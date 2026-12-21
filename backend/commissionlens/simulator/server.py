"""Run one pymodbus TCP server per simulated device inside a single asyncio loop."""

from __future__ import annotations

import asyncio
import logging
import random

from pymodbus.constants import ExcCodes
from pymodbus.datastore import ModbusServerContext
from pymodbus.exceptions import NoSuchIdException
from pymodbus.server import ModbusTcpServer

from .config import SimulatorConfig
from .device import SimDevice

log = logging.getLogger("commissionlens.sim")

READ_FCS = {3, 4}  # holding + input registers map to the same image


class DeviceContext(ModbusServerContext):
    """pymodbus server context backed by a :class:`SimDevice`.

    * Answers every unit ID (like many TCP-native field devices); the device's own
      unit ID is advertised in identity register 1 instead. See ADR 0003.
    * Adds simulated latency/jitter.
    * Simulates packet loss and link_down by silently dropping the request
      (raising NoSuchIdException with ``ignore_missing_devices=True`` makes pymodbus
      send nothing, so the client times out exactly like a lost frame).
    """

    def __init__(self, device: SimDevice, rng: random.Random):  # noqa: D107
        # Deliberately skip ModbusServerContext.__init__ (it insists on legacy
        # datablocks); set the attributes the server checks instead.
        self.device = device
        self.rng = rng
        self.old_simulator = True
        self.simdevices = []

    def device_ids(self):
        return [0]

    async def _simulate_link(self) -> None:
        dev = self.device
        poll = dev.cfg.poll
        if dev.overrides.link_down or self.rng.random() < poll.packet_loss:
            dev.requests_dropped += 1
            raise NoSuchIdException("simulated frame loss")
        delay = max(0.0, poll.latency_ms + self.rng.uniform(-poll.jitter_ms, poll.jitter_ms))
        if delay:
            await asyncio.sleep(delay / 1000.0)

    async def async_getValues(self, device_id, func_code, address, count=1):
        await self._simulate_link()
        if func_code not in READ_FCS:
            return ExcCodes.ILLEGAL_FUNCTION
        regs = self.device.read(address, count)
        if regs is None:
            return ExcCodes.ILLEGAL_ADDRESS
        self.device.requests_served += 1
        return regs

    async def async_setValues(self, device_id, func_code, address, values):
        await self._simulate_link()
        # The simulated devices are read-only; commissioning is observation.
        return ExcCodes.ILLEGAL_FUNCTION


class Simulator:
    """Owns all simulated devices, their Modbus servers and their drift loops."""

    def __init__(self, config: SimulatorConfig, *, bind_host: str | None = None):
        self.config = config
        self.bind_host = bind_host or config.bind_host
        seed = config.seed
        self.devices: dict[str, SimDevice] = {}
        self._rngs: dict[str, random.Random] = {}
        for i, cfg in enumerate(config.devices):
            rng = random.Random(None if seed is None else seed + i)
            self._rngs[cfg.name] = random.Random(None if seed is None else seed * 1000 + i)
            self.devices[cfg.name] = SimDevice(cfg, rng)
        self._servers: list[ModbusTcpServer] = []
        self._tasks: list[asyncio.Task] = []

    async def start(self) -> None:
        for dev in self.devices.values():
            ctx = DeviceContext(dev, self._rngs[dev.name])
            server = ModbusTcpServer(
                ctx,
                address=(self.bind_host, dev.cfg.port),
                ignore_missing_devices=True,
            )
            await server.serve_forever(background=True)
            self._servers.append(server)
            self._tasks.append(asyncio.create_task(self._drift(dev), name=f"drift-{dev.name}"))
            log.info("device %s (%s) listening on %s:%s", dev.name, dev.cfg.type.name,
                     self.bind_host, dev.cfg.port)

    async def _drift(self, dev: SimDevice) -> None:
        interval = dev.cfg.poll.update_interval_s
        while True:
            dev.step(interval)
            await asyncio.sleep(interval)

    async def stop(self) -> None:
        for t in self._tasks:
            t.cancel()
        for t in self._tasks:
            try:
                await t
            except asyncio.CancelledError:
                pass
        for s in self._servers:
            await s.shutdown()
        self._tasks.clear()
        self._servers.clear()

    async def __aenter__(self) -> "Simulator":
        await self.start()
        return self

    async def __aexit__(self, *exc) -> None:
        await self.stop()
