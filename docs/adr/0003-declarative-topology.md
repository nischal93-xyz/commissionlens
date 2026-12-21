# 0003: Validate against a declarative expected topology

**Status:** accepted

## Context
Commissioning is checking that what was installed matches what was designed. The design
usually lives in spreadsheets and drawings; the installed system lives on the wire.

## Decision
The design is a single JSON file, `expected_topology.json`, listing subnets and devices with
type, unit ID, IP, subnet, endpoint and expected register ranges. The validator is a pure
function `validate(topology, observations, now) -> [Discrepancy]`.

Because all simulated devices run on one host, each device has two addresses:
- `endpoint` (host:port): how the poller reaches it in this simulation;
- `ip`: the address the device *advertises* in its identity registers, which is what the
  IP and subnet checks compare.

## Consequences
- The plan is reviewable and diffable in git, and the same file drives the UI graph.
- A pure validator is easy to unit test with fixtures, one test per discrepancy type.
- Clean plan + clean simulator = zero discrepancies, which is itself a test.
- The advertised-IP approach is a simplification. On a real network the poller would reach
  devices by their IP, and a wrong IP would usually show up as unreachable plus an unmapped
  device somewhere else. This is stated in the README limitations.
- Devices answer any unit ID and report their own in HR 1, which is what makes duplicates
  visible to a single poller.
