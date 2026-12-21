"""``commissionlens`` command line: inject/clear faults and print status.

Talks to the CommissionLens API (default http://localhost:8000) or directly to the
simulator control API (http://localhost:8001); both expose the same /faults routes.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

import httpx

FAULT_TYPES = ["link_down", "subnet_mismatch", "stale_polling", "duplicate_unit_id",
               "register_out_of_range"]


def _parse_params(items: list[str]) -> dict:
    out = {}
    for item in items:
        k, sep, v = item.partition("=")
        if not sep:
            raise SystemExit(f"--param must look like key=value, got {item!r}")
        try:
            out[k] = json.loads(v)
        except json.JSONDecodeError:
            out[k] = v
    return out


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="commissionlens", description=__doc__.splitlines()[0])
    p.add_argument("--url", default=os.environ.get("CL_API_URL", "http://localhost:8000"))
    sub = p.add_subparsers(dest="cmd", required=True)

    f = sub.add_parser("faults", help="list, inject or clear simulated faults")
    fs = f.add_subparsers(dest="action", required=True)
    fs.add_parser("list")
    inj = fs.add_parser("inject")
    inj.add_argument("type", choices=FAULT_TYPES)
    inj.add_argument("device")
    inj.add_argument("--param", action="append", default=[], metavar="KEY=VALUE")
    clr = fs.add_parser("clear")
    clr.add_argument("fault_id", nargs="?")
    clr.add_argument("--all", action="store_true")
    clr.add_argument("--device")
    clr.add_argument("--type", choices=FAULT_TYPES)

    sub.add_parser("discrepancies", help="print current discrepancies (API only)")
    return p


def run(argv: list[str] | None = None, client: httpx.Client | None = None) -> int:
    args = build_parser().parse_args(argv)
    client = client or httpx.Client(base_url=args.url, timeout=5)

    def show(resp: httpx.Response) -> int:
        if resp.is_error:
            print(f"error {resp.status_code}: {resp.text}", file=sys.stderr)
            return 1
        print(json.dumps(resp.json(), indent=2, default=str))
        return 0

    if args.cmd == "faults":
        if args.action == "list":
            return show(client.get("/faults"))
        if args.action == "inject":
            body = {"type": args.type, "device": args.device, "params": _parse_params(args.param)}
            return show(client.post("/faults", json=body))
        if args.action == "clear":
            if args.fault_id:
                return show(client.delete(f"/faults/{args.fault_id}"))
            if not (args.all or args.device or args.type):
                print("give a fault id, --all, --device or --type", file=sys.stderr)
                return 2
            params = {k: v for k, v in (("device", args.device), ("type", args.type)) if v}
            return show(client.delete("/faults", params=params))
    if args.cmd == "discrepancies":
        return show(client.get("/discrepancies"))
    return 2


def main() -> None:
    sys.exit(run())


if __name__ == "__main__":
    main()
