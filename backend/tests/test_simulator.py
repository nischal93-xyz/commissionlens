"""Slice 1: start the simulator, read every device over Modbus TCP, check ranges + drift."""

from __future__ import annotations

import asyncio
import random

from pymodbus.client import AsyncModbusTcpClient

from commissionlens.registers import (
    IDENTITY_COUNT,
    PROCESS_BASE,
    REG_DEVICE_TYPE,
    REG_HEARTBEAT,
    REG_IP_BASE,
    REG_UNIT_ID,
    DeviceType,
    points_for,
    process_count,
)
from commissionlens.simulator import SimDevice, load_config


async def read_device(port: int, dtype: DeviceType):
    client = AsyncModbusTcpClient("127.0.0.1", port=port, timeout=1, retries=1)
    await client.connect()
    try:
        ident = await client.read_holding_registers(0, count=IDENTITY_COUNT, device_id=1)
        proc = await client.read_holding_registers(
            PROCESS_BASE, count=process_count(dtype), device_id=1
        )
        assert not ident.isError() and not proc.isError()
        return ident.registers, proc.registers
    finally:
        client.close()


def test_devices_yaml_covers_all_four_types():
    cfg = load_config()
    assert {d.type for d in cfg.devices} == set(DeviceType)


async def test_read_every_device_identity_and_ranges(simulator):
    for dev in simulator.devices.values():
        ident, proc = await read_device(dev.cfg.port, dev.cfg.type)
        assert ident[REG_DEVICE_TYPE] == int(dev.cfg.type)
        assert ident[REG_UNIT_ID] == dev.cfg.unit_id
        assert ".".join(str(o) for o in ident[REG_IP_BASE:REG_IP_BASE + 4]) == dev.cfg.ip
        for p in points_for(dev.cfg.type):
            eng = p.from_raw(proc[p.address - PROCESS_BASE])
            assert p.min <= eng <= p.max, (dev.name, p.name, eng)


async def test_values_drift_and_heartbeat_advances(simulator):
    first = {}
    for dev in simulator.devices.values():
        first[dev.name] = await read_device(dev.cfg.port, dev.cfg.type)
    await asyncio.sleep(0.8)  # ~8 ticks at 0.1 s
    for dev in simulator.devices.values():
        ident0, proc0 = first[dev.name]
        ident1, proc1 = await read_device(dev.cfg.port, dev.cfg.type)
        assert ident1[REG_HEARTBEAT] > ident0[REG_HEARTBEAT], dev.name
        analog = [p for p in points_for(dev.cfg.type) if p.kind == "analog"]
        changed = [p for p in analog if proc1[p.address - PROCESS_BASE] != proc0[p.address - PROCESS_BASE]]
        assert changed, f"{dev.name}: no analog value drifted"


def test_drift_is_bounded_and_mean_reverting():
    cfg = load_config().devices[0]
    dev = SimDevice(cfg, random.Random(1))
    seen = []
    for _ in range(5000):
        dev.step(0.5)
        seen.append(dev.values["supply_air_temp"])
    p = next(p for p in dev.points if p.name == "supply_air_temp")
    assert min(seen) >= p.min and max(seen) <= p.max
    mean = sum(seen) / len(seen)
    assert abs(mean - p.nominal) < 1.0  # stays around nominal, not a runaway walk
    # realistic: tick-to-tick change is small
    steps = [abs(b - a) for a, b in zip(seen, seen[1:])]
    assert max(steps) < 1.5


def test_drift_is_deterministic_with_seed():
    cfg = load_config().devices[0]
    a, b = SimDevice(cfg, random.Random(7)), SimDevice(cfg, random.Random(7))
    for _ in range(50):
        a.step(), b.step()
    assert a.values == b.values


async def test_latency_is_applied(sim_config):
    from commissionlens.simulator import Simulator

    sim_config.devices[0].poll.latency_ms = 150
    sim_config.devices[0].poll.jitter_ms = 0
    async with Simulator(sim_config) as sim:
        dev = sim_config.devices[0]
        loop = asyncio.get_running_loop()
        t0 = loop.time()
        await read_device(dev.port, dev.type)
        assert loop.time() - t0 >= 0.28  # two reads x 150 ms


async def test_packet_loss_drops_requests(sim_config):
    from commissionlens.simulator import Simulator

    sim_config.devices[0].poll.packet_loss = 1.0
    async with Simulator(sim_config) as sim:
        dev = sim_config.devices[0]
        client = AsyncModbusTcpClient("127.0.0.1", port=dev.port, timeout=0.3, retries=0)
        await client.connect()
        try:
            try:
                rr = await client.read_holding_registers(0, count=IDENTITY_COUNT, device_id=1)
                assert rr.isError()
            except Exception:
                pass  # timeout surfaced as exception: expected
        finally:
            client.close()
        assert sim.devices[dev.name].requests_dropped >= 1
