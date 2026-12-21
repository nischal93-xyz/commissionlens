"use client";

import { checkBadge } from "@/lib/format";
import type { Check } from "@/lib/types";

const ICON = { pass: "✓", warn: "!", fail: "✕" } as const;

/** Device x check matrix. */
export function Checklist({ checks }: { checks: Check[] }) {
  const columns = [...new Set(checks.filter((c) => !c.device.startsWith("unmapped@")).map((c) => c.check))];
  const devices = [...new Set(checks.map((c) => c.device))];
  const cell = (device: string, check: string) => checks.find((c) => c.device === device && c.check === check);
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-sm" data-testid="checklist">
        <thead>
          <tr className="text-left text-xs text-slate-400">
            <th className="py-1 pr-2 font-medium">Device</th>
            {columns.map((c) => (
              <th key={c} className="px-1 py-1 text-center font-medium">{c}</th>
            ))}
          </tr>
        </thead>
        <tbody>
          {devices.map((d) => (
            <tr key={d} className="border-t border-slate-800">
              <td className="py-1 pr-2 font-mono text-xs">{d}</td>
              {d.startsWith("unmapped@") ? (
                <td colSpan={columns.length} className="px-1 py-1 text-xs text-warn">
                  Not declared in the expected topology
                </td>
              ) : (
                columns.map((c) => {
                  const x = cell(d, c);
                  if (!x) return <td key={c} />;
                  return (
                    <td key={c} className="px-1 py-1 text-center">
                      <span
                        data-testid={`check-${d}-${c}`}
                        data-status={x.status}
                        title={x.detail || x.status}
                        className={`inline-flex h-6 w-6 items-center justify-center rounded ring-1 text-xs font-bold ${checkBadge[x.status]}`}
                      >
                        {ICON[x.status]}
                      </span>
                    </td>
                  );
                })
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
