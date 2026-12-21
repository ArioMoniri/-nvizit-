"""Load test of a pod's booth panel (issue 15): N virtual kiosks run synthetic visits for a while.

    /opt/onvizit/current/venv/bin/python scripts/ops/load_test.py \\
        --booth-url https://127.0.0.1:8443 --identities /root/drill-ids.json \\
        --kiosks 10 --duration 300 --think-ms 500 --json-out /root/load.json

Each virtual kiosk repeats one visit after another (T.C. number → appointment → consent → complaint →
every question → story approved → done; ``podclient.interview``, the answers of ``onvizitctl
acceptance``) until ``--duration`` seconds have passed, then finishes the visit it is in. The report:
p50/p95/p99 and errors per route, visits started and finished, how they ended, and the visit length.

- Synthetic text only: the fixed complaint and fixed answers; the identities are the admin panel's test
  patients (``{"<label>": {"tc": "..."}}``, the ``onvizitctl acceptance --identities`` file), whose
  pre-visit rows are marked test. Kiosk ``i`` uses identity ``i`` modulo their number: one each keeps
  two kiosks from restarting each other's visit.
- Refused on a pod that is not in the commissioning phase (``onvizitctl config check``) unless ``--force``.
- The pod allows ``lookup_rate_per_kiosk_per_min`` (default 5) T.C. lookups a minute per kiosk, counted by
  the kiosk's device token, else its address. On the pod's own loopback each virtual kiosk therefore
  calls from its own address (127.0.0.2, 127.0.0.3, ...) and paces its lookups to ``--lookups-per-min``.
  ``--device-tokens FILE`` (one kiosk token per line, ``onvizitctl device add``) is used instead when the
  pod requires device tokens.

Exit 0 when the error ratio is at most ``--max-error-ratio`` and the p95 of every interactive route at
most ``--max-p95-ms``; 1 otherwise; 2 when refused.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import statistics
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import podclient  # noqa: E402

#: Routes whose length is not the booth's to answer quickly: the story waits for the model.
SLOW_ROUTES = ("GET /api/v1/sessions/{id}/story",)


@dataclass
class Kiosk:
    index: int
    tc: str
    booth: podclient.Booth
    lookups_per_min: float
    visits: list[podclient.Visit] = field(default_factory=list)
    lengths_s: list[float] = field(default_factory=list)
    last_lookup: float = -1e9

    async def run(self, until: float, think_s: float) -> None:
        gap = 60.0 / self.lookups_per_min if self.lookups_per_min > 0 else 0.0
        while time.monotonic() < until:
            wait = self.last_lookup + gap - time.monotonic()
            if wait > 0:
                await asyncio.sleep(min(wait, max(0.0, until - time.monotonic())))
                if time.monotonic() >= until:
                    return
            self.last_lookup = time.monotonic()
            started = time.monotonic()
            visit = await podclient.interview(self.booth, self.tc, think_s=think_s)
            self.visits.append(visit)
            if visit.code == "done":
                self.lengths_s.append(time.monotonic() - started)
            elif visit.code.startswith("lookup:429"):
                await asyncio.sleep(gap or 5.0)


def source_addresses(base: str, kiosks: int, first: int = 2) -> list[str | None]:
    """One loopback address per kiosk (127.0.0.2, ...) when the panel is on loopback, else none."""
    host = urlsplit(base).hostname or ""
    if not podclient.is_loopback(host) or host in ("localhost", "::1"):
        return [None] * kiosks
    if kiosks + first > 254:
        raise SystemExit("at most 252 kiosks on one loopback network")
    return [f"127.0.0.{first + i}" for i in range(kiosks)]


def summarise(kiosks: list[Kiosk], recorder: podclient.Recorder, wall_s: float) -> dict[str, Any]:
    visits = [v for k in kiosks for v in k.visits]
    ends: dict[str, int] = {}
    for v in visits:
        ends[v.code] = ends.get(v.code, 0) + 1
    lengths = [s for k in kiosks for s in k.lengths_s]
    routes = recorder.report()
    calls = sum(r["calls"] for r in routes)
    errors = sum(r["errors"] for r in routes)
    return {
        "schema": "onvizit.load_test/1",
        "kiosks": len(kiosks),
        "wall_s": round(wall_s, 1),
        "visits_started": len(visits),
        "visits_done": ends.get("done", 0),
        "visit_ends": dict(sorted(ends.items())),
        "visit_length_s": {
            "p50": _r(podclient.percentile(lengths, 0.5)),
            "p95": _r(podclient.percentile(lengths, 0.95)),
            "mean": _r(statistics.fmean(lengths)) if lengths else None,
        },
        "calls": calls,
        "errors": errors,
        "error_ratio": round(errors / calls, 4) if calls else None,
        "throughput_rps": round(calls / wall_s, 2) if wall_s else None,
        "routes": routes,
    }


def _r(v: float | None) -> float | None:
    return None if v is None else round(v, 1)


def verdict(report: dict[str, Any], max_error_ratio: float, max_p95_ms: float) -> list[str]:
    """What fails the run; empty when it passes."""
    bad = []
    if not report["calls"]:
        bad.append("no calls were made")
    if (report["error_ratio"] or 0) > max_error_ratio:
        bad.append(f"error ratio {report['error_ratio']} > {max_error_ratio}")
    for r in report["routes"]:
        if r["route"] not in SLOW_ROUTES and (r["p95_ms"] or 0) > max_p95_ms:
            bad.append(f"{r['route']}: p95 {r['p95_ms']} ms > {max_p95_ms:g} ms")
    return bad


async def run(
    args: argparse.Namespace, identities: list[tuple[str, str]], tokens: list[str]
) -> dict[str, Any]:
    recorder = podclient.Recorder()
    addresses = [None] * args.kiosks if tokens else source_addresses(args.booth_url, args.kiosks)
    clients = [
        podclient.client(args.booth_url, local_address=addresses[i], timeout=args.timeout, ca=args.ca)
        for i in range(args.kiosks)
    ]
    kiosks = [
        Kiosk(
            i,
            identities[i % len(identities)][1],
            podclient.Booth(clients[i], recorder, tokens[i % len(tokens)] if tokens else None),
            args.lookups_per_min,
        )
        for i in range(args.kiosks)
    ]
    started = time.monotonic()
    until = started + args.duration
    try:
        tasks = []
        for k in kiosks:  # a short ramp: the kiosks start over the first --ramp seconds
            tasks.append(asyncio.create_task(k.run(until, args.think_ms / 1000)))
            await asyncio.sleep(args.ramp / max(1, args.kiosks))
        await asyncio.gather(*tasks)
    finally:
        for c in clients:
            await c.aclose()
    return summarise(kiosks, recorder, time.monotonic() - started)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="load_test.py", description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--booth-url", required=True, help="the booth panel, e.g. https://127.0.0.1:8443")
    parser.add_argument("--identities", type=Path, required=True, help="the test patients' file (owner-only)")
    parser.add_argument("--kiosks", type=int, default=10, help="virtual kiosks running at once")
    parser.add_argument("--duration", type=float, default=300.0, help="seconds to start new visits")
    parser.add_argument("--think-ms", type=float, default=500.0, help="pause before each answer")
    parser.add_argument("--ramp", type=float, default=10.0, help="seconds over which the kiosks start")
    parser.add_argument("--lookups-per-min", type=float, default=5.0, help="per kiosk; the pod's limit")
    parser.add_argument("--device-tokens", type=Path, help="kiosk tokens, one per line (owner-only)")
    parser.add_argument("--timeout", type=float, default=30.0)
    parser.add_argument("--ca", type=Path, help="the pod's certificate, for a URL that is not loopback")
    parser.add_argument("--ctl", default="/opt/onvizit/bin/onvizitctl", help="asked for the pod's phase")
    parser.add_argument("--force", action="store_true", help="run although the pod is not commissioning")
    parser.add_argument("--max-error-ratio", type=float, default=0.01)
    parser.add_argument("--max-p95-ms", type=float, default=1000.0, help="interactive routes")
    parser.add_argument("--json-out", type=Path, help="also write the report here")
    args = parser.parse_args(argv)
    if args.kiosks < 1 or args.duration <= 0:
        parser.error("--kiosks ≥ 1 and --duration > 0")
    phase = podclient.refuse_production(args.ctl, args.force)
    identities = podclient.load_identities(args.identities)
    tokens = podclient.read_secret(args.device_tokens, "").split() if args.device_tokens else []
    report = asyncio.run(run(args, identities, tokens))
    report["phase"] = phase
    report["settings"] = {k: getattr(args, k) for k in ("kiosks", "duration", "think_ms", "lookups_per_min")}
    bad = verdict(report, args.max_error_ratio, args.max_p95_ms)
    report["passed"], report["failures"] = not bad, bad
    if args.json_out:
        args.json_out.write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    sys.stdout.write(podclient.table(report["routes"]))
    lengths = report["visit_length_s"]
    sys.stdout.write(
        f"visits: {report['visits_done']}/{report['visits_started']} done {report['visit_ends']}; "
        f"length p50 {lengths['p50']} s, p95 {lengths['p95']} s\n"
        f"calls {report['calls']}, errors {report['errors']} (ratio {report['error_ratio']}), "
        f"{report['throughput_rps']} req/s over {report['wall_s']} s\n"
    )
    sys.stdout.write("load test: PASS\n" if not bad else "load test: FAIL\n  " + "\n  ".join(bad) + "\n")
    return 0 if not bad else 1


if __name__ == "__main__":
    raise SystemExit(main())
