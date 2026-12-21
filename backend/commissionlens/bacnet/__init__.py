"""Optional BACnet/IP profile (stretch goal).

A *mirror* of the Modbus simulator: every device in ``sim/devices.yaml`` is also exposed as
a BACnet/IP device (one UDP port each) with an analog-input object per analog point, plus
a probe that reads them back and checks them against ``expected_topology.json``.

It is deliberately separate from the Modbus pipeline: the API and UI do not use it yet.
Requires the ``bacnet`` extra (bacpypes3).
"""

BASE_PORT = 47809  # device i listens on BASE_PORT + i (47808 is left free for real BACnet)
INSTANCE_OFFSET = 1000  # BACnet device instance = INSTANCE_OFFSET + Modbus unit id

UNITS = {
    "degC": "degreesCelsius",
    "%": "percent",
    "Pa": "pascals",
    "rpm": "revolutionsPerMinute",
    "A": "amperes",
    "mm/s": "millimetersPerSecond",
    "L/s": "litersPerSecond",
    "m3": "cubicMeters",
    "mA": "milliamperes",
}


def resolve_bind_host(host: str) -> str:
    """bacpypes3 needs a concrete interface IP (0.0.0.0 makes it bind a bogus broadcast)."""
    import socket

    if host in ("", "0.0.0.0"):
        return socket.gethostbyname(socket.gethostname())
    return host
