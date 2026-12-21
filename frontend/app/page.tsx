"use client";

import { Checklist } from "@/components/Checklist";
import { DiffTable } from "@/components/DiffTable";
import { PresetBar } from "@/components/PresetBar";
import { TopologyGraph } from "@/components/TopologyGraph";
import { DEMO, downloadDemoReport, REPORT_FORMATS, reportUrl, useLiveState, useStatic } from "@/lib/api";

export default function Home() {
  const { snapshot, conn } = useLiveState();
  const { topology, scenarios } = useStatic();
  const s = snapshot?.summary;

  return (
    <main className="mx-auto flex min-h-screen max-w-[1600px] flex-col gap-3 p-4">
      <header className="flex flex-wrap items-center gap-4">
        <div>
          <h1 className="text-2xl font-bold tracking-tight">
            Commission<span className="text-sky-400">Lens</span>
          </h1>
          <p className="text-xs text-slate-400">{snapshot?.site ?? topology?.site ?? "connecting..."}</p>
        </div>
        <span
          data-testid="conn"
          data-state={conn}
          className={`rounded-full px-2.5 py-0.5 text-xs font-semibold ring-1 ${
            conn === "live" ? "text-ok ring-ok/50" : conn === "connecting" ? "text-warn ring-warn/50" : "text-fail ring-fail/50"
          }`}
        >
          {conn === "live" ? "● live" : conn}
        </span>
        {s && (
          <div className="flex gap-2 text-sm" data-testid="summary">
            <Stat label="ok" value={s.devices.ok} cls="text-ok" />
            <Stat label="warn" value={s.devices.warn} cls="text-warn" />
            <Stat label="fail" value={s.devices.fail} cls="text-fail" />
            <Stat label="discrepancies" value={s.discrepancies} cls={s.discrepancies ? "text-fail" : "text-slate-200"} />
          </div>
        )}
        <div className="ml-auto flex items-center gap-2">
          <span className="text-xs text-slate-400">Export</span>
          {REPORT_FORMATS.map((f) => (
            <a
              key={f}
              data-testid={`export-${f}`}
              href={DEMO ? "#" : reportUrl(f)}
              onClick={DEMO ? (e) => { e.preventDefault(); downloadDemoReport(f as "json" | "csv" | "md"); } : undefined}
              download
              className="rounded bg-slate-800 px-2.5 py-1 text-xs font-semibold uppercase ring-1 ring-slate-700 hover:bg-slate-700"
            >
              {f === "md" ? "Markdown" : f.toUpperCase()}
            </a>
          ))}
        </div>
      </header>

      <PresetBar scenarios={scenarios} snapshot={snapshot} />

      <div className="grid flex-1 gap-3 lg:grid-cols-[3fr_2fr]">
        <section className="min-h-[560px] rounded-xl border border-slate-800 bg-slate-900/60">
          {topology ? (
            <TopologyGraph topology={topology} snapshot={snapshot} />
          ) : (
            <div className="flex h-full items-center justify-center text-sm text-slate-500">Waiting for API...</div>
          )}
        </section>
        <div className="flex flex-col gap-3">
          <section className="rounded-xl border border-slate-800 bg-slate-900 p-3">
            <h2 className="mb-2 text-sm font-semibold">Commissioning checklist</h2>
            <Checklist checks={snapshot?.checklist ?? []} />
          </section>
          <section className="rounded-xl border border-slate-800 bg-slate-900 p-3">
            <h2 className="mb-2 text-sm font-semibold">Expected vs observed</h2>
            <DiffTable checks={snapshot?.checklist ?? []} discrepancies={snapshot?.discrepancies ?? []} />
          </section>
        </div>
      </div>

      <footer className="text-[11px] text-slate-500">
        {DEMO && (
          <span className="mr-1 rounded bg-sky-500/15 px-1.5 py-0.5 text-sky-300">
            Browser demo: the simulation runs in your browser. The full Modbus TCP stack runs with docker compose up.
          </span>
        )}
        Synthetic data only. Faults are simulated protocol-level symptoms, not physical-layer models.
        {snapshot && <> Updated {new Date(snapshot.generated_at).toLocaleTimeString()} (rev {snapshot.revision}).</>}
      </footer>
    </main>
  );
}

function Stat({ label, value, cls }: { label: string; value: number; cls: string }) {
  return (
    <span className="rounded-md bg-slate-900 px-2 py-0.5 ring-1 ring-slate-800">
      <span className={`font-bold ${cls}`}>{value}</span> <span className="text-xs text-slate-400">{label}</span>
    </span>
  );
}
