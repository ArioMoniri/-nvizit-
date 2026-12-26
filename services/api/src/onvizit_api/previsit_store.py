"""The pre-visit store: the only code that writes ``previsit_record`` and ``previsit_revision``.

Contract: docs/contracts/onprem-v1.md section 3 and docs/contracts/previsit-sql.md.

- :func:`find_for_day` answers, before an interview starts, whether a row already exists for that
  person on that day, one entry per appointment, so the booth can show a filled one and offer to change
  a part or restart.
- :func:`create_or_bind` binds one session to exactly one row at session start (an ``empty`` row the
  owner's side created for the context, or a new one). The caller puts :func:`start_event_payload` into
  the session's hash-chained ``session_started`` event.
- :func:`write` updates the row and inserts a full revision snapshot in the caller's transaction, with
  the date and the time of writing. :func:`set_red` latches red in the transaction of the answer that
  caused it. Both take a row lock and refuse a session that is not the one bound to the row, on the row
  and in the session's start event, so two appointments of one day cannot mix.
- :func:`read_context` reads ``previous_context``. The booth never writes that column.
- One pre-visit per appointment (owner rule, on-site request 2026-12-23): :func:`is_complete` says whether
  a row holds a whole pre-visit, which blocks a new one for that appointment; :func:`reopen` is the admin's
  audited way to let the patient do it again once, and :func:`reopened` reads it back. The reopening is the
  admin audit row itself: no column, nothing the owner's service reads changes.
- :func:`erase_person` and :func:`apply_retention` are the privileged erasure procedure (operator
  command ``onvizit-admin previsit erase``); nothing in the booth or the admin panel calls them.

Every function works in the caller's transaction and never commits. The TC number and the identifiers
exist only on the row: this module logs row ids and counts, and its errors carry a code and a row id.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import shutil
import uuid
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import delete, select, text, union_all, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api import audit
from onvizit_api import tc as tc_number
from onvizit_api.canonical import canonical_json, iso, sha256_hex, utcnow
from onvizit_api.chain import ChainReport, lock_chain
from onvizit_api.models import (
    AuditRecord,
    ContextQuestion,
    Event,
    LookupTicket,
    PrevisitRecord,
    PrevisitRevision,
    PurgedRevision,
    ResearchRecord,
)
from onvizit_api.storage import SIDECAR_SUFFIX, ObjectStorage
from onvizit_api.tc import InvalidTc

__all__ = [
    "AUDIT_ERASED",
    "AUDIT_REOPENED",
    "REOPEN_REASONS",
    "CHAIN",
    "ERASED_TC",
    "Binding",
    "ErasureReport",
    "InvalidTc",
    "PrevisitBusy",
    "PrevisitError",
    "PrevisitErased",
    "PrevisitNotBound",
    "PrevisitNotFound",
    "PrevisitRow",
    "PrevisitTestMismatch",
    "Revision",
    "RowSummary",
    "SessionBoundElsewhere",
    "WriteResult",
    "apply_retention",
    "canonical_json",
    "check",
    "checkpoint_head",
    "create_or_bind",
    "erase_person",
    "find_for_appointment",
    "find_for_day",
    "history",
    "mark_cancelled",
    "is_complete",
    "read",
    "read_context",
    "read_revision",
    "relink",
    "release",
    "reopen",
    "reopened",
    "revisions_digest",
    "rows_of_patient",
    "set_red",
    "start_event_payload",
    "verify",
    "write",
]

logger = logging.getLogger("onvizit.previsit")

#: Local time of the pod's hospital: ``written_on`` is the date there.
TZ = ZoneInfo("Europe/Istanbul")
CHANGE_KINDS = ("initial", "part", "restart")
#: Migration 0022 (RB-63): whether a write holds a whole pre-visit or one stopped before its end.
COMPLETIONS = ("complete", "incomplete")
#: Name of the revisions' entry in the daily checkpoint (onvizit_api.checkpoints).
CHAIN = "previsit"
#: A revision this fresh is left to the next checkpoint: its transaction may still be committing.
SETTLE = timedelta(minutes=10)
AUDIT_ERASED = "previsit.erased"
#: The admin let the patient do a completed pre-visit again (one admin audit row per reopening).
AUDIT_REOPENED = "previsit.reopened"
#: 12-24 review B: an earlier visit's row moved aside so a new visit of the same appointment id starts clean.
AUDIT_PREVIOUS_VISIT = "previsit.previous_visit_set_aside"
#: Joins the appointment id and the earlier visit's date on a row moved aside (``<id>@visit:<date>``).
PREVIOUS_VISIT_MARK = "@visit:"
#: Owner decision 221 (signed 2026-12-26): the completion status of a written pre-visit
#: (``_onvizit.completion.status``), the stop reasons it comes from (RB-63) and its signed labels: the
#: records panel's column, the EHR export and the doctor's card. ``incomplete``: rows written before it.
COMPLETE, ENDED_EARLY, ABANDONED = "complete", "ended_early", "abandoned"
STATUS_OF_STOP = {"finish_early": ENDED_EARLY, "abandoned": ABANDONED, "timeout": ABANDONED}
COMPLETION_LABEL_TR = {COMPLETE: "Tamamlandı", ENDED_EARLY: "Erken bitirildi", ABANDONED: "Yarıda kaldı"}
COMPLETION_LABEL_EN = {COMPLETE: "Complete", ENDED_EARLY: "Ended early", ABANDONED: "Not finished"}
COMPLETION_HEADER_TR, COMPLETION_HEADER_EN = "Tamamlanma durumu", "Completion"


def completion_status(completion: str | None, content_json: Any) -> str:
    """Owner decision 221: a row's status, always one of the three: the content's own when it has one,
    else from the row's ``completion`` column (an ``incomplete`` row written before the decision is
    ``abandoned`` unless its stop reason says the patient finished early)."""
    block = (
        ((content_json or {}).get("_onvizit") or {}).get("completion")
        if isinstance(content_json, dict)
        else None
    )
    status = block.get("status") if isinstance(block, dict) else None
    if status in COMPLETION_LABEL_TR:
        return str(status)
    if status == "incomplete" or completion == "incomplete":
        reason = block.get("reason") if isinstance(block, dict) else None
        return STATUS_OF_STOP.get(str(reason), ABANDONED)
    return COMPLETE


#: Why a completed pre-visit is reopened: closed codes, so no free text (and no health data) reaches the
#: audit log.
REOPEN_REASONS = ("patient_request", "wrong_answers", "clinical_request", "technical_problem", "other")
#: What an erased row holds in ``tc``: eleven digits for the column check, and never a real number
#: (a TC number does not start with zero), so no lookup can reach an erased row.
ERASED_TC = "0" * 11
ERASED_PREFIX = "erased:"
ERASED_SESSION = uuid.UUID(int=0)
#: Top-level keys of the form JSON that are not parts of the form.
_NOT_PARTS = frozenset({"schema", "form_map_version"})
_RESEARCH_ROOT = "research/"


class PrevisitError(Exception):
    """Base of the store's refusals. ``code`` is closed; the message names a row id at most."""

    code = "previsit_error"
    status_code = 409

    def __init__(self, previsit_id: uuid.UUID | None = None) -> None:
        self.previsit_id = previsit_id
        super().__init__(self.code if previsit_id is None else f"{self.code} previsit_id={previsit_id}")


class PrevisitNotFound(PrevisitError):
    code = "previsit_not_found"
    status_code = 404


class PrevisitBusy(PrevisitError):
    """Another session is bound to the row and has not finished."""

    code = "previsit_busy"


class PrevisitNotBound(PrevisitError):
    """The session is not the one bound to the row (on the row, or in its start event)."""

    code = "previsit_not_bound"


class SessionBoundElsewhere(PrevisitError):
    """The session is already bound to another row: one session, one appointment."""

    code = "previsit_session_bound_elsewhere"


class PrevisitTestMismatch(PrevisitError):
    """A test session and a real row (or the other way round): ``is_test`` is fixed when a row is made."""

    code = "previsit_test_mismatch"


class PrevisitErased(PrevisitError):
    code = "previsit_erased"
    status_code = 410


@dataclass(frozen=True)
class RowSummary:
    """One appointment of the day, for the existing-row screen. No content."""

    previsit_id: uuid.UUID
    appointment_id: str
    appointment_time: time | None
    department: str | None
    department_code: str | None
    doctor: str | None
    status: str
    filled: bool
    in_use: bool
    revision: int
    written_on: date | None
    written_at: datetime | None
    parts: tuple[str, ...]
    has_context: bool
    #: The session bound to the row, if any. For the booth's own use; never sent to a screen.
    session_id: uuid.UUID | None = None
    #: ``complete``, ``incomplete`` (RB-63: stopped before its end) or None (written before the flag).
    completion: str | None = None


@dataclass(frozen=True)
class Binding:
    previsit_id: uuid.UUID
    session_id: uuid.UUID
    created: bool
    status: str
    revision: int
    has_context: bool


@dataclass(frozen=True)
class WriteResult:
    previsit_id: uuid.UUID
    revision: int
    change_kind: str
    changed_parts: tuple[str, ...]
    content_sha256: str
    red: bool
    written_on: date
    written_at: datetime


@dataclass(frozen=True)
class PrevisitRow:
    id: uuid.UUID
    tc: str
    appointment_id: str
    identifiers: dict[str, Any]
    visit_date: date
    appointment_time: time | None
    department: str | None
    department_code: str | None
    doctor: str | None
    previous_context: dict[str, Any] | None
    previous_context_at: datetime | None
    status: str
    revision: int
    session_id: uuid.UUID | None
    content_json: dict[str, Any] | None
    html: str | None
    patient_story: str | None
    patient_story_approved_at: datetime | None
    red: bool
    red_at: datetime | None
    research_refs: dict[str, Any] | None
    created_at: datetime
    updated_at: datetime
    written_on: date | None
    written_at: datetime | None
    erased: bool
    completion: str | None = None
    stopped_at: dict[str, Any] | None = None
    patient_number: str | None = None
    doctor_code: str | None = None
    branch_code: str | None = None
    link_cancelled_at: datetime | None = None
    is_test: bool = False
    #: Migration 0027 (owner decision 145): ``red`` or ``non_red``, latched with ``red``.
    clinical_severity: str = "non_red"


@dataclass(frozen=True)
class Revision:
    previsit_id: uuid.UUID
    revision: int
    session_id: uuid.UUID
    change_kind: str
    changed_parts: tuple[str, ...]
    content_json: dict[str, Any]
    html: str
    patient_story: str | None
    red: bool
    content_sha256: str
    written_on: date
    written_at: datetime


@dataclass(frozen=True)
class ErasureReport:
    rows: int = 0
    revisions: int = 0
    research_objects: int = 0
    lookup_tickets: int = 0
    previsit_ids: tuple[uuid.UUID, ...] = ()


# ---------------------------------------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------------------------------------


def _is_erased(row: PrevisitRecord) -> bool:
    return row.appointment_id.startswith(ERASED_PREFIX)


def _has_value(value: Any) -> bool:
    if isinstance(value, dict):
        return any(_has_value(v) for v in value.values())
    if isinstance(value, list | tuple):
        return any(_has_value(v) for v in value)
    return value not in (None, "")


def _form_parts(content: dict[str, Any] | None) -> dict[str, Any]:
    """The parts of the form in ``content``: its top-level keys without the envelope keys and the
    booth's own ``_onvizit`` block."""
    return {k: v for k, v in (content or {}).items() if k not in _NOT_PARTS and not k.startswith("_")}


def _filled_parts(content: dict[str, Any] | None) -> tuple[str, ...]:
    return tuple(sorted(k for k, v in _form_parts(content).items() if _has_value(v)))


def _changed_parts(before: dict[str, Any] | None, after: dict[str, Any]) -> tuple[str, ...]:
    old, new = _form_parts(before), _form_parts(after)
    return tuple(sorted(k for k in old.keys() | new.keys() if old.get(k) != new.get(k)))


def _has_context(value: Any) -> bool:
    return bool(value)


def _as_row(row: PrevisitRecord) -> PrevisitRow:
    return PrevisitRow(
        id=row.id,
        tc=row.tc,
        appointment_id=row.appointment_id,
        identifiers=row.identifiers,
        visit_date=row.visit_date,
        appointment_time=row.appointment_time,
        department=row.department,
        department_code=row.department_code,
        doctor=row.doctor,
        previous_context=row.previous_context,
        previous_context_at=row.previous_context_at,
        status=row.status,
        revision=row.revision,
        session_id=row.session_id,
        content_json=row.content_json,
        html=row.html,
        patient_story=row.patient_story,
        patient_story_approved_at=row.patient_story_approved_at,
        red=row.red,
        red_at=row.red_at,
        research_refs=row.research_refs,
        created_at=row.created_at,
        updated_at=row.updated_at,
        written_on=row.written_on,
        written_at=row.written_at,
        erased=_is_erased(row),
        completion=row.completion,
        stopped_at=row.stopped_at,
        patient_number=row.patient_number,
        doctor_code=row.doctor_code,
        branch_code=row.branch_code,
        link_cancelled_at=row.link_cancelled_at,
        is_test=row.is_test,
        clinical_severity=row.clinical_severity,
    )


def _as_revision(r: PrevisitRevision) -> Revision:
    return Revision(
        previsit_id=r.previsit_id,
        revision=r.revision,
        session_id=r.session_id,
        change_kind=r.change_kind,
        changed_parts=tuple(r.changed_parts),
        content_json=r.content_json,
        html=r.html,
        patient_story=r.patient_story,
        red=r.red,
        content_sha256=str(r.content_sha256).strip(),
        written_on=r.written_on,
        written_at=r.written_at,
    )


async def _load(db: AsyncSession, previsit_id: uuid.UUID, *, lock: bool = False) -> PrevisitRecord:
    # populate_existing: a row lock is only worth something with the row as it is now, not as an
    # earlier statement of this unit of work saw it.
    query = (
        select(PrevisitRecord)
        .where(PrevisitRecord.id == previsit_id)
        .execution_options(populate_existing=True)
    )
    row = (await db.execute(query.with_for_update() if lock else query)).scalar_one_or_none()
    if row is None:
        raise PrevisitNotFound(previsit_id)
    return row


async def _last_writer(db: AsyncSession, previsit_id: uuid.UUID) -> uuid.UUID | None:
    return (
        await db.execute(
            select(PrevisitRevision.session_id)
            .where(PrevisitRevision.previsit_id == previsit_id)
            .order_by(PrevisitRevision.revision.desc())
            .limit(1)
        )
    ).scalar_one_or_none()


async def _in_use(db: AsyncSession, row: PrevisitRecord) -> bool:
    """A session is bound and has not written yet. A session that wrote is finished: the next one
    (change a part, restart) may take the row."""
    if row.session_id is None:
        return False
    if row.revision == 0:
        return True
    return await _last_writer(db, row.id) != row.session_id


def start_event_payload(binding: Binding | uuid.UUID) -> dict[str, str]:
    """What the caller adds to the session's ``session_started`` payload. The row id is random and says
    nothing about the person; the TC and the appointment id never go into an event."""
    previsit_id = binding.previsit_id if isinstance(binding, Binding) else binding
    return {"previsit_id": str(previsit_id)}


async def _require_bound(db: AsyncSession, row: PrevisitRecord, session_id: uuid.UUID) -> None:
    """The mixing guard. Called with the row locked."""
    if _is_erased(row):
        raise PrevisitErased(row.id)
    if row.session_id != session_id:
        raise PrevisitNotBound(row.id)
    start = (
        await db.execute(
            select(Event.type, Event.payload).where(Event.session_id == session_id, Event.seq == 1)
        )
    ).first()
    if start is None or start.type != "session_started" or start.payload.get("previsit_id") != str(row.id):
        raise PrevisitNotBound(row.id)


# ---------------------------------------------------------------------------------------------------------
# before the interview
# ---------------------------------------------------------------------------------------------------------


async def find_for_day(db: AsyncSession, tc: str, on: date) -> list[RowSummary]:
    """The person's rows for that day, one per appointment, in appointment order. Run before the
    appointment service is called. An erased row is never found."""
    tc_number.validate(tc)
    rows = (
        await db.execute(
            select(PrevisitRecord)
            .where(PrevisitRecord.tc == tc, PrevisitRecord.visit_date == on)
            .order_by(PrevisitRecord.appointment_time.asc().nulls_last(), PrevisitRecord.created_at)
            .execution_options(populate_existing=True)
        )
    ).scalars()
    return [
        RowSummary(
            previsit_id=r.id,
            appointment_id=r.appointment_id,
            appointment_time=r.appointment_time,
            department=r.department,
            department_code=r.department_code,
            doctor=r.doctor,
            status=r.status,
            filled=r.status == "filled",
            in_use=await _in_use(db, r),
            revision=r.revision,
            written_on=r.written_on,
            written_at=r.written_at,
            parts=_filled_parts(r.content_json),
            has_context=_has_context(r.previous_context),
            session_id=r.session_id,
            completion=r.completion,
        )
        for r in rows
    ]


async def find_for_appointment(db: AsyncSession, tc: str, appointment_id: str, on: date) -> RowSummary | None:
    """The row of one appointment of that person on that day, or None: what a session is about to be
    bound to, with the session that holds it now."""
    return next((r for r in await find_for_day(db, tc, on) if r.appointment_id == appointment_id), None)


async def create_or_bind(
    db: AsyncSession,
    *,
    tc: str,
    appointment_id: str,
    visit_date: date,
    session_id: uuid.UUID,
    identifiers: dict[str, Any] | None = None,
    appointment_time: time | None = None,
    department: str | None = None,
    department_code: str | None = None,
    doctor: str | None = None,
    patient_number: str | None = None,
    doctor_code: str | None = None,
    branch_code: str | None = None,
    takeover: bool = False,
    test: bool = False,
) -> Binding:
    """Bind ``session_id`` to the row of this person and appointment, creating the row when the owner's
    side has not. Of several sessions binding at once, one wins and the others get :class:`PrevisitBusy`.

    A bound session that has not written keeps the row. ``takeover`` is for the caller that knows that
    session's resume window has ended; the earlier session can then no longer write. Binding again with
    the same session is harmless. The booth's copies of the appointment data are refreshed from the
    values given; ``previous_context`` is never touched."""
    tc_number.validate(tc)
    if not isinstance(appointment_id, str) or not appointment_id or appointment_id.startswith(ERASED_PREFIX):
        raise ValueError("appointment_id must be the appointment service's id")
    await lock_chain(db, f"previsit-bind:{session_id}")
    await _set_aside_previous_visit(db, tc, appointment_id, visit_date, session_id)
    inserted = (
        await db.execute(
            insert(PrevisitRecord)
            # An acceptance test patient's row is marked when it is made (migration 0017); the mark never
            # changes afterwards (migration 0035a).
            .values(tc=tc, appointment_id=appointment_id, visit_date=visit_date, is_test=test)
            .on_conflict_do_nothing(constraint="previsit_one_per_appointment")
            .returning(PrevisitRecord.id)
        )
    ).scalar_one_or_none()
    row = (
        await db.execute(
            select(PrevisitRecord)
            .where(PrevisitRecord.tc == tc, PrevisitRecord.appointment_id == appointment_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one()
    elsewhere = (
        await db.execute(
            select(PrevisitRecord.id).where(
                PrevisitRecord.session_id == session_id, PrevisitRecord.id != row.id
            )
        )
    ).first()
    if elsewhere is not None:
        raise SessionBoundElsewhere(row.id)
    if row.is_test != test:
        # A test session never binds a real row, nor a real session a test row.
        raise PrevisitTestMismatch(row.id)
    if row.session_id != session_id:
        if not takeover and await _in_use(db, row):
            raise PrevisitBusy(row.id)
        row.session_id = session_id
    if row.status == "empty":
        row.status = "in_progress"
    if row.revision == 0:
        row.visit_date = visit_date
    for column, value in (
        ("identifiers", identifiers),
        ("appointment_time", appointment_time),
        ("department", department),
        ("department_code", department_code),
        ("doctor", doctor),
        ("patient_number", patient_number),
        ("doctor_code", doctor_code),
        ("branch_code", branch_code),
    ):
        if value is not None:
            setattr(row, column, value)
    row.link_cancelled_at = None  # the service offered this appointment again
    await db.flush()
    logger.info(
        "previsit_bound previsit_id=%s created=%s revision=%d", row.id, inserted is not None, row.revision
    )
    return Binding(
        previsit_id=row.id,
        session_id=session_id,
        created=inserted is not None,
        status=row.status,
        revision=row.revision,
        has_context=_has_context(row.previous_context),
    )


async def _set_aside_previous_visit(
    db: AsyncSession, tc: str, appointment_id: str, visit_date: date, session_id: uuid.UUID
) -> uuid.UUID | None:
    """12-24 review B: a row written for an earlier visit date of the same appointment id (an appointment
    service that gives one id to a patient's visits on several days) is never the new visit's row. A doctor
    would otherwise read the earlier visit's report, red included, as today's. The row keeps its content,
    history and red (red is latched, migration 0008) and moves aside under ``<id>@visit:<its date>``,
    unbound; the new visit then gets a row of its own. Its id, or None when there is nothing to set aside
    (no row, nothing written yet, the same or a later date, or an erased row)."""
    row = (
        await db.execute(
            select(PrevisitRecord)
            .where(PrevisitRecord.tc == tc, PrevisitRecord.appointment_id == appointment_id)
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    if row is None or row.revision == 0 or row.visit_date is None or row.visit_date >= visit_date:
        return None
    if _is_erased(row):
        return None
    tag = f"{appointment_id}{PREVIOUS_VISIT_MARK}{row.visit_date.isoformat()}"
    taken = (
        await db.execute(
            select(PrevisitRecord.id).where(PrevisitRecord.tc == tc, PrevisitRecord.appointment_id == tag)
        )
    ).first()
    if taken is not None:
        tag = f"{tag}:{row.id}"
    row.appointment_id = tag
    row.session_id = None  # the earlier visit's session can no longer write to it
    await db.flush()
    await audit.write(
        db,
        audit.DATA_ACCESS,
        actor_sub="booth",
        actor_realm="booth",
        action=AUDIT_PREVIOUS_VISIT,
        target_type="previsit",
        target_id=str(row.id),
        details={
            "visit_date": row.visit_date.isoformat(),
            "new_visit_date": visit_date.isoformat(),
            "revision": row.revision,
            "session_id": str(session_id),
        },
    )
    logger.info(
        "previsit_previous_visit_set_aside previsit_id=%s visit_date=%s revision=%d",
        row.id,
        row.visit_date,
        row.revision,
    )
    return row.id


async def release(db: AsyncSession, previsit_id: uuid.UUID, session_id: uuid.UUID) -> bool:
    """Unbind a session that ends without writing (the patient left, the session was closed). False when
    the row is bound to another session. Content and history are untouched."""
    row = await _load(db, previsit_id, lock=True)
    if row.session_id != session_id:
        return False
    row.session_id = None
    if row.status == "in_progress":
        row.status = "empty"
    await db.flush()
    return True


def is_complete(row: RowSummary | PrevisitRow | PrevisitRecord) -> bool:
    """A whole pre-visit is on the row: it blocks a new one for that appointment (owner rule). A row
    stopped before its end (RB-63, ``incomplete``) resumes instead; a row written before the flag existed
    was always a whole one."""
    return row.status == "filled" and row.completion != "incomplete"


async def reopened(db: AsyncSession, row: RowSummary | PrevisitRow | PrevisitRecord) -> bool:
    """Whether an admin reopened the row's completed pre-visit after its last write. The next complete
    write closes it again."""
    previsit_id = row.previsit_id if isinstance(row, RowSummary) else row.id
    where = [
        AuditRecord.stream == audit.ADMIN,
        AuditRecord.action == AUDIT_REOPENED,
        AuditRecord.target_type == "previsit",
        AuditRecord.target_id == str(previsit_id),
    ]
    if row.written_at is not None:
        where.append(AuditRecord.at > row.written_at)
    return (await db.execute(select(AuditRecord.id).where(*where).limit(1))).first() is not None


async def reopen(
    db: AsyncSession,
    previsit_id: uuid.UUID,
    *,
    actor_sub: str,
    actor_realm: str,
    roles: list[str],
    reason: str,
) -> bool:
    """Let the patient do a completed pre-visit again, once (the admin panel, ``platform_operator`` or
    ``clinical_approver``). One admin audit row names who, with which roles, and why (a closed code). The
    row, its history and its red are untouched: the next session writes a ``restart`` revision. False when
    the row holds no completed pre-visit or is already reopened (nothing is written then)."""
    if reason not in REOPEN_REASONS:
        raise ValueError("reason must be one of " + ", ".join(REOPEN_REASONS))
    row = await _load(db, previsit_id, lock=True)
    if _is_erased(row):
        raise PrevisitErased(row.id)
    if not is_complete(row) or await reopened(db, row):
        return False
    await audit.write(
        db,
        audit.ADMIN,
        actor_sub=actor_sub[:128],
        actor_realm=actor_realm,
        action=AUDIT_REOPENED,
        target_type="previsit",
        target_id=str(row.id),
        details={
            "roles": sorted(roles),
            "reason": reason,
            "revision": row.revision,
            "test": bool(row.is_test),
        },
    )
    logger.info("previsit_reopened previsit_id=%s revision=%d", row.id, row.revision)
    return True


# ---------------------------------------------------------------------------------------------------------
# writes
# ---------------------------------------------------------------------------------------------------------


async def write(
    db: AsyncSession,
    previsit_id: uuid.UUID,
    session_id: uuid.UUID,
    *,
    content_json: dict[str, Any],
    html: str,
    patient_story: str | None = None,
    patient_story_approved_at: datetime | None = None,
    red: bool = False,
    change_kind: str | None = None,
    research_refs: dict[str, Any] | None = None,
    completion: str = "complete",
    stopped_at: dict[str, Any] | None = None,
    now: datetime | None = None,
) -> WriteResult:
    """Insert the next full revision and bring the head row to it, in the caller's transaction.

    Refused (:class:`PrevisitNotBound`) unless ``session_id`` is the session bound to the row. The first
    revision of a row is always ``initial``; a later one is ``restart`` when the caller says so and
    ``part`` otherwise. ``red`` can only raise the row's red. ``research_refs`` is kept when None.
    ``completion`` is ``complete`` or ``incomplete`` (RB-63: a pre-visit stopped before its end, with
    ``stopped_at`` saying where); a complete write clears ``stopped_at``.
    ``now`` is the clock; leave it unset outside tests."""
    if change_kind is not None and change_kind not in CHANGE_KINDS:
        raise ValueError("change_kind must be one of initial, part, restart")
    if completion not in COMPLETIONS:
        raise ValueError("completion must be complete or incomplete")
    if not isinstance(content_json, dict) or not isinstance(html, str):
        raise TypeError("content_json must be an object and html text")
    digest = sha256_hex(canonical_json(content_json))
    row = await _load(db, previsit_id, lock=True)
    await _require_bound(db, row, session_id)
    when = now or utcnow()
    local_day = when.astimezone(TZ).date()
    number = row.revision + 1
    if number == 1:
        kind, changed = "initial", _filled_parts(content_json)
    elif change_kind == "restart":
        kind, changed = "restart", _filled_parts(content_json)
    else:
        kind, changed = "part", _changed_parts(row.content_json, content_json)
    latched = bool(row.red or red)
    db.add(
        PrevisitRevision(
            previsit_id=row.id,
            revision=number,
            session_id=session_id,
            change_kind=kind,
            changed_parts=list(changed),
            content_json=content_json,
            html=html,
            patient_story=patient_story,
            red=latched,
            content_sha256=digest,
            written_on=local_day,
            written_at=when,
            completion=completion,
        )
    )
    row.status = "filled"
    row.completion = completion
    row.stopped_at = dict(stopped_at) if completion == "incomplete" and stopped_at else None
    row.revision = number
    row.content_json = content_json
    row.html = html
    row.patient_story = patient_story
    row.patient_story_approved_at = patient_story_approved_at
    if latched and not row.red:
        row.red, row.red_at = True, when
    if research_refs is not None:
        row.research_refs = research_refs
    row.written_on, row.written_at = local_day, when
    await db.flush()
    logger.info(
        "previsit_written previsit_id=%s revision=%d kind=%s parts=%d", row.id, number, kind, len(changed)
    )
    return WriteResult(row.id, number, kind, changed, digest, latched, local_day, when)


async def set_red(
    db: AsyncSession, previsit_id: uuid.UUID, session_id: uuid.UUID, *, now: datetime | None = None
) -> bool:
    """Latch red on the row. Call it in the transaction that stores the answer which satisfied the red
    rule, so both are stored or neither. True when this call set it, False when it was already set."""
    row = await _load(db, previsit_id, lock=True)
    await _require_bound(db, row, session_id)
    if row.red:
        return False
    row.red, row.red_at = True, now or utcnow()
    await db.flush()
    logger.info("previsit_red_set previsit_id=%s", row.id)
    return True


# ---------------------------------------------------------------------------------------------------------
# reads
# ---------------------------------------------------------------------------------------------------------


async def rows_of_patient(
    db: AsyncSession, patient_number: str, around: date, days: int
) -> list[PrevisitRow]:
    """The query API's candidates (contract section 17): the rows of one patient number whose visit date
    is within ``days`` of ``around``, test and erased rows left out. A row written before migration 0028
    has the number in its identifiers only, and is found there."""
    legacy = PrevisitRecord.patient_number.is_(None) & (
        PrevisitRecord.identifiers["patient"]["patient_id"].astext == patient_number
    )
    rows = (
        await db.execute(
            select(PrevisitRecord)
            .where(
                (PrevisitRecord.patient_number == patient_number) | legacy,
                PrevisitRecord.visit_date.between(around - timedelta(days), around + timedelta(days)),
                PrevisitRecord.is_test.is_(False),
                PrevisitRecord.tc != ERASED_TC,
            )
            .order_by(PrevisitRecord.visit_date, PrevisitRecord.appointment_time.asc().nulls_last())
            .execution_options(populate_existing=True)
        )
    ).scalars()
    return [_as_row(r) for r in rows if not _is_erased(r)]


#: The columns :func:`relink` follows, as the query API names them in its audit row.
LINK_FIELDS = ("appointment_id", "visit_date", "appointment_time", "doctor_code", "doctor", "branch_code")


async def relink(
    db: AsyncSession,
    previsit_id: uuid.UUID,
    *,
    appointment_id: str,
    visit_date: date,
    appointment_time: time | None,
    doctor_code: str | None,
    doctor: str | None,
    branch_code: str | None,
) -> tuple[str, ...]:
    """Bring the row's link to its appointment to what the service says now (a moved date, time or
    doctor), and clear a cancelled mark. The names of the columns that changed; none when nothing did.
    The appointment id follows only when no other row of the person has it already. Content, red and
    the context are never touched."""
    row = await _load(db, previsit_id, lock=True)
    if _is_erased(row):
        raise PrevisitErased(row.id)
    wanted: dict[str, Any] = {
        "appointment_id": appointment_id,
        "visit_date": visit_date,
        "appointment_time": appointment_time,
        "doctor_code": doctor_code,
        "doctor": doctor if doctor is not None else row.doctor,
        "branch_code": branch_code,
    }
    if appointment_id != row.appointment_id:
        taken = (
            await db.execute(
                select(PrevisitRecord.id).where(
                    PrevisitRecord.tc == row.tc, PrevisitRecord.appointment_id == appointment_id
                )
            )
        ).first()
        if taken is not None:
            wanted["appointment_id"] = row.appointment_id
    changed = tuple(name for name in LINK_FIELDS if getattr(row, name) != wanted[name])
    for name in changed:
        setattr(row, name, wanted[name])
    if changed:
        doc = dict(row.identifiers or {})
        appointment = dict(doc.get("appointment") or {})
        appointment["date"] = visit_date.isoformat()
        appointment["time"] = appointment_time.strftime("%H:%M") if appointment_time else None
        appointment["branch_code"] = branch_code
        doc["appointment"] = appointment
        doc["appointment_id"] = row.appointment_id
        doc["doctor"] = {**dict(doc.get("doctor") or {}), "id": doctor_code, "name": row.doctor}
        row.identifiers = doc
    if row.link_cancelled_at is not None:
        row.link_cancelled_at = None
        changed = (*changed, "link_cancelled_at")
    await db.flush()
    if changed:
        logger.info("previsit_relinked previsit_id=%s fields=%s", row.id, ",".join(changed))
    return changed


async def mark_cancelled(db: AsyncSession, previsit_id: uuid.UUID, now: datetime | None = None) -> bool:
    """The service no longer lists the row's appointment on its day: the row is not answered to a query
    any more, not even from the stored link. True when this call set the mark."""
    row = await _load(db, previsit_id, lock=True)
    if row.link_cancelled_at is not None or _is_erased(row):
        return False
    row.link_cancelled_at = now or utcnow()
    await db.flush()
    logger.info("previsit_link_cancelled previsit_id=%s", row.id)
    return True


async def read(db: AsyncSession, previsit_id: uuid.UUID) -> PrevisitRow:
    return _as_row(await _load(db, previsit_id))


async def read_context(db: AsyncSession, previsit_id: uuid.UUID) -> dict[str, Any] | None:
    """The previous-visit context the owner's side wrote with SQL, or None when there is none (NULL or
    ``{}``: the interview runs as planned). Read once at session start; the booth never writes it."""
    found = (
        await db.execute(select(PrevisitRecord.previous_context).where(PrevisitRecord.id == previsit_id))
    ).first()
    if found is None:
        raise PrevisitNotFound(previsit_id)
    return found[0] if _has_context(found[0]) else None


async def history(db: AsyncSession, previsit_id: uuid.UUID) -> list[Revision]:
    rows = (
        await db.execute(
            select(PrevisitRevision)
            .where(PrevisitRevision.previsit_id == previsit_id)
            .order_by(PrevisitRevision.revision)
            .execution_options(populate_existing=True)
        )
    ).scalars()
    return [_as_revision(r) for r in rows]


async def read_revision(db: AsyncSession, previsit_id: uuid.UUID, revision: int) -> Revision | None:
    row = (
        await db.execute(
            select(PrevisitRevision)
            .where(PrevisitRevision.previsit_id == previsit_id, PrevisitRevision.revision == revision)
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    return None if row is None else _as_revision(row)


# ---------------------------------------------------------------------------------------------------------
# verification and the daily checkpoint
# ---------------------------------------------------------------------------------------------------------


def _check_row(row: PrevisitRecord, revisions: list[PrevisitRevision]) -> str | None:
    """The first thing wrong with one row and its history: ``<revision>:<what>``, or None."""
    if [r.revision for r in revisions] != list(range(1, row.revision + 1)):
        return f"{row.revision}:sequence"
    if _is_erased(row):
        blank = all(r.content_json == {} and r.html == "" and r.patient_story is None for r in revisions)
        return None if blank and row.content_json is None else f"{row.revision}:erased"
    for r in revisions:
        if sha256_hex(canonical_json(r.content_json)) != str(r.content_sha256).strip():
            return f"{r.revision}:content_sha256"
    if not revisions:
        return None if row.status != "filled" and row.content_json is None else "0:head"
    last = revisions[-1]
    same = (row.content_json, row.html, row.patient_story, row.written_at, row.written_on) == (
        last.content_json,
        last.html,
        last.patient_story,
        last.written_at,
        last.written_on,
    )
    if not same or row.status != "filled":
        return f"{last.revision}:head"
    if any(r.red for r in revisions) and not row.red:
        return f"{last.revision}:red"
    return None


async def check(db: AsyncSession, previsit_id: uuid.UUID) -> str | None:
    """:func:`verify` for one row (the admin panel's check of what was written): the first thing wrong
    with the row and its history as ``<revision>:<what>``, or None. Codes only, never a value."""
    row = await _load(db, previsit_id)
    revisions = list(
        (
            await db.execute(
                select(PrevisitRevision)
                .where(PrevisitRevision.previsit_id == previsit_id)
                .order_by(PrevisitRevision.revision)
                .execution_options(populate_existing=True)
            )
        ).scalars()
    )
    return _check_row(row, revisions)


async def verify(db: AsyncSession) -> ChainReport:
    """Every row against its history: revision numbers without a gap, each snapshot's digest, and the
    head row equal to its last revision. ``first_bad`` is ``<row id>:<revision>:<what>``; ``checked``
    counts revisions."""
    checked = 0
    ids = (await db.execute(select(PrevisitRecord.id).order_by(PrevisitRecord.id))).scalars().all()
    for previsit_id in ids:
        row = await _load(db, previsit_id)
        revisions = list(
            (
                await db.execute(
                    select(PrevisitRevision)
                    .where(PrevisitRevision.previsit_id == previsit_id)
                    .order_by(PrevisitRevision.revision)
                    .execution_options(populate_existing=True)
                )
            ).scalars()
        )
        bad = _check_row(row, revisions)
        if bad is not None:
            return ChainReport(False, checked, f"{previsit_id}:{bad}")
        checked += len(revisions)
    return ChainReport(True, checked)


async def revisions_digest(db: AsyncSession, until: datetime) -> tuple[int, str]:
    """(count, digest) over ``(row id, revision, content digest)`` of the revisions written up to
    ``until``. Erasure keeps those three values, so an erased person does not break a checkpoint."""
    # With the skeletons of the revisions a test-data purge deleted (migration 0035).
    both = union_all(
        select(
            PrevisitRevision.previsit_id,
            PrevisitRevision.revision,
            PrevisitRevision.content_sha256,
            PrevisitRevision.written_at,
        ),
        select(
            PurgedRevision.previsit_id,
            PurgedRevision.revision,
            PurgedRevision.content_sha256,
            PurgedRevision.written_at,
        ),
    ).subquery()
    rows = (
        await db.execute(
            select(both.c.previsit_id, both.c.revision, both.c.content_sha256)
            .where(both.c.written_at <= until)
            .order_by(both.c.previsit_id, both.c.revision)
        )
    ).all()
    body = [[str(pid), int(rev), str(digest).strip()] for pid, rev, digest in rows]
    return len(body), sha256_hex(canonical_json(body))


async def checkpoint_head(db: AsyncSession, now: datetime | None = None) -> dict[str, Any] | None:
    """The revisions' entry for today's checkpoint, or None while no revision is old enough (so a
    deployment without pre-visit rows writes the same checkpoint document as before)."""
    until = (now or utcnow()) - SETTLE
    count, digest = await revisions_digest(db, until)
    if count == 0:
        return None
    return {"until": iso(until), "count": count, "head_hash": digest}


async def checkpoint_matches(db: AsyncSession, head: dict[str, Any]) -> bool:
    try:
        until = datetime.fromisoformat(str(head.get("until")).replace("Z", "+00:00"))
    except ValueError:
        return False
    return await revisions_digest(db, until) == (head.get("count"), head.get("head_hash"))


# ---------------------------------------------------------------------------------------------------------
# erasure (privileged procedure, never an application path) and retention
# ---------------------------------------------------------------------------------------------------------


def _research_folder(storage: ObjectStorage, refs: dict[str, Any] | None) -> Path | None:
    """The folder ``research_refs`` names, as a path this procedure may remove; None when there is none.
    Raises before anything is deleted when the folder is not one it can prove it emptied."""
    folder = (refs or {}).get("folder")
    if not isinstance(folder, str) or not folder:
        return None
    root = getattr(storage, "root", None)
    if (
        not folder.startswith(_RESEARCH_ROOT)
        or any(p in ("", ".", "..") for p in folder.split("/"))
        or root is None
    ):
        raise RuntimeError("research folder cannot be removed by this storage backend")
    return Path(root) / folder


def _remove_tree(target: Path) -> int:
    if not target.is_dir():
        return 0
    files = sum(1 for p in target.rglob("*") if p.is_file() and not p.name.endswith(SIDECAR_SUFFIX))
    shutil.rmtree(target)
    return files


async def _delete_research(db: AsyncSession, storage: ObjectStorage, refs: dict[str, Any] | None) -> int:
    """Delete the research record and files a row points to. Returns the number of objects removed."""
    if not refs:
        return 0
    folder = _research_folder(storage, refs)
    removed = 0
    try:
        research_id = uuid.UUID(str(refs.get("research_id")))
    except ValueError:
        research_id = None
    if research_id is not None:
        record = await db.get(ResearchRecord, research_id, with_for_update=True)
        if record is not None:
            for key in record.object_keys:
                await storage.delete(key)
            removed += len(record.object_keys)
            await db.delete(record)
    if folder is not None:
        removed += await asyncio.to_thread(_remove_tree, folder)
    return removed


async def _erase_rows(
    db: AsyncSession, storage: ObjectStorage, rows: list[PrevisitRecord], actor: str, reason: str
) -> ErasureReport:
    if not rows:
        return ErasureReport()
    revisions = research = 0
    # The history is append-only by trigger. Switching the trigger off needs the table's owner and locks
    # the table against every other writer until this transaction ends; it is back on before then.
    for row in rows:
        _research_folder(storage, row.research_refs)  # refuse before anything is changed
    try:
        await db.execute(text("ALTER TABLE previsit_revision DISABLE TRIGGER previsit_revision_append_only"))
    except DBAPIError as exc:
        raise PermissionError("erasure must run as the owner of the pre-visit tables") from exc
    try:
        for row in rows:
            research_here = await _delete_research(db, storage, row.research_refs)
            blanked = (
                await db.execute(
                    update(PrevisitRevision)
                    .where(PrevisitRevision.previsit_id == row.id)
                    .values(
                        content_json={},
                        html="",
                        patient_story=None,
                        changed_parts=[],
                        session_id=ERASED_SESSION,
                    )
                )
            ).rowcount
            # The context questions of the row hold words of the context and the patient's answers.
            await db.execute(delete(ContextQuestion).where(ContextQuestion.previsit_id == row.id))
            row.tc = ERASED_TC
            row.appointment_id = f"{ERASED_PREFIX}{row.id}"
            row.identifiers = {}
            row.appointment_time = None
            row.department = None
            row.doctor = None
            row.previous_context = None
            row.previous_context_at = None
            row.status = "empty"
            row.session_id = None
            row.content_json = None
            row.html = None
            row.patient_story = None
            row.patient_story_approved_at = None
            row.completion = None
            row.stopped_at = None
            row.patient_number = None
            row.doctor_code = None
            row.branch_code = None
            row.research_refs = None
            await db.flush()
            await audit.write(
                db,
                audit.ADMIN,
                actor_sub=actor[:128],
                actor_realm="system" if reason == "retention" else "cli",
                action=AUDIT_ERASED,
                target_type="previsit_record",
                target_id=str(row.id),
                details={"reason": reason, "revisions": int(blanked), "research_objects": research_here},
            )
            revisions += int(blanked)
            research += research_here
            logger.info("previsit_erased previsit_id=%s revisions=%d reason=%s", row.id, blanked, reason)
    except BaseException:
        # A failed statement has already ended the transaction, and its rollback puts the trigger back;
        # for any other failure the trigger is switched back on here, whatever the caller does next.
        with contextlib.suppress(DBAPIError):
            await db.execute(
                text("ALTER TABLE previsit_revision ENABLE TRIGGER previsit_revision_append_only")
            )
        raise
    await db.execute(text("ALTER TABLE previsit_revision ENABLE TRIGGER previsit_revision_append_only"))
    return ErasureReport(
        rows=len(rows), revisions=revisions, research_objects=research, previsit_ids=tuple(r.id for r in rows)
    )


async def erase_person(db: AsyncSession, storage: ObjectStorage, tc: str, *, actor: str) -> ErasureReport:
    """Blank every pre-visit of one person: the head rows, their revisions, the lookup tickets, and the
    research record and files the rows point to. One audit row per pre-visit records that it ran.

    What stays is a skeleton with no identifier and no content: row id, dates, department code, revision
    numbers and digests, red. The session ids are removed from the row and its history, so nothing links
    the person to the sessions' events any more. Runs in the caller's transaction; file deletion is not
    transactional, so a failed run is simply run again. See docs/contracts/previsit-sql.md."""
    tc_number.validate(tc)
    rows = list(
        (
            await db.execute(
                select(PrevisitRecord)
                .where(PrevisitRecord.tc == tc)
                .order_by(PrevisitRecord.id)
                .with_for_update()
                .execution_options(populate_existing=True)
            )
        ).scalars()
    )
    report = await _erase_rows(db, storage, rows, actor, "request")
    tickets = (await db.execute(delete(LookupTicket).where(LookupTicket.tc == tc))).rowcount
    return ErasureReport(
        rows=report.rows,
        revisions=report.revisions,
        research_objects=report.research_objects,
        lookup_tickets=int(tickets),
        previsit_ids=report.previsit_ids,
    )


async def apply_retention(
    db: AsyncSession, storage: ObjectStorage, retention_days: int | None, *, today: date | None = None
) -> int:
    """Blank the rows whose visit date is more than ``retention_days`` old, the same way as an erasure.
    ``None`` (the default of ``previsit.retention_days``) does nothing: rows are kept."""
    if retention_days is None:
        return 0
    cutoff = (today or utcnow().astimezone(TZ).date()) - timedelta(days=retention_days)
    rows = list(
        (
            await db.execute(
                select(PrevisitRecord)
                .where(PrevisitRecord.visit_date < cutoff, PrevisitRecord.tc != ERASED_TC)
                .order_by(PrevisitRecord.id)
                .with_for_update(skip_locked=True)
                .execution_options(populate_existing=True)
            )
        ).scalars()
    )
    return (await _erase_rows(db, storage, rows, "retention", "retention")).rows
