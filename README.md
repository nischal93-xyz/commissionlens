# CommissionLens

Simulated Modbus TCP facility network + declarative topology validator. Synthetic data only.

_Full README is written in slice 6._

## Fault injection

Faults are **simulated protocol-level symptoms, not physical-layer models.** `link_down`
means the device stops answering Modbus requests; it does not model a cut cable, a failed
transceiver or a switch port going err-disabled. Likewise `subnet_mismatch` changes the IP
address a device *advertises* in its identity registers; no real interface is re-addressed.

| Fault | What the simulator does | Validator reports |
|---|---|---|
| `link_down` | silently drops every request | `unreachable` |
| `subnet_mismatch` | advertises an IP outside its declared subnet | `wrong_ip` |
| `stale_polling` | keeps answering, but values and heartbeat freeze | `stale_data` |
| `duplicate_unit_id` | advertises another device's unit ID | `duplicate_unit_id` |
| `register_out_of_range` | forces one register outside its declared range | `out_of_range` |

All faults are reversible at runtime without restarting the simulator:

```bash
commissionlens faults inject link_down AHU-1
commissionlens faults inject register_out_of_range EF-1 --param point=vibration --param value=9.5
commissionlens faults list
commissionlens faults clear F1        # or --all, --device EF-1, --type link_down
```
