# Expo demo script (3 minutes)

Setup before visitors arrive: `docker compose up`, open http://localhost:3000 full screen,
press **Clean**. Everything should be green with 0 discrepancies.

## 0:00 - The problem (30 s)
> "When a building's controls are installed, someone has to check that every device on the
> network is the one on the drawings: right address, right ID, sending sensible data. That is
> usually done by hand with a laptop and a spreadsheet. CommissionLens does it continuously."

Point at the graph: core switch, two subnets, six devices (two air handlers, two exhaust fans,
a flow meter, a remote I/O panel). Point at the checklist: 30 checks, all passing.
Mention: "All of this is a simulation with made-up data, talking real Modbus TCP."

## 0:30 - Link Down (30 s)
Press **Link Down**. AHU-1 turns red within about a second, the edge goes dashed, a LINK DOWN
badge appears, Reachable fails in the checklist.
> "The air handler stopped answering. The other checks for it go amber: we can't verify what we
> can't reach."

## 1:00 - Duplicate ID (30 s)
Press **Duplicate ID**. EF-1 and EF-2 both turn red; EF-2's unit shows 3 in red.
> "Someone set EF-2's address to the same as EF-1. On a serial gateway that means two devices
> answer the same request. The tool flags both, because you don't know which one is wrong yet."

## 1:30 - Subnet Mismatch and Stale Data (40 s)
Press **Subnet Mismatch**: FM-1 reports 10.20.102.31, outside 10.20.2.0/24.
Press **Stale Data**: RIO-1 stays reachable but goes amber after ~1.5 s.
> "Stale data is the sneaky one: the device answers, so a ping looks fine, but its values
> stopped changing. We watch a heartbeat register to catch it."

## 2:10 - Break it / Fix it (20 s)
Press **Clean**, then **Break it** (EF-2 goes red), then **Fix it** (green again).
> "Faults are reversible at runtime. Nothing restarts."

## 2:30 - Report (30 s)
Press **Out of Range**, filter the diff table to **warn**, then click **Markdown** export and
open the file.
> "Every discrepancy has expected, observed, severity and a timestamp, and exports to JSON,
> CSV or Markdown for the commissioning record."

Close: "Next steps would be BACnet support and running it against real lab hardware."

## If something goes wrong
- Graph says "Waiting for API...": `docker compose ps`, then `docker compose restart api`.
- A device stays red after Clean: press Clean again; check `docker compose logs simulator`.
- Fallback with no Docker: `make dev-api` and `make dev-ui`.
