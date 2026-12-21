"use client";

import { useState } from "react";
import { applyScenario, toggleBreakFix } from "@/lib/api";
import type { Scenario, Snapshot } from "@/lib/types";

const BREAK_FIX = { device: "EF-2", type: "link_down" };

export function PresetBar({ scenarios, snapshot }: { scenarios: Scenario[]; snapshot: Snapshot | null }) {
  const [busy, setBusy] = useState<string | null>(null);
  const [active, setActive] = useState<string>("clean");
  const [error, setError] = useState<string | null>(null);
  const broken = !!snapshot?.faults.some((f) => f.device === BREAK_FIX.device && f.type === BREAK_FIX.type);

  async function run(key: string, fn: () => Promise<unknown>) {
    setBusy(key);
    setError(null);
    try {
      await fn();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(null);
    }
  }

  return (
    <div className="flex flex-wrap items-center gap-2" data-testid="preset-bar">
      <span className="mr-1 text-xs font-semibold uppercase tracking-wider text-slate-400">Scenario</span>
      {scenarios.map((s) => (
        <button
          key={s.name}
          data-testid={`preset-${s.name}`}
          title={s.description}
          disabled={busy === s.name}
          onClick={() => run(s.name, async () => { await applyScenario(s.name); setActive(s.name); })}
          className={`rounded-md px-3 py-1.5 text-sm font-medium ring-1 transition ${
            active === s.name
              ? s.name === "clean" ? "bg-ok/20 text-ok ring-ok/60" : "bg-sky-500/20 text-sky-300 ring-sky-400/60"
              : "bg-slate-800 text-slate-200 ring-slate-700 hover:bg-slate-700"
          }`}
        >
          {s.label}
        </button>
      ))}
      <button
        data-testid="break-fix"
        data-state={broken ? "broken" : "fixed"}
        disabled={busy === "break-fix"}
        onClick={() => run("break-fix", toggleBreakFix)}
        title="First click breaks EF-2's link, second click fixes it"
        className={`ml-2 rounded-md px-4 py-1.5 text-sm font-bold ring-2 transition ${
          broken ? "bg-ok/20 text-ok ring-ok hover:bg-ok/30" : "bg-fail/20 text-fail ring-fail hover:bg-fail/30"
        }`}
      >
        {broken ? "Fix it" : "Break it"}
      </button>
      {error && <span className="text-xs text-fail">{error}</span>}
    </div>
  );
}
