"""Where a trace broke: the origin step, its failing check, the step chain and the error groups.

:func:`explain` reads one trace's spans (from any process) and names its origin by "first failing check"
bisection: the earliest failing verifier of the trace; with none, the deepest step an exception surfaced in
first (a span whose error links to no earlier one); with none of those, the earliest error. The chain is the
path from the outermost step to the origin; ``downstream`` lists the later errors that link back to it.

:func:`group` folds origin spans into error groups by fingerprint (origin step + error class + failing check
+ normalised code) with their count and first and last time seen.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from onvizit_obs.steps import SpanRecord, fingerprint, label_of
from onvizit_obs.verifiers import CHECKS


def _iso(ts: float | None) -> str | None:
    return None if ts is None else datetime.fromtimestamp(ts, UTC).isoformat().replace("+00:00", "Z")


@dataclass
class Explanation:
    trace_id: str
    origin: SpanRecord | None
    chain: list[SpanRecord] = field(default_factory=list)
    downstream: list[SpanRecord] = field(default_factory=list)
    spans: list[SpanRecord] = field(default_factory=list)

    @property
    def origin_step(self) -> str | None:
        return None if self.origin is None else (self.origin.origin_step or self.origin.step)

    @property
    def fingerprint(self) -> str | None:
        o = self.origin
        return (
            None
            if o is None
            else fingerprint(self.origin_step or o.step, o.error_class, o.check, o.error_code)
        )

    def as_dict(self) -> dict[str, Any]:
        o = self.origin
        depth = _depths(self.spans)
        return {
            "trace_id": self.trace_id,
            "status": "ok" if o is None else "failed",
            "origin_step": self.origin_step,
            "origin_label": None if o is None else label_of(self.origin_step or o.step),
            "surfaced_step": None if o is None else o.step,
            "check": None if o is None else o.check,
            "check_label": None if o is None or o.check is None else CHECKS.get(o.check, o.check),
            "error_class": None if o is None else o.error_class,
            "error_code": None if o is None else o.error_code,
            "fingerprint": self.fingerprint,
            "chain": [s.step for s in self.chain],
            "downstream": [s.step for s in self.downstream],
            "waterfall": [_bar(s, self.spans, depth, o) for s in self.spans],
        }


def _depths(spans: list[SpanRecord]) -> dict[str, int]:
    by_id = {s.span_id: s for s in spans}
    out: dict[str, int] = {}

    def depth(s: SpanRecord, seen: int = 0) -> int:
        if s.span_id in out:
            return out[s.span_id]
        parent = by_id.get(s.parent_id or "")
        d = 0 if parent is None or seen > 64 else depth(parent, seen + 1) + 1
        out[s.span_id] = d
        return d

    for s in spans:
        depth(s)
    return out


def _bar(
    s: SpanRecord, spans: list[SpanRecord], depth: dict[str, int], origin: SpanRecord | None
) -> dict[str, Any]:
    t0 = spans[0].started_at if spans else s.started_at
    return {
        "span_id": s.span_id,
        "parent_id": s.parent_id,
        "service": s.service,
        "step": s.step,
        "label": label_of(s.step),
        "depth": depth.get(s.span_id, 0),
        "offset_ms": round((s.started_at - t0) * 1000, 3),
        "duration_ms": round(s.duration_ms, 3),
        "status": s.status,
        "check": s.check,
        "error_class": s.error_class,
        "error_code": s.error_code,
        "origin": origin is not None and s.span_id == origin.span_id,
        "links": list(s.links),
        "attrs": dict(s.attrs),
    }


def find_origin(spans: list[SpanRecord]) -> SpanRecord | None:
    checks = [s for s in spans if s.check is not None]
    if checks:
        return min(checks, key=lambda s: s.check_at if s.check_at is not None else s.started_at)
    errors = [s for s in spans if s.status == "error"]
    if not errors:
        return None
    by_id = {s.span_id: s for s in spans}
    # The first span an exception passed through has no link; of those, the earliest. A parent whose
    # error came from a child links to it.
    first = [s for s in errors if not any(link in by_id for link in s.links)]
    pool = first or errors
    children = {s.parent_id for s in errors}
    leaves = [s for s in pool if s.span_id not in children] or pool
    return min(leaves, key=lambda s: s.started_at)


def explain(trace_id: str, spans: Iterable[SpanRecord]) -> Explanation:
    unique = {s.span_id: s for s in spans if s.trace_id == trace_id}  # a span seen twice counts once
    ordered = sorted(unique.values(), key=lambda s: s.started_at)
    origin = find_origin(ordered)
    chain: list[SpanRecord] = []
    if origin is not None:
        by_id = {s.span_id: s for s in ordered}
        node: SpanRecord | None = origin
        while node is not None and len(chain) < 64:
            chain.append(node)
            node = by_id.get(node.parent_id or "")
        chain.reverse()
        if (
            origin.origin_step
            and origin.origin_step != origin.step
            and origin.origin_step not in [s.step for s in chain]
        ):
            # The blamed step (the caller) sits before the step that noticed.
            chain.insert(0, _virtual(origin))
    downstream = [
        s
        for s in ordered
        if origin is not None
        and s is not origin
        and s.failed
        and s.started_at + s.duration_ms / 1000 >= origin.started_at
    ]
    return Explanation(trace_id, origin, chain, downstream, ordered)


def _virtual(origin: SpanRecord) -> SpanRecord:
    return SpanRecord(
        trace_id=origin.trace_id,
        span_id=origin.parent_id or "0" * 16,
        parent_id=None,
        service="caller",
        step=origin.origin_step or origin.step,
        started_at=origin.started_at,
    )


def text(explanation: Explanation) -> str:
    """The plain-text explanation ``onvizitctl trace explain`` prints."""
    d = explanation.as_dict()
    lines = [f"trace {d['trace_id']}"]
    if d["status"] == "ok":
        lines.append("no failing step: every check held and no step raised")
    else:
        lines.append(f"origin: {d['origin_step']} ({d['origin_label']})")
        if d["check"]:
            lines.append(f"first failing check: {d['check']} - {d['check_label']}")
        if d["error_class"] or d["error_code"]:
            lines.append(f"error: {d['error_class'] or '-'} {d['error_code'] or ''}".rstrip())
        if d["surfaced_step"] != d["origin_step"]:
            lines.append(f"noticed at: {d['surfaced_step']}")
        lines.append("chain: " + " -> ".join(d["chain"]))
        if d["downstream"]:
            lines.append("downstream errors: " + ", ".join(d["downstream"]))
        lines.append(f"fingerprint: {d['fingerprint']}")
    lines.append("steps:")
    for bar in d["waterfall"]:
        mark = " <- origin" if bar["origin"] else ""
        flag = f" check={bar['check']}" if bar["check"] else ""
        err = f" {bar['error_class'] or ''}:{bar['error_code'] or ''}" if bar["status"] == "error" else ""
        lines.append(
            f"  {'  ' * bar['depth']}{bar['step']} [{bar['service']}] {bar['status']}"
            f" +{bar['offset_ms']:.1f}ms {bar['duration_ms']:.1f}ms{flag}{err}{mark}"
        )
    return "\n".join(lines) + "\n"


def group(origins: Iterable[SpanRecord | Mapping[str, Any]]) -> list[dict[str, Any]]:
    """Origin spans folded by fingerprint, most frequent first."""
    groups: dict[str, dict[str, Any]] = {}
    for raw in origins:
        s = raw if isinstance(raw, SpanRecord) else SpanRecord.from_dict(raw)
        if s is None:
            continue
        step = s.origin_step or s.step
        fp = s.fingerprint or fingerprint(step, s.error_class, s.check, s.error_code)
        g = groups.get(fp)
        if g is None:
            groups[fp] = g = {
                "fingerprint": fp,
                "origin_step": step,
                "origin_label": label_of(step),
                "check": s.check,
                "check_label": CHECKS.get(s.check, s.check) if s.check else None,
                "error_class": s.error_class,
                "error_code": s.error_code,
                "count": 0,
                "first_seen": s.started_at,
                "last_seen": s.started_at,
                "example_trace_id": s.trace_id,
            }
        g["count"] += 1
        g["first_seen"] = min(g["first_seen"], s.started_at)
        if s.started_at >= g["last_seen"]:
            g["last_seen"], g["example_trace_id"] = s.started_at, s.trace_id
    out = sorted(groups.values(), key=lambda g: (-g["count"], -g["last_seen"]))
    for g in out:
        g["first_seen"], g["last_seen"] = _iso(g["first_seen"]), _iso(g["last_seen"])
    return out
