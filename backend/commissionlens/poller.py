"""Poll every declared endpoint (and scan for undeclared ones) over Modbus TCP."""

from __future__ import annotations

import asyncio
import logging
import time

from pymodbus.client import AsyncModbusTcpClient

from .models import Identity, Observation, utcnow
from .registers import (
    IDENTITY_COUNT,
    PROCESS_BASE,
    REG_DEVICE_TYPE,
    REG_FIRMWARE,
    REG_HEARTBEAT,
    REG_IP_BASE,
    REG_PREFIX_LEN,
    REG_STATUS,
    REG_UNIT_ID,
    DeviceType,
    points_for,
    process_count,
)
from .topology import Topology

log = logging.getLogger("commissionlens.poller")
logging.getLogger("pymodbus").setLevel(logging.CRITICAL)

POLL_UNIT_ID = 1  # simulated devices answer any unit id; see ADR 0003


def parse_identity(regs: list[int]) -> Identity:
    code = regs[REG_DEVICE_TYPE]
    try:
        dtype = DeviceType(code).name
    except ValueError:
        dtype = None
    fw = regs[REG_FIRMWARE]
    return Identity(
        type=dtype,
        unit_id=regs[REG_UNIT_ID],
        ip=".".join(str(o) for o in regs[REG_IP_BASE:REG_IP_BASE + 4]),
        prefix_len=regs[REG_PREFIX_LEN],
        heartbeat=regs[REG_HEARTBEAT],
        firmware=f"{fw >> 8}.{fw & 0xFF}",
        status=regs[REG_STATUS],
    )


def parse_values(dtype: str, regs: list[int]) -> dict[str, float]:
    return {p.name: p.from_raw(regs[p.address]) for p in points_for(dtype) if p.address < len(regs)}


class Endpoint:
    def __init__(self, host: str, port: int, device: str | None, dtype: str | None):
        self.host, self.port = host, port
        self.key = f"{host}:{port}"
        self.device = device
        self.dtype = dtype  # best knowledge of type (declared, then reported)
        self.client: AsyncModbusTcpClient | None = None
        self.obs = Observation(endpoint=self.key, device=device)

    async def _client(self, timeout: float) -> AsyncModbusTcpClient | None:
        if self.client is None:
            self.client = AsyncModbusTcpClient(self.host, port=self.port, timeout=timeout,
                                               retries=0, reconnect_delay=0)
        if not self.client.connected:
            try:
                await asyncio.wait_for(self.client.connect(), timeout=max(timeout, 0.5))
            except (asyncio.TimeoutError, OSError):
                pass
            if not self.client.connected:
                self.close()
                return None
        return self.client

    def close(self) -> None:
        if self.client is not None:
            self.client.close()
            self.client = None

    async def _read(self, address: int, count: int, timeout: float, attempts: int):
        for _ in range(attempts):
            client = await self._client(timeout)
            if client is None:
                return None
            try:
                rr = await client.read_holding_registers(address, count=count, device_id=POLL_UNIT_ID)
                if not rr.isError():
                    return rr.registers
            except Exception:  # timeout / connection reset: try again
                pass
        return None

    async def poll(self, timeout: float, attempts: int) -> Observation:
        t0 = time.monotonic()
        now = utcnow()
        regs = None
        if self.dtype is None:
            ident = await self._read(0, IDENTITY_COUNT, timeout, attempts)
            if ident is not None:
                self.dtype = parse_identity(ident).type
        if self.dtype is not None:
            regs = await self._read(0, PROCESS_BASE + process_count(self.dtype), timeout, attempts)
        obs = self.obs
        obs.last_poll = now
        if regs is None:
            obs.reachable = False
            obs.consecutive_failures += 1
            return obs
        ident = parse_identity(regs)
        if ident.type and ident.type != self.dtype:
            self.dtype = ident.type  # re-read with the right block size next time
        if obs.identity is None or obs.identity.heartbeat != ident.heartbeat:
            obs.heartbeat_changed_at = now
        obs.identity = ident
        obs.values = parse_values(self.dtype, regs)
        obs.reachable = True
        obs.consecutive_failures = 0
        obs.last_seen = now
        obs.latency_ms = round((time.monotonic() - t0) * 1000, 1)
        return obs


class Poller:
    """Background polling of all endpoints. ``observations`` is always the latest state."""

    def __init__(self, topology: Topology):
        self.topology = topology
        self.endpoints: dict[str, Endpoint] = {}
        for d in topology.devices:
            ep = Endpoint(d.endpoint.host, d.endpoint.port, d.name, d.type)
            self.endpoints[ep.key] = ep
        self._tasks: list[asyncio.Task] = []
        self.cycle = 0

    @property
    def observations(self) -> dict[str, Observation]:
        return {k: ep.obs for k, ep in self.endpoints.items()}

    async def poll_all_once(self) -> dict[str, Observation]:
        t = self.topology.timing
        await asyncio.gather(*(ep.poll(t.request_timeout_s, t.attempts) for ep in self.endpoints.values()))
        self.cycle += 1
        return self.observations

    async def _loop(self, ep: Endpoint) -> None:
        t = self.topology.timing
        while True:
            start = time.monotonic()
            try:
                await ep.poll(t.request_timeout_s, t.attempts)
            except Exception:  # never let one endpoint kill polling
                log.exception("poll failed for %s", ep.key)
            await asyncio.sleep(max(0.0, t.poll_interval_s - (time.monotonic() - start)))

    async def discover_once(self) -> list[str]:
        """Scan the discovery port range for undeclared endpoints. Returns new keys."""
        disc = self.topology.discovery
        if not disc.port_range:
            return []
        lo, hi = disc.port_range
        known = {ep.port for ep in self.endpoints.values() if ep.host == disc.host}
        found = []

        async def probe(port: int):
            ep = Endpoint(disc.host, port, None, None)
            obs = await ep.poll(self.topology.timing.request_timeout_s, 1)
            if obs.reachable:
                return ep
            ep.close()
            return None

        results = await asyncio.gather(*(probe(p) for p in range(lo, hi + 1) if p not in known))
        for ep in results:
            if ep is not None:
                self.endpoints[ep.key] = ep
                found.append(ep.key)
                if self._tasks:
                    self._tasks.append(asyncio.create_task(self._loop(ep)))
        return found

    async def _discovery_loop(self) -> None:
        while True:
            try:
                await self.discover_once()
            except Exception:
                log.exception("discovery failed")
            await asyncio.sleep(self.topology.discovery.interval_s)

    async def start(self) -> None:
        for ep in list(self.endpoints.values()):
            self._tasks.append(asyncio.create_task(self._loop(ep), name=f"poll-{ep.key}"))
        if self.topology.discovery.port_range:
            self._tasks.append(asyncio.create_task(self._discovery_loop(), name="discovery"))

    async def stop(self) -> None:
        for t in self._tasks:
            t.cancel()
        await asyncio.gather(*self._tasks, return_exceptions=True)
        self._tasks.clear()
        for ep in self.endpoints.values():
            ep.close()
