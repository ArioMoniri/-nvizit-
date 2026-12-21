"""Participation and drop-off in the admin panel ("Katılım ve bırakma", RB-65, contract section 16.2).

``platform_operator`` only. Everything here is counted from tables that hold no identity and no link to the
visit, and nothing new is recorded for it:

- the pre-visit from the conversation traces (section 16): how many reached their end, how many stopped
  (left, or went quiet and timed out), the churn rate, the question on screen and the minute at which
  patients stopped with how many questions had been put and answered until then, and how long a whole
  pre-visit took. A trace still linked to a live session that has not reached its end is counted apart as
  in progress, never as a drop-off;
- the research read-aloud from ``research_reading`` (one row per research record, the research id alone):
  participants, takes and minutes gathered, words read, words per minute, the churn rate and the story word
  at which a reading stopped.

Filters: ``from``, ``to`` (ISO days, both inclusive) and ``department`` (the pack code). The data is kept as
long as its source: ``traces.retention_days`` and ``research.retention_days``.
"""

from __future__ import annotations

import datetime as dt
import statistics
from collections import Counter
from typing import Any

from fastapi import APIRouter, Request, Response
from onvizit_obs import SafeError
from sqlalchemy import func, select, text

from onvizit_api.deps import admin_principal, tx
from onvizit_api.models import ConversationTrace, ResearchReading, ResearchRecord

router = APIRouter(prefix="/admin/v1/telemetry", tags=["admin"])

READERS = ("platform_operator",)
#: Minute buckets of a stop and of a whole pre-visit: [low, high) minutes; the last is open.
MINUTE_BUCKETS = ((0, 1), (1, 2), (2, 5), (5, 10), (10, 15), (15, None))
#: Story-word buckets of a stopped reading: 10 words each up to 100, then open.
WORD_STEP, WORD_TOP = 10, 100
DROP_TOP = 15
RECENT_TRACES = 20
#: The screens of a pre-visit whose questions are done (``previsit_flow.STORY_SCREENS``).
END_SCREENS = ("story", "research", "done")
DEFAULT_DAYS = 30


def _bad() -> SafeError:
    return SafeError("invalid_filter", "Geçersiz süzgeç.", status_code=422)


def _range(q: Any) -> tuple[dt.date, dt.date, str | None]:
    try:
        to = dt.date.fromisoformat(str(q["to"])) if q.get("to") else dt.date.today()
        start = (
            dt.date.fromisoformat(str(q["from"]))
            if q.get("from")
            else to - dt.timedelta(days=DEFAULT_DAYS - 1)
        )
    except ValueError:
        raise _bad() from None
    if start > to or (to - start).days > 3660:
        raise _bad()
    department = str(q["department"])[:64] if q.get("department") else None
    return start, to, department


def _minute_bucket(minutes: float) -> str:
    for low, high in MINUTE_BUCKETS:
        if high is None or minutes < high:
            return f"{low}-{high}" if high is not None else f"{low}+"
    return "?"  # pragma: no cover


def _minute_histogram(values: list[float]) -> list[dict[str, Any]]:
    counts = Counter(_minute_bucket(v) for v in values)
    keys = [f"{lo}-{hi}" if hi is not None else f"{lo}+" for lo, hi in MINUTE_BUCKETS]
    return [{"bucket": k, "n": counts.get(k, 0)} for k in keys]


def _quantile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    if len(values) == 1:
        return round(values[0], 1)
    return round(statistics.quantiles(values, n=100, method="inclusive")[int(q * 100) - 1], 1)


def _rate(part: int, whole: int) -> float | None:
    return round(part / whole, 4) if whole else None


def _mean(values: list[float]) -> float | None:
    return round(statistics.fmean(values), 1) if values else None


async def _departments(db: Any) -> list[str]:
    found = set(
        (
            await db.execute(
                select(ConversationTrace.department)
                .where(ConversationTrace.department.is_not(None))
                .distinct()
            )
        ).scalars()
    )
    found |= set(
        (
            await db.execute(
                select(ResearchReading.department).where(ResearchReading.department.is_not(None)).distinct()
            )
        ).scalars()
    )
    return sorted(found)


# ------------------------------------------------------------------ pre-visit


_TRACES = text(
    """
SELECT t.id, t.started_on, t.department, t.closed, t.end_reason, t.group_hash IS NOT NULL AS linked,
       coalesce(bool_or(e.kind = 'screen' AND e.data->>'screen' = ANY(:ends)), false) AS reached,
       min(e.t_ms) FILTER (WHERE e.kind = 'screen' AND e.data->>'screen' = ANY(:ends)) AS end_ms,
       coalesce(max(e.t_ms), 0) AS last_ms,
       count(*) FILTER (WHERE e.kind = 'question') AS asked,
       count(DISTINCT e.item_id) FILTER (WHERE e.kind = 'answer' AND e.item_id IS NOT NULL) AS answered,
       (array_agg(e.item_id ORDER BY e.seq DESC) FILTER (WHERE e.kind = 'question'))[1] AS last_item,
       (array_agg(e.data->>'screen' ORDER BY e.seq DESC) FILTER (WHERE e.kind = 'screen'))[1] AS last_screen
  FROM conversation_trace t
  LEFT JOIN conversation_trace_event e ON e.trace_id = t.id
 WHERE t.started_on BETWEEN :start AND :to
   AND (CAST(:department AS text) IS NULL OR t.department = :department)
 GROUP BY t.id
"""
)


def _outcome(row: Any) -> str:
    if row.reached:
        return "completed"
    if row.closed:
        return "left"
    return "in_progress" if row.linked else "timed_out"


@router.get("/previsit")
async def previsit_telemetry(request: Request, response: Response) -> dict[str, Any]:
    """Pre-visit completion and drop-off over the filtered traces."""
    await admin_principal(request, *READERS)
    start, to, department = _range(request.query_params)
    async with tx(request) as db:
        rows = (
            await db.execute(
                _TRACES, {"start": start, "to": to, "department": department, "ends": list(END_SCREENS)}
            )
        ).all()
        departments = await _departments(db)
    outcomes = Counter(_outcome(r) for r in rows)
    stopped = [r for r in rows if _outcome(r) in ("left", "timed_out")]
    whole = [r for r in rows if _outcome(r) == "completed"]
    finished = outcomes["completed"] + len(stopped)
    by_item: dict[str, list[Any]] = {}
    for r in stopped:
        by_item.setdefault(r.last_item or "", []).append(r)
    drop = sorted(
        (
            {
                "item_id": item or None,
                "n": len(found),
                "minute_p50": _quantile([x.last_ms / 60000 for x in found], 0.5),
                "asked_mean": _mean([float(x.asked) for x in found]),
                "answered_mean": _mean([float(x.answered) for x in found]),
                "screens": dict(Counter(x.last_screen or "none" for x in found)),
            }
            for item, found in by_item.items()
        ),
        key=lambda d: (-d["n"], d["item_id"] or ""),
    )[:DROP_TOP]
    done_min = [r.end_ms / 60000 for r in whole if r.end_ms is not None]
    days: dict[str, Counter[str]] = {}
    for r in rows:
        days.setdefault(r.started_on.isoformat(), Counter())[_outcome(r)] += 1
    recent = sorted(stopped, key=lambda r: (r.started_on, str(r.id)), reverse=True)[:RECENT_TRACES]
    response.headers["Cache-Control"] = "no-store"
    return {
        "from": start.isoformat(),
        "to": to.isoformat(),
        "department": department,
        "departments": departments,
        "sessions": len(rows),
        "completed": outcomes["completed"],
        "left": outcomes["left"],
        "timed_out": outcomes["timed_out"],
        "in_progress": outcomes["in_progress"],
        "churn_rate": _rate(len(stopped), finished),
        "stopped": {
            "minute_histogram": _minute_histogram([r.last_ms / 60000 for r in stopped]),
            "minute_p50": _quantile([r.last_ms / 60000 for r in stopped], 0.5),
            "asked_mean": _mean([float(r.asked) for r in stopped]),
            "answered_mean": _mean([float(r.answered) for r in stopped]),
            "by_item": drop,
            "recent": [
                {
                    "trace_id": str(r.id),
                    "day": r.started_on.isoformat(),
                    "department": r.department,
                    "item_id": r.last_item,
                    "minute": round(r.last_ms / 60000, 1),
                    "asked": r.asked,
                    "answered": r.answered,
                    "outcome": _outcome(r),
                }
                for r in recent
            ],
        },
        "completion": {
            "minute_histogram": _minute_histogram(done_min),
            "minute_p50": _quantile(done_min, 0.5),
            "minute_p90": _quantile(done_min, 0.9),
            "asked_mean": _mean([float(r.asked) for r in whole]),
            "answered_mean": _mean([float(r.answered) for r in whole]),
        },
        "days": [
            {"day": d, **{k: c.get(k, 0) for k in ("completed", "left", "timed_out", "in_progress")}}
            for d, c in sorted(days.items())
        ],
    }


# ------------------------------------------------------------------ research read-aloud


def _word_bucket(word: int) -> str:
    if word >= WORD_TOP:
        return f"{WORD_TOP}+"
    low = word // WORD_STEP * WORD_STEP
    return f"{low}-{low + WORD_STEP - 1}"


@router.get("/research")
async def research_telemetry(request: Request, response: Response) -> dict[str, Any]:
    """The research read-aloud over the filtered readings: what was gathered and where readings stopped."""
    await admin_principal(request, *READERS)
    start, to, department = _range(request.query_params)
    where = [ResearchReading.read_on >= start, ResearchReading.read_on <= to]
    if department:
        where.append(ResearchReading.department == department)
    async with tx(request) as db:
        rows = list((await db.execute(select(ResearchReading).where(*where))).scalars())
        joined = None
        if department is None:
            joined = (
                await db.execute(
                    select(func.count()).where(
                        ResearchRecord.created_at >= start, ResearchRecord.created_at <= to
                    )
                )
            ).scalar_one()
        departments = await _departments(db)
    stopped = [r for r in rows if r.completion != "complete"]
    minutes = sum(r.duration_ms for r in rows) / 60000
    words = sum(r.words_read for r in rows)
    wpm = [r.words_read / (r.duration_ms / 60000) for r in rows if r.duration_ms > 0 and r.words_read > 0]
    counts = Counter(_word_bucket(int(r.stopped_at_word or 0)) for r in stopped)
    buckets = [f"{lo}-{lo + WORD_STEP - 1}" for lo in range(0, WORD_TOP, WORD_STEP)] + [f"{WORD_TOP}+"]
    share = Counter(
        min(9, int(10 * (r.stopped_at_word or 0) / r.words_total)) for r in stopped if r.words_total
    )
    days: dict[str, list[ResearchReading]] = {}
    for r in rows:
        days.setdefault(r.read_on.isoformat(), []).append(r)
    response.headers["Cache-Control"] = "no-store"
    return {
        "from": start.isoformat(),
        "to": to.isoformat(),
        "department": department,
        "departments": departments,
        # Records that joined the research in the range (with or without a reading); not by department.
        "joined": joined,
        "participants": len(rows),
        "complete": len(rows) - len(stopped),
        "stopped": len(stopped),
        "churn_rate": _rate(len(stopped), len(rows)),
        "recordings": sum(r.sentences_read for r in rows),
        "minutes": round(minutes, 1),
        "words_read": words,
        "words_total": sum(r.words_total for r in rows),
        "words_per_minute": round(words / minutes, 1) if minutes > 0 else None,
        "words_per_minute_p50": _quantile(wpm, 0.5),
        "duration_p50_s": _quantile([r.duration_ms / 1000 for r in rows if r.duration_ms], 0.5),
        "stop_words": [{"bucket": b, "n": counts.get(b, 0)} for b in buckets],
        "stop_share": [{"bucket": f"{10 * k}-{10 * k + 10}%", "n": share.get(k, 0)} for k in range(10)],
        "stop_word_p50": _quantile([float(r.stopped_at_word or 0) for r in stopped], 0.5),
        "days": [
            {
                "day": d,
                "participants": len(found),
                "complete": sum(1 for r in found if r.completion == "complete"),
                "minutes": round(sum(r.duration_ms for r in found) / 60000, 1),
                "words_read": sum(r.words_read for r in found),
            }
            for d, found in sorted(days.items())
        ],
    }
