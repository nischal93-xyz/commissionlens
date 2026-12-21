# CommissionLens

**Does the network on the wire match the network on paper?**

CommissionLens simulates a small building-automation network of Modbus TCP devices and
continuously checks what it observes against a declared *expected topology*. When a device
goes quiet, answers from the wrong subnet, clones another device's unit ID, stops updating
or reports an impossible value, CommissionLens flags it within about a second and shows it
on a live topology graph, a commissioning checklist and an expected-vs-observed table.

Built by **Nischal** as an undergraduate Senior Design Expo project.

> **Everything here is synthetic.** Device names, IP addresses, register maps and values
> are invented for the demo. No real equipment, site, vendor or customer data is used.

![dashboard](docs/screenshot.png)

## Quick start

```bash
git clone <this repo> commissionlens && cd commissionlens
docker compose up --build
```

| What | Where |
|---|---|
| Dashboard | http://localhost:3000 |
| API + OpenAPI docs | http://localhost:8000/docs |
| Simulator control API (ground truth, faults) | http://localhost:8001/docs |
| Modbus TCP devices | `localhost:5021` - `localhost:5026` |

Click a scenario in the preset bar (Clean, Link Down, Duplicate ID, Subnet Mismatch,
Stale Data, Out of Range) or press **Break it** / **Fix it**. The demo walkthrough is in
[docs/expo-script.md](docs/expo-script.md).

### Browser-only demo (no backend)

`NEXT_PUBLIC_DEMO=1` builds a static site where a TypeScript port of the simulator, fault
injection and validator runs in the browser. It is what the public demo link serves
(Vercel via `vercel.json`, or GitHub Pages via `.github/workflows/pages.yml`). It imitates
the real pipeline's behaviour; it does not speak Modbus.

```bash
cd frontend && NEXT_PUBLIC_DEMO=1 npx next build   # static files in frontend/out
```

### Without Docker

Needs Python 3.12 and Node 22.

```bash
make install      # .venv + frontend/node_modules
make dev-api      # API with the simulator embedded, :8000
make dev-ui       # Next.js dev server, :3000 (second terminal)
make test         # backend tests, frontend typecheck + build, Playwright smoke test
```

The Playwright smoke test needs a Chromium: `cd frontend && npx playwright install chromium`.

## Architecture

```mermaid
flowchart LR
    subgraph sim["simulator container"]
        Y[sim/devices.yaml] --> S
        S["6 simulated devices<br/>pymodbus TCP servers<br/>:5021-5026"]
        F["FaultManager"] -- overrides --> S
        C["control API :8001"] --> F
    end
    subgraph api["api container"]
        T[expected_topology.json] --> V
        P["Poller<br/>(one task per endpoint<br/>+ port-range discovery)"] --> V["Validator<br/>(pure function)"]
        V --> M["Monitor snapshot<br/>state, discrepancies,<br/>checklist, faults"]
        M --> R["REST + SSE :8000"]
    end
    subgraph ui["ui container"]
        N["Next.js dashboard :3000<br/>React Flow graph, checklist,<br/>diff table, presets, export"]
    end
    P -- "Modbus TCP FC3" --> S
    R -- "POST/DELETE /faults" --> C
    N -- "EventSource /stream" --> R
    N -- "POST /scenarios, GET /report" --> R
    CLI["commissionlens CLI"] --> R
```

**Repository layout**

```
sim/devices.yaml              simulated devices: type, unit id, advertised IP, port, latency, loss
expected_topology.json        the plan: subnets, devices, endpoints, register ranges, timing
backend/commissionlens/
  registers.py                register maps for the 4 device types
  simulator/                  devices, drift, pymodbus servers, control API
  faults.py                   runtime fault injection
  poller.py, validator.py     observe and compare
  api/                        FastAPI app, monitor, SSE
  report.py                   JSON / CSV / Markdown reports
  cli.py                      `commissionlens faults inject ...`
backend/tests/                pytest: simulator, validator fixtures, fault round trips, API
frontend/                     Next.js + Tailwind + React Flow, Playwright smoke test
docs/adr/                     architecture decision records
docs/expo-script.md           3-minute demo flow
```

## Device types and register map

All registers are holding registers (FC3), 0-based. Every device shares an identity block:

| HR | Meaning |
|---|---|
| 0 | device type code (1 AHU, 2 exhaust fan, 3 flow meter, 4 remote I/O) |
| 1 | unit ID the device believes it has |
| 2-5 | advertised IPv4 address, one octet per register |
| 6 | prefix length |
| 7 | heartbeat counter (increments every update tick) |
| 8 | firmware (major << 8 \| minor) |
| 9 | status bits (bit 0 running, bit 1 alarm) |

Process values start at HR 100 and are scaled integers (`engineering = raw / scale`):

| Type | Points (scale) |
|---|---|
| Air handling unit | supply_air_temp (x10 °C), return_air_temp (x10 °C), supply_fan_speed (x10 %), outdoor_damper (x10 %), duct_static_pressure (Pa) |
| Exhaust fan | fan_speed (rpm), motor_current (x10 A), vibration (x100 mm/s) |
| Flow meter | flow_rate (x10 L/s), fluid_temp (x10 °C), totalizer (m³) |
| Remote I/O | digital_inputs (bitmap), analog_in_1 / analog_in_2 (x100 mA), panel_temp (x10 °C) |

Values drift as a mean-reverting random walk around a nominal value, clamped to physical
limits and seeded for reproducibility. Each device has its own simulated latency, jitter
and packet loss.

## What the validator checks

| Discrepancy | Severity | Raised when |
|---|---|---|
| `unreachable` | critical | a poll gets no answer after 3 attempts |
| `wrong_ip` | critical | advertised IP differs from the plan (message says if it is outside the subnet) |
| `duplicate_unit_id` | critical | two live devices report the same unit ID, or the plan itself reuses one |
| `stale_data` | warning | heartbeat has not changed for `stale_after_s` (1.5 s) |
| `out_of_range` | warning | a value is outside its declared range |
| `unmapped_device` | warning | something answers on a scanned port but is not in the plan |

Each discrepancy is `{device, type, severity, expected, observed, timestamp}` plus a
human-readable `message`.

## Fault injection

Faults are **simulated protocol-level symptoms, not physical-layer models.** `link_down`
means the device stops answering Modbus requests; it does not model a cut cable, a failed
transceiver or a switch port going err-disabled. `subnet_mismatch` changes the IP address
a device *advertises* in its identity registers; no real interface is re-addressed.

| Fault | What the simulator does | Validator reports |
|---|---|---|
| `link_down` | silently drops every request | `unreachable` |
| `subnet_mismatch` | advertises an IP outside its declared subnet | `wrong_ip` |
| `stale_polling` | keeps answering, but values and heartbeat freeze | `stale_data` |
| `duplicate_unit_id` | advertises another device's unit ID | `duplicate_unit_id` |
| `register_out_of_range` | forces one register outside its declared range | `out_of_range` |

All faults are reversible at runtime without restarting anything:

```bash
pip install -e backend            # or use .venv from `make install`
commissionlens faults inject link_down AHU-1
commissionlens faults inject register_out_of_range EF-1 --param point=vibration --param value=9.5
commissionlens faults list
commissionlens faults clear F1    # or --all, --device EF-1, --type link_down
commissionlens discrepancies
```

## API

| Method | Path | |
|---|---|---|
| GET | `/topology` | declared topology |
| GET | `/state` | latest snapshot: devices, status, discrepancies, checklist, faults |
| GET | `/discrepancies` | filter with `?severity=`, `?type=`, `?device=` |
| GET | `/checklist` | pass/warn/fail per device and check |
| GET/POST/DELETE | `/faults`, `/faults/{id}` | list, inject, clear |
| GET/POST | `/scenarios`, `/scenarios/{name}` | demo presets |
| POST | `/scenarios/break-fix/toggle` | the Break it / Fix it button |
| GET | `/report?format=json\|csv\|md\|pdf` | downloadable report (`&table=checklist` for the checklist CSV) |
| GET | `/stream` | Server-Sent Events, one `state` event per validation cycle |

## What is simulated vs. real

| Real | Simulated |
|---|---|
| Modbus TCP framing and function code 3 reads (pymodbus on both ends) | the devices, their register maps and their values |
| TCP connections, timeouts and retries between poller and devices | IP addresses (advertised in registers; all devices share one host and differ by port) |
| the validation logic, reports, API and UI | latency, jitter and packet loss (injected inside the server) |
| | every fault (protocol-level symptoms only) |

## Limitations

- Modbus TCP is the main pipeline. BACnet/IP exists only as the optional mirror + probe above. No Modbus RTU, PCAP replay or real hardware.
- One simulator host: IP and subnet checks compare *advertised* addresses, not real
  interfaces, and the poller reaches devices by host:port. See [ADR 0003](docs/adr/0003-declarative-topology.md).
- Devices answer any unit ID and are read-only.
- A device reporting a different type, or a different-but-unique unit ID, is not flagged yet.
- No authentication, wide-open CORS. It is a demo; do not expose it to a network you care about.
- Detection timing is tuned for localhost (poll 0.4 s, 150 ms timeouts). Over a slow
  network raise `timing` in `expected_topology.json`.

## Optional: BACnet/IP profile (stretch)

```bash
docker compose --profile bacnet up --build
docker compose logs -f bacnet-probe
```

`bacnet-sim` mirrors the same six devices as BACnet/IP devices (bacpypes3): device instance
`1000 + unit id`, one UDP port each from 47809, one analog-input object per analog point with
drifting `present-value`. `bacnet-probe` reads them with ReadProperty every 5 s and prints the
`unreachable` / `out_of_range` discrepancies it finds as JSON. It is a separate pipeline: the
API, faults and UI are still Modbus-only. Unicast only, no Who-Is discovery.

## Docs

- [Architecture decision records](docs/adr/)
- [3-minute expo script](docs/expo-script.md)
- [Build log, assumptions and open questions](OVERNIGHT_NOTES.md)

## License

MIT © 2026 Nischal. See [LICENSE](LICENSE).
