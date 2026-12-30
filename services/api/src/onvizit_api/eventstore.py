"""Append-only, per-session hash-chained event store."""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api.canonical import GENESIS_HASH, chain_hash, iso, utcnow
from onvizit_api.chain import ChainReport, lock_chain
from onvizit_api.metrics import EVENTS_APPENDED
from onvizit_api.models import Event

ENGINE_EVENT_TYPES = frozenset(
    {
        "session_started",
        "consent_given",
        "department_set",
        "mode_set",
        # RB-47: who answers in a paediatric visit (wording only; replayed by the engine).
        "answerer_set",
        "narrative_submitted",
        "narrative_finished",
        "narrative_reopened",
        "facts_extracted",
        "fact_decided",
        "question_presented",
        "answer_recorded",
        "item_covered",
        "answers_retracted",
        "plan_merged",
        "finish_early_requested",
        "told_check_requested",
        "summary_edited",
        "summary_approved",
        "readback_recorded",
        "signed",
        "research_consented",
        "session_closed",
        "ai_wait_started",
        "ai_wait_ended",
        "red_core_started",
        "red_core_ended",
        "identity_verified",
        "story_decided",
        # C-FLOW v1.0.1: the proxy handover of the patient-only questions (onvizit_protocols.handover).
        "handover_accepted",
        "handover_declined",
        "handover_returned",
        # C-FLOW v1.0.1 (onvizit_protocols.harm_words): words a signed table reads as the patient thinking
        # of harming themselves or someone else; RED on replay from this event alone.
        "harm_words_told",
    }
)
# Appended by the API for staff/operational facts; never replayed through the protocol engine.
# ``story_red_flag_alerted`` (pack revision 13): the staff pre-alert for a red flag the story told that the
# patient has not confirmed yet; staff only, triage unchanged.
# ``previsit_written`` / ``previsit_write_failed`` (flow 2): the pre-visit row was written from this log
# (revision and digests only) or a write failed and waits for its retry (a closed code only).
# RB-47: ``appointment_bound`` (the age of the confirmed appointment, for the child-mode age band) and
# ``parent_check_confirmed`` (a parent confirmed the child's red-flag, medicine and allergy answers).
# ``staff_called``: written by earlier kits' "Görevli çağır" (removed, owner decision: the hospital has no
# staff-call feature). Nothing writes it now; it stays listed so those sessions' logs still replay.
API_ONLY_EVENTS = frozenset(
    {
        "red_acknowledged",
        "staff_called",
        "story_red_flag_alerted",
        "previsit_written",
        "previsit_write_failed",
        "appointment_bound",
        "parent_check_confirmed",
        # RB-41: a model-phrased follow-up on screen and its reply; the engine never reads them.
        "followup_asked",
        "followup_answered",
        # Owner decisions 98 and 99: the booth's reply to a side question or an off-topic remark (signed
        # line or the pod's checked variation of it); no answer, the engine never reads it.
        "side_reply_given",
        # Owner decision 105: the one check when a denial contradicts the patient's own earlier yes, and
        # its reply (a "yes" there is recorded as a ``summary_edited`` correction).
        "premise_check_asked",
        "premise_check_answered",
        # Owner decision 106: the reply to the closing question (vault reference, or skipped).
        "closing_question_answered",
        # One pre-visit per appointment (on-site request 2026-12-23): a session resumed after a booth reset
        # whose consent texts changed since asks the consent again (the screen is ``consent`` until then),
        # and the renewed consent. The engine never reads them: the interview goes on where it stopped.
        "consent_renewal_required",
        "consent_renewed",
        # Owner decision 207 (T2-VERIFY note 3): a late story reading that came once the patient could no
        # longer be asked: the items it found, for the staff lines of the row (never an answer).
        "late_story_alert",
    }
)
EVENT_TYPES = ENGINE_EVENT_TYPES | API_ONLY_EVENTS


class DuplicateAnswer(Exception):
    """An ``answer_recorded`` with the same (session, item, client_ts) already exists."""


@dataclass(frozen=True)
class StoredEvent:
    session_id: uuid.UUID
    seq: int
    type: str
    payload: dict[str, Any]
    at: datetime
    prev_hash: str
    hash: str

    def as_engine_dict(self) -> dict[str, Any]:
        return {**self.payload, "type": self.type, "seq": self.seq, "at": iso(self.at)}


def event_body(
    session_id: uuid.UUID, seq: int, type_: str, payload: dict[str, Any], at: datetime
) -> dict[str, Any]:
    return {"session_id": str(session_id), "seq": seq, "type": type_, "payload": payload, "at": iso(at)}


def _row(e: Event) -> StoredEvent:
    return StoredEvent(e.session_id, e.seq, e.type, e.payload, e.at, e.prev_hash, e.hash)


async def append(
    db: AsyncSession, session_id: uuid.UUID, type_: str, payload: dict[str, Any], at: datetime | None = None
) -> StoredEvent:
    if type_ not in EVENT_TYPES:
        raise ValueError(f"unknown event type {type_}")
    await lock_chain(db, f"events:{session_id}")
    last = (
        await db.execute(
            select(Event).where(Event.session_id == session_id).order_by(Event.seq.desc()).limit(1)
        )
    ).scalar_one_or_none()
    seq = 1 if last is None else last.seq + 1
    prev = GENESIS_HASH if last is None else last.hash
    when = at or utcnow()
    digest = chain_hash(prev, event_body(session_id, seq, type_, payload, when))
    row = Event(
        session_id=session_id, seq=seq, type=type_, payload=payload, at=when, prev_hash=prev, hash=digest
    )
    try:
        async with db.begin_nested():
            db.add(row)
            await db.flush()
    except IntegrityError as exc:
        if "uq_events_answer_idempotency" in str(exc.orig):
            raise DuplicateAnswer from exc
        raise
    EVENTS_APPENDED.labels(type=type_).inc()
    return _row(row)


async def lock(db: AsyncSession, session_id: uuid.UUID) -> int:
    """Take the session's log for this transaction (the lock :func:`append` takes) and return the
    number of its last event, 0 for none. For a writer that locks something else as well: the log
    first, so every writer takes its locks in the same order."""
    await lock_chain(db, f"events:{session_id}")
    last = await db.execute(select(func.max(Event.seq)).where(Event.session_id == session_id))
    return int(last.scalar_one() or 0)


async def load(db: AsyncSession, session_id: uuid.UUID) -> list[StoredEvent]:
    rows = (
        await db.execute(select(Event).where(Event.session_id == session_id).order_by(Event.seq))
    ).scalars()
    return [_row(r) for r in rows]


def verify_events(events: list[StoredEvent]) -> ChainReport:
    prev = GENESIS_HASH
    for i, e in enumerate(events, start=1):
        expected = chain_hash(prev, event_body(e.session_id, e.seq, e.type, e.payload, e.at))
        if e.seq != i or e.prev_hash != prev or e.hash != expected:
            return ChainReport(False, i - 1, f"{e.session_id}:{e.seq}")
        prev = e.hash
    return ChainReport(True, len(events))
