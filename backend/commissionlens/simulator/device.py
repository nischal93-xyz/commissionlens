"""In-memory state of one simulated device: register values, drift, and fault overrides."""

from __future__ import annotations

import random
import time
from dataclasses import dataclass, field

from ..registers import (
    IDENTITY_COUNT,
    PROCESS_BASE,
    REG_DEVICE_TYPE,
    REG_FIRMWARE,
    REG_HEARTBEAT,
    REG_IP_BASE,
    REG_PREFIX_LEN,
    REG_STATUS,
    REG_UNIT_ID,
    Point,
    points_for,
    process_count,
)
from .config import DeviceConfig


@dataclass
class Overrides:
    """Runtime fault overrides. Clearing a fault resets the matching field."""

    link_down: bool = False
    frozen: bool = False  # stale_polling: values + heartbeat stop updating
    ip: str | None = None  # subnet_mismatch
    unit_id: int | None = None  # duplicate_unit_id
    values: dict[str, float] = field(default_factory=dict)  # register_out_of_range

    def any(self) -> bool:
        return bool(self.link_down or self.frozen or self.ip or self.unit_id or self.values)


def _firmware_word(fw: str) -> int:
    major, _, minor = fw.partition(".")
    return (int(major or 0) & 0xFF) << 8 | (int(minor or 0) & 0xFF)


class SimDevice:
    def __init__(self, cfg: DeviceConfig, rng: random.Random | None = None):
        self.cfg = cfg
        self.rng = rng or random.Random()
        self.points: tuple[Point, ...] = points_for(cfg.type)
        self.values: dict[str, float] = {p.name: p.nominal for p in self.points}
        self.heartbeat = 0
        self.overrides = Overrides()
        self.started_at = time.time()
        self.last_update = self.started_at
        self.requests_served = 0
        self.requests_dropped = 0

    # ----- identity as currently advertised (faults applied) -----
    @property
    def name(self) -> str:
        return self.cfg.name

    @property
    def effective_ip(self) -> str:
        return self.overrides.ip or self.cfg.ip

    @property
    def effective_unit_id(self) -> int:
        return self.overrides.unit_id or self.cfg.unit_id

    # ----- dynamics -----
    def step(self, dt: float = 1.0) -> None:
        """Advance one update tick. Frozen devices do not change at all."""
        if self.overrides.frozen:
            return
        self.heartbeat = (self.heartbeat + 1) & 0xFFFF
        self.last_update = time.time()
        for p in self.points:
            v = self.values[p.name]
            if p.kind == "counter":
                # totalizer integrates flow (if present) or creeps upward.
                flow = self.values.get("flow_rate", 1.0)
                v = (v + flow * dt * 0.001) % 65536
            elif p.kind == "bitmap":
                if self.rng.random() < 0.05:
                    v = int(v) ^ (1 << self.rng.randrange(16))
            else:
                # Ornstein-Uhlenbeck style: mean-reverting random walk, clamped.
                v += p.theta * (p.nominal - v) + self.rng.gauss(0.0, p.sigma)
                v = min(p.max, max(p.min, v))
            self.values[p.name] = v

    def value(self, name: str) -> float:
        if name in self.overrides.values:
            return self.overrides.values[name]
        return self.values[name]

    # ----- register image -----
    def identity_registers(self) -> list[int]:
        regs = [0] * IDENTITY_COUNT
        regs[REG_DEVICE_TYPE] = int(self.cfg.type)
        regs[REG_UNIT_ID] = self.effective_unit_id
        for i, octet in enumerate(self.effective_ip.split(".")):
            regs[REG_IP_BASE + i] = int(octet)
        regs[REG_PREFIX_LEN] = self.cfg.prefix_len
        regs[REG_HEARTBEAT] = self.heartbeat
        regs[REG_FIRMWARE] = _firmware_word(self.cfg.firmware)
        status = 0b1  # running
        if self.overrides.values:
            status |= 0b10  # alarm
        regs[REG_STATUS] = status
        return regs

    def process_registers(self) -> list[int]:
        regs = [0] * process_count(self.cfg.type)
        for p in self.points:
            regs[p.address - PROCESS_BASE] = p.to_raw(self.value(p.name))
        return regs

    def register_image(self) -> list[int]:
        """Contiguous image HR 0..end of process block; 10..99 are reserved (0)."""
        image = self.identity_registers() + [0] * (PROCESS_BASE - IDENTITY_COUNT)
        return image + self.process_registers()

    def read(self, address: int, count: int) -> list[int] | None:
        """Return ``count`` holding registers from ``address`` or None if out of map."""
        image = self.register_image()
        if address < 0 or address + count > len(image):
            return None
        return image[address : address + count]

    def snapshot(self) -> dict:
        """Ground-truth view (for the simulator control API and tests)."""
        return {
            "name": self.name,
            "type": self.cfg.type.name,
            "port": self.cfg.port,
            "configured_ip": self.cfg.ip,
            "effective_ip": self.effective_ip,
            "configured_unit_id": self.cfg.unit_id,
            "effective_unit_id": self.effective_unit_id,
            "heartbeat": self.heartbeat,
            "values": {p.name: round(self.value(p.name), 3) for p in self.points},
            "link_down": self.overrides.link_down,
            "frozen": self.overrides.frozen,
            "requests_served": self.requests_served,
            "requests_dropped": self.requests_dropped,
        }
