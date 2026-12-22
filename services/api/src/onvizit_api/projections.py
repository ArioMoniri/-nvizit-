"""session_projection: worklist and ops counters, derived from (and rebuildable from) the event store."""

from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api.engine_adapter import EngineFacade, department_code, get, to_plain, triage_of
from onvizit_api.eventstore import StoredEvent, load
from onvizit_api.models import Event, SessionProjection

#: ``finish_early_requested`` reason when the decision model settled the optional questions.
DECISION_STOP = "decision_model"
#: ``finish_early_requested`` reason when the hidden DDx is settled (pack revision 11, adaptive stop).
DDX_STOP = "ddx"
#: Early stops the booth made itself: never the patient's fatigue.
SYSTEM_STOPS = frozenset({DECISION_STOP, DDX_STOP})

SCREEN_ORDER = (
    "consent",
    "department",
    "narrative",
    "confirm",
    "question",
    "red_core",
    "red",
    "summary",
    "readback",
    "research",
    "done",
)


def screen_rank(screen: str | None) -> int:
    return SCREEN_ORDER.index(screen) if screen in SCREEN_ORDER else -1


def progress_of(state: Any) -> tuple[int, int, float]:
    p = to_plain(get(state, "progress")) or {}
    answered = int(p.get("answered") or 0)
    total = int(p.get("estimated_total") or 0)
    fraction = p.get("fraction")
    if fraction is None:
        fraction = answered / total if total else 0.0
    return answered, total, max(0.0, min(1.0, float(fraction)))


def staff_triage_of(state: Any) -> dict[str, Any]:
    """The level staff surfaces read: in flow 2 (the pod, where a RED rule only latches the row and the
    patient's ``triage`` carries no level) the engine's ``staff_triage`` (RED once a rule of
    ``red_marks`` held, YELLOW for an unanswered red flag); in flow 1 the session's own ``triage``.
    Site test 2026-12-22, finding 1: the projection read GREEN for a session whose row was red."""
    staff = to_plain(get(state, "staff_triage"))
    if isinstance(staff, dict) and staff.get("level"):
        return {
            "level": staff["level"],
            "rules_fired": list(staff.get("rules_fired") or []),
            "yellow_review": staff.get("yellow_review") or [],
        }
    return triage_of(state)


def build_row(
    session_id: uuid.UUID,
    events: list[StoredEvent],
    state: Any,
    previous: SessionProjection | None,
    resume_days: int,
) -> dict[str, Any]:
    first = events[0]
    last = events[-1]
    answered, total, fraction = progress_of(state)
    screen = str(get(state, "screen") or "consent")
    signed = next((e for e in events if e.type == "signed"), None)
    closed = next((e for e in events if e.type == "session_closed"), None)
    triage = staff_triage_of(state)
    furthest = screen
    if previous is not None and screen_rank(previous.furthest_screen) > screen_rank(screen):
        furthest = previous.furthest_screen
    return {
        "session_id": session_id,
        "status": "closed" if closed else ("completed" if signed else "active"),
        "screen": screen,
        "department": department_code(state),
        "booked_department": first.payload.get("booked_department"),
        "language": first.payload.get("language") or "tr",
        "mode": get(state, "mode"),
        # Latched like the row's red column: a later correction never takes RED back.
        "triage_level": "RED" if previous is not None and previous.red else triage["level"],
        "red": bool(get(state, "red"))
        or triage["level"] == "RED"
        or bool(to_plain(get(state, "red_marks")))
        or bool(previous and previous.red),
        "answered": answered,
        "estimated_total": total,
        "progress_fraction": max(fraction, previous.progress_fraction if previous else 0.0),
        # The patient's own early stop; the decision model settling the optional questions is not one.
        "finish_early": any(
            e.type == "finish_early_requested" and e.payload.get("reason") not in SYSTEM_STOPS for e in events
        ),
        "furthest_screen": furthest,
        "identity_ref": uuid.UUID(first.payload["identity_ref"])
        if first.payload.get("identity_ref")
        else None,
        "started_at": first.at,
        "last_event_at": last.at,
        "completed_at": signed.at if signed else None,
        "signed_at": signed.at if signed else None,
        "closed_at": closed.at if closed else None,
        "resume_until": first.at + timedelta(days=resume_days),
        "last_seq": last.seq,
    }


async def get_projection(db: AsyncSession, session_id: uuid.UUID) -> SessionProjection | None:
    return (
        await db.execute(select(SessionProjection).where(SessionProjection.session_id == session_id))
    ).scalar_one_or_none()


async def session_language(db: AsyncSession, session_id: uuid.UUID) -> str:
    """The session's patient language; Turkish when unknown."""
    found = await db.execute(
        select(SessionProjection.language).where(SessionProjection.session_id == session_id)
    )
    return found.scalar_one_or_none() or "tr"


async def upsert(db: AsyncSession, row: dict[str, Any]) -> None:
    stmt = insert(SessionProjection).values(**row)
    stmt = stmt.on_conflict_do_update(
        index_elements=[SessionProjection.session_id],
        set_={k: stmt.excluded[k] for k in row if k != "session_id"},
    )
    await db.execute(stmt)


async def project(
    db: AsyncSession, session_id: uuid.UUID, events: list[StoredEvent], state: Any, resume_days: int
) -> SessionProjection:
    previous = await get_projection(db, session_id)
    await upsert(db, build_row(session_id, events, state, previous, resume_days))
    await db.flush()
    projection = await get_projection(db, session_id)
    assert projection is not None
    await db.refresh(projection)
    return projection


async def rebuild_session(
    db: AsyncSession, engine: EngineFacade, session_id: uuid.UUID, resume_days: int
) -> None:
    """Recompute one projection row from scratch by replaying every prefix of the event log."""
    events = await load(db, session_id)
    await db.execute(delete(SessionProjection).where(SessionProjection.session_id == session_id))
    previous: SessionProjection | None = None
    row: dict[str, Any] = {}
    for n in range(1, len(events) + 1):
        prefix = events[:n]
        state = engine.replay([e.as_engine_dict() for e in prefix])
        row = build_row(session_id, prefix, state, previous, resume_days)
        previous = SessionProjection(**row)
    if row:
        await upsert(db, row)


async def rebuild_all(db: AsyncSession, engine: EngineFacade, resume_days: int) -> int:
    ids = (await db.execute(select(Event.session_id).distinct())).scalars().all()
    for sid in ids:
        await rebuild_session(db, engine, sid, resume_days)
    return len(ids)
