import type { CheckStatus, Status } from "./types";

export const statusColor: Record<Status | "unknown", string> = {
  ok: "bg-ok",
  warn: "bg-warn",
  fail: "bg-fail",
  unknown: "bg-unknown",
};

export const statusRing: Record<Status | "unknown", string> = {
  ok: "border-ok/70",
  warn: "border-warn",
  fail: "border-fail",
  unknown: "border-slate-600",
};

export const checkBadge: Record<CheckStatus, string> = {
  pass: "bg-ok/15 text-ok ring-ok/40",
  warn: "bg-warn/15 text-warn ring-warn/40",
  fail: "bg-fail/15 text-fail ring-fail/40",
};

export const typeLabel: Record<string, string> = {
  ahu: "Air handling unit",
  exhaust_fan: "Exhaust fan",
  flow_meter: "Flow meter",
  remote_io: "Remote I/O node",
};

export function ago(iso: string | null | undefined, nowIso: string): string {
  if (!iso) return "never";
  const s = (Date.parse(nowIso) - Date.parse(iso)) / 1000;
  if (s < 1) return "just now";
  if (s < 60) return `${s.toFixed(0)}s ago`;
  if (s < 3600) return `${Math.floor(s / 60)}m ago`;
  return `${Math.floor(s / 3600)}h ago`;
}

export function fmt(v: unknown): string {
  if (v === null || v === undefined) return "-";
  if (typeof v === "string") return v;
  if (typeof v === "number") return Number.isInteger(v) ? String(v) : v.toFixed(2);
  if (typeof v === "object") {
    const o = v as Record<string, unknown>;
    if ("min" in o && "max" in o) return `${fmt(o.min)} .. ${fmt(o.max)}`;
    return Object.entries(o)
      .filter(([, x]) => x !== null && x !== undefined)
      .map(([k, x]) => `${k}: ${fmt(x)}`)
      .join(", ");
  }
  return String(v);
}

export const faultLabel: Record<string, string> = {
  link_down: "LINK DOWN",
  subnet_mismatch: "SUBNET",
  stale_polling: "STALE",
  duplicate_unit_id: "DUP ID",
  register_out_of_range: "RANGE",
};
