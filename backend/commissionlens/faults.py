"""Runtime fault injection for the simulator.

Faults are *protocol-level symptoms* (what a poller would see), not physical-layer
models: link_down drops every Modbus request, it does not model a cut cable, a bad
SFP or a spanning-tree event. See ADR 0004.

Every fault is reversible at runtime. The device's overrides are recomputed from the
set of active faults on every change, so clearing one fault never disturbs another.
"""

from __future__ import annotations

import itertools
from datetime import datetime
from enum import StrEnum
from typing import Any

from pydantic import BaseModel, Field

from .models import utcnow
from .registers import point_by_name
from .simulator.device import Overrides, SimDevice


class FaultType(StrEnum):
    link_down = "link_down"
    subnet_mismatch = "subnet_mismatch"
    stale_polling = "stale_polling"
    duplicate_unit_id = "duplicate_unit_id"
    register_out_of_range = "register_out_of_range"


#: Which discrepancy the validator is expected to raise for each fault.
EXPECTED_DISCREPANCY = {
    FaultType.link_down: "unreachable",
    FaultType.subnet_mismatch: "wrong_ip",
    FaultType.stale_polling: "stale_data",
    FaultType.duplicate_unit_id: "duplicate_unit_id",
    FaultType.register_out_of_range: "out_of_range",
}

DESCRIPTIONS = {
    FaultType.link_down: "Device stops answering Modbus requests (frames silently dropped).",
    FaultType.subnet_mismatch: "Device advertises an IP outside its declared subnet. params: ip",
    FaultType.stale_polling: "Device answers but its values and heartbeat stop updating.",
    FaultType.duplicate_unit_id: "Device advertises another device's unit ID. params: unit_id",
    FaultType.register_out_of_range: "One register is forced outside its range. params: point, value",
}


class FaultRequest(BaseModel):
    type: FaultType
    device: str
    params: dict[str, Any] = Field(default_factory=dict)


class Fault(FaultRequest):
    id: str
    created_at: datetime
    expected_discrepancy: str


class FaultError(ValueError):
    pass


class FaultManager:
    def __init__(self, devices: dict[str, SimDevice]):
        self.devices = devices
        self._faults: dict[str, Fault] = {}
        self._ids = itertools.count(1)

    def list(self) -> list[Fault]:
        return list(self._faults.values())

    def inject(self, req: FaultRequest) -> Fault:
        if req.device not in self.devices:
            raise FaultError(f"unknown device {req.device!r}; known: {sorted(self.devices)}")
        params = self._resolve_params(req)
        # one fault of each type per device: re-injecting replaces the old one
        for f in list(self._faults.values()):
            if f.device == req.device and f.type == req.type:
                del self._faults[f.id]
        fault = Fault(id=f"F{next(self._ids)}", type=req.type, device=req.device, params=params,
                      created_at=utcnow(), expected_discrepancy=EXPECTED_DISCREPANCY[req.type])
        self._faults[fault.id] = fault
        self._apply(req.device)
        return fault

    def clear(self, fault_id: str) -> Fault:
        fault = self._faults.pop(fault_id, None)
        if fault is None:
            raise KeyError(fault_id)
        self._apply(fault.device)
        return fault

    def clear_matching(self, device: str | None = None, type: FaultType | None = None) -> list[Fault]:
        cleared = [f for f in self._faults.values()
                   if (device is None or f.device == device) and (type is None or f.type == type)]
        for f in cleared:
            self.clear(f.id)
        return cleared

    # ---------------------------------------------------------------
    def _resolve_params(self, req: FaultRequest) -> dict[str, Any]:
        dev = self.devices[req.device]
        p = dict(req.params)
        if req.type == FaultType.subnet_mismatch:
            if "ip" not in p:
                o = dev.cfg.ip.split(".")
                o[2] = str((int(o[2]) + 100) % 256)
                p["ip"] = ".".join(o)
        elif req.type == FaultType.duplicate_unit_id:
            if "unit_id" not in p:
                others = sorted((d for d in self.devices.values() if d.name != dev.name),
                                key=lambda d: d.cfg.unit_id)
                if not others:
                    raise FaultError("duplicate_unit_id needs at least two devices")
                p["unit_id"] = others[0].cfg.unit_id
                p["collides_with"] = others[0].name
            p["unit_id"] = int(p["unit_id"])
        elif req.type == FaultType.register_out_of_range:
            analog = [pt for pt in dev.points if pt.kind == "analog"]
            name = p.get("point") or analog[0].name
            try:
                pt = point_by_name(dev.cfg.type, name)
            except KeyError as e:
                raise FaultError(str(e)) from None
            p["point"] = name
            p["value"] = float(p.get("value", pt.max + (pt.max - pt.min) * 0.25))
        return p

    def _apply(self, device: str) -> None:
        dev = self.devices[device]
        ov = Overrides()
        for f in self._faults.values():
            if f.device != device:
                continue
            match f.type:
                case FaultType.link_down:
                    ov.link_down = True
                case FaultType.stale_polling:
                    ov.frozen = True
                case FaultType.subnet_mismatch:
                    ov.ip = f.params["ip"]
                case FaultType.duplicate_unit_id:
                    ov.unit_id = f.params["unit_id"]
                case FaultType.register_out_of_range:
                    ov.values[f.params["point"]] = f.params["value"]
        dev.overrides = ov
