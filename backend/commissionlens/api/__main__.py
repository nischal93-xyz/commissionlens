"""``python -m commissionlens.api`` - run the API (optionally with an embedded simulator)."""

from __future__ import annotations

import argparse
import logging
import os

import uvicorn

from .app import create_app


def main() -> None:
    p = argparse.ArgumentParser(description="CommissionLens API")
    p.add_argument("--host", default=os.environ.get("CL_API_HOST", "0.0.0.0"))
    p.add_argument("--port", type=int, default=int(os.environ.get("CL_API_PORT", "8000")))
    p.add_argument("--embed-sim", action="store_true",
                   default=os.environ.get("CL_EMBED_SIM") == "1",
                   help="run the simulator inside the API process (single-process dev mode)")
    args = p.parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
    logging.getLogger("pymodbus").setLevel(logging.CRITICAL)
    logging.getLogger("httpx").setLevel(logging.WARNING)
    simulator = None
    if args.embed_sim:
        from ..simulator import Simulator, load_config

        cfg = load_config()
        simulator = Simulator(cfg, bind_host="127.0.0.1")
    uvicorn.run(create_app(simulator=simulator), host=args.host, port=args.port, log_level="info")


if __name__ == "__main__":
    main()
