"use client";

import { useState } from "react";
import { checkBadge, fmt } from "@/lib/format";
import type { Check, CheckStatus, Discrepancy } from "@/lib/types";

const CHECK_TYPES: Record<string, string[]> = {
  Reachable: ["unreachable"],
  "IP address / subnet": ["wrong_ip"],
  "Unique unit ID": ["duplicate_unit_id"],
  "Data fresh": ["stale_data"],
  "Values in range": ["out_of_range"],
  "Declared in topology": ["unmapped_device"],
};

type Filter = "all" | CheckStatus;

/** Expected vs observed, one row per check, filterable by result. */
export function DiffTable({ checks, discrepancies }: { checks: Check[]; discrepancies: Discrepancy[] }) {
  const [filter, setFilter] = useState<Filter>("all");
  const counts = { all: checks.length, pass: 0, warn: 0, fail: 0 } as Record<Filter, number>;
  checks.forEach((c) => counts[c.status]++);
  const rows = checks
    .filter((c) => filter === "all" || c.status === filter)
    .sort((a, b) => rank(b.status) - rank(a.status));

  return (
    <div>
      <div className="mb-2 flex gap-1" data-testid="diff-filter">
        {(["all", "fail", "warn", "pass"] as Filter[]).map((f) => (
          <button
            key={f}
            data-testid={`filter-${f}`}
            onClick={() => setFilter(f)}
            className={`rounded px-2.5 py-1 text-xs font-medium ring-1 ${
              filter === f ? "bg-slate-200 text-slate-900 ring-slate-200" : "bg-slate-800 text-slate-300 ring-slate-700 hover:bg-slate-700"
            }`}
          >
            {f} <span className="opacity-60">{counts[f]}</span>
          </button>
        ))}
      </div>
      <div className="max-h-[340px] overflow-y-auto">
        <table className="w-full text-sm" data-testid="diff-table">
          <thead className="sticky top-0 bg-slate-900">
            <tr className="text-left text-xs text-slate-400">
              <th className="py-1 pr-2 font-medium">Result</th>
              <th className="py-1 pr-2 font-medium">Device</th>
              <th className="py-1 pr-2 font-medium">Check</th>
              <th className="py-1 pr-2 font-medium">Expected</th>
              <th className="py-1 font-medium">Observed</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((c) => {
              const ds = discrepancies.filter(
                (d) => d.device === c.device && (CHECK_TYPES[c.check] ?? []).includes(d.type),
              );
              return (
                <tr key={`${c.device}|${c.check}`} className="border-t border-slate-800 align-top" data-testid="diff-row" data-status={c.status}>
                  <td className="py-1 pr-2">
                    <span className={`rounded px-1.5 py-0.5 text-[11px] font-bold uppercase ring-1 ${checkBadge[c.status]}`}>{c.status}</span>
                  </td>
                  <td className="py-1 pr-2 font-mono text-xs">{c.device}</td>
                  <td className="py-1 pr-2 text-xs" title={c.detail}>
                    {c.check}
                    {ds[0]?.point ? <span className="text-slate-400"> ({ds.map((d) => d.point).join(", ")})</span> : null}
                  </td>
                  <td className="py-1 pr-2 font-mono text-[11px] text-slate-300">{ds.length ? ds.map((d) => fmt(d.expected)).join("; ") : ""}</td>
                  <td className="py-1 font-mono text-[11px] text-slate-300">
                    {ds.length ? ds.map((d) => fmt(d.observed)).join("; ") : c.detail ? <span className="text-slate-500">{c.detail}</span> : "matches"}
                  </td>
                </tr>
              );
            })}
            {rows.length === 0 && (
              <tr>
                <td colSpan={5} className="py-4 text-center text-xs text-slate-500">No rows with this result.</td>
              </tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}

const rank = (s: CheckStatus) => ({ fail: 2, warn: 1, pass: 0 })[s];
