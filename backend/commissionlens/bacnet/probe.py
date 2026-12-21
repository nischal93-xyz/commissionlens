"""Read the BACnet mirror and validate it against the expected topology."""

from __future__ import annotations

import asyncio
import socket

from bacpypes3.pdu import Address

from ..models import Discrepancy, DiscrepancyType as T, Severity, utcnow
from ..simulator.config import SimulatorConfig
from ..topology import Topology
from . import BASE_PORT, INSTANCE_OFFSET, resolve_bind_host
from .sim import make_app


class BacnetProbe:
    def __init__(self, topology: Topology, config: SimulatorConfig, *, target_host: str,
                 bind: str | None = None, base_port: int = BASE_PORT, timeout: float = 1.5):
        self.topology, self.config = topology, config
        # bacpypes3 addresses need an IP, not a hostname (e.g. the compose service name)
        self.target_host = socket.gethostbyname(target_host)
        self.base_port, self.timeout = base_port, timeout
        bind = bind or f"{resolve_bind_host('0.0.0.0')}:47900"
        self.app = make_app("commissionlens-probe", 4194000, bind)
        self.index = {d.name: i for i, d in enumerate(config.devices)}

    def close(self) -> None:
        self.app.close()

    async def read_device(self, name: str) -> dict | None:
        """Return {'name', 'instance', 'values'} or None if the device does not answer."""
        i = self.index.get(name)
        if i is None:
            return None
        addr = Address(f"{self.target_host}:{self.base_port + i}")
        unit_id = next(d.unit_id for d in self.topology.devices if d.name == name)
        inst = INSTANCE_OFFSET + unit_id
        try:
            obj_name = await asyncio.wait_for(
                self.app.read_property(addr, f"device,{inst}", "object-name"), self.timeout)
            objects = await asyncio.wait_for(
                self.app.read_property(addr, f"device,{inst}", "object-list"), self.timeout)
            values = {}
            for oid in objects:
                if str(oid[0]) != "analog-input":
                    continue
                pname = await asyncio.wait_for(self.app.read_property(addr, oid, "object-name"), self.timeout)
                pv = await asyncio.wait_for(self.app.read_property(addr, oid, "present-value"), self.timeout)
                values[str(pname)] = float(pv)
        except (asyncio.TimeoutError, Exception):
            return None
        return {"name": str(obj_name), "instance": inst, "values": values}

    async def validate(self) -> list[Discrepancy]:
        now = utcnow()
        out: list[Discrepancy] = []
        results = await asyncio.gather(*(self.read_device(d.name) for d in self.topology.devices))
        for dev, r in zip(self.topology.devices, results):
            if r is None:
                out.append(Discrepancy(device=dev.name, type=T.unreachable, severity=Severity.critical,
                                       expected=f"BACnet device {INSTANCE_OFFSET + dev.unit_id}",
                                       observed=None, timestamp=now,
                                       message=f"{dev.name} did not answer BACnet ReadProperty"))
                continue
            for point, rng in dev.registers.items():
                v = r["values"].get(point)
                if v is not None and not rng.contains(v):
                    out.append(Discrepancy(device=dev.name, type=T.out_of_range, severity=Severity.warning,
                                           expected={"min": rng.min, "max": rng.max}, observed=round(v, 3),
                                           timestamp=now, point=point,
                                           message=f"{dev.name}.{point} = {v:g} (BACnet) outside range"))
        return out
