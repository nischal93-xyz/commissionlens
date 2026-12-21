"""Load the simulator's device list from ``sim/devices.yaml``."""

from __future__ import annotations

import ipaddress
import os
from pathlib import Path

import yaml
from pydantic import BaseModel, Field, field_validator

from .. import REPO_ROOT
from ..registers import DeviceType

DEFAULT_DEVICES_PATH = REPO_ROOT / "sim" / "devices.yaml"


class PollBehavior(BaseModel):
    """How the device responds to polls. All values are simulated."""

    latency_ms: float = Field(10.0, ge=0)
    jitter_ms: float = Field(5.0, ge=0)
    packet_loss: float = Field(0.0, ge=0.0, le=1.0)
    update_interval_s: float = Field(0.5, gt=0)


class DeviceConfig(BaseModel):
    name: str
    type: DeviceType
    unit_id: int = Field(ge=1, le=247)
    ip: str
    prefix_len: int = Field(24, ge=8, le=30)
    port: int = Field(ge=1, le=65535)
    firmware: str = "1.0"
    poll: PollBehavior = PollBehavior()

    @field_validator("type", mode="before")
    @classmethod
    def _type_from_name(cls, v):
        if isinstance(v, str):
            return DeviceType[v]
        return v

    @field_validator("ip")
    @classmethod
    def _valid_ip(cls, v: str) -> str:
        ipaddress.IPv4Address(v)
        return v


class SimulatorConfig(BaseModel):
    bind_host: str = "0.0.0.0"
    control_port: int = 8001
    seed: int | None = 42
    devices: list[DeviceConfig]

    @field_validator("devices")
    @classmethod
    def _unique(cls, devices: list[DeviceConfig]):
        names = [d.name for d in devices]
        ports = [d.port for d in devices]
        if len(set(names)) != len(names):
            raise ValueError("device names must be unique")
        if len(set(ports)) != len(ports):
            raise ValueError("device ports must be unique (one TCP endpoint per device)")
        return devices


def load_config(path: str | Path | None = None) -> SimulatorConfig:
    path = Path(path or os.environ.get("CL_DEVICES_FILE") or DEFAULT_DEVICES_PATH)
    with open(path) as fh:
        raw = yaml.safe_load(fh)
    return SimulatorConfig.model_validate(raw)
