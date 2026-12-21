"""``python -m commissionlens.bacnet {sim,probe}`` - optional BACnet/IP profile."""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import os

from ..simulator.config import load_config
from ..topology import load_topology


async def _sim(args) -> None:
    from .sim import BacnetSimulator

    sim = BacnetSimulator(load_config(), host=args.host)
    await sim.start()
    try:
        await asyncio.Event().wait()
    finally:
        await sim.stop()


async def _probe(args) -> None:
    from .probe import BacnetProbe

    probe = BacnetProbe(load_topology(), load_config(), target_host=args.target)
    try:
        while True:
            ds = await probe.validate()
            print(json.dumps({"bacnet_discrepancies": len(ds),
                              "items": [d.model_dump(mode="json") for d in ds]}), flush=True)
            if args.once:
                return
            await asyncio.sleep(args.interval)
    finally:
        probe.close()


def main() -> None:
    p = argparse.ArgumentParser(description="CommissionLens BACnet/IP profile (stretch)")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sim")
    s.add_argument("--host", default=os.environ.get("CL_BACNET_HOST", "0.0.0.0"))
    pr = sub.add_parser("probe")
    pr.add_argument("--target", default=os.environ.get("CL_BACNET_TARGET", "127.0.0.1"))
    pr.add_argument("--interval", type=float, default=5.0)
    pr.add_argument("--once", action="store_true")
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    asyncio.run(_sim(args) if args.cmd == "sim" else _probe(args))


if __name__ == "__main__":
    main()
