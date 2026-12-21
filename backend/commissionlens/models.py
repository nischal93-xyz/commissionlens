"""Shared data models: observations from the poller, discrepancies from the validator."""

from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum
from typing import Any

from pydantic import BaseModel


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Identity(BaseModel):
    type: str | None  # DeviceType name, or None if the code is unknown
    unit_id: int
    ip: str
    prefix_len: int
    heartbeat: int
    firmware: str
    status: int


class Observation(BaseModel):
    """Latest known live state of one Modbus endpoint."""

    endpoint: str
    device: str | None = None  # expected device name; None = not declared
    reachable: bool = False
    consecutive_failures: int = 0
    last_poll: datetime | None = None
    last_seen: datetime | None = None
    heartbeat_changed_at: datetime | None = None
    latency_ms: float | None = None
    identity: Identity | None = None
    values: dict[str, float] = {}


class DiscrepancyType(StrEnum):
    unreachable = "unreachable"
    wrong_ip = "wrong_ip"
    duplicate_unit_id = "duplicate_unit_id"
    stale_data = "stale_data"
    out_of_range = "out_of_range"
    unmapped_device = "unmapped_device"


class Severity(StrEnum):
    critical = "critical"
    warning = "warning"


class Discrepancy(BaseModel):
    device: str
    type: DiscrepancyType
    severity: Severity
    expected: Any
    observed: Any
    timestamp: datetime
    message: str = ""
    point: str | None = None  # register name for out_of_range

    def key(self) -> tuple:
        return (self.device, self.type.value, self.point or "")


class CheckStatus(StrEnum):
    passed = "pass"
    warn = "warn"
    fail = "fail"


class Check(BaseModel):
    device: str
    check: str
    status: CheckStatus
    detail: str = ""
