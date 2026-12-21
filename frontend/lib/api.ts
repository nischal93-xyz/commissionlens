"use client";

import { useEffect, useRef, useState } from "react";
import type { Scenario, Snapshot, Topology } from "./types";
import { BREAK_FIX, DemoEngine, renderReport, SCENARIOS, TOPOLOGY } from "./demo/model";

/** Static build for GitHub Pages: everything runs in the browser, no backend. */
export const DEMO = process.env.NEXT_PUBLIC_DEMO === "1";

let engine: DemoEngine | null = null;
const demo = () => (engine ??= new DemoEngine());

export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

export async function apiJson<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(`${API_URL}${path}`, { cache: "no-store", ...init });
  if (!r.ok) throw new Error(`${init?.method ?? "GET"} ${path}: ${r.status} ${await r.text()}`);
  return r.json() as Promise<T>;
}

export async function applyScenario(name: string): Promise<unknown> {
  if (!DEMO) return apiJson(`/scenarios/${name}`, { method: "POST" });
  const sc = SCENARIOS.find((s) => s.name === name);
  if (!sc) throw new Error(`unknown scenario ${name}`);
  demo().clear();
  return sc.faults.map((f) => demo().inject(f.type, f.device, f.params));
}

export async function toggleBreakFix(): Promise<{ state: "broken" | "fixed" }> {
  if (!DEMO) return apiJson("/scenarios/break-fix/toggle", { method: "POST" });
  const gone = demo().clear((f) => f.device === BREAK_FIX.device && f.type === BREAK_FIX.type);
  if (gone.length) return { state: "fixed" };
  demo().inject(BREAK_FIX.type, BREAK_FIX.device);
  return { state: "broken" };
}

export type ReportFormat = "json" | "csv" | "md" | "pdf";
export const REPORT_FORMATS: ReportFormat[] = DEMO ? ["json", "csv", "md"] : ["json", "csv", "md", "pdf"];
export const reportUrl = (format: ReportFormat) => `${API_URL}/report?format=${format}`;

/** Demo mode: build the report in the browser and download it. */
export function downloadDemoReport(format: "json" | "csv" | "md") {
  const { body, mime } = renderReport(demo().snapshot(), format);
  const url = URL.createObjectURL(new Blob([body], { type: mime }));
  const a = document.createElement("a");
  a.href = url;
  a.download = `commissionlens-report.${format}`;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export type Conn = "connecting" | "live" | "offline";

/** Subscribe to the SSE stream. EventSource reconnects on its own. */
export function useLiveState() {
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [conn, setConn] = useState<Conn>("connecting");
  const esRef = useRef<EventSource | null>(null);

  useEffect(() => {
    if (DEMO) {
      setSnapshot(demo().tick());
      setConn("live");
      const id = setInterval(() => setSnapshot(demo().tick()), DemoEngine.TICK_MS);
      return () => clearInterval(id);
    }
    const es = new EventSource(`${API_URL}/stream`);
    esRef.current = es;
    es.addEventListener("state", (ev) => {
      setSnapshot(JSON.parse((ev as MessageEvent).data));
      setConn("live");
    });
    es.onerror = () => setConn(es.readyState === EventSource.CLOSED ? "offline" : "connecting");
    return () => es.close();
  }, []);

  return { snapshot, conn };
}

export function useStatic() {
  const [topology, setTopology] = useState<Topology | null>(null);
  const [scenarios, setScenarios] = useState<Scenario[]>([]);
  useEffect(() => {
    if (DEMO) {
      setTopology(TOPOLOGY);
      setScenarios(SCENARIOS);
      return;
    }
    let cancelled = false;
    const load = async () => {
      try {
        const [t, s] = await Promise.all([apiJson<Topology>("/topology"), apiJson<Scenario[]>("/scenarios")]);
        if (!cancelled) {
          setTopology(t);
          setScenarios(s);
        }
      } catch {
        if (!cancelled) setTimeout(load, 1000);
      }
    };
    load();
    return () => {
      cancelled = true;
    };
  }, []);
  return { topology, scenarios };
}
