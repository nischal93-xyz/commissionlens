from __future__ import annotations

import socket

import pytest

from commissionlens.simulator import Simulator, load_config


def free_ports(n: int) -> list[int]:
    socks, ports = [], []
    for _ in range(n):
        s = socket.socket()
        s.bind(("127.0.0.1", 0))
        socks.append(s)
        ports.append(s.getsockname()[1])
    for s in socks:
        s.close()
    return ports


@pytest.fixture
def sim_config():
    """The real sim/devices.yaml, re-ported onto free localhost ports, no packet loss."""
    cfg = load_config()
    for dev, port in zip(cfg.devices, free_ports(len(cfg.devices))):
        dev.port = port
        dev.poll.packet_loss = 0.0
        dev.poll.update_interval_s = 0.1
        dev.poll.latency_ms = min(dev.poll.latency_ms, 5)
        dev.poll.jitter_ms = min(dev.poll.jitter_ms, 2)
    cfg.bind_host = "127.0.0.1"
    return cfg


@pytest.fixture
async def simulator(sim_config):
    sim = Simulator(sim_config)
    await sim.start()
    yield sim
    await sim.stop()


@pytest.fixture
def live_topology(sim_config):
    """expected_topology.json re-pointed at the test simulator's ports."""
    from commissionlens.topology import load_topology

    topo = load_topology().with_host("127.0.0.1")
    ports = {d.name: d.port for d in sim_config.devices}
    for d in topo.devices:
        d.endpoint.port = ports[d.name]
    topo.discovery.port_range = None
    topo.timing.poll_interval_s = 0.1
    topo.timing.stale_after_s = 1.0
    return topo
