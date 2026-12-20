"""RB-40: the stored per-lane model evaluation runs (``onvizitctl eval``) and the admin panel's view.

:func:`clean` keeps only the closed shape of an ``onvizit.lane_eval/1`` document: lane names, metric names
(identifiers), numbers, pass/fail and telemetry counts. Free text of any kind is refused, so no dataset
text, model output or model name can be stored.
"""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api.models import EvalRun

LANES = ("extraction", "interpret", "side_reply", "followup")
SCHEMA = "onvizit.lane_eval/1"
_METRIC = re.compile(r"^[a-z][a-z0-9_]{0,47}$")
_HOST = re.compile(r"^[A-Za-z0-9.\-:\[\]]{1,253}$")
_COUNTS = ("cases", "errors", "duration_ms", "latency_p50_ms", "latency_p95_ms")


def _number(v: Any) -> float | None:
    if v is None:
        return None
    if isinstance(v, bool) or not isinstance(v, int | float):
        raise ValueError("a metric value is a number")
    return float(v)


def clean(doc: Any) -> list[dict[str, Any]]:
    """The runs of ``doc`` in the stored shape; ValueError on anything else."""
    if not isinstance(doc, dict) or doc.get("schema") != SCHEMA or not isinstance(doc.get("runs"), list):
        raise ValueError(f"expected a {SCHEMA} document")
    runs = []
    for r in doc["runs"]:
        if not isinstance(r, dict) or r.get("lane") not in LANES or not isinstance(r.get("passed"), bool):
            raise ValueError("a run names a known lane and passed")
        metrics = []
        for m in r.get("metrics") or []:
            if (
                not isinstance(m, dict)
                or not _METRIC.match(str(m.get("metric")))
                or m.get("op") not in ("min", "max")
            ):
                raise ValueError("a metric is a name, min or max, a bound and passed")
            metrics.append(
                {
                    "metric": m["metric"],
                    "value": _number(m.get("value")),
                    "op": m["op"],
                    "bound": _number(m.get("bound")),
                    "passed": bool(m.get("passed")),
                }
            )
        t = r.get("telemetry") if isinstance(r.get("telemetry"), dict) else {}
        telemetry: dict[str, Any] = {k: _number(t.get(k)) for k in _COUNTS if t.get(k) is not None}
        if isinstance(t.get("endpoint_host"), str) and _HOST.match(t["endpoint_host"]):
            telemetry["endpoint_host"] = t["endpoint_host"]
        runs.append({"lane": r["lane"], "passed": r["passed"], "metrics": metrics, "telemetry": telemetry})
    return runs


async def record(db: AsyncSession, doc: Any) -> int:
    runs = clean(doc)
    db.add_all(EvalRun(**r) for r in runs)
    return len(runs)


async def latest(db: AsyncSession) -> list[dict[str, Any]]:
    """The newest run of each lane, in lane order; a lane never run is absent."""
    out = []
    for lane in LANES:
        row = (
            await db.execute(
                select(EvalRun).where(EvalRun.lane == lane).order_by(EvalRun.ran_at.desc()).limit(1)
            )
        ).scalar_one_or_none()
        if row is not None:
            out.append(
                {
                    "lane": row.lane,
                    "passed": row.passed,
                    "metrics": row.metrics,
                    "telemetry": row.telemetry,
                    "ran_at": row.ran_at.isoformat(),
                }
            )
    return out
