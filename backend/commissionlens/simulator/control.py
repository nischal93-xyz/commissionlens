"""Simulator control plane: a small REST API to inspect devices and inject faults."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException

from ..faults import DESCRIPTIONS, Fault, FaultError, FaultManager, FaultRequest, FaultType
from .server import Simulator


def create_control_app(sim: Simulator, *, manage_lifecycle: bool = False) -> FastAPI:
    faults = FaultManager(sim.devices)

    @asynccontextmanager
    async def lifespan(app):
        if manage_lifecycle:
            await sim.start()
        yield
        if manage_lifecycle:
            await sim.stop()

    app = FastAPI(title="CommissionLens simulator control", lifespan=lifespan,
                  description="Ground truth and fault injection for the simulated devices.")
    app.state.sim = sim
    app.state.faults = faults

    @app.get("/health")
    def health():
        return {"ok": True, "devices": len(sim.devices)}

    @app.get("/devices")
    def devices():
        return [d.snapshot() for d in sim.devices.values()]

    @app.get("/fault-types")
    def fault_types():
        return [{"type": t.value, "description": DESCRIPTIONS[t]} for t in FaultType]

    @app.get("/faults", response_model=list[Fault])
    def list_faults():
        return faults.list()

    @app.post("/faults", response_model=Fault, status_code=201)
    def inject(req: FaultRequest):
        try:
            return faults.inject(req)
        except FaultError as e:
            raise HTTPException(422, str(e)) from None

    @app.delete("/faults/{fault_id}", response_model=Fault)
    def clear(fault_id: str):
        try:
            return faults.clear(fault_id)
        except KeyError:
            raise HTTPException(404, f"no active fault {fault_id}") from None

    @app.delete("/faults", response_model=list[Fault])
    def clear_many(device: str | None = None, type: FaultType | None = None):
        return faults.clear_matching(device, type)

    return app
