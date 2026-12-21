/**
 * Browser-only demo engine for the static (GitHub Pages) build.
 *
 * A TypeScript port of the Python simulator, fault manager and validator, so the dashboard
 * works with no backend. The real Modbus TCP pipeline lives in backend/; this mode only
 * imitates its behaviour and timing. Synthetic data only.
 */
import topologyJson from "./expected_topology.json"; // copy of /expected_topology.json (a backend test keeps them in sync)
import type { Check, CheckStatus, DeviceState, Discrepancy, Fault, Scenario, Snapshot, Status, Topology } from "../types";

type Point = { name: string; nominal: number; min: number; max: number; sigma: number; theta?: number; kind?: "analog" | "counter" | "bitmap" };

const POINTS: Record<string, Point[]> = {
  ahu: [
    { name: "supply_air_temp", nominal: 13, min: 8, max: 22, sigma: 0.15 },
    { name: "return_air_temp", nominal: 22.5, min: 16, max: 30, sigma: 0.1 },
    { name: "supply_fan_speed", nominal: 65, min: 0, max: 100, sigma: 1 },
    { name: "outdoor_damper", nominal: 30, min: 0, max: 100, sigma: 1 },
    { name: "duct_static_pressure", nominal: 250, min: 0, max: 600, sigma: 4 },
  ],
  exhaust_fan: [
    { name: "fan_speed", nominal: 1150, min: 0, max: 1800, sigma: 12 },
    { name: "motor_current", nominal: 6.2, min: 0, max: 15, sigma: 0.08 },
    { name: "vibration", nominal: 1.8, min: 0, max: 12, sigma: 0.05 },
  ],
  flow_meter: [
    { name: "flow_rate", nominal: 42, min: 0, max: 120, sigma: 0.6 },
    { name: "fluid_temp", nominal: 7.5, min: 2, max: 20, sigma: 0.05 },
    { name: "totalizer", nominal: 1000, min: 0, max: 65535, sigma: 0, kind: "counter" },
  ],
  remote_io: [
    { name: "digital_inputs", nominal: 181, min: 0, max: 65535, sigma: 0, kind: "bitmap" },
    { name: "analog_in_1", nominal: 12, min: 4, max: 20, sigma: 0.1 },
    { name: "analog_in_2", nominal: 8, min: 4, max: 20, sigma: 0.1 },
    { name: "panel_temp", nominal: 31, min: 10, max: 60, sigma: 0.05 },
  ],
};

type Range = { min: number; max: number };
type ExpectedDevice = {
  name: string; type: string; unit_id: number; ip: string; subnet: string; location?: string;
  endpoint: { host: string; port: number }; registers: Record<string, Range>;
};
type TopologyFull = Omit<Topology, "devices"> & { devices: ExpectedDevice[]; timing: { stale_after_s: number } };

export const TOPOLOGY = topologyJson as unknown as TopologyFull;

const TICK_MS = 250;
const UPDATE_MS = 500; // device value update interval
const DETECT_MS = 600; // a dropped poll is noticed after ~3 x 150 ms attempts + poll gap

function gauss(): number {
  let u = 0, v = 0;
  while (u === 0) u = Math.random();
  while (v === 0) v = Math.random();
  return Math.sqrt(-2 * Math.log(u)) * Math.cos(2 * Math.PI * v);
}

interface SimDev {
  cfg: ExpectedDevice;
  values: Record<string, number>;
  heartbeat: number;
  lastUpdate: number;
  // observation (what the "poller" last saw)
  obsValues: Record<string, number>;
  obsIp: string;
  obsUnit: number;
  obsHeartbeat: number;
  hbChangedAt: number;
  lastSeen: number;
  downSince: number | null;
}

export class DemoEngine {
  private devs: SimDev[];
  private faults: Fault[] = [];
  private nextId = 1;
  revision = 0;

  constructor() {
    const now = Date.now();
    this.devs = TOPOLOGY.devices.map((cfg) => {
      const values = Object.fromEntries(POINTS[cfg.type].map((p) => [p.name, p.nominal]));
      return {
        cfg, values, heartbeat: 0, lastUpdate: now, obsValues: { ...values }, obsIp: cfg.ip,
        obsUnit: cfg.unit_id, obsHeartbeat: 0, hbChangedAt: now, lastSeen: now, downSince: null,
      };
    });
  }

  static TICK_MS = TICK_MS;

  // ---------- faults ----------
  listFaults(): Fault[] {
    return [...this.faults];
  }

  inject(type: string, device: string, params: Record<string, unknown> = {}): Fault {
    const dev = this.devs.find((d) => d.cfg.name === device);
    if (!dev) throw new Error(`unknown device ${device}`);
    const p: Record<string, unknown> = { ...params };
    if (type === "subnet_mismatch" && !p.ip) {
      const o = dev.cfg.ip.split(".");
      o[2] = String((Number(o[2]) + 100) % 256);
      p.ip = o.join(".");
    }
    if (type === "duplicate_unit_id" && p.unit_id === undefined) {
      const other = this.devs.filter((d) => d !== dev).sort((a, b) => a.cfg.unit_id - b.cfg.unit_id)[0];
      p.unit_id = other.cfg.unit_id;
    }
    if (type === "register_out_of_range") {
      const analog = POINTS[dev.cfg.type].filter((x) => !x.kind);
      const pt = analog.find((x) => x.name === p.point) ?? analog[0];
      p.point = pt.name;
      p.value = p.value ?? pt.max + (pt.max - pt.min) * 0.25;
    }
    this.faults = this.faults.filter((f) => !(f.device === device && f.type === type));
    const expected: Record<string, string> = {
      link_down: "unreachable", subnet_mismatch: "wrong_ip", stale_polling: "stale_data",
      duplicate_unit_id: "duplicate_unit_id", register_out_of_range: "out_of_range",
    };
    const f: Fault = {
      id: `F${this.nextId++}`, type, device, params: p, created_at: new Date().toISOString(),
      expected_discrepancy: expected[type],
    };
    this.faults.push(f);
    return f;
  }

  clear(predicate: (f: Fault) => boolean = () => true): Fault[] {
    const gone = this.faults.filter(predicate);
    this.faults = this.faults.filter((f) => !predicate(f));
    return gone;
  }

  private has(dev: SimDev, type: string) {
    return this.faults.find((f) => f.device === dev.cfg.name && f.type === type);
  }

  // ---------- dynamics + polling ----------
  tick(now = Date.now()): Snapshot {
    for (const d of this.devs) {
      const frozen = !!this.has(d, "stale_polling");
      if (!frozen && now - d.lastUpdate >= UPDATE_MS) {
        d.lastUpdate = now;
        d.heartbeat = (d.heartbeat + 1) & 0xffff;
        for (const p of POINTS[d.cfg.type]) {
          let v = d.values[p.name];
          if (p.kind === "counter") v = (v + (d.values.flow_rate ?? 1) * 0.0005) % 65536;
          else if (p.kind === "bitmap") { if (Math.random() < 0.05) v = v ^ (1 << Math.floor(Math.random() * 16)); }
          else v = Math.min(p.max, Math.max(p.min, v + (p.theta ?? 0.15) * (p.nominal - v) + gauss() * p.sigma));
          d.values[p.name] = v;
        }
      }
      // poll
      if (this.has(d, "link_down")) {
        d.downSince ??= now;
        continue;
      }
      d.downSince = null;
      const range = this.has(d, "register_out_of_range");
      d.obsValues = { ...d.values };
      if (range) d.obsValues[range.params.point as string] = range.params.value as number;
      d.obsIp = (this.has(d, "subnet_mismatch")?.params.ip as string) ?? d.cfg.ip;
      d.obsUnit = (this.has(d, "duplicate_unit_id")?.params.unit_id as number) ?? d.cfg.unit_id;
      if (d.obsHeartbeat !== d.heartbeat) { d.obsHeartbeat = d.heartbeat; d.hbChangedAt = now; }
      d.lastSeen = now;
    }
    this.revision++;
    return this.snapshot(now);
  }

  // ---------- validator (port of backend/commissionlens/validator.py) ----------
  private validate(now: number): Discrepancy[] {
    const ts = new Date(now).toISOString();
    const out: Discrepancy[] = [];
    const add = (device: string, type: string, severity: "critical" | "warning", expected: unknown, observed: unknown, message: string, point: string | null = null) =>
      out.push({ device, type, severity, expected, observed, timestamp: ts, message, point });
    const live: Record<number, string[]> = {};
    for (const d of this.devs) {
      const c = d.cfg;
      const unreachable = d.downSince !== null && now - d.downSince >= DETECT_MS;
      if (unreachable) {
        add(c.name, "unreachable", "critical", `responding at ${c.endpoint.host}:${c.endpoint.port}`,
          { last_seen: new Date(d.lastSeen).toISOString() }, `${c.name} did not answer Modbus requests`);
        continue;
      }
      if (d.obsIp !== c.ip) {
        const subnet = TOPOLOGY.subnets.find((s) => s.name === c.subnet)!;
        const inSubnet = inCidr(d.obsIp, subnet.cidr);
        add(c.name, "wrong_ip", "critical", { ip: c.ip, subnet: subnet.cidr }, { ip: d.obsIp, in_expected_subnet: inSubnet },
          `${c.name} reports ${d.obsIp}, expected ${c.ip}${inSubnet ? "" : ` (outside subnet ${c.subnet} ${subnet.cidr})`}`);
      }
      const age = (now - d.hbChangedAt) / 1000;
      if (age > TOPOLOGY.timing.stale_after_s) {
        add(c.name, "stale_data", "warning", `heartbeat advancing (< ${TOPOLOGY.timing.stale_after_s}s)`, `unchanged for ${age.toFixed(1)}s`,
          `${c.name} answers but its data has not updated for ${age.toFixed(1)}s`);
      }
      for (const [point, r] of Object.entries(c.registers)) {
        const v = d.obsValues[point];
        if (v !== undefined && (v < r.min || v > r.max)) {
          add(c.name, "out_of_range", "warning", r, Math.round(v * 1000) / 1000, `${c.name}.${point} = ${+v.toFixed(3)} outside [${r.min}, ${r.max}]`, point);
        }
      }
      (live[d.obsUnit] ??= []).push(c.name);
    }
    for (const [uid, names] of Object.entries(live)) {
      if (names.length > 1) {
        for (const n of names) {
          const exp = TOPOLOGY.devices.find((x) => x.name === n)!.unit_id;
          add(n, "duplicate_unit_id", "critical", exp, Number(uid), `Unit id ${uid} is reported by ${[...names].sort().join(", ")}`);
        }
      }
    }
    return out.sort((a, b) => (a.device + a.type).localeCompare(b.device + b.type));
  }

  snapshot(now = Date.now()): Snapshot {
    const discrepancies = this.validate(now);
    const checklist = buildChecklist(discrepancies);
    const devices: DeviceState[] = this.devs.map((d) => {
      const ds = discrepancies.filter((x) => x.device === d.cfg.name);
      const status: Status = ds.some((x) => x.severity === "critical") ? "fail" : ds.length ? "warn" : "ok";
      const reachable = d.downSince === null || now - d.downSince < DETECT_MS;
      return {
        name: d.cfg.name, type: d.cfg.type, subnet: d.cfg.subnet, location: d.cfg.location ?? null,
        expected: { ip: d.cfg.ip, unit_id: d.cfg.unit_id, endpoint: `${d.cfg.endpoint.host}:${d.cfg.endpoint.port}` },
        observed: {
          endpoint: `${d.cfg.endpoint.host}:${d.cfg.endpoint.port}`, reachable,
          last_seen: new Date(d.lastSeen).toISOString(), latency_ms: 12,
          identity: { type: d.cfg.type, unit_id: d.obsUnit, ip: d.obsIp, firmware: "1.0", heartbeat: d.obsHeartbeat },
          values: d.obsValues,
        },
        status, discrepancy_count: ds.length, active_faults: this.faults.filter((f) => f.device === d.cfg.name),
      };
    });
    const counts = { ok: 0, warn: 0, fail: 0 } as Record<Status, number>;
    devices.forEach((d) => counts[d.status]++);
    const checks = { pass: 0, warn: 0, fail: 0 } as Record<CheckStatus, number>;
    checklist.forEach((c) => checks[c.status]++);
    return {
      revision: this.revision, site: TOPOLOGY.site, generated_at: new Date(now).toISOString(),
      summary: {
        devices: counts, discrepancies: discrepancies.length,
        critical: discrepancies.filter((d) => d.severity === "critical").length,
        checks, simulator_control_reachable: true,
      },
      devices, discrepancies, checklist, faults: this.listFaults(),
    };
  }
}

function inCidr(ip: string, cidr: string): boolean {
  const [net, bits] = cidr.split("/");
  const toInt = (s: string) => s.split(".").reduce((a, o) => (a << 8) + Number(o), 0) >>> 0;
  const mask = bits === "0" ? 0 : (~0 << (32 - Number(bits))) >>> 0;
  return (toInt(ip) & mask) === (toInt(net) & mask);
}

const CHECKS: [string, string][] = [
  ["Reachable", "unreachable"],
  ["IP address / subnet", "wrong_ip"],
  ["Unique unit ID", "duplicate_unit_id"],
  ["Data fresh", "stale_data"],
  ["Values in range", "out_of_range"],
];

function buildChecklist(ds: Discrepancy[]): Check[] {
  const rows: Check[] = [];
  for (const dev of TOPOLOGY.devices) {
    const found = ds.filter((d) => d.device === dev.name);
    const unreachable = found.some((d) => d.type === "unreachable");
    for (const [label, type] of CHECKS) {
      const hits = found.filter((d) => d.type === type);
      if (hits.length) rows.push({ device: dev.name, check: label, status: hits.some((h) => h.severity === "critical") ? "fail" : "warn", detail: hits.map((h) => h.message).join("; ") });
      else if (unreachable) rows.push({ device: dev.name, check: label, status: "warn", detail: "not verified: device unreachable" });
      else rows.push({ device: dev.name, check: label, status: "pass", detail: "" });
    }
  }
  return rows;
}

export const SCENARIOS: (Scenario & { faults: { type: string; device: string; params?: Record<string, unknown> }[] })[] = [
  { name: "clean", label: "Clean", description: "Clear every fault. The site should match the plan exactly.", faults: [] },
  { name: "link_down", label: "Link Down", description: "AHU-1 stops answering Modbus requests.", faults: [{ type: "link_down", device: "AHU-1" }] },
  { name: "duplicate_id", label: "Duplicate ID", description: "EF-2 was commissioned with EF-1's unit ID.", faults: [{ type: "duplicate_unit_id", device: "EF-2", params: { unit_id: 3 } }] },
  { name: "subnet_mismatch", label: "Subnet Mismatch", description: "FM-1 was addressed on the wrong subnet.", faults: [{ type: "subnet_mismatch", device: "FM-1" }] },
  { name: "stale_data", label: "Stale Data", description: "RIO-1 answers polls but its values stopped updating.", faults: [{ type: "stale_polling", device: "RIO-1" }] },
  { name: "out_of_range", label: "Out of Range", description: "EF-1 vibration reads far above its declared range.", faults: [{ type: "register_out_of_range", device: "EF-1", params: { point: "vibration", value: 9.5 } }] },
];

export const BREAK_FIX = { type: "link_down", device: "EF-2" };

// ---------- reports (port of backend/commissionlens/report.py) ----------
const DISCLAIMER = "Generated by CommissionLens (browser demo mode) from a simulated Modbus TCP network. All devices, addresses and values are synthetic.";
const cell = (v: unknown) => (v === null || v === undefined ? "" : typeof v === "object" ? JSON.stringify(v) : String(v));

export function renderReport(s: Snapshot, format: "json" | "csv" | "md"): { body: string; mime: string } {
  if (format === "json") {
    return { mime: "application/json", body: JSON.stringify({ report: "CommissionLens commissioning report", disclaimer: DISCLAIMER, site: s.site, generated_at: s.generated_at, summary: s.summary, discrepancies: s.discrepancies, checklist: s.checklist, active_faults: s.faults }, null, 2) };
  }
  if (format === "csv") {
    const cols = ["device", "type", "severity", "expected", "observed", "timestamp", "message"] as const;
    const q = (x: string) => (/[",\n]/.test(x) ? `"${x.replace(/"/g, '""')}"` : x);
    const lines = [cols.join(","), ...s.discrepancies.map((d) => cols.map((c) => q(cell(d[c]))).join(","))];
    return { mime: "text/csv", body: lines.join("\r\n") + "\r\n" };
  }
  const esc = (x: string) => x.replace(/\|/g, "\\|");
  const icon = { pass: "PASS", warn: "WARN", fail: "FAIL" };
  const L = [
    `# Commissioning report: ${s.site}`, "", `_Generated ${s.generated_at}. ${DISCLAIMER}_`, "", "## Summary", "",
    `- Devices: ${s.summary.devices.ok} ok, ${s.summary.devices.warn} warn, ${s.summary.devices.fail} fail`,
    `- Checks: ${s.summary.checks.pass} pass, ${s.summary.checks.warn} warn, ${s.summary.checks.fail} fail`,
    `- Discrepancies: ${s.summary.discrepancies} (${s.summary.critical} critical)`,
    `- Active simulated faults: ${s.faults.length}`, "", "## Discrepancies", "",
  ];
  if (s.discrepancies.length) {
    L.push("| Device | Type | Severity | Expected | Observed | Detail |", "|---|---|---|---|---|---|");
    s.discrepancies.forEach((d) => L.push(`| ${[d.device, d.type, d.severity, cell(d.expected), cell(d.observed), d.message].map((x) => esc(String(x))).join(" | ")} |`));
  } else L.push("None. Observed state matches the expected topology.");
  L.push("", "## Checklist", "", "| Device | Check | Result | Detail |", "|---|---|---|---|");
  s.checklist.forEach((c) => L.push(`| ${c.device} | ${c.check} | ${icon[c.status]} | ${esc(c.detail || "")} |`));
  return { mime: "text/markdown", body: L.join("\n") + "\n" };
}
