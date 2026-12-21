"""Slice 3: inject each fault at runtime, see the right discrepancy, clear it, see it resolve."""

from __future__ import annotations

import asyncio

import httpx
import pytest
from fastapi.testclient import TestClient

from commissionlens import cli
from commissionlens.faults import EXPECTED_DISCREPANCY, FaultManager, FaultRequest, FaultType
from commissionlens.poller import Poller
from commissionlens.simulator import Simulator
from commissionlens.simulator.control import create_control_app
from commissionlens.validator import validate

TARGET = "EF-1"


async def wait_for(predicate, timeout=4.0, interval=0.05):
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while loop.time() < deadline:
        if predicate():
            return True
        await asyncio.sleep(interval)
    return predicate()


@pytest.fixture
async def rig(simulator, live_topology):
    app = create_control_app(simulator)
    poller = Poller(live_topology)
    await poller.start()
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://sim") as c:
        await asyncio.sleep(0.4)
        yield simulator, live_topology, poller, c
    await poller.stop()


def discrepancy_types(topo, poller, device):
    return {d.type.value for d in validate(topo, poller.observations) if d.device == device}


@pytest.mark.parametrize("fault", list(FaultType))
async def test_inject_detect_clear_resolve(rig, fault):
    sim, topo, poller, client = rig
    assert validate(topo, poller.observations) == []
    expected = EXPECTED_DISCREPANCY[fault]

    r = await client.post("/faults", json={"type": fault.value, "device": TARGET})
    assert r.status_code == 201, r.text
    fault_id = r.json()["id"]
    assert await wait_for(lambda: expected in discrepancy_types(topo, poller, TARGET)), \
        f"{fault} did not produce {expected}"
    assert (await client.get("/faults")).json()[0]["id"] == fault_id

    r = await client.delete(f"/faults/{fault_id}")
    assert r.status_code == 200
    assert await wait_for(lambda: validate(topo, poller.observations) == []), \
        [d.message for d in validate(topo, poller.observations)]
    assert (await client.get("/faults")).json() == []


async def test_duplicate_unit_id_flags_both_devices(rig):
    sim, topo, poller, client = rig
    r = await client.post("/faults", json={"type": "duplicate_unit_id", "device": "RIO-1",
                                           "params": {"unit_id": 3}})
    assert r.json()["params"]["unit_id"] == 3
    assert await wait_for(lambda: {d.device for d in validate(topo, poller.observations)
                                   if d.type == "duplicate_unit_id"} == {"RIO-1", "EF-1"})


async def test_faults_stack_and_clear_independently(rig):
    sim, topo, poller, client = rig
    a = (await client.post("/faults", json={"type": "subnet_mismatch", "device": TARGET})).json()
    await client.post("/faults", json={"type": "register_out_of_range", "device": TARGET,
                                       "params": {"point": "vibration", "value": 9.5}})
    assert await wait_for(lambda: discrepancy_types(topo, poller, TARGET) == {"wrong_ip", "out_of_range"})
    await client.delete(f"/faults/{a['id']}")
    assert await wait_for(lambda: discrepancy_types(topo, poller, TARGET) == {"out_of_range"})
    cleared = (await client.delete("/faults", params={"device": TARGET})).json()
    assert len(cleared) == 1
    assert await wait_for(lambda: validate(topo, poller.observations) == [])


async def test_bad_requests_are_rejected(rig):
    _, _, _, client = rig
    assert (await client.post("/faults", json={"type": "link_down", "device": "NOPE"})).status_code == 422
    assert (await client.post("/faults", json={"type": "melt", "device": TARGET})).status_code == 422
    assert (await client.post("/faults", json={"type": "register_out_of_range", "device": TARGET,
                                               "params": {"point": "nope"}})).status_code == 422
    assert (await client.delete("/faults/F999")).status_code == 404


def test_reinjecting_replaces_and_clearing_restores_overrides(sim_config):
    sim = Simulator(sim_config)
    fm = FaultManager(sim.devices)
    dev = sim.devices["AHU-1"]
    fm.inject(FaultRequest(type="subnet_mismatch", device="AHU-1"))
    assert dev.effective_ip == "10.20.101.11"
    fm.inject(FaultRequest(type="subnet_mismatch", device="AHU-1", params={"ip": "192.168.0.5"}))
    assert len(fm.list()) == 1 and dev.effective_ip == "192.168.0.5"
    fm.clear_matching()
    assert dev.effective_ip == dev.cfg.ip and not dev.overrides.any()


def test_cli_inject_list_clear(sim_config, capsys):
    sim = Simulator(sim_config)
    with TestClient(create_control_app(sim, manage_lifecycle=True)) as tc:
        assert cli.run(["faults", "inject", "link_down", "AHU-1"], client=tc) == 0
        assert '"link_down"' in capsys.readouterr().out
        assert sim.devices["AHU-1"].overrides.link_down
        assert cli.run(["faults", "inject", "register_out_of_range", "AHU-2",
                        "--param", "point=supply_fan_speed", "--param", "value=120"], client=tc) == 0
        assert sim.devices["AHU-2"].value("supply_fan_speed") == 120
        capsys.readouterr()
        assert cli.run(["faults", "list"], client=tc) == 0
        assert capsys.readouterr().out.count('"id"') == 2
        assert cli.run(["faults", "clear", "--all"], client=tc) == 0
        assert not sim.devices["AHU-1"].overrides.link_down
        assert cli.run(["faults", "clear", "F404"], client=tc) == 1
