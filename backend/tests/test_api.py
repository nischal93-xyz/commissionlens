"""Slice 4: REST API, reports, SSE stream and OpenAPI docs."""

from __future__ import annotations

import csv
import io
import json
import time

import pytest
from fastapi.testclient import TestClient

from commissionlens.api import create_app
from commissionlens.simulator import Simulator


@pytest.fixture
def api(sim_config, live_topology):
    app = create_app(live_topology, simulator=Simulator(sim_config))
    with TestClient(app) as c:
        wait_until(c, lambda s: all(d["observed"] and d["observed"]["reachable"] for d in s["devices"]))
        yield c


def wait_until(client, pred, timeout=4.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        s = client.get("/state").json()
        if pred(s):
            return s
        time.sleep(0.05)
    raise AssertionError(f"condition not met; last state summary: {s['summary']}")


def test_health_and_topology(api):
    assert api.get("/health").json()["ok"] is True
    topo = api.get("/topology").json()
    assert {d["name"] for d in topo["devices"]} == {"AHU-1", "AHU-2", "EF-1", "EF-2", "FM-1", "RIO-1"}


def test_state_clean(api):
    s = wait_until(api, lambda s: s["summary"]["discrepancies"] == 0)
    assert s["summary"]["devices"] == {"ok": 6, "warn": 0, "fail": 0}
    assert s["summary"]["checks"]["fail"] == 0
    dev = next(d for d in s["devices"] if d["name"] == "AHU-1")
    assert dev["observed"]["identity"]["ip"] == "10.20.1.11"
    assert "supply_air_temp" in dev["observed"]["values"]
    assert api.get("/discrepancies").json() == []


def test_fault_round_trip_and_filters(api):
    r = api.post("/faults", json={"type": "link_down", "device": "FM-1"})
    assert r.status_code == 201
    fid = r.json()["id"]
    s = wait_until(api, lambda s: s["summary"]["critical"] >= 1)
    fm = next(d for d in s["devices"] if d["name"] == "FM-1")
    assert fm["status"] == "fail" and fm["active_faults"][0]["id"] == fid
    assert [d["type"] for d in api.get("/discrepancies", params={"device": "FM-1"}).json()] == ["unreachable"]
    assert api.get("/discrepancies", params={"severity": "warning"}).json() == []
    assert len(api.get("/faults").json()) == 1
    assert api.delete(f"/faults/{fid}").status_code == 200
    wait_until(api, lambda s: s["summary"]["discrepancies"] == 0)
    assert api.delete("/faults/F999").status_code == 404
    assert api.post("/faults", json={"type": "link_down", "device": "NOPE"}).status_code == 422


def test_scenarios_and_break_fix(api):
    names = [s["name"] for s in api.get("/scenarios").json()]
    assert names[0] == "clean" and "duplicate_id" in names
    api.post("/scenarios/duplicate_id")
    s = wait_until(api, lambda s: {d["device"] for d in s["discrepancies"]} == {"EF-1", "EF-2"})
    assert {d["type"] for d in s["discrepancies"]} == {"duplicate_unit_id"}
    api.post("/scenarios/subnet_mismatch")  # replaces the previous scenario
    wait_until(api, lambda s: [d["type"] for d in s["discrepancies"]] == ["wrong_ip"])
    api.post("/scenarios/clean")
    wait_until(api, lambda s: s["summary"]["discrepancies"] == 0)
    assert api.post("/scenarios/nope").status_code == 404

    assert api.post("/scenarios/break-fix/toggle").json()["state"] == "broken"
    wait_until(api, lambda s: s["summary"]["critical"] == 1)
    assert api.post("/scenarios/break-fix/toggle").json()["state"] == "fixed"
    wait_until(api, lambda s: s["summary"]["discrepancies"] == 0)


def test_reports(api):
    api.post("/faults", json={"type": "register_out_of_range", "device": "EF-1",
                              "params": {"point": "vibration", "value": 9.5}})
    wait_until(api, lambda s: s["summary"]["discrepancies"] == 1)

    j = api.get("/report", params={"format": "json"})
    assert j.headers["content-disposition"].endswith('.json"')
    body = j.json()
    assert body["discrepancies"][0]["type"] == "out_of_range" and "synthetic" in body["disclaimer"]

    c = api.get("/report", params={"format": "csv"})
    assert c.headers["content-type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(c.text)))
    assert rows[0]["device"] == "EF-1" and json.loads(rows[0]["expected"]) == {"min": 0, "max": 4.5}
    checks = list(csv.DictReader(io.StringIO(api.get("/report?format=csv&table=checklist").text)))
    assert len(checks) == 6 * 5 and {r["status"] for r in checks} == {"pass", "warn"}

    md = api.get("/report", params={"format": "md"}).text
    assert md.startswith("# Commissioning report") and "| EF-1 | Values in range | WARN |" in md
    pdf = api.get("/report", params={"format": "pdf"})
    assert pdf.headers["content-type"] == "application/pdf" and pdf.content.startswith(b"%PDF")
    assert api.get("/report", params={"format": "xml"}).status_code == 422


def test_sse_stream_delivers_state_events(api):
    with api.stream("GET", "/stream", params={"max_events": 2}) as r:
        assert r.headers["content-type"].startswith("text/event-stream")
        events = [json.loads(line[6:]) for line in r.iter_lines() if line.startswith("data: ")]
    assert len(events) == 2
    assert events[1]["revision"] > events[0]["revision"]
    assert {"summary", "devices", "discrepancies", "checklist", "faults"} <= events[0].keys()


def test_openapi_docs_render(api):
    spec = api.get("/openapi.json").json()
    for path in ["/topology", "/state", "/discrepancies", "/faults", "/faults/{fault_id}", "/report", "/stream"]:
        assert path in spec["paths"], path
    assert {"post", "delete", "get"} <= spec["paths"]["/faults"].keys()
    docs = api.get("/docs")
    assert docs.status_code == 200 and "swagger-ui" in docs.text.lower()
    assert api.get("/redoc").status_code == 200
