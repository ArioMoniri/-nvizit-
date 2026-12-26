"""Test-data purge (on-site request 2026-12-23): the rows an acceptance round leaves behind, deleted.

``onvizitctl test-data purge [--before DATE] [--label PREFIX] [--dry-run]`` and ``onvizitctl
acceptance-patient remove`` (that patient's rows) run :func:`purge`. It deletes the ``is_test`` pre-visit
rows (``previsit_record``), their revisions and context questions, and the sessions tied to them: their
events, projection, cookies, consent ledger, vault texts, read-back texts, pending model judgements and
raw intake recordings. So a re-run of the same test appointment starts fresh.

What it never does:

- touch a real row. Every session it would delete must be an acceptance test session (its start event
  says ``test``) bound to an ``is_test`` row and to no other; one that is not stops the whole purge with
  :class:`PurgeRefused` before anything is changed.
- break the chains. Before an event or a revision is deleted its hash skeleton (ids, sequence, hash, time)
  is copied to ``purged_event`` / ``purged_revision`` (migration 0035), so a daily checkpoint written
  before the purge still verifies. The audit log and the MEDLOG chain (one linear chain each, holding ids
  and references only) are kept whole.
- log a value. The one admin audit row ``test_data.purged`` holds counts only.

The write-once guards stay on throughout: no DDL, no grant, no trigger switched off. The purge sets
``onvizit.purge_test_data = on`` for its own transaction (``set_config(..., true)``), and the append-only
triggers (migration 0035) then let through a DELETE of a row the database itself sees as test data: a
revision of an ``is_test`` row, or an event, consent or vault row of a session whose start event says
``test`` and names an ``is_test`` row and that no real row is tied to. Everything else, a real row first, is
refused as before, with the setting or without it; a failure rolls the whole purge back.
"""

from __future__ import annotations

import datetime as dt
import uuid
from dataclasses import asdict, dataclass
from typing import Any

from sqlalchemy import delete, func, insert, or_, select, text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api import audit
from onvizit_api.acceptance_patients import APPOINTMENT_PREFIX
from onvizit_api.models import (
    BoothCookie,
    ConsentRecord,
    ContextQuestion,
    Event,
    IntakeRecording,
    MedlogPendingJudgement,
    PrevisitRecord,
    PrevisitRevision,
    PurgedEvent,
    PurgedRevision,
    ReadbackText,
    ResearchRecord,
    SessionProjection,
    VaultRecord,
)
from onvizit_api.previsit_store import PREVIOUS_VISIT_MARK

__all__ = ["AUDIT_PURGED", "PurgeRefused", "PurgeReport", "purge"]

AUDIT_PURGED = "test_data.purged"
#: The transaction-local switch the append-only triggers read (migration 0035). Constant SQL, no input.
_PURGE_ON = text("SELECT set_config('onvizit.purge_test_data', 'on', true)")
_PURGE_OFF = text("SELECT set_config('onvizit.purge_test_data', 'off', true)")


class PurgeRefused(Exception):
    """The purge would touch a real row (or cannot run): nothing was changed. The message names a code."""


@dataclass(frozen=True)
class PurgeReport:
    records: int = 0
    revisions: int = 0
    context_questions: int = 0
    sessions: int = 0
    events: int = 0
    projections: int = 0
    cookies: int = 0
    consents: int = 0
    vault_texts: int = 0
    readback_texts: int = 0
    pending_judgements: int = 0
    intake_recordings: int = 0
    #: Research records made in test sessions (owner choice B, ``research.allow_test_patients``), with
    #: their files.
    research_records: int = 0
    dry_run: bool = False

    def counts(self) -> dict[str, int]:
        return {k: v for k, v in asdict(self).items() if k != "dry_run"}

    def lines(self) -> list[str]:
        head = "dry run, nothing deleted:" if self.dry_run else "deleted:"
        return [head, *(f"  {k.replace('_', ' ')}: {v}" for k, v in self.counts().items())]


def _where(before: dt.date | None, label: str | None, exact: bool) -> list[Any]:
    where: list[Any] = [PrevisitRecord.is_test.is_(True)]
    if before is not None:
        where.append(PrevisitRecord.visit_date < before)
    if label is not None:
        appointment = APPOINTMENT_PREFIX + label
        if exact:
            # With the earlier days' rows of that appointment set aside as ``<id>@visit:<date>`` (12-24
            # review B1): a test appointment re-run on a new day leaves those behind otherwise.
            aside = appointment.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            where.append(
                or_(
                    PrevisitRecord.appointment_id == appointment,
                    PrevisitRecord.appointment_id.like(aside + PREVIOUS_VISIT_MARK + "%", escape="\\"),
                )
            )
        else:
            escaped = appointment.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            where.append(PrevisitRecord.appointment_id.like(escaped + "%", escape="\\"))
    return where


async def _sessions(db: AsyncSession, ids: list[uuid.UUID]) -> set[uuid.UUID]:
    """Every session tied to the rows: bound to one, wrote one, or started for one."""
    keys = [str(i) for i in ids]
    bound = await db.execute(select(PrevisitRecord.session_id).where(PrevisitRecord.id.in_(ids)))
    wrote = await db.execute(select(PrevisitRevision.session_id).where(PrevisitRevision.previsit_id.in_(ids)))
    started = await db.execute(
        select(Event.session_id).where(
            Event.seq == 1,
            Event.type == "session_started",
            Event.payload["previsit_id"].astext.in_(keys),
        )
    )
    return {s for (s,) in [*bound.all(), *wrote.all(), *started.all()] if s is not None}


async def _guard(db: AsyncSession, ids: list[uuid.UUID], sessions: set[uuid.UUID]) -> None:
    """Refuse when a real row, or a session that is not a test session of these rows, would be touched."""
    if not ids:
        return
    real = await db.execute(
        select(func.count()).where(PrevisitRecord.id.in_(ids), PrevisitRecord.is_test.is_(False))
    )
    if real.scalar_one():
        raise PurgeRefused("real_row")
    if not sessions:
        return
    elsewhere = await db.execute(
        select(func.count()).where(PrevisitRecord.session_id.in_(sessions), PrevisitRecord.id.not_in(ids))
    )
    other_writes = await db.execute(
        select(func.count()).where(
            PrevisitRevision.session_id.in_(sessions), PrevisitRevision.previsit_id.not_in(ids)
        )
    )
    if elsewhere.scalar_one() or other_writes.scalar_one():
        raise PurgeRefused("session_of_another_row")
    starts = await db.execute(
        select(Event.session_id, Event.payload).where(
            Event.session_id.in_(sessions), Event.seq == 1, Event.type == "session_started"
        )
    )
    keys = {str(i) for i in ids}
    seen = 0
    for _sid, payload in starts.all():
        seen += 1
        if payload.get("test") is not True or payload.get("previsit_id") not in keys:
            raise PurgeRefused("not_a_test_session")
    if seen != len(sessions):
        raise PurgeRefused("not_a_test_session")


async def _count(db: AsyncSession, model: Any, column: Any, values: Any) -> int:
    return int(
        (await db.execute(select(func.count()).select_from(model).where(column.in_(values)))).scalar_one()
    )


async def purge(
    db: AsyncSession,
    *,
    actor: str,
    before: dt.date | None = None,
    label: str | None = None,
    exact: bool = False,
    dry_run: bool = False,
    storage: Any = None,
) -> PurgeReport:
    """Delete the ``is_test`` pre-visit rows chosen (visit date before ``before``; appointment
    ``TEST-<label>`` exactly, or starting with it), in the caller's transaction. Raises
    :class:`PurgeRefused` before changing anything when a real row would be touched. ``storage``: the
    object store, to delete the sessions' raw intake recordings with their rows."""
    rows = (
        await db.execute(
            select(PrevisitRecord.id)
            .where(*_where(before, label, exact))
            .order_by(PrevisitRecord.id)
            .with_for_update()
        )
    ).all()
    ids = [r for (r,) in rows]
    research = await _test_research(db, before)
    sessions = await _sessions(db, ids) if ids else set()
    await _guard(db, ids, sessions)
    report = PurgeReport(
        records=len(ids),
        revisions=await _count(db, PrevisitRevision, PrevisitRevision.previsit_id, ids),
        context_questions=await _count(db, ContextQuestion, ContextQuestion.previsit_id, ids),
        sessions=len(sessions),
        events=await _count(db, Event, Event.session_id, sessions),
        projections=await _count(db, SessionProjection, SessionProjection.session_id, sessions),
        cookies=await _count(db, BoothCookie, BoothCookie.session_id, sessions),
        consents=await _count(db, ConsentRecord, ConsentRecord.session_id, sessions),
        vault_texts=await _count(db, VaultRecord, VaultRecord.session_id, sessions),
        readback_texts=await _count(db, ReadbackText, ReadbackText.session_id, sessions),
        pending_judgements=await _count(
            db, MedlogPendingJudgement, MedlogPendingJudgement.session_id, sessions
        ),
        intake_recordings=await _count(db, IntakeRecording, IntakeRecording.session_id, sessions),
        research_records=len(research),
        dry_run=dry_run,
    )
    if dry_run or not (ids or research):
        return report
    await _delete_research(db, research, storage)
    if not ids:
        return report
    await db.execute(_PURGE_ON)  # this transaction only: a rollback or the commit ends it
    try:
        await _delete(db, ids, sessions, storage)
    except DBAPIError as exc:  # a guard refused a row: the caller's transaction rolls everything back
        raise PurgeRefused("refused_by_database") from exc
    await db.execute(_PURGE_OFF)
    await audit.write(
        db,
        audit.ADMIN,
        actor_sub=actor[:128],
        actor_realm="cli",
        action=AUDIT_PURGED,
        target_type="previsit_record",
        target_id="is_test",
        details=report.counts(),
    )
    return report


async def _test_research(db: AsyncSession, before: dt.date | None) -> list[ResearchRecord]:
    """The research records made in test sessions (``is_test``; owner choice B), made before ``before``
    when it is given. A record names no session, so a label does not narrow it: every test one goes."""
    query = select(ResearchRecord).where(ResearchRecord.is_test.is_(True))
    if before is not None:
        query = query.where(ResearchRecord.created_at < before)
    return list((await db.execute(query.with_for_update())).scalars())


async def _delete_research(db: AsyncSession, rows: list[ResearchRecord], storage: Any) -> None:
    """Test research records with every file they name (audio included); their readings go with them."""
    for row in rows:
        if storage is not None:
            for key in row.object_keys:
                await storage.delete(key)
        await db.delete(row)
    await db.flush()


async def _delete(db: AsyncSession, ids: list[uuid.UUID], sessions: set[uuid.UUID], storage: Any) -> None:
    """The deletes, in the order the triggers check them: a session's rows while its start event and its
    pre-visit row still exist, the start event last of its events, the pre-visit rows last of all."""
    # The hash skeletons first, so every checkpoint written before still verifies.
    await db.execute(
        insert(PurgedEvent).from_select(
            ["id", "session_id", "seq", "hash", "at"],
            select(Event.id, Event.session_id, Event.seq, Event.hash, Event.at).where(
                Event.session_id.in_(sessions)
            ),
        )
    )
    await db.execute(
        insert(PurgedRevision).from_select(
            ["previsit_id", "revision", "content_sha256", "written_at"],
            select(
                PrevisitRevision.previsit_id,
                PrevisitRevision.revision,
                PrevisitRevision.content_sha256,
                PrevisitRevision.written_at,
            ).where(PrevisitRevision.previsit_id.in_(ids)),
        )
    )
    if storage is not None:
        from onvizit_api import research

        for session_id in sessions:
            await research.delete_session_intake(db, storage, session_id)
    for model, column in (
        (IntakeRecording, IntakeRecording.session_id),
        (MedlogPendingJudgement, MedlogPendingJudgement.session_id),
        (ReadbackText, ReadbackText.session_id),
        (VaultRecord, VaultRecord.session_id),
        (ConsentRecord, ConsentRecord.session_id),
        (BoothCookie, BoothCookie.session_id),
        (SessionProjection, SessionProjection.session_id),
    ):
        await db.execute(delete(model).where(column.in_(sessions)))
    await db.execute(delete(Event).where(Event.session_id.in_(sessions), Event.seq > 1))
    await db.execute(delete(Event).where(Event.session_id.in_(sessions)))
    await db.execute(delete(ContextQuestion).where(ContextQuestion.previsit_id.in_(ids)))
    await db.execute(delete(PrevisitRevision).where(PrevisitRevision.previsit_id.in_(ids)))
    gone = (
        await db.execute(
            delete(PrevisitRecord).where(PrevisitRecord.id.in_(ids), PrevisitRecord.is_test.is_(True))
        )
    ).rowcount
    if gone != len(ids):
        raise PurgeRefused("rows_changed")  # rolled back by the caller's transaction
