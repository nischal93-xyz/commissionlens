"""Slice 2: each discrepancy type against fixtures; clean topology => zero discrepancies."""

from __future__ import annotations

import asyncio
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from commissionlens.models import DiscrepancyType as T, Observation, Severity
from commissionlens.poller import Poller
from commissionlens.topology import Topology, load_topology
from commissionlens.validator import checklist, validate

FIX = Path(__file__).parent / "fixtures"
NOW = datetime(2026, 1, 1, 12, 0, 1, tzinfo=timezone.utc)


@pytest.fixture
def topo() -> Topology:
    return load_topology(FIX / "topology.json")


@pytest.fixture
def obs() -> dict[str, Observation]:
    raw = json.loads((FIX / "observations_clean.json").read_text())
    return {k: Observation.model_validate(v) for k, v in raw.items()}


def key(topo, name):
    return topo.device(name).endpoint.key()


def types(ds):
    return sorted((d.device, d.type.value) for d in ds)


def test_clean_fixture_has_zero_discrepancies(topo, obs):
    assert validate(topo, obs, NOW) == []
    assert all(c.status == "pass" for c in checklist(topo, []))


def test_unreachable(topo, obs):
    o = obs[key(topo, "EF-1")]
    o.reachable, o.consecutive_failures = False, 2
    ds = validate(topo, obs, NOW)
    assert types(ds) == [("EF-1", "unreachable")]
    assert ds[0].severity == Severity.critical


def test_never_seen_and_missing_observation_are_unreachable(topo, obs):
    obs[key(topo, "EF-1")].last_seen = None
    del obs[key(topo, "FM-1")]
    assert types(validate(topo, obs, NOW)) == [("EF-1", "unreachable"), ("FM-1", "unreachable")]


def test_wrong_ip_inside_and_outside_subnet(topo, obs):
    obs[key(topo, "AHU-1")].identity.ip = "10.20.1.99"
    obs[key(topo, "FM-1")].identity.ip = "10.20.102.31"
    ds = {d.device: d for d in validate(topo, obs, NOW)}
    assert ds["AHU-1"].type == T.wrong_ip and ds["AHU-1"].observed["in_expected_subnet"] is True
    assert ds["FM-1"].type == T.wrong_ip and ds["FM-1"].observed["in_expected_subnet"] is False
    assert "outside subnet" in ds["FM-1"].message


def test_duplicate_unit_id_live(topo, obs):
    obs[key(topo, "EF-1")].identity.unit_id = 1  # collides with AHU-1
    ds = validate(topo, obs, NOW)
    assert types(ds) == [("AHU-1", "duplicate_unit_id"), ("EF-1", "duplicate_unit_id")]
    assert all(d.observed == 1 for d in ds)


def test_duplicate_unit_id_declared(topo, obs):
    topo.device("FM-1").unit_id = 3  # plan itself reuses EF-1's id
    obs[key(topo, "FM-1")].identity.unit_id = 3
    ds = validate(topo, obs, NOW)
    assert {d.device for d in ds} == {"EF-1", "FM-1"}
    assert {d.type for d in ds} == {T.duplicate_unit_id}


def test_stale_data(topo, obs):
    obs[key(topo, "FM-1")].heartbeat_changed_at = NOW - timedelta(seconds=5)
    ds = validate(topo, obs, NOW)
    assert types(ds) == [("FM-1", "stale_data")]
    assert ds[0].severity == Severity.warning


def test_fresh_heartbeat_within_threshold_is_not_stale(topo, obs):
    obs[key(topo, "FM-1")].heartbeat_changed_at = NOW - timedelta(seconds=1.0)
    assert validate(topo, obs, NOW) == []


def test_out_of_range_high_and_low(topo, obs):
    obs[key(topo, "AHU-1")].values["supply_air_temp"] = 31.0
    obs[key(topo, "EF-1")].values["motor_current"] = 0.5
    ds = validate(topo, obs, NOW)
    assert types(ds) == [("AHU-1", "out_of_range"), ("EF-1", "out_of_range")]
    assert {d.point for d in ds} == {"supply_air_temp", "motor_current"}
    assert ds[0].expected == {"min": 10, "max": 16}


def test_unmapped_device(topo, obs):
    o = obs[key(topo, "EF-1")].model_copy(deep=True)
    o.endpoint, o.device = "localhost:5029", None
    o.identity.unit_id, o.identity.ip = 42, "10.20.1.200"
    obs[o.endpoint] = o
    ds = validate(topo, obs, NOW)
    assert types(ds) == [("unmapped@localhost:5029", "unmapped_device")]
    assert any(c.check == "Declared in topology" for c in checklist(topo, ds))


def test_unreachable_suppresses_other_checks(topo, obs):
    o = obs[key(topo, "AHU-1")]
    o.reachable = False
    o.values["supply_air_temp"] = 99
    ds = validate(topo, obs, NOW)
    assert types(ds) == [("AHU-1", "unreachable")]
    rows = [c for c in checklist(topo, ds) if c.device == "AHU-1"]
    assert rows[0].status == "fail" and all(r.status == "warn" for r in rows[1:])


def test_discrepancy_shape(topo, obs):
    obs[key(topo, "EF-1")].reachable = False
    d = validate(topo, obs, NOW)[0].model_dump(mode="json")
    assert {"device", "type", "severity", "expected", "observed", "timestamp"} <= d.keys()


def test_repo_topology_loads_and_matches_simulator():
    from commissionlens.simulator import load_config

    topo, sim = load_topology(), load_config()
    by_name = {d.name: d for d in sim.devices}
    for d in topo.devices:
        s = by_name[d.name]
        assert (s.type.name, s.unit_id, s.ip, s.port) == (d.type, d.unit_id, d.ip, d.endpoint.port)


async def test_live_clean_topology_yields_zero_discrepancies(simulator, live_topology):
    poller = Poller(live_topology)
    await poller.start()
    try:
        await asyncio.sleep(1.5)
        ds = validate(live_topology, poller.observations)
        assert ds == [], [d.message for d in ds]
        assert all(o.reachable for o in poller.observations.values())
    finally:
        await poller.stop()


async def test_live_discovery_finds_undeclared_device(simulator, live_topology):
    hidden = live_topology.devices.pop()  # RIO-1 runs but is no longer declared
    live_topology.discovery.port_range = (hidden.endpoint.port, hidden.endpoint.port)
    poller = Poller(live_topology)
    await poller.poll_all_once()
    assert await poller.discover_once() == [hidden.endpoint.key()]
    ds = validate(live_topology, poller.observations)
    assert types(ds) == [(f"unmapped@{hidden.endpoint.key()}", "unmapped_device")]
    await poller.stop()


def test_browser_demo_topology_copy_is_in_sync():
    """frontend/lib/demo has a copy of expected_topology.json for the static Pages build."""
    from commissionlens import REPO_ROOT

    a = json.loads((REPO_ROOT / "expected_topology.json").read_text())
    b = json.loads((REPO_ROOT / "frontend/lib/demo/expected_topology.json").read_text())
    assert a == b, "run: cp expected_topology.json frontend/lib/demo/"
