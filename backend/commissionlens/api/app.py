"""CommissionLens REST API + Server-Sent Events stream."""

from __future__ import annotations

import asyncio
import json
import os
from contextlib import asynccontextmanager
from enum import StrEnum

import httpx
from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, PlainTextResponse, Response, StreamingResponse

from .. import __version__, report
from ..faults import Fault, FaultRequest, FaultType
from ..models import Discrepancy, DiscrepancyType, Severity
from ..scenarios import BREAK_FIX, SCENARIOS, Scenario
from ..topology import Topology, load_topology
from .monitor import FaultBackend, Monitor


class ReportFormat(StrEnum):
    json = "json"
    csv = "csv"
    md = "md"
    pdf = "pdf"


def create_app(topology: Topology | None = None, *, sim_control_url: str | None = None,
               simulator=None) -> FastAPI:
    """Build the API.

    * ``sim_control_url``: talk to a separately running simulator (Docker Compose).
    * ``simulator``: run that :class:`Simulator` inside this process (tests, ``--embed-sim``).
    """
    topology = topology or load_topology()
    sim_control_url = sim_control_url or os.environ.get("CL_SIM_CONTROL_URL", "http://localhost:8001")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if simulator is not None:
            from ..simulator.control import create_control_app

            await simulator.start()
            client = httpx.AsyncClient(transport=httpx.ASGITransport(app=create_control_app(simulator)),
                                       base_url="http://sim")
        else:
            client = httpx.AsyncClient(base_url=sim_control_url, timeout=3.0)
        monitor = Monitor(topology, FaultBackend(client))
        app.state.monitor = monitor
        await monitor.start()
        try:
            yield
        finally:
            await monitor.stop()
            await client.aclose()
            if simulator is not None:
                await simulator.stop()

    app = FastAPI(
        title="CommissionLens API",
        version=__version__,
        description=("Validates a **simulated** Modbus TCP network against a declared expected "
                     "topology. All data is synthetic. Faults are protocol-level symptoms."),
        lifespan=lifespan,
    )
    app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

    def mon(request: Request) -> Monitor:
        return request.app.state.monitor

    async def forward(request: Request, method: str, path: str, **kw):
        m = mon(request)
        try:
            r = await m.faults.request(method, path, **kw)
        except httpx.HTTPError as e:
            raise HTTPException(503, f"simulator control API unreachable: {e}") from None
        if r.is_error:
            raise HTTPException(r.status_code, r.json().get("detail", r.text))
        await m.refresh()  # make the change visible to /state and the stream immediately
        return r.json()

    @app.get("/health", tags=["meta"])
    def health(request: Request):
        m = mon(request)
        return {"ok": True, "version": __version__, "revision": m.revision,
                "simulator_control_reachable": m.faults.reachable}

    @app.get("/topology", tags=["state"])
    def get_topology() -> dict:
        """The declared (expected) topology."""
        return topology.model_dump(mode="json")

    @app.get("/state", tags=["state"])
    def get_state(request: Request) -> dict:
        """Latest observed state, per-device status, checklist and active faults."""
        return mon(request).snapshot

    @app.get("/discrepancies", response_model=list[Discrepancy], tags=["state"])
    def get_discrepancies(request: Request, severity: Severity | None = None,
                          type: DiscrepancyType | None = None, device: str | None = None):
        return [d for d in mon(request).discrepancies
                if (severity is None or d.severity == severity)
                and (type is None or d.type == type)
                and (device is None or d.device == device)]

    @app.get("/checklist", tags=["state"])
    def get_checklist(request: Request) -> list[dict]:
        return mon(request).snapshot["checklist"]

    # ---- faults ----
    @app.get("/fault-types", tags=["faults"])
    async def fault_types(request: Request):
        return await forward(request, "GET", "/fault-types")

    @app.get("/faults", response_model=list[Fault], tags=["faults"])
    async def list_faults(request: Request):
        return await forward(request, "GET", "/faults")

    @app.post("/faults", response_model=Fault, status_code=201, tags=["faults"])
    async def inject_fault(request: Request, req: FaultRequest):
        return await forward(request, "POST", "/faults", json=req.model_dump(mode="json"))

    @app.delete("/faults/{fault_id}", response_model=Fault, tags=["faults"])
    async def clear_fault(request: Request, fault_id: str):
        return await forward(request, "DELETE", f"/faults/{fault_id}")

    @app.delete("/faults", response_model=list[Fault], tags=["faults"])
    async def clear_faults(request: Request, device: str | None = None, type: FaultType | None = None):
        params = {k: v for k, v in (("device", device), ("type", type and type.value)) if v}
        return await forward(request, "DELETE", "/faults", params=params)

    # ---- scenarios ----
    @app.get("/scenarios", response_model=list[Scenario], tags=["scenarios"])
    def list_scenarios():
        return list(SCENARIOS.values())

    @app.post("/scenarios/{name}", tags=["scenarios"])
    async def apply_scenario(request: Request, name: str):
        """Clear all faults, then inject the scenario's faults."""
        sc = SCENARIOS.get(name)
        if sc is None:
            raise HTTPException(404, f"unknown scenario {name!r}")
        await forward(request, "DELETE", "/faults")
        injected = [await forward(request, "POST", "/faults", json=f.model_dump(mode="json"))
                    for f in sc.faults]
        return {"scenario": name, "faults": injected}

    @app.post("/scenarios/break-fix/toggle", tags=["scenarios"])
    async def break_fix(request: Request):
        """First call breaks (injects the Break Fix fault), second call fixes it."""
        active = [f for f in await forward(request, "GET", "/faults")
                  if f["device"] == BREAK_FIX.device and f["type"] == BREAK_FIX.type]
        if active:
            for f in active:
                await forward(request, "DELETE", f"/faults/{f['id']}")
            return {"state": "fixed", "fault": active[0]}
        f = await forward(request, "POST", "/faults", json=BREAK_FIX.model_dump(mode="json"))
        return {"state": "broken", "fault": f}

    # ---- report ----
    @app.get("/report", tags=["report"])
    def get_report(request: Request, format: ReportFormat = ReportFormat.json,
                   table: str = Query("discrepancies", pattern="^(discrepancies|checklist)$")):
        snap = mon(request).snapshot
        stamp = snap["generated_at"][:19].replace(":", "").replace("-", "")
        name = f"commissionlens-report-{stamp}"
        if format == ReportFormat.csv:
            return PlainTextResponse(report.to_csv(snap, table), media_type="text/csv",
                                     headers={"Content-Disposition": f'attachment; filename="{name}-{table}.csv"'})
        if format == ReportFormat.pdf:
            return Response(report.to_pdf(snap), media_type="application/pdf",
                            headers={"Content-Disposition": f'attachment; filename="{name}.pdf"'})
        if format == ReportFormat.md:
            return PlainTextResponse(report.to_markdown(snap), media_type="text/markdown",
                                     headers={"Content-Disposition": f'attachment; filename="{name}.md"'})
        return JSONResponse(report.to_json(snap),
                            headers={"Content-Disposition": f'attachment; filename="{name}.json"'})

    # ---- live stream ----
    @app.get("/stream", tags=["state"])
    async def stream(request: Request, max_events: int | None = Query(None, ge=1)):
        """Server-Sent Events: one `state` event per validation cycle (~4/s)."""
        m = mon(request)

        async def events():
            sent, rev = 0, -1
            yield "retry: 1000\n\n"
            while True:
                if m.revision == rev:
                    await m.wait_for_change(rev)
                if await request.is_disconnected():
                    break
                rev = m.revision
                yield f"event: state\nid: {rev}\ndata: {json.dumps(m.snapshot)}\n\n"
                sent += 1
                if max_events and sent >= max_events:
                    break

        return StreamingResponse(events(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    return app
