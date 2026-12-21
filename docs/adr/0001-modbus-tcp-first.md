# 0001: Start with Modbus TCP only

**Status:** accepted

## Context
Building and industrial networks speak many protocols (Modbus TCP and RTU, BACnet/IP and
MS/TP, proprietary ones). A senior design project has a fixed deadline and needs one thing
that works end to end on demo day.

## Decision
Support Modbus TCP only in the first version. BACnet/IP is a stretch goal behind a separate,
optional Docker Compose profile.

## Consequences
- Modbus TCP is simple (MBAP header + function code + registers), widely documented, and
  has a mature Python library, so the time goes into validation logic rather than protocol plumbing.
- It runs over plain TCP, so it works inside Docker without serial ports or broadcast traffic.
- Modbus has no built-in discovery or object model. Identity (type, unit ID, IP) has to come
  from a register convention we define (HR 0-9). A BACnet version would get much of that for
  free from Who-Is / I-Am and device objects.
- The validator, faults, API and UI are protocol-agnostic in shape (`Observation` in,
  `Discrepancy` out), so a second protocol means a new poller, not a rewrite.
