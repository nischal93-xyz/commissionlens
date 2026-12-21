"""Declared (expected) topology, loaded from ``expected_topology.json``."""

from __future__ import annotations

import ipaddress
import json
import os
from pathlib import Path

from pydantic import BaseModel, Field, field_validator, model_validator

from . import REPO_ROOT
from .registers import DeviceType, points_for

DEFAULT_TOPOLOGY_PATH = REPO_ROOT / "expected_topology.json"


class Subnet(BaseModel):
    name: str
    cidr: str
    vlan: int | None = None

    @property
    def network(self) -> ipaddress.IPv4Network:
        return ipaddress.IPv4Network(self.cidr)


class Endpoint(BaseModel):
    host: str = "localhost"
    port: int

    def key(self) -> str:
        return f"{self.host}:{self.port}"


class Range(BaseModel):
    min: float
    max: float

    def contains(self, v: float) -> bool:
        return self.min <= v <= self.max


class ExpectedDevice(BaseModel):
    name: str
    type: str
    unit_id: int = Field(ge=1, le=247)
    ip: str
    subnet: str
    endpoint: Endpoint
    location: str | None = None
    registers: dict[str, Range] = {}

    @field_validator("type")
    @classmethod
    def _known_type(cls, v: str) -> str:
        DeviceType[v]
        return v

    @model_validator(mode="after")
    def _known_registers(self):
        names = {p.name for p in points_for(self.type)}
        unknown = set(self.registers) - names
        if unknown:
            raise ValueError(f"{self.name}: unknown register(s) {sorted(unknown)}")
        return self


class Discovery(BaseModel):
    """Ports scanned for devices that are on the wire but not declared."""

    host: str = "localhost"
    port_range: tuple[int, int] | None = None
    interval_s: float = 5.0


class Timing(BaseModel):
    poll_interval_s: float = 0.5
    request_timeout_s: float = 0.2
    attempts: int = 3
    stale_after_s: float = 1.5


class Topology(BaseModel):
    site: str
    description: str | None = None
    subnets: list[Subnet]
    devices: list[ExpectedDevice]
    timing: Timing = Timing()
    discovery: Discovery = Discovery()

    @model_validator(mode="after")
    def _check_refs(self):
        subnets = {s.name for s in self.subnets}
        for d in self.devices:
            if d.subnet not in subnets:
                raise ValueError(f"{d.name}: unknown subnet {d.subnet!r}")
        names = [d.name for d in self.devices]
        if len(names) != len(set(names)):
            raise ValueError("device names must be unique")
        return self

    def subnet(self, name: str) -> Subnet:
        return next(s for s in self.subnets if s.name == name)

    def device(self, name: str) -> ExpectedDevice:
        return next(d for d in self.devices if d.name == name)

    def with_host(self, host: str) -> "Topology":
        """Point every endpoint (and discovery) at ``host`` (e.g. the compose service)."""
        t = self.model_copy(deep=True)
        for d in t.devices:
            d.endpoint.host = host
        t.discovery.host = host
        return t


def load_topology(path: str | Path | None = None) -> Topology:
    path = Path(path or os.environ.get("CL_TOPOLOGY_FILE") or DEFAULT_TOPOLOGY_PATH)
    topo = Topology.model_validate(json.loads(Path(path).read_text()))
    host = os.environ.get("CL_SIM_HOST")
    return topo.with_host(host) if host else topo
