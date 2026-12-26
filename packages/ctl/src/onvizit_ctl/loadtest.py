"""``onvizitctl load-test``: N virtual kiosks run whole visits at once against this pod's booth panel, and
the report gives p50/p95/p99 and errors per route (issue 15; ``scripts/ops/load_test.py`` is the build
machine's version of the same run).

Each virtual kiosk repeats one visit after another (T.C. number → appointment → consent → the fixed
complaint → every question → the end check → the story read back and approved → done, the
``onvizitctl acceptance`` interview) until ``--duration`` seconds have passed, then finishes the visit it
is in.

Safe on the real pod, by construction:

- only test patients: the command adds one temporary acceptance test patient per kiosk (``load-01``, ...,
  a made-up T.C. number with the 990 prefix of the stand-ins), whose lookups the booth answers from the
  admin panel's table and never sends to the appointment service, and whose pre-visit rows are marked
  test; they are removed again at the end, after Ctrl-C too (:mod:`onvizit_ctl.cli`);
- typed answers only: nothing reaches the speech service; the model lanes are the pod's own, so in the
  production phase the hospital's model takes the load as well, and the command asks for ``--force``;
- the pod limits T.C. lookups per kiosk (``lookup_rate_per_kiosk_per_min``, 5 by default), counted by the
  kiosk's address: each virtual kiosk calls from its own loopback address (127.0.0.2, 127.0.0.3, ...)
  and paces its lookups to ``--lookups-per-min``.

Nothing a patient could say is sent, and the T.C. numbers are never printed or written. Standard library
only.
"""

from __future__ import annotations

import re
import threading
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from onvizit_ctl import acceptance

SCHEMA = "onvizit.load_test/1"
#: The story waits for the model's writing: its length is the model's, not the booth's.
SLOW_ROUTES = ("GET /api/v1/sessions/{id}/story",)
#: Refusals the booth gives by design: the story not written yet, an answer it asks to skip.
EXPECTED = {("GET /api/v1/sessions/{id}/story", 409), ("POST /api/v1/sessions/{id}/answers", 422)}
MAX_KIOSKS = 50
_SESSION = re.compile(r"/sessions/[^/?]+")


def route_of(method: str, path: str) -> str:
    """``POST /api/v1/sessions/{id}/answers``: the route, never the session's id."""
    return f"{method} /api/v1{_SESSION.sub('/sessions/{id}', path)}"


def percentile(values: Sequence[float], q: float) -> float | None:
    """Nearest-rank percentile (``q`` in 0..1); None without values."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[min(len(ordered) - 1, max(0, round(q * (len(ordered) - 1))))]


@dataclass
class Recorder:
    """Call lengths (ms) and outcomes per route, from every kiosk's thread."""

    ms: dict[str, list[float]] = field(default_factory=dict)
    errors: dict[str, dict[str, int]] = field(default_factory=dict)
    _lock: threading.Lock = field(default_factory=threading.Lock)

    def add(self, route: str, status: int, ms: float) -> None:
        with self._lock:
            self.ms.setdefault(route, []).append(ms)
            if status == 0 or (status >= 400 and (route, status) not in EXPECTED):
                bucket = self.errors.setdefault(route, {})
                bucket[str(status)] = bucket.get(str(status), 0) + 1

    def report(self) -> list[dict[str, Any]]:
        out = []
        for route in sorted(self.ms):
            values, errors = self.ms[route], self.errors.get(route, {})
            out.append({
                "route": route,
                "calls": len(values),
                "errors": sum(errors.values()),
                "error_statuses": dict(sorted(errors.items())),
                **{f"p{q}_ms": _ms(percentile(values, q / 100)) for q in (50, 95, 99)},
            })  # fmt: skip
        return out


def _ms(value: float | None) -> float | None:
    return None if value is None else round(value, 1)


@dataclass
class TimedBooth(acceptance.Booth):
    """The acceptance client, timing every call and waiting ``think_s`` after each (a patient reading)."""

    recorder: Recorder | None = None
    think_s: float = 0.0

    def call(self, method: str, path: str, body: Any = None) -> tuple[int, Any]:
        started = time.monotonic()
        status, answer = super().call(method, path, body)
        if self.recorder is not None:
            self.recorder.add(route_of(method, path), status, (time.monotonic() - started) * 1000)
        if self.think_s:
            time.sleep(self.think_s)
        return status, answer


@dataclass
class Kiosk:
    index: int
    tc: str
    source: str | None
    ends: list[str] = field(default_factory=list)
    lengths_s: list[float] = field(default_factory=list)


def source_addresses(kiosks: int, first: int = 2) -> list[str]:
    """One loopback address per kiosk (127.0.0.2, ...): the pod counts lookups per kiosk address."""
    if not 1 <= kiosks <= MAX_KIOSKS:
        raise ValueError(f"--kiosks is 1-{MAX_KIOSKS}")
    return [f"127.0.0.{first + i}" for i in range(kiosks)]


def _drive(
    kiosk: Kiosk,
    make: Callable[[Kiosk], acceptance.Booth],
    until: float,
    gap_s: float,
    interview: Callable[[acceptance.Booth, str], tuple[str | None, str]],
) -> None:
    last = -1e9
    while time.monotonic() < until:
        wait = last + gap_s - time.monotonic()
        if wait > 0:
            time.sleep(min(wait, max(0.0, until - time.monotonic())))
            if time.monotonic() >= until:
                return
        last = started = time.monotonic()
        _, code = interview(make(kiosk), kiosk.tc)  # a new booth cookie per visit, as a kiosk has
        kiosk.ends.append(code)
        if code == "done":
            kiosk.lengths_s.append(time.monotonic() - started)


def run(
    base: str,
    numbers: Sequence[str],
    *,
    duration_s: float,
    think_s: float = 0.5,
    lookups_per_min: float = 4.0,
    timeout_s: float = 30.0,
    sources: Sequence[str | None] | None = None,
    interview: Callable[[acceptance.Booth, str], tuple[str | None, str]] = acceptance.interview,
) -> dict[str, Any]:
    """One kiosk per number in ``numbers`` (each its own test patient), all at once for ``duration_s``."""
    recorder = Recorder()
    addresses = list(sources) if sources is not None else source_addresses(len(numbers))
    kiosks = [Kiosk(i, tc, addresses[i]) for i, tc in enumerate(numbers)]

    def make(kiosk: Kiosk) -> acceptance.Booth:
        return TimedBooth(base, timeout=timeout_s, source=kiosk.source, recorder=recorder, think_s=think_s)

    gap_s = 60.0 / lookups_per_min if lookups_per_min > 0 else 0.0
    started = time.monotonic()
    until = started + duration_s
    threads = [
        threading.Thread(target=_drive, args=(k, make, until, gap_s, interview), daemon=True) for k in kiosks
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    return summarise(kiosks, recorder, time.monotonic() - started)


def summarise(kiosks: Sequence[Kiosk], recorder: Recorder, wall_s: float) -> dict[str, Any]:
    ends: dict[str, int] = {}
    for code in (c for k in kiosks for c in k.ends):
        ends[code] = ends.get(code, 0) + 1
    lengths = [s for k in kiosks for s in k.lengths_s]
    routes = recorder.report()
    calls = sum(r["calls"] for r in routes)
    errors = sum(r["errors"] for r in routes)
    return {
        "schema": SCHEMA,
        "kiosks": len(kiosks),
        "wall_s": round(wall_s, 1),
        "visits_started": sum(ends.values()),
        "visits_done": ends.get("done", 0),
        "visit_ends": dict(sorted(ends.items())),
        "visit_length_s": {
            "p50": _ms(percentile(lengths, 0.5)),
            "p95": _ms(percentile(lengths, 0.95)),
        },
        "calls": calls,
        "errors": errors,
        "error_ratio": round(errors / calls, 4) if calls else None,
        "throughput_rps": round(calls / wall_s, 2) if wall_s else None,
        "routes": routes,
    }


def verdict(report: dict[str, Any], max_error_ratio: float, max_p95_ms: float) -> list[str]:
    """What fails the run; empty when it passes. The story's route waits for the model and is reported
    but not judged."""
    bad = []
    if not report["calls"]:
        bad.append("no calls were made")
    if (report["error_ratio"] or 0) > max_error_ratio:
        bad.append(f"error ratio {report['error_ratio']} > {max_error_ratio}")
    if report["calls"] and not report["visits_done"]:
        bad.append("no visit reached done")
    for r in report["routes"]:
        if r["route"] not in SLOW_ROUTES and (r["p95_ms"] or 0) > max_p95_ms:
            bad.append(f"{r['route']}: p95 {r['p95_ms']} ms > {max_p95_ms:g} ms")
    return bad


def table(report: dict[str, Any], bad: list[str], max_error_ratio: float, max_p95_ms: float) -> str:
    lines = [
        f"load test: {report['kiosks']} kiosks, {report['wall_s']} s, {report['visits_started']} visits "
        f"started, {report['visits_done']} done; {report['calls']} calls, {report['errors']} errors, "
        f"{report['throughput_rps']} calls/s",
        f"visit length p50 {report['visit_length_s']['p50']} s, p95 {report['visit_length_s']['p95']} s",
    ]
    width = max([len(r["route"]) for r in report["routes"]] + [5])
    heads = "  ".join(f"{h:>8}" for h in ("p50_ms", "p95_ms", "p99_ms"))
    lines.append(f"{'route':<{width}}  {'calls':>6}  {'errors':>6}  {heads}")
    for r in report["routes"]:
        cells = [f"{r[k]:>8}" if r[k] is not None else f"{'-':>8}" for k in ("p50_ms", "p95_ms", "p99_ms")]
        lines.append(f"{r['route']:<{width}}  {r['calls']:>6}  {r['errors']:>6}  {'  '.join(cells)}")
    for code, count in report["visit_ends"].items():
        if code != "done":
            lines.append(f"visits ending at {code}: {count}")
    target = f"p95 <= {max_p95_ms:g} ms on every interactive route, errors <= {max_error_ratio:.0%}"
    lines.append(f"load-test: {'PASS' if not bad else 'FAIL'} ({target})")
    lines += [f"  {line}" for line in bad]
    return "\n".join(lines) + "\n"
