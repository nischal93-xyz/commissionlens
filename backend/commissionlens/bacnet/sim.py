"""BACnet/IP mirror of the simulated devices (bacpypes3)."""

from __future__ import annotations

import asyncio
import logging
import random

from bacpypes3.app import Application
from bacpypes3.argparse import SimpleArgumentParser
from bacpypes3.local.analog import AnalogInputObject

from ..simulator.config import SimulatorConfig
from ..simulator.device import SimDevice
from . import BASE_PORT, INSTANCE_OFFSET, UNITS, resolve_bind_host

log = logging.getLogger("commissionlens.bacnet")


def make_app(name: str, instance: int, address: str) -> Application:
    args = SimpleArgumentParser().parse_args(
        ["--name", name, "--instance", str(instance), "--address", address])
    return Application.from_args(args)


class BacnetDevice:
    def __init__(self, dev: SimDevice, address: str):
        self.dev = dev
        self.address = address
        self.instance = INSTANCE_OFFSET + dev.cfg.unit_id
        self.app = make_app(dev.name, self.instance, address)
        self.objects: dict[str, AnalogInputObject] = {}
        for i, p in enumerate(pt for pt in dev.points if pt.kind == "analog"):
            obj = AnalogInputObject(
                objectIdentifier=("analog-input", i + 1),
                objectName=p.name,
                presentValue=float(dev.value(p.name)),
                units=UNITS.get(p.unit, "noUnits"),
                description=f"{dev.name} {p.name} (synthetic)",
            )
            self.app.add_object(obj)
            self.objects[p.name] = obj

    def sync(self) -> None:
        for name, obj in self.objects.items():
            obj.presentValue = float(round(self.dev.value(name), 3))

    def close(self) -> None:
        self.app.close()


class BacnetSimulator:
    def __init__(self, config: SimulatorConfig, *, host: str = "0.0.0.0",
                 base_port: int = BASE_PORT):
        self.config = config
        self.host, self.base_port = resolve_bind_host(host), base_port
        self.sim_devices = [SimDevice(cfg, random.Random(None if config.seed is None else config.seed + i))
                            for i, cfg in enumerate(config.devices)]
        self.devices: dict[str, BacnetDevice] = {}
        self._task: asyncio.Task | None = None

    def port_of(self, index: int) -> int:
        return self.base_port + index

    async def start(self) -> None:
        for i, dev in enumerate(self.sim_devices):
            # No /prefix: unicast only. With a prefix bacpypes3 also binds the subnet
            # broadcast address, which fails inside Docker bridge networks.
            addr = f"{self.host}:{self.port_of(i)}"
            self.devices[dev.name] = BacnetDevice(dev, addr)
            log.info("BACnet device %s instance %s on %s", dev.name, self.devices[dev.name].instance, addr)
        self._task = asyncio.create_task(self._drift())

    async def _drift(self) -> None:
        while True:
            for b in self.devices.values():
                b.dev.step(b.dev.cfg.poll.update_interval_s)
                b.sync()
            await asyncio.sleep(0.5)

    async def stop(self) -> None:
        if self._task:
            self._task.cancel()
            await asyncio.gather(self._task, return_exceptions=True)
        for b in self.devices.values():
            b.close()
        self.devices.clear()
