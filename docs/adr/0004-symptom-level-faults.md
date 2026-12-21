# 0004: Model faults as protocol-level symptoms

**Status:** accepted

## Context
Real commissioning faults have physical causes: a bad crimp, a wrong VLAN on a switch port,
a DIP switch set to the wrong address, a sensor wired to the wrong input. Modelling those
physically (link layer, switch fabric, electrical signals) is a project of its own.

## Decision
Faults are injected as the *symptom a Modbus poller would observe*: no answer
(`link_down`), a wrong advertised address (`subnet_mismatch`), frozen data (`stale_polling`),
a colliding unit ID (`duplicate_unit_id`) or an impossible value (`register_out_of_range`).
Every fault is reversible at runtime and recorded with the discrepancy it should produce.

## Consequences
- Each fault maps one-to-one to a validator discrepancy, so integration tests can assert
  inject -> detect -> clear -> resolve for every fault type.
- The demo can break and fix things on stage in about a second.
- We cannot say *why* a link is down (cable vs. switch vs. power). The README says plainly
  that these are not physical-layer models.
