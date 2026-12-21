"""Stretch: BACnet/IP mirror + probe (skipped if bacpypes3 is not installed)."""

from __future__ import annotations

import pytest

pytest.importorskip("bacpypes3")

from commissionlens.bacnet.probe import BacnetProbe  # noqa: E402
from commissionlens.bacnet.sim import BacnetSimulator  # noqa: E402
from commissionlens.simulator import load_config  # noqa: E402
from commissionlens.topology import load_topology  # noqa: E402

from .conftest import free_ports  # noqa: E402


@pytest.fixture
async def bacnet():
    cfg = load_config()
    base = 48100 + free_ports(1)[0] % 500  # UDP ports; avoid clashing between runs
    sim = BacnetSimulator(cfg, host="127.0.0.1", base_port=base)
    await sim.start()
    probe = BacnetProbe(load_topology(), cfg, target_host="127.0.0.1",
                        bind=f"127.0.0.1:{base + 50}", base_port=base, timeout=0.5)
    yield sim, probe
    probe.close()
    await sim.stop()


async def test_bacnet_mirror_clean_and_out_of_range(bacnet):
    sim, probe = bacnet
    r = await probe.read_device("AHU-1")
    assert r["name"] == "AHU-1" and r["instance"] == 1001
    assert 10 <= r["values"]["supply_air_temp"] <= 16
    assert await probe.validate() == []

    sim.devices["EF-1"].dev.overrides.values["vibration"] = 9.5
    sim.devices["EF-1"].sync()
    ds = await probe.validate()
    assert [(d.device, d.type.value, d.point) for d in ds] == [("EF-1", "out_of_range", "vibration")]


async def test_bacnet_unreachable(bacnet):
    sim, probe = bacnet
    sim.devices["FM-1"].close()
    ds = await probe.validate()
    assert [(d.device, d.type.value) for d in ds] == [("FM-1", "unreachable")]
