"""Service-level burn on the pod itself (issue 15): the on-prem server has no Prometheus, so the burn of
the model and speech lanes' objectives is computed from what the pod already keeps, the MEDLOG table.

Every lane call writes a ``requested`` row; a call that was answered also writes ``validated`` (with
``schema_valid`` and ``latency_ms``); a call that failed (unreachable, timeout, error) stops at
``requested``. Rows of a lane that is not configured (``model_id`` ``none``) never reached a service
and are left out. Per objective and window:

- availability: bad = a requested call with no valid answer (none, or ``schema_valid`` not true);
- question order (``ranker-fallback``): counted on sessions, not on ranker calls, because the booth does
  not call a ranker that is off or a model that is known to be down: it asks in the signed fallback order
  straight away, and a count of calls then said "Yeterli çağrı yok" while every patient got the fallback.
  A session that was asked questions in the window counts once; it is bad when its picks there were all
  the fallback order (``chosen_by`` ``static``) and none came from the ranker, its plan, the hidden
  differential or the decision model (red-flag, place and localisation questions have a fixed order and
  are left out). Read from the ``question_presented`` events: counts only;
- latency: of the answered calls, bad = slower than the threshold (the ranker's 800 ms deadline).

``burn = (bad / total) / (1 - objective)``; a window fails at the multi-window policy's page rates
(docs/slo, scripts/ci/gen_slo_rules.py): 14.4 over 1 h, 6 over 6 h, and only with at least
``min_calls`` calls in it (fewer: ``no_data``). The objectives are those of docs/slo/inference.yaml.

Read by ``onvizit-admin slo`` (``onvizitctl slo``) and the admin panel's "Bağlantılar" page. Counts and
names only: no session, text or model name leaves this module.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

SCHEMA = "onvizit.slo/1"
MIN_CALLS = 10
#: The pseudo-lane of the question order: sessions, from the events (see the module notes).
QUESTION_ORDER = "question_order"
#: The picks that are not the fallback order; ``static`` is the fallback.
GUIDED_PICKS = ("ranker", "ranker_plan", "ddx", "decision_model")


@dataclass(frozen=True)
class Objective:
    name: str
    lanes: tuple[str, ...]
    kind: str  # availability | latency
    objective: float  # percent good
    threshold_ms: int | None = None


OBJECTIVES = (
    Objective("ranker-fallback", (QUESTION_ORDER,), "availability", 97.0),
    Objective("ranker-latency", ("ranker",), "latency", 99.0, 800),
    Objective("model-availability", ("planner", "extraction", "summary", "triage"), "availability", 99.0),
    Objective("stt-availability", ("stt",), "availability", 98.0),
)
#: (window, seconds, burn rate that pages)
WINDOWS = (("1h", 3600, 14.4), ("6h", 21600, 6.0))

_COUNTS = text(
    """
    SELECT r.lane AS lane,
           count(*) FILTER (WHERE r.created_at >= now() - make_interval(secs => :short)) AS calls_short,
           count(*) FILTER (WHERE r.created_at >= now() - make_interval(secs => :short)
                            AND v.schema_valid IS NOT TRUE) AS failed_short,
           count(v.run_id) FILTER (WHERE r.created_at >= now() - make_interval(secs => :short))
               AS answered_short,
           count(*) FILTER (WHERE r.created_at >= now() - make_interval(secs => :short)
                            AND v.latency_ms > :slow_ms) AS slow_short,
           count(*) AS calls_long,
           count(*) FILTER (WHERE v.schema_valid IS NOT TRUE) AS failed_long,
           count(v.run_id) AS answered_long,
           count(*) FILTER (WHERE v.latency_ms > :slow_ms) AS slow_long
    FROM medlog r
    LEFT JOIN medlog v ON v.run_id = r.run_id AND v.stage = 'validated'
    WHERE r.stage = 'requested' AND r.model_id <> 'none'
      AND r.created_at >= now() - make_interval(secs => :long)
    GROUP BY r.lane
    """
)


_SESSIONS = text(
    """
    SELECT count(*) FILTER (WHERE in_short) AS calls_short,
           count(*) FILTER (WHERE in_short AND static_short AND NOT guided_short) AS failed_short,
           count(*) AS calls_long,
           count(*) FILTER (WHERE static_long AND NOT guided_long) AS failed_long
    FROM (
        SELECT session_id,
               bool_or(at >= now() - make_interval(secs => :short)) AS in_short,
               bool_or(pick = 'static' AND at >= now() - make_interval(secs => :short)) AS static_short,
               bool_or(pick <> 'static' AND at >= now() - make_interval(secs => :short)) AS guided_short,
               bool_or(pick = 'static') AS static_long,
               bool_or(pick <> 'static') AS guided_long
        FROM (
            SELECT session_id, at, payload->>'chosen_by' AS pick
            FROM events
            WHERE type = 'question_presented' AND at >= now() - make_interval(secs => :long)
        ) p
        WHERE pick = 'static' OR pick = ANY(:guided)
        GROUP BY session_id
    ) s
    """
)


async def counts(db: AsyncSession, slow_ms: int = 800) -> dict[str, dict[str, int]]:
    """Per lane: calls, failed, answered and slow calls over the short (1 h) and long (6 h) window; and
    :data:`QUESTION_ORDER`: sessions asked questions and those asked in the fallback order only."""
    params = {"short": float(WINDOWS[0][1]), "long": float(WINDOWS[1][1]), "slow_ms": slow_ms}
    rows = (await db.execute(_COUNTS, params)).mappings().all()
    out = {str(r["lane"]): {k: int(v) for k, v in r.items() if k != "lane"} for r in rows}
    order = (await db.execute(_SESSIONS, {**params, "guided": list(GUIDED_PICKS)})).mappings().one()
    out[QUESTION_ORDER] = {k: int(v or 0) for k, v in order.items()}
    return out


def evaluate(per_lane: dict[str, dict[str, int]], min_calls: int = MIN_CALLS) -> dict[str, Any]:
    """The report: every objective with its two windows (calls, bad, burn, the paging rate, status) and
    an overall ``status``: ``fail`` when any window burns at its paging rate, else ``pass`` (``no_data``
    when no window had enough calls)."""
    slos = []
    for o in OBJECTIVES:
        windows = []
        for (window, _, page), suffix in zip(WINDOWS, ("short", "long"), strict=True):
            total = bad = 0
            for lane in o.lanes:
                c = per_lane.get(lane, {})
                if o.kind == "availability":
                    total += c.get(f"calls_{suffix}", 0)
                    bad += c.get(f"failed_{suffix}", 0)
                else:
                    total += c.get(f"answered_{suffix}", 0)
                    bad += c.get(f"slow_{suffix}", 0)
            budget = 1 - o.objective / 100
            burn = round((bad / total) / budget, 2) if total else None
            if total < min_calls:
                status = "no_data"
            else:
                status = "burning" if burn is not None and burn >= page else "ok"
            windows.append(
                {
                    "window": window,
                    "calls": total,
                    "bad": bad,
                    "burn": burn,
                    "page_at": page,
                    "status": status,
                }
            )
        states = {w["status"] for w in windows}
        status = "fail" if "burning" in states else ("pass" if "ok" in states else "no_data")
        slos.append(
            {
                "name": o.name,
                "kind": o.kind,
                "objective": o.objective,
                "threshold_ms": o.threshold_ms,
                "status": status,
                "windows": windows,
            }
        )
    statuses = {s["status"] for s in slos}
    overall = "fail" if "fail" in statuses else ("pass" if "pass" in statuses else "no_data")
    return {"schema": SCHEMA, "status": overall, "min_calls": min_calls, "slos": slos}


async def report(db: AsyncSession, min_calls: int = MIN_CALLS) -> dict[str, Any]:
    return evaluate(await counts(db), min_calls)


def table(doc: dict[str, Any]) -> str:
    """The report as lines for a terminal (``onvizitctl slo``)."""
    lines = []
    for s in doc["slos"]:
        cells = []
        for w in s["windows"]:
            burn = "-" if w["burn"] is None else f"{w['burn']:g}"
            cells.append(
                f"{w['window']} {w['bad']}/{w['calls']} burn {burn} (page ≥ {w['page_at']:g}) {w['status']}"
            )
        lines.append(f"{s['status'].upper():<8} {s['name']:<20} " + "; ".join(cells))
    lines.append(f"slo: {doc['status'].upper()} (windows with fewer than {doc['min_calls']} calls: no_data)")
    return "\n".join(lines) + "\n"
