# 0002: Write the simulator in Python on pymodbus

**Status:** accepted

## Context
We need several devices with realistic, drifting values, per-device latency and packet
loss, and runtime fault injection, all controllable from tests.

## Decision
Write the simulator in Python 3.12 on pymodbus, running one `ModbusTcpServer` per device in a
single asyncio event loop. The poller, validator and API are also Python, sharing models.

## Consequences
- One language for the whole backend; the register map is defined once (`registers.py`) and
  used by both simulator and poller.
- Tests can start the whole simulator in-process on random ports in well under a second.
- Latency, loss and link_down are implemented in a custom server context that sleeps or
  silently drops a request, which looks exactly like a lost frame to the client.
- pymodbus 3.16 deprecates the datastore context API we hook into, in favour of `SimDevice`.
  We pin `pymodbus<4` and will migrate when v4 ships.
- Python is not the fastest choice for thousands of devices; for a demo with six it is irrelevant.
