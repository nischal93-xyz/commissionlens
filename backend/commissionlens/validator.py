"""Compare observed live state against the declared topology.

``validate`` is a pure function of (topology, observations, now), which keeps it easy to
unit test with fixtures. The poller supplies observations; the API calls validate after
every poll cycle.
"""

from __future__ import annotations

import ipaddress
from collections import defaultdict
from datetime import datetime

from .models import (
    Check,
    CheckStatus,
    Discrepancy,
    DiscrepancyType as T,
    Observation,
    Severity,
    utcnow,
)
from .topology import ExpectedDevice, Topology

SEVERITY = {
    T.unreachable: Severity.critical,
    T.wrong_ip: Severity.critical,
    T.duplicate_unit_id: Severity.critical,
    T.stale_data: Severity.warning,
    T.out_of_range: Severity.warning,
    T.unmapped_device: Severity.warning,
}


def _d(device, typ, expected, observed, now, message, point=None) -> Discrepancy:
    return Discrepancy(device=device, type=typ, severity=SEVERITY[typ], expected=expected,
                       observed=observed, timestamp=now, message=message, point=point)


def _is_unreachable(obs: Observation | None) -> bool:
    return obs is None or obs.last_seen is None or not obs.reachable


def validate(topology: Topology, observations: dict[str, Observation],
             now: datetime | None = None) -> list[Discrepancy]:
    """Return every discrepancy between ``topology`` and ``observations``.

    ``observations`` is keyed by endpoint (``host:port``).
    """
    now = now or utcnow()
    out: list[Discrepancy] = []
    expected_endpoints = {d.endpoint.key(): d for d in topology.devices}

    # --- declaration-level problems: the plan itself reuses a unit id ---
    declared = defaultdict(list)
    for d in topology.devices:
        declared[d.unit_id].append(d.name)
    for uid, names in declared.items():
        if len(names) > 1:
            for n in names:
                out.append(_d(n, T.duplicate_unit_id, f"unique unit id {uid}",
                              f"declared for {', '.join(names)}", now,
                              f"Expected topology declares unit id {uid} more than once"))

    live_unit_ids: dict[int, list[str]] = defaultdict(list)

    for dev in topology.devices:
        obs = observations.get(dev.endpoint.key())
        if _is_unreachable(obs):
            out.append(_d(dev.name, T.unreachable, f"responding at {dev.endpoint.key()}",
                          {"last_seen": obs.last_seen.isoformat() if obs and obs.last_seen else None,
                           "consecutive_failures": obs.consecutive_failures if obs else None},
                          now, f"{dev.name} did not answer Modbus requests at {dev.endpoint.key()}"))
            continue  # nothing else about it can be trusted
        out.extend(_check_device(topology, dev, obs, now))
        if obs.identity:
            live_unit_ids[obs.identity.unit_id].append(dev.name)

    # --- unmapped devices: answering on the wire but not declared ---
    for key, obs in observations.items():
        if key in expected_endpoints or _is_unreachable(obs) or obs.identity is None:
            continue
        label = f"unmapped@{key}"
        out.append(_d(label, T.unmapped_device, "no device at this endpoint",
                      {"endpoint": key, "type": obs.identity.type, "unit_id": obs.identity.unit_id,
                       "ip": obs.identity.ip}, now,
                      f"A {obs.identity.type or 'unknown'} device answered at {key} but is not in the expected topology"))
        live_unit_ids[obs.identity.unit_id].append(label)

    # --- duplicate unit ids observed live ---
    for uid, names in live_unit_ids.items():
        if len(names) > 1:
            for n in names:
                exp = topology.device(n).unit_id if not n.startswith("unmapped@") else None
                out.append(_d(n, T.duplicate_unit_id, exp, uid, now,
                              f"Unit id {uid} is reported by {', '.join(sorted(names))}"))

    return sorted(_dedupe(out), key=lambda d: (d.device, d.type.value, d.point or ""))


def _dedupe(items: list[Discrepancy]) -> list[Discrepancy]:
    seen, res = set(), []
    for d in items:
        if d.key() in seen:
            continue
        seen.add(d.key())
        res.append(d)
    return res


def _check_device(topology: Topology, dev: ExpectedDevice, obs: Observation,
                  now: datetime) -> list[Discrepancy]:
    out: list[Discrepancy] = []
    ident = obs.identity
    if ident is not None:
        if ident.ip != dev.ip:
            net = topology.subnet(dev.subnet).network
            in_subnet = ipaddress.IPv4Address(ident.ip) in net
            msg = (f"{dev.name} reports {ident.ip}, expected {dev.ip}"
                   + ("" if in_subnet else f" (outside subnet {dev.subnet} {net})"))
            out.append(_d(dev.name, T.wrong_ip, {"ip": dev.ip, "subnet": str(net)},
                          {"ip": ident.ip, "in_expected_subnet": in_subnet}, now, msg))

    if obs.heartbeat_changed_at is not None:
        age = (now - obs.heartbeat_changed_at).total_seconds()
        if age > topology.timing.stale_after_s:
            out.append(_d(dev.name, T.stale_data,
                          f"heartbeat advancing (< {topology.timing.stale_after_s:g}s)",
                          f"unchanged for {age:.1f}s", now,
                          f"{dev.name} answers but its data has not updated for {age:.1f}s"))

    for point, rng in dev.registers.items():
        if point not in obs.values:
            continue
        v = obs.values[point]
        if not rng.contains(v):
            out.append(_d(dev.name, T.out_of_range, {"min": rng.min, "max": rng.max},
                          round(v, 3), now,
                          f"{dev.name}.{point} = {v:g} outside [{rng.min:g}, {rng.max:g}]",
                          point=point))
    return out


CHECKS = [
    ("Reachable", {T.unreachable}),
    ("IP address / subnet", {T.wrong_ip}),
    ("Unique unit ID", {T.duplicate_unit_id}),
    ("Data fresh", {T.stale_data}),
    ("Values in range", {T.out_of_range}),
]


def checklist(topology: Topology, discrepancies: list[Discrepancy]) -> list[Check]:
    """Commissioning checklist: one row per (device, check) with pass/warn/fail."""
    by_dev: dict[str, list[Discrepancy]] = defaultdict(list)
    for d in discrepancies:
        by_dev[d.device].append(d)
    rows: list[Check] = []
    for dev in topology.devices:
        found = by_dev.get(dev.name, [])
        unreachable = any(d.type == T.unreachable for d in found)
        for label, types in CHECKS:
            hits = [d for d in found if d.type in types]
            if hits:
                worst = (CheckStatus.fail if any(h.severity == Severity.critical for h in hits)
                         else CheckStatus.warn)
                rows.append(Check(device=dev.name, check=label, status=worst,
                                  detail="; ".join(h.message for h in hits)))
            elif unreachable:
                rows.append(Check(device=dev.name, check=label, status=CheckStatus.warn,
                                  detail="not verified: device unreachable"))
            else:
                rows.append(Check(device=dev.name, check=label, status=CheckStatus.passed))
    for d in discrepancies:
        if d.type == T.unmapped_device:
            rows.append(Check(device=d.device, check="Declared in topology",
                              status=CheckStatus.warn, detail=d.message))
    return rows
