# Overnight notes

_Summary goes here at the end of the run._

## Log

### Slice 1: Simulator
- **Assumption:** all simulated devices live in one simulator process/container. Each device is a separate Modbus TCP endpoint (one port each). The device "IP" is what the device *advertises* in identity registers 2-5, not a real interface address. This keeps Docker networking trivial and still lets the validator check IP/subnet declarations. See ADR 0003.
- **Assumption:** devices answer every unit ID and advertise their configured unit ID in register 1 (many TCP-native devices ignore the MBAP unit ID). This is what makes duplicate_unit_id observable from the poller side.
- **Choice:** shared identity block (HR 0-9: type, unit id, IP octets, prefix, heartbeat, firmware, status) + per-type process block at HR 100+. Holding and input register reads hit the same image. Unsigned 16-bit with per-point scale; no signed/float32 values (synthetic ranges never go negative).
- **Choice:** drift is a mean-reverting random walk (Ornstein-Uhlenbeck flavour) clamped to physical bounds; totalizer integrates flow; RIO digital inputs flip occasionally. Seeded per device for reproducibility.
- **Choice:** packet loss and (later) link_down are simulated by silently dropping the request inside the pymodbus server context, so clients see a timeout exactly like a lost frame.
- **Tradeoff:** pymodbus 3.16 marks `ModbusServerContext` deprecated in favour of `SimDevice`; we subclass it to get async hooks for latency/loss. Pinned `pymodbus<4`. Open question: migrate to SimDevice API when pymodbus 4 lands.
- Devices are read-only (writes return ILLEGAL_FUNCTION); commissioning here is observation only.
