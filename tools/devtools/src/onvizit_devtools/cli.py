"""Command line: ``python -m onvizit_devtools serve <kind>`` and ``... identities``.

``serve`` prints one JSON line ``{"stub": kind, "url": ...}`` once the port is bound, then runs until
interrupted. With ``--port 0`` a free port is chosen.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from collections.abc import Sequence

from onvizit_devtools.appointment import AppointmentStub
from onvizit_devtools.identities import IdentityGenerator
from onvizit_devtools.model import ModelStub
from onvizit_devtools.server import DEFAULT_CEILING, StubApp, StubServer
from onvizit_devtools.stt import SttStub
from onvizit_devtools.tts import TtsStub

KINDS = ("model", "stt", "tts", "appointment")


def build_stub(kind: str, *, ceiling: int, seed: int, cases: int) -> StubApp:
    if kind == "model":
        return ModelStub(ceiling=ceiling)
    if kind == "stt":
        return SttStub(ceiling=ceiling)
    if kind == "tts":
        return TtsStub(ceiling=ceiling)
    stub = AppointmentStub(ceiling=ceiling)
    for case in IdentityGenerator(seed=seed).cases(cases):
        stub.register(case)
    return stub


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(prog="onvizit-stubs", description=__doc__)
    sub = top.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve", help="run one stand-in server on a loopback address")
    serve.add_argument("kind", choices=KINDS)
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=0)
    serve.add_argument("--behaviour", default="ok")
    serve.add_argument("--latency-ms", type=float, default=0.0)
    serve.add_argument("--ceiling", type=int, default=DEFAULT_CEILING)
    serve.add_argument("--seed", type=int, default=1, help="appointment cases: generator seed")
    serve.add_argument("--cases", type=int, default=14, help="appointment cases: how many to register")
    ids = sub.add_parser("identities", help="print synthetic cases, one JSON object per line")
    ids.add_argument("--seed", type=int, required=True)
    ids.add_argument("--count", type=int, default=7)
    ids.add_argument("--date", type=dt.date.fromisoformat, default=None)
    return top


def serve(args: argparse.Namespace) -> int:
    try:
        stub = build_stub(args.kind, ceiling=args.ceiling, seed=args.seed, cases=args.cases)
        stub.faults.set(args.behaviour)
        stub.faults.latency_s = args.latency_ms / 1000
        runner = StubServer(stub, host=args.host, port=args.port)
        sock = runner.bind()
    except (ValueError, OSError) as exc:
        print(f"onvizit-stubs: {exc}", file=sys.stderr)
        return 2
    print(json.dumps({"stub": stub.kind, "url": runner.base_url}), flush=True)
    runner.make_server().run(sockets=[sock])
    return 0


def identities(args: argparse.Namespace) -> int:
    for case in IdentityGenerator(seed=args.seed).cases(args.count, on=args.date):
        row = {
            "scenario": case.scenario,
            "tc": case.person.tc,
            "first_name": case.person.first_name,
            "last_name": case.person.last_name,
            "appointments": len(case.appointments),
        }
        print(json.dumps(row, ensure_ascii=False))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    args = parser().parse_args(argv)
    return serve(args) if args.command == "serve" else identities(args)
