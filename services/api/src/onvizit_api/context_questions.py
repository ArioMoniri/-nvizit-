"""Previous-visit context questions in the booth (RB-46, owner decisions 73 and 74).

When the pre-visit row a session is bound to carries a previous-visit context, the booth asks a few
patient-specific questions from it (is a medicine named there still used, a follow-up on something noted
there, is an earlier health problem still there) and writes the confirmed answers back. The colleague
asks them through the hand-over device, because they have no clip.

* :func:`prepare` plans the questions once per session, in the background: the inference lane proposes,
  and the deterministic gate of :mod:`onvizit_protocols.context_questions` runs here again on the
  context as stored. With the lane down the medicine questions are still planned from the signed
  lexicon. No context, the cloud profile, mode ``off`` or no usable wording: no call and no row.
* :func:`next_question` hands out one question at a time, and only when :func:`may_ask` allows it:
  never during the red handling (RED core), never before an open red-flag or core question, within the count
  ceiling and the time budget.
* :func:`answer` records a reply. A tapped choice is confirmed at once; read words are shown back and
  count only after :func:`answer` is called with ``confirm``. The patient may skip any question and may
  ask why it is asked (a fixed line).
* :func:`outcome` is what the writer of the pre-visit puts into ``_onvizit.context_followups`` and adds
  to the fact sheet of the note and story lanes: confirmed answers only.

The questions and answers are stored in ``context_question`` on the pod. Audit rows, metrics and log
lines carry offsets, hashes, codes and counts: never a word of the context, a question or an answer.
"""

from __future__ import annotations

import logging
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from onvizit_obs import SafeError
from onvizit_protocols import context_questions as cq
from onvizit_protocols.context_questions import Asked, Candidate, Frames, InterviewGate
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api import audit, settings_store
from onvizit_api.canonical import iso, utcnow
from onvizit_api.chain import lock_chain
from onvizit_api.config import Settings
from onvizit_api.inference import InferenceClient
from onvizit_api.metrics import CONTEXT_QUESTIONS
from onvizit_api.models import ContextQuestion, PrevisitRecord

logger = logging.getLogger("onvizit.context_questions")

AUDIT_PLANNED = "context.questions_planned"
AUDIT_ASKED = "context.question_asked"
AUDIT_ANSWERED = "context.question_answered"
FRAMES_FILE = "context_questions_tr.yaml"
#: After this many "why are you asking?" the question is recorded as declined (owner decision 17).
MAX_WHY = 2
TERMINAL = frozenset({"confirmed", "skipped", "declined", "expired"})
CHOICES = ("yes", "no", "unknown")
#: Where a draft (unsigned) frames file may be used: never where patients are.
DRAFT_ENVS = frozenset({"test", "dev"})
_FRAMES: dict[str, tuple[float, Frames | None]] = {}


def not_found() -> SafeError:
    return SafeError("context_question_not_found", "Böyle bir soru yok.", status_code=404)


def conflict() -> SafeError:
    return SafeError("context_question_state", "Bu soru şu anda yanıtlanamaz.", status_code=409)


def frames_for(settings: Settings) -> Frames | None:
    """The fixed wording, or None when there is none to use: no file, a file that does not load, or a
    draft outside a test or development install (owner decision 80: new clinical wording is not spoken
    to a patient until a clinician signed it)."""
    path = settings.context_frames or (
        str(Path(settings.phrases_dir) / FRAMES_FILE) if settings.phrases_dir else ""
    )
    if not path:
        return None
    file = Path(path)
    try:
        mtime = file.stat().st_mtime
    except OSError:
        return None
    cached = _FRAMES.get(path)
    if cached is None or cached[0] != mtime:
        try:
            frames: Frames | None = cq.load_frames(file)
        except (OSError, cq.FramesError):
            logger.warning("context_frames_unusable")
            frames = None
        cached = _FRAMES[path] = (mtime, frames)
    frames = cached[1]
    if frames is not None and not frames.signed and settings.env not in DRAFT_ENVS:
        return None
    return frames


@dataclass(frozen=True)
class Knobs:
    mode: str
    disclosure: str
    max_questions: int
    time_budget_s: int
    colleague_mode: str
    colleague_name: str
    handover_line: str
    return_line: str


async def knobs(db: AsyncSession) -> Knobs:
    v = (await settings_store.snapshot(db)).values
    name = str(v["colleague.name"]).strip()
    return Knobs(
        mode=v["context.questions_mode"],
        disclosure=v["context.disclosure"],
        max_questions=int(v["context.max_questions"]),
        time_budget_s=int(v["context.time_budget_s"]),
        colleague_mode=v["colleague.mode"],
        colleague_name=name,
        handover_line=str(v["colleague.handover_line"]).replace("{colleague_name}", name),
        return_line=str(v["colleague.return_line"]).replace("{colleague_name}", name),
    )


async def bound_row(db: AsyncSession, session_id: uuid.UUID) -> PrevisitRecord | None:
    return (
        await db.execute(select(PrevisitRecord).where(PrevisitRecord.session_id == session_id))
    ).scalar_one_or_none()


async def rows_of(db: AsyncSession, session_id: uuid.UUID) -> list[ContextQuestion]:
    return list(
        (
            await db.execute(
                select(ContextQuestion)
                .where(ContextQuestion.session_id == session_id)
                .order_by(ContextQuestion.seq)
            )
        ).scalars()
    )


def asked_of(row: ContextQuestion, context: str) -> Asked:
    c = Candidate(
        row.kind,
        row.span_start,
        row.span_end,
        row.question_text,
        row.wording,
        None if row.wording == "open" else context[row.span_start : row.span_end],
        row.answer_type,
        row.step,
        tuple((int(s["start"]), int(s["end"])) for s in row.spans or []),
    )
    return Asked(
        row.question_id,
        c,
        row.state,
        row.status,
        row.answer_text or "",
        iso(row.asked_at) if row.asked_at else None,
        row.parent_id,
    )


def _identifiers(row: PrevisitRecord) -> list[str]:
    patient = (row.identifiers or {}).get("patient") if isinstance(row.identifiers, Mapping) else None
    patient = patient if isinstance(patient, Mapping) else {}
    return [str(v) for v in (patient.get("first_name"), patient.get("last_name"), row.tc) if v]


def _row(
    session_id: uuid.UUID,
    previsit_id: uuid.UUID,
    seq: int,
    question_id: str,
    c: Candidate,
    context: str,
    frames: Frames,
    run_id: str | None,
    parent_id: str | None = None,
) -> ContextQuestion:
    return ContextQuestion(
        session_id=session_id,
        previsit_id=previsit_id,
        seq=seq,
        question_id=question_id,
        parent_id=parent_id,
        kind=c.kind,
        step=c.step,
        wording=c.wording,
        answer_type=c.answer_type,
        span_start=c.start,
        span_end=c.end,
        spans=[{"start": s, "end": e} for s, e in c.spans],
        span_sha256=cq.sha256_text(context[c.start : c.end]),
        context_sha256=cq.sha256_text(context),
        question_text=c.text,
        text_sha256=cq.sha256_text(c.text),
        state="planned",
        why_count=0,
        run_id=run_id,
        validator=cq.VERSION,
        frames_version=frames.version,
        planned_at=utcnow(),
    )


async def prepare(
    db: AsyncSession,
    settings: Settings,
    inference: InferenceClient,
    session_id: uuid.UUID,
    *,
    department: str,
    complaint: str,
    told: list[str],
    topics: list[dict[str, Any]],
    language: str,
    consent: bool,
) -> dict[str, Any]:
    """Plan the context questions of a session, once. Returns ``{"status", "planned"}``; the status is a
    code (``planned``, ``already``, ``off``, ``no_frames``, ``no_context``, ``nothing``).

    Without a context this reads one row, calls nothing and writes nothing: the interview is the one of
    today."""
    if settings.deployment != "onprem":
        return {"status": "off", "planned": 0}
    frames = frames_for(settings)
    if frames is None:
        return {"status": "no_frames", "planned": 0}
    k = await knobs(db)
    if k.mode == "off" or k.max_questions <= 0 or language != "tr":
        return {"status": "off", "planned": 0}
    row = await bound_row(db, session_id)
    context = cq.flatten_context(row.previous_context) if row is not None else ""
    if row is None or not context:
        return {"status": "no_context", "planned": 0}
    await lock_chain(db, f"context-questions:{session_id}")
    existing = await rows_of(db, session_id)
    if existing:
        return {"status": "already", "planned": len(existing)}

    common = {
        "mode": k.mode,
        "disclosure": k.disclosure,
        "max_questions": k.max_questions,
        # A session is bound to its row only after the patient accepted the verification screen.
        "identity_confirmed": True,
    }
    res = await inference.context_questions(
        session_id,
        context_text=context,
        department=department,
        complaint=complaint,
        topics=topics,
        told_medicines=told,
        told_conditions=told,
        frames=frames.as_dict(),
        identifiers=_identifiers(row),
        language=language,
        deadline_ms=settings.context_questions_deadline_ms,
        consent=consent,
        **common,
    )
    proposed: list[Candidate] = []
    lane_ok = res.ok and isinstance((res.body or {}).get("questions"), list)
    if lane_ok:
        proposed = [Candidate.from_dict(q) for q in res.body["questions"] if isinstance(q, Mapping)]  # type: ignore[index]
    if not lane_ok:
        # The lane did not answer: the medicine questions need no model.
        proposed = cq.medicine_candidates(context, frames)
    if lane_ok and k.disclosure == "open":
        # The lane already folded the spans into open questions; they are checked as they are.
        kept = [c for c in proposed if c.wording == "open" and cq.reject_question(c, context, frames) is None]
        kept = kept[: k.max_questions]
    else:
        kept, _ = cq.select(
            proposed,
            context=context,
            frames=frames,
            told_medicines=told,
            told_conditions=told,
            told_text=" ".join([complaint, *told]),
            relevance_text=" ".join([department, complaint, *(str(t.get("label_tr") or "") for t in topics)]),
            **common,
        )
    run_id = str(res.run_id) if res.remote_run else None
    for n, c in enumerate(kept, start=1):
        db.add(_row(session_id, row.id, n * 10, f"cq-{n}", c, context, frames, run_id))
        CONTEXT_QUESTIONS.labels(outcome="planned", kind=c.kind).inc()
    await db.flush()
    await audit.write(
        db,
        audit.DATA_ACCESS,
        actor_sub="booth",
        actor_realm="system",
        action=AUDIT_PLANNED,
        target_type="session",
        target_id=str(session_id),
        details={
            "context_sha256": cq.sha256_text(context),
            "planned": len(kept),
            "kinds": sorted({c.kind for c in kept}),
            "mode": k.mode,
            "disclosure": k.disclosure,
            "lane": "ok" if lane_ok else "fallback",
            "frames": frames.version,
            "validator": cq.VERSION,
        },
    )
    logger.info(
        "context_questions_planned session_id=%s planned=%d lane_ok=%s", session_id, len(kept), lane_ok
    )
    return {"status": "planned" if kept else "nothing", "planned": len(kept)}


def _utterance(session_id: uuid.UUID, line_id: str, text: str, source: str, speaker: str) -> dict[str, Any]:
    """One spoken line (contract section 7.3). These lines have no clip: live speech, generic loop."""
    return {
        "id": line_id,
        "source": source,
        "text": text,
        "audio": {"kind": "live", "url": f"/api/v1/sessions/{session_id}/tts"},
        "mascot": {"state": "checking_notes" if source == "followup" else "speaking", "video_url": None},
        "interruptible": True,
        "speaker": speaker,
        "origin": "previous_context" if source == "followup" else "settings",
    }


def _payload(session_id: uuid.UUID, row: ContextQuestion, k: Knobs, remaining: int) -> dict[str, Any]:
    with_colleague = k.colleague_mode != "off"
    # Owner decisions 103, 104: the model phrased the question and it has no clip: Vela asks it, off
    # screen, in her on-prem voice; the hand-over and return lines are the host's.
    speaker = "vela"
    return {
        "question": {
            "id": row.question_id,
            "kind": row.kind,
            "step": row.step,
            "answer_type": row.answer_type,
            "choices": list(CHOICES) if row.answer_type == "yes_no" else ["no"],
            "skippable": True,
            "state": row.state,
            "speaker": speaker,
            "origin": "previous_context",
            "colleague": {"mode": k.colleague_mode, "name": k.colleague_name},
            "handover": _utterance(session_id, "cq-handover", k.handover_line, "signed", "viva")
            if with_colleague
            else None,
            "utterance": _utterance(session_id, row.question_id, row.question_text, "followup", speaker),
            "return": _utterance(session_id, "cq-return", k.return_line, "signed", "viva")
            if with_colleague
            else None,
        },
        "reason": None,
        "remaining": remaining,
    }


async def next_question(
    db: AsyncSession, settings: Settings, session_id: uuid.UUID, gate: InterviewGate
) -> dict[str, Any]:
    """The context question to ask now, with the hand-over and return lines, or ``question: null`` and
    the reason (a code). A question that is on screen is handed out again unchanged."""
    none = {"question": None, "remaining": 0}
    if settings.deployment != "onprem":
        return {**none, "reason": "off"}
    k = await knobs(db)
    await lock_chain(db, f"context-questions:{session_id}")
    rows = await rows_of(db, session_id)
    if not rows:
        return {**none, "reason": "none_planned"}
    waiting = [r for r in rows if r.state == "planned"]
    current = next((r for r in rows if r.state in ("asked", "heard")), None)
    asked = [r for r in rows if r.asked_at is not None]
    first = min((r.asked_at for r in asked if r.asked_at is not None), default=None)
    elapsed = (utcnow() - first).total_seconds() if first is not None else 0.0
    reason = cq.may_ask(
        gate,
        mode=k.mode,
        # A question that is already on screen may be shown again; only a new one needs room.
        asked=len(asked) - (1 if current is not None else 0),
        max_questions=k.max_questions,
        elapsed_s=0.0 if current is not None else elapsed,
        time_budget_s=float(k.time_budget_s),
    )
    if reason is not None:
        if reason in ("count_budget", "time_budget", "off"):
            for r in waiting:
                r.state = "expired"
                CONTEXT_QUESTIONS.labels(outcome="expired", kind=r.kind).inc()
        CONTEXT_QUESTIONS.labels(outcome=f"refused_{reason}", kind="none").inc()
        return {**none, "reason": reason, "remaining": len(waiting)}
    if current is None:
        if not waiting:
            return {**none, "reason": "done"}
        current = waiting[0]
        current.state = "asked"
        current.asked_at = utcnow()
        CONTEXT_QUESTIONS.labels(outcome="asked", kind=current.kind).inc()
        await audit.write(
            db,
            audit.DATA_ACCESS,
            actor_sub="booth",
            actor_realm="system",
            action=AUDIT_ASKED,
            target_type="session",
            target_id=str(session_id),
            details=_audit(current),
        )
    await db.flush()
    return _payload(session_id, current, k, len([r for r in rows if r.state == "planned"]))


def _audit(row: ContextQuestion) -> dict[str, Any]:
    """Which span led to which question: offsets and hashes, no text."""
    return {
        "question_id": row.question_id,
        "kind": row.kind,
        "step": row.step,
        "wording": row.wording,
        "source": {"start": row.span_start, "end": row.span_end, "sha256": row.span_sha256},
        "context_sha256": row.context_sha256,
        "text_sha256": row.text_sha256,
        "state": row.state,
        "status": row.status if row.state == "confirmed" else None,
        "validator": row.validator,
        "frames": row.frames_version,
    }


async def answer(
    db: AsyncSession,
    settings: Settings,
    session_id: uuid.UUID,
    question_id: str,
    *,
    action: str,
    choice: str | None = None,
    text: str | None = None,
) -> dict[str, Any]:
    """Record what the patient did with a question on screen. ``action``: ``answer`` (a tapped ``choice``
    or typed or spoken ``text``), ``confirm`` or ``reject`` (of the reading shown back), ``skip``, ``why``.

    Nothing is written into the pre-visit from here; only a ``confirmed`` row is ever read by
    :func:`outcome`."""
    frames = frames_for(settings)
    if settings.deployment != "onprem" or frames is None:
        raise not_found()
    await lock_chain(db, f"context-questions:{session_id}")
    rows = await rows_of(db, session_id)
    row = next((r for r in rows if r.question_id == question_id), None)
    if row is None:
        raise not_found()
    if row.state not in ("asked", "heard"):
        raise conflict()
    record = await bound_row(db, session_id)
    context = cq.flatten_context(record.previous_context) if record is not None else ""
    if cq.sha256_text(context) != row.context_sha256:
        raise conflict()  # the context under the question changed: it is no longer grounded
    asked = asked_of(row, context)
    out: dict[str, Any] = {"id": question_id, "understood": True, "needs_confirmation": False, "why": None}

    if action == "answer" and choice is None and text is not None and cq.is_objection(text):
        action = "why"
    if action == "why":
        row.why_count += 1
        CONTEXT_QUESTIONS.labels(outcome="why", kind=row.kind).inc()
        if row.why_count >= MAX_WHY:
            row.state, row.status, row.answer_text, row.answered_at = "declined", None, None, utcnow()
        else:
            # Said live after a model-phrased question: Vela's, like the question (owner decision 103).
            out["why"] = _utterance(session_id, "cq-why", frames.why, "signed", "vela")
    elif action == "skip":
        row.state, row.status, row.answer_text, row.answered_at = "skipped", None, None, utcnow()
    elif action == "reject" and row.state == "heard":
        row.state, row.status, row.answer_text = "asked", None, None
    elif action == "confirm" and row.state == "heard" and row.status is not None:
        row.state, row.answered_at = "confirmed", utcnow()
    elif action == "answer" and row.state == "asked":
        reading = cq.read_answer(asked.candidate, choice=choice, text=text)
        if reading is None:
            out["understood"] = False
        else:
            row.status, row.answer_text = reading.status, reading.said or None
            if reading.confirmed:
                row.state, row.answered_at = "confirmed", utcnow()
            else:
                row.state = "heard"
                out["needs_confirmation"] = True
                out["reading"] = {"status": reading.status, "said": reading.said}
    else:
        raise conflict()

    if row.state in TERMINAL:
        CONTEXT_QUESTIONS.labels(outcome=row.state, kind=row.kind).inc()
        await audit.write(
            db,
            audit.DATA_ACCESS,
            actor_sub="booth",
            actor_realm="system",
            action=AUDIT_ANSWERED,
            target_type="session",
            target_id=str(session_id),
            details=_audit(row),
        )
    elif row.state == "heard":
        CONTEXT_QUESTIONS.labels(outcome="heard", kind=row.kind).inc()
    # A condition the patient says is still there may be followed by its relation to today's complaint,
    # in the patient's own words only.
    if (
        row.state == "confirmed"
        and row.kind == cq.CONDITION
        and row.step == "status"
        and row.wording != "open"
        and row.status == "ongoing"
        and record is not None
        and not any(r.parent_id == row.question_id for r in rows)
    ):
        relation = cq.relation_question(asked.candidate, frames)
        if cq.reject_question(relation, context, frames) is None:
            db.add(
                _row(
                    session_id,
                    record.id,
                    row.seq + 1,
                    f"{row.question_id}r",
                    relation,
                    context,
                    frames,
                    row.run_id,
                    parent_id=row.question_id,
                )  # fmt: skip
            )
            CONTEXT_QUESTIONS.labels(outcome="planned", kind=relation.kind).inc()
    await db.flush()
    out["state"] = row.state
    return out


@dataclass(frozen=True)
class Outcome:
    """What the pre-visit writer takes from the context questions of a session."""

    #: ``_onvizit.context_followups``; None when the session had no context questions (nothing is added).
    block: dict[str, Any] | None
    #: Facts and fixed lines to append to the fact sheet of the note (doctor) and story (patient) lanes.
    doctor: dict[str, list[dict[str, Any]]]
    patient: dict[str, list[dict[str, Any]]]


EMPTY = Outcome(None, {"facts": [], "templates": []}, {"facts": [], "templates": []})


async def outcome(db: AsyncSession, settings: Settings, session_id: uuid.UUID) -> Outcome:
    """The confirmed answers of a session, for the form JSON and the fact sheet. Unconfirmed, skipped and
    declined questions add nothing but their audit entry."""
    frames = frames_for(settings)
    if settings.deployment != "onprem" or frames is None:
        return EMPTY
    rows = await rows_of(db, session_id)
    record = await bound_row(db, session_id)
    if not rows or record is None:
        return EMPTY
    context = cq.flatten_context(record.previous_context)
    # A question whose context changed under it is no longer grounded: it is left out.
    digest = cq.sha256_text(context)
    asked = [asked_of(r, context) for r in rows if r.context_sha256 == digest]
    if not asked:
        return EMPTY
    k = await knobs(db)
    return Outcome(
        cq.outcome_block(context, asked, mode=k.mode, disclosure=k.disclosure),
        cq.fact_sheet_additions(context, asked, frames, voice="doctor"),
        cq.fact_sheet_additions(context, asked, frames, voice="patient"),
    )


def apply_block(content: dict[str, Any], block: dict[str, Any] | None) -> dict[str, Any]:
    """``content`` (the form JSON) with the block under ``_onvizit.context_followups``. With no block
    the content is returned as it is, byte for byte."""
    if block is None:
        return content
    return {**content, "_onvizit": {**(content.get("_onvizit") or {}), "context_followups": block}}
