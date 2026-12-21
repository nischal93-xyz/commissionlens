"""``python -m commissionlens.simulator`` - run all simulated devices."""

from __future__ import annotations

import argparse
import asyncio
import logging

from .config import load_config
from .server import Simulator


async def _run(args) -> None:
    cfg = load_config(args.config)
    sim = Simulator(cfg, bind_host=args.host)
    await sim.start()
    try:
        await asyncio.Event().wait()
    finally:
        await sim.stop()


def main() -> None:
    p = argparse.ArgumentParser(description="CommissionLens Modbus TCP simulator")
    p.add_argument("--config", help="path to devices.yaml (default sim/devices.yaml)")
    p.add_argument("--host", help="bind host (default from config)")
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    logging.getLogger("pymodbus").setLevel(logging.ERROR)
    asyncio.run(_run(args))


if __name__ == "__main__":
    main()
