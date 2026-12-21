"use client";

import { useEffect, useRef, useState } from "react";
import type { Scenario, Snapshot, Topology } from "./types";

export const API_URL = (process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000").replace(/\/$/, "");

export async function apiJson<T>(path: string, init?: RequestInit): Promise<T> {
  const r = await fetch(`${API_URL}${path}`, { cache: "no-store", ...init });
  if (!r.ok) throw new Error(`${init?.method ?? "GET"} ${path}: ${r.status} ${await r.text()}`);
  return r.json() as Promise<T>;
}

export const applyScenario = (name: string) => apiJson(`/scenarios/${name}`, { method: "POST" });
export const toggleBreakFix = () =>
  apiJson<{ state: "broken" | "fixed" }>("/scenarios/break-fix/toggle", { method: "POST" });
export const reportUrl = (format: "json" | "csv" | "md" | "pdf") => `${API_URL}/report?format=${format}`;

export type Conn = "connecting" | "live" | "offline";

/** Subscribe to the SSE stream. EventSource reconnects on its own. */
export function useLiveState() {
  const [snapshot, setSnapshot] = useState<Snapshot | null>(null);
  const [conn, setConn] = useState<Conn>("connecting");
  const esRef = useRef<EventSource | null>(null);

  useEffect(() => {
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
