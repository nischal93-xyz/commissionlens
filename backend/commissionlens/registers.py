"""Register maps for the four simulated device types.

All registers are Modbus *holding registers* (function code 3), 0-based addresses.
Every device type shares the same identity block (0-9) so a poller can discover
what it is talking to before reading the process block (100+).

Values are stored as unsigned 16-bit integers. ``scale`` converts raw -> engineering
units: ``eng = raw / scale``. Signed values are not needed for the synthetic ranges
used here, which keeps the map simple (noted in OVERNIGHT_NOTES.md).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import IntEnum


class DeviceType(IntEnum):
    ahu = 1
    exhaust_fan = 2
    flow_meter = 3
    remote_io = 4


# Identity block addresses
REG_DEVICE_TYPE = 0
REG_UNIT_ID = 1
REG_IP_BASE = 2  # 2..5 = four IPv4 octets
REG_PREFIX_LEN = 6
REG_HEARTBEAT = 7
REG_FIRMWARE = 8
REG_STATUS = 9
IDENTITY_COUNT = 10

PROCESS_BASE = 100


@dataclass(frozen=True)
class Point:
    """One process value in a device's register map."""

    name: str
    address: int
    unit: str
    scale: float
    nominal: float
    min: float  # physical lower bound the simulator never drifts below
    max: float  # physical upper bound the simulator never drifts above
    sigma: float  # random-walk step size per tick, engineering units
    theta: float = 0.15  # mean-reversion strength per tick (0 = pure random walk)
    kind: str = "analog"  # "analog" | "counter" | "bitmap"

    def to_raw(self, value: float) -> int:
        return max(0, min(0xFFFF, int(round(value * self.scale))))

    def from_raw(self, raw: int) -> float:
        return raw / self.scale


REGISTER_MAPS: dict[DeviceType, tuple[Point, ...]] = {
    DeviceType.ahu: (
        Point("supply_air_temp", 100, "degC", 10, 13.0, 8.0, 22.0, 0.15),
        Point("return_air_temp", 101, "degC", 10, 22.5, 16.0, 30.0, 0.1),
        Point("supply_fan_speed", 102, "%", 10, 65.0, 0.0, 100.0, 1.0),
        Point("outdoor_damper", 103, "%", 10, 30.0, 0.0, 100.0, 1.0),
        Point("duct_static_pressure", 104, "Pa", 1, 250.0, 0.0, 600.0, 4.0),
    ),
    DeviceType.exhaust_fan: (
        Point("fan_speed", 100, "rpm", 1, 1150.0, 0.0, 1800.0, 12.0),
        Point("motor_current", 101, "A", 10, 6.2, 0.0, 15.0, 0.08),
        Point("vibration", 102, "mm/s", 100, 1.8, 0.0, 12.0, 0.05),
    ),
    DeviceType.flow_meter: (
        Point("flow_rate", 100, "L/s", 10, 42.0, 0.0, 120.0, 0.6),
        Point("fluid_temp", 101, "degC", 10, 7.5, 2.0, 20.0, 0.05),
        Point("totalizer", 102, "m3", 1, 1000.0, 0.0, 65535.0, 0.0, kind="counter"),
    ),
    DeviceType.remote_io: (
        Point("digital_inputs", 100, "bitmap", 1, 0b0000000010110101, 0, 0xFFFF, 0.0, kind="bitmap"),
        Point("analog_in_1", 101, "mA", 100, 12.0, 4.0, 20.0, 0.1),
        Point("analog_in_2", 102, "mA", 100, 8.0, 4.0, 20.0, 0.1),
        Point("panel_temp", 103, "degC", 10, 31.0, 10.0, 60.0, 0.05),
    ),
}


def points_for(device_type: DeviceType | str) -> tuple[Point, ...]:
    if isinstance(device_type, str):
        device_type = DeviceType[device_type]
    return REGISTER_MAPS[device_type]


def point_by_name(device_type: DeviceType | str, name: str) -> Point:
    for p in points_for(device_type):
        if p.name == name:
            return p
    raise KeyError(f"{device_type} has no point named {name!r}")


def process_count(device_type: DeviceType | str) -> int:
    pts = points_for(device_type)
    return max(p.address for p in pts) - PROCESS_BASE + 1
