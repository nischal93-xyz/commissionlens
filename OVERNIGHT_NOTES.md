# Overnight notes

## Summary

**Completed: all six slices plus both stretch goals.** Every slice met its definition of
done and was committed separately. Author: Nischal.

| Slice | Result |
|---|---|
| 1. Simulator | 6 devices (2 AHU, 2 exhaust fans, flow meter, remote I/O) from `sim/devices.yaml`, pymodbus TCP servers, seeded mean-reverting drift, per-device latency/jitter/loss. |
| 2. Topology + validator | `expected_topology.json`, async poller with port-range discovery, pure `validate()` emitting all 6 discrepancy types; fixture test per type; clean plan = 0 discrepancies (fixture and live). |
| 3. Fault injection | 5 faults via simulator control REST API and `commissionlens` CLI, reversible at runtime; integration tests inject -> detect -> clear -> resolve for each. |
| 4. API | FastAPI: `/topology /state /discrepancies /checklist /faults /scenarios /report?format=json,csv,md,pdf /stream` (SSE); OpenAPI docs render (tested). |
| 5. Frontend | Next.js 16 + Tailwind 4 + React Flow 13 dashboard: status-coloured graph with last-seen and fault badges, checklist matrix, filterable expected-vs-observed table, exports, scenario presets + Break it/Fix it. Playwright: fault visible in ~0.9-1.4 s, resolved after Clean. |
| 6. Docs + packaging | README (Mermaid diagram, simulated vs real, limitations), 5 ADRs, 3-minute expo script, MIT LICENSE, Dockerfiles, `docker compose up`, `make test`, GitHub Actions CI. |
| Stretch | PDF report export; optional `bacnet` compose profile (bacpypes3 mirror + probe). |

**Verification (fresh `git clone`):** `make test` passes (41 backend tests, typecheck + production
build, 3 Playwright tests). `docker compose up --build --wait` brings up simulator, API and UI
healthy with 0 discrepancies, and the Playwright suite passes against the compose stack too.

**Cut / not done**
- BACnet profile is a side pipeline: not wired into the API, UI or fault injection; no Who-Is.
- No per-device detail drawer with live values in the UI; no mobile layout work.
- No auth, CORS `*` (demo only).

**Known bugs / rough edges**
- In the graph, edges of one subnet share a vertical "bus" line, so one red edge can tint the
  whole bus segment.
- `stale_data` message text includes the age ("unchanged for 2.3s"), so that discrepancy's
  `observed` changes every cycle; harmless but noisy in diffs.
- pymodbus 3.16 prints deprecation warnings for `ModbusServerContext` at startup (we subclass it).
- Building the Docker images inside this build sandbox needed a local, uncommitted override to
  trust the sandbox's TLS proxy CA. A normal machine needs nothing extra.

**Suggested next steps**
1. Flag a reported device type or unit ID that differs from the plan even without a collision.
2. Device detail drawer with sparkline of live values; highlight which register is out of range on the node.
3. Feed the BACnet probe into the same Monitor so both protocols show on one graph.
4. Migrate the simulator to pymodbus `SimDevice` before pymodbus 4.
5. Load-test with ~100 devices; switch SSE to deltas if snapshots get large.

---

## Log

### Slice 1: Simulator
- **Assumption:** all simulated devices live in one simulator process/container. Each device is a separate Modbus TCP endpoint (one port each). The device "IP" is what the device *advertises* in identity registers 2-5, not a real interface address. This keeps Docker networking trivial and still lets the validator check IP/subnet declarations. See ADR 0003.
- **Assumption:** devices answer every unit ID and advertise their configured unit ID in register 1 (many TCP-native devices ignore the MBAP unit ID). This is what makes duplicate_unit_id observable from the poller side.
- **Choice:** shared identity block (HR 0-9: type, unit id, IP octets, prefix, heartbeat, firmware, status) + per-type process block at HR 100+. Holding and input register reads hit the same image. Unsigned 16-bit with per-point scale; no signed/float32 values (synthetic ranges never go negative).
- **Choice:** drift is a mean-reverting random walk (Ornstein-Uhlenbeck flavour) clamped to physical bounds; totalizer integrates flow; RIO digital inputs flip occasionally. Seeded per device for reproducibility.
- **Choice:** packet loss and (later) link_down are simulated by silently dropping the request inside the pymodbus server context, so clients see a timeout exactly like a lost frame.
- **Tradeoff:** pymodbus 3.16 marks `ModbusServerContext` deprecated in favour of `SimDevice`; we subclass it to get async hooks for latency/loss. Pinned `pymodbus<4`. Open question: migrate to SimDevice API when pymodbus 4 lands.
- Devices are read-only (writes return ILLEGAL_FUNCTION); commissioning here is observation only.

### Slice 2: Expected topology + validator
- **Choice:** `expected_topology.json` adds a per-device `endpoint` (host:port) because all devices share one simulator host; `CL_SIM_HOST` env overrides the host (used by Docker Compose).
- **Choice:** one Modbus read per poll (HR 0..end of process block, 10-99 reserved as zeros), up to 3 attempts x 200 ms. A poll that fails all attempts marks the device unreachable immediately, so link_down shows within ~1 s. With the configured 1-2% loss a false "unreachable" needs 3 consecutive losses (~1e-5 per poll).
- **Choice:** stale_data = heartbeat register unchanged for more than `stale_after_s` (1.5 s; devices tick every 0.5 s).
- **Choice:** unit IDs must be unique site-wide (commissioning convention), not just per subnet. Declared duplicates in the plan are also reported.
- **Choice:** wrong_ip covers subnet mismatch; the message and `observed.in_expected_subnet` say whether the reported IP is outside the declared subnet.
- **Choice:** an unreachable device suppresses its other checks (checklist shows them as "not verified").
- **Open question:** a reported unit ID that differs from the plan but collides with nothing is not flagged (no matching discrepancy type in the spec). A device reporting a different *type* than declared is also not flagged yet.
- Unmapped devices are found by scanning `discovery.port_range` every 5 s; they are labelled `unmapped@host:port`.
- Authorship: project credited to Nischal (per Rohan); git author set to Nischal.

### Slice 3: Fault injection
- **Choice:** faults live in the simulator process (`FaultManager`); the simulator exposes a control REST API on :8001 (`/faults`, `/devices` ground truth). The main API (slice 4) proxies `/faults` to it, so the CLI works against either (`--url`).
- **Choice:** one fault per (device, type); re-injecting replaces it. Overrides are recomputed from the active set on every change, so faults stack and clear independently.
- Defaults when params are omitted: subnet_mismatch moves the third octet +100 (10.20.1.21 -> 10.20.101.21); duplicate_unit_id copies the lowest other unit ID; register_out_of_range uses the first analog point at max + 25% of span.
- register_out_of_range also sets the alarm bit in the status register (cosmetic).

### Slice 4: API
- **Choice:** SSE (`GET /stream`, event `state`, full snapshot each validation cycle, ~4/s) instead of WebSocket: one-way, works with plain `EventSource`, no extra deps. Snapshots are small (6 devices), so no diffing.
- **Choice:** the API runs a `Monitor` (poller + validate every 250 ms). Fault changes trigger an immediate refresh so `/state` reflects the new fault list at once; the discrepancy itself appears on the next poll (~0.5-1 s).
- Extra endpoints beyond the spec: `/health`, `/checklist`, `/fault-types`, `/scenarios`, `POST /scenarios/{name}` (clear all + inject), `POST /scenarios/break-fix/toggle` (Break Fix button: EF-2 link_down on/off). Keeping scenario logic server-side lets the CLI, UI and expo script share it.
- `GET /report?format=csv` exports discrepancies by default; `&table=checklist` exports the checklist.
- `--embed-sim` / `CL_EMBED_SIM=1` runs simulator + API in one process for quick local dev; tests use the same path.
- CORS is wide open (`*`): demo only, no auth. Noted as a limitation.

### Slice 5: Frontend
- Next.js 16 (App Router, Turbopack) + React 19 + Tailwind 4 + @xyflow/react 13. Single client-rendered page; data comes from the SSE stream (`EventSource`), topology/scenarios from REST.
- **Choice:** the browser talks to the API directly at `NEXT_PUBLIC_API_URL` (default `http://localhost:8000`, baked in at build time). No Next.js proxy, because proxies tend to buffer SSE.
- Graph layout: core switch -> subnet nodes -> devices hanging off a per-subnet "bus" line. Hand-rolled layout (no dagre/elk) since the plan is small and fixed. Undeclared devices get their own "Undeclared" column.
- Diff table = one row per checklist item with expected/observed pulled from the matching discrepancy; filter all/fail/warn/pass.
- Preset bar = server-side scenarios (`POST /scenarios/{name}`); "Break it / Fix it" toggles EF-2 link_down. Added an extra "Out of Range" preset.
- Timing tuned for the 2 s requirement: poll 0.4 s, 3 attempts x 150 ms. Playwright measures ~1.1-1.4 s from click to red node locally.
- Playwright pinned to 1.63.0 to match the browsers available in this build environment. The smoke test starts the API with `--embed-sim` and `next start` itself; `E2E_EXTERNAL=1` runs it against an already running stack.
- Not done: mobile layout polish, dark/light toggle, per-device detail drawer with live values (values are in `/state` but not shown in the UI beyond the diff table).

### Stretch: PDF export
- `GET /report?format=pdf` renders a landscape A4 report with fpdf2 core fonts (pure Python, no system deps). Non-Latin-1 characters are replaced. UI has a PDF export button.

### Stretch: BACnet/IP profile
- `commissionlens.bacnet` (bacpypes3 0.2): `sim` mirrors every device in `sim/devices.yaml` as a BACnet/IP device (instance 1000 + unit id, UDP 47809+i, analog-input per analog point, same drift model); `probe` reads them via ReadProperty and reports `unreachable` / `out_of_range` against `expected_topology.json`.
- Compose profile `bacnet` adds `bacnet-sim` and `bacnet-probe`. Verified in Docker: probe reports 0 discrepancies.
- **Gotcha:** bacpypes3 binds the subnet broadcast address when the address has a `/prefix`, which fails inside Docker bridge networks (and `0.0.0.0` produces a bogus `0.0.0.255`). We bind the container's concrete IP with no prefix (unicast only).
- **Cut:** not integrated with the API/UI/fault injection; no Who-Is discovery; no BACnet-specific discrepancy types (e.g. wrong device instance).
