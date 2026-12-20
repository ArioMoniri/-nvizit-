"""Booth endpoints of the previous-visit context questions (RB-46; docs/contracts/onprem-v1.md §13).

On-prem profile only: in the cloud profile ``prepare`` and ``next`` answer "off" without reading or
writing anything, and there is no question to answer.
"""

from __future__ import annotations

import uuid
from typing import Any, Literal

from fastapi import APIRouter, BackgroundTasks, Request, status
from onvizit_protocols.context_questions import InterviewGate
from pydantic import BaseModel, Field, model_validator

from onvizit_api import consent, context_questions
from onvizit_api.booth_service import RED_SCREENS, BoothService, Loaded
from onvizit_api.deps import booth_guard, services, tx
from onvizit_api.engine_adapter import catalogue, department_code, eligible_ids, get
from onvizit_api.schemas import Strict

router = APIRouter(prefix="/api/v1", tags=["booth"])
ASKING = frozenset({"question", "confirm", "summary"})


class Utterance(BaseModel):
    id: str
    source: Literal["signed", "followup"]
    text: str
    audio: dict[str, Any]
    mascot: dict[str, Any]
    interruptible: bool
    speaker: Literal["viva", "vida", "vela"]
    origin: Literal["previous_context", "settings"]


class ContextQuestionOut(BaseModel):
    id: str
    kind: Literal["medicine_still_used", "followup_on_mention", "past_condition_relation"]
    step: Literal["status", "relation"]
    answer_type: Literal["yes_no", "short_text"]
    choices: list[Literal["yes", "no", "unknown"]]
    skippable: bool
    state: str
    speaker: Literal["viva", "vida", "vela"]
    origin: Literal["previous_context"]
    colleague: dict[str, str]
    handover: Utterance | None
    utterance: Utterance
    return_: Utterance | None = Field(alias="return")

    model_config = {"populate_by_name": True}


class ContextNext(BaseModel):
    question: ContextQuestionOut | None
    #: Why nothing is asked now (a code), or null.
    reason: str | None
    remaining: int


class ContextPrepared(BaseModel):
    status: Literal["accepted"]


class ContextAnswerBody(Strict):
    action: Literal["answer", "confirm", "reject", "skip", "why"]
    choice: Literal["yes", "no", "unknown"] | None = None
    text: str | None = Field(default=None, min_length=1, max_length=500)

    @model_validator(mode="after")
    def _shape(self) -> ContextAnswerBody:
        given = (self.choice is not None) + (self.text is not None)
        if (self.action == "answer") != (given == 1):
            raise ValueError("an answer carries a choice or a text; any other action carries neither")
        return self


class ContextAnswerResult(BaseModel):
    id: str
    state: str
    understood: bool
    needs_confirmation: bool
    reading: dict[str, str] | None = None
    why: Utterance | None = None


def interview_gate(booth: BoothService, loaded: Loaded) -> InterviewGate:
    """Where the interview stands. Fail-safe: an eligible item whose tier is not known counts as a core
    question that is still open, so a context question never jumps ahead of it."""
    state = loaded.state
    screen = get(state, "screen")
    eligible = set(eligible_ids(state))
    dept = department_code(state) or ""
    specs = {c["item_id"]: c for c in catalogue(booth.s.registry, dept, sorted(eligible))} if dept else {}
    return InterviewGate(
        # The question phase, or the moment after its last question and before the patient approves
        # the summary: the context questions are part of what the summary shows.
        interviewing=screen in ASKING and not (loaded.closed or loaded.signed),
        # Owner decision 1: a red finding only latches the red column and every patient gets the full
        # interview. So "red" here is the red handling on screen (the RED core and its closing screen);
        # a red session that goes on with the interview gets these questions after its own, like any other.
        red=screen in RED_SCREENS,
        red_core=screen == "red_core",
        red_flag_open=any(specs.get(i, {}).get("red_flag", True) for i in eligible),
        core_open=any(specs.get(i, {}).get("tier") not in ("T2", "T3") for i in eligible),
        language=booth.language_of(loaded),
    )


@router.post(
    "/sessions/{session_id}/context-questions/prepare",
    response_model=ContextPrepared,
    status_code=status.HTTP_202_ACCEPTED,
)
async def prepare_context_questions(
    session_id: uuid.UUID, request: Request, background: BackgroundTasks
) -> dict[str, str]:
    """Plan the context questions of this session in the background (the booth calls it once the opening
    complaint is known and waits for nothing). Without a previous-visit context nothing happens."""
    await booth_guard(request, session_id)
    svc = services(request)
    booth = BoothService(svc)
    async with tx(request) as db:
        loaded = await booth.load_open(db, session_id)
        if svc.settings.deployment != "onprem":
            return {"status": "accepted"}
        complaint = await booth.narrative_text(db, loaded)
        allowed = consent.AI_CROSS_BORDER in await booth.scopes(db, session_id)
    dept = department_code(loaded.state) or ""
    topics = [
        {"topic_id": c["item_id"], "label_tr": c.get("label_tr", "")}
        for c in (catalogue(svc.registry, dept, []) if dept else [])
        if c.get("label_tr")
    ][:200]
    language = booth.language_of(loaded)

    async def run() -> None:
        async with svc.sessionmaker() as db, db.begin():
            await context_questions.prepare(
                db,
                svc.settings,
                svc.inference,
                session_id,
                department=dept,
                complaint=complaint,
                told=[complaint] if complaint.strip() else [],
                topics=topics,
                language=language,
                consent=allowed,
            )

    background.add_task(run)
    return {"status": "accepted"}


@router.get("/sessions/{session_id}/context-questions/next", response_model=ContextNext)
async def next_context_question(session_id: uuid.UUID, request: Request) -> dict[str, Any]:
    """The context question to ask now with its hand-over and return lines, or ``question: null``. Never
    during the red handling and never before an open red-flag or core question."""
    await booth_guard(request, session_id)
    svc = services(request)
    booth = BoothService(svc)
    async with tx(request) as db:
        loaded = await booth.load_open(db, session_id)
        return await context_questions.next_question(
            db, svc.settings, session_id, interview_gate(booth, loaded)
        )


@router.post("/sessions/{session_id}/context-questions/{question_id}", response_model=ContextAnswerResult)
async def answer_context_question(
    session_id: uuid.UUID, question_id: str, body: ContextAnswerBody, request: Request
) -> dict[str, Any]:
    """Answer, confirm, reject, skip or ask "why" for the context question on screen."""
    await booth_guard(request, session_id)
    svc = services(request)
    async with tx(request) as db:
        await BoothService(svc).load_open(db, session_id)
        return await context_questions.answer(
            db,
            svc.settings,
            session_id,
            question_id[:16],
            action=body.action,
            choice=body.choice,
            text=body.text,
        )
