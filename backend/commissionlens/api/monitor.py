"""Background monitor: polls, validates and keeps the latest snapshot for the API."""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Any

import httpx

from ..models import Discrepancy, Severity, utcnow
from ..poller import Poller
from ..topology import Topology
from ..validator import checklist, validate

log = logging.getLogger("commissionlens.monitor")


class FaultBackend:
    """Talks to the simulator control API (over HTTP or in-process ASGI)."""

    def __init__(self, client: httpx.AsyncClient):
        self.client = client
        self.reachable = False

    async def request(self, method: str, path: str, **kw) -> httpx.Response:
        return await self.client.request(method, path, **kw)

    async def list(self) -> list[dict]:
        try:
            r = await self.client.get("/faults", timeout=1.0)
            r.raise_for_status()
            self.reachable = True
            return r.json()
        except httpx.HTTPError:
            self.reachable = False
            return []


def device_status(discrepancies: list[Discrepancy]) -> str:
    if any(d.severity == Severity.critical for d in discrepancies):
        return "fail"
    if discrepancies:
        return "warn"
    return "ok"


class Monitor:
    def __init__(self, topology: Topology, faults: FaultBackend, *, interval_s: float | None = None):
        self.topology = topology
        self.faults = faults
        self.poller = Poller(topology)
        self.interval_s = interval_s or min(0.25, topology.timing.poll_interval_s)
        self.revision = 0
        self.snapshot: dict[str, Any] = {}
        self.discrepancies: list[Discrepancy] = []
        self.active_faults: list[dict] = []
        self.started_at: datetime = utcnow()
        self._changed = asyncio.Condition()
        self._task: asyncio.Task | None = None

    async def start(self) -> None:
        await self.poller.start()
        await self.refresh()
        self._task = asyncio.create_task(self._loop(), name="monitor")

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
        await self.poller.stop()

    async def _loop(self) -> None:
        while True:
            await asyncio.sleep(self.interval_s)
            try:
                await self.refresh()
            except Exception:
                log.exception("refresh failed")

    async def refresh(self) -> dict[str, Any]:
        self.active_faults = await self.faults.list()
        now = utcnow()
        self.discrepancies = validate(self.topology, self.poller.observations, now)
        self.snapshot = self._build(now)
        self.revision += 1
        self.snapshot["revision"] = self.revision
        async with self._changed:
            self._changed.notify_all()
        return self.snapshot

    async def wait_for_change(self, revision: int, timeout: float = 15.0) -> bool:
        async with self._changed:
            try:
                await asyncio.wait_for(self._changed.wait_for(lambda: self.revision > revision), timeout)
                return True
            except asyncio.TimeoutError:
                return False

    def _build(self, now: datetime) -> dict[str, Any]:
        obs_by_ep = self.poller.observations
        by_dev: dict[str, list[Discrepancy]] = {}
        for d in self.discrepancies:
            by_dev.setdefault(d.device, []).append(d)
        faults_by_dev: dict[str, list[dict]] = {}
        for f in self.active_faults:
            faults_by_dev.setdefault(f["device"], []).append(f)

        devices = []
        for dev in self.topology.devices:
            o = obs_by_ep.get(dev.endpoint.key())
            ds = by_dev.get(dev.name, [])
            devices.append({
                "name": dev.name,
                "type": dev.type,
                "subnet": dev.subnet,
                "location": dev.location,
                "expected": {"ip": dev.ip, "unit_id": dev.unit_id, "endpoint": dev.endpoint.key()},
                "observed": o.model_dump(mode="json") if o else None,
                "status": device_status(ds),
                "discrepancy_count": len(ds),
                "active_faults": faults_by_dev.get(dev.name, []),
            })
        for key, o in obs_by_ep.items():
            label = f"unmapped@{key}"
            if label in by_dev:
                devices.append({
                    "name": label, "type": o.identity.type if o.identity else None,
                    "subnet": None, "location": None, "expected": None,
                    "observed": o.model_dump(mode="json"), "status": "warn",
                    "discrepancy_count": len(by_dev[label]), "active_faults": [],
                })
        checks = checklist(self.topology, self.discrepancies)
        counts = {"ok": 0, "warn": 0, "fail": 0}
        for d in devices:
            counts[d["status"]] += 1
        return {
            "site": self.topology.site,
            "generated_at": now.isoformat(),
            "summary": {
                "devices": counts,
                "discrepancies": len(self.discrepancies),
                "critical": sum(d.severity == Severity.critical for d in self.discrepancies),
                "checks": {s: sum(c.status == s for c in checks) for s in ("pass", "warn", "fail")},
                "simulator_control_reachable": self.faults.reachable,
            },
            "devices": devices,
            "discrepancies": [d.model_dump(mode="json") for d in self.discrepancies],
            "checklist": [c.model_dump(mode="json") for c in checks],
            "faults": self.active_faults,
        }
