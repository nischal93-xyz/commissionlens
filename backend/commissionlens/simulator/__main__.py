"""``python -m commissionlens.simulator`` - run all simulated devices + control API."""

from __future__ import annotations

import argparse
import asyncio
import logging

import uvicorn

from .config import load_config
from .control import create_control_app
from .server import Simulator


async def _run(args) -> None:
    cfg = load_config(args.config)
    sim = Simulator(cfg, bind_host=args.host)
    app = create_control_app(sim)
    port = args.control_port or cfg.control_port
    server = uvicorn.Server(uvicorn.Config(app, host=args.host or cfg.bind_host, port=port,
                                           log_level="warning"))
    await sim.start()
    logging.getLogger("commissionlens.sim").info("control API on :%s", port)
    try:
        await server.serve()
    finally:
        await sim.stop()


def main() -> None:
    p = argparse.ArgumentParser(description="CommissionLens Modbus TCP simulator")
    p.add_argument("--config", help="path to devices.yaml (default sim/devices.yaml)")
    p.add_argument("--host", help="bind host (default from config)")
    p.add_argument("--control-port", type=int, help="control API port (default from config)")
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    logging.getLogger("pymodbus").setLevel(logging.CRITICAL)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    asyncio.run(_run(args))


if __name__ == "__main__":
    main()
