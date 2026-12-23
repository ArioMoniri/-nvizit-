"""Booth endpoints of the pod only (docs/contracts/onprem-v1.md, sections 4.3, 5.4 and 10.6): a session
started from a lookup ticket, the read-back and approval of the patient story, and the story read aloud
for research.

This router is mounted in the on-prem profile and nowhere else, in front of the booth router. There
``POST /booth/sessions`` with a ``lookup_id`` starts a session from a lookup ticket; any other body is
handed to the staff-started route unchanged (the fallback when the appointment service is down). In
the cloud profile this router does not exist and that path is the staff-started route alone.
"""

from __future__ import annotations

import uuid
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Body, File, Form, Request, Response, UploadFile, status
from fastapi.exceptions import RequestValidationError
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from onvizit_api import languages, research_story, research_timing
from onvizit_api.booth_service import BoothService, not_found
from onvizit_api.canonical import iso
from onvizit_api.deps import (
    booth_cookie_secure,
    booth_guard,
    issue_cookie,
    kiosk_id,
    services,
    set_booth_cookie,
    tx,
)
from onvizit_api.previsit_flow import PrevisitFlow
from onvizit_api.routes_booth import start_session as staff_start_session
from onvizit_api.schemas import (
    SessionState,
    StartSession,
    StoryDecisionBody,
    StoryView,
    TicketSessionBody,
    TicketSessionCreated,
)

router = APIRouter(prefix="/api/v1", tags=["booth"])


def _flow(request: Request) -> PrevisitFlow:
    flow = services(request).previsit
    if flow is None:
        raise not_found()
    return flow


def _parsed[T: BaseModel](model: type[T], payload: dict[str, Any]) -> T:
    try:
        return model.model_validate(payload)
    except ValidationError as exc:
        # The same 422 a typed body gives; the input is left out of the answer and of every log.
        errors = [{**e, "loc": ("body", *e["loc"]), "input": None} for e in exc.errors(include_url=False)]
        raise RequestValidationError(errors) from None


@router.post("/booth/sessions", status_code=status.HTTP_201_CREATED, response_model=TicketSessionCreated)
async def start_session_from_lookup(
    request: Request,
    response: Response,
    payload: Annotated[dict[str, Any], Body()],
) -> dict[str, Any]:
    """The patient confirmed the verification screen: a session for the chosen appointment, bound to
    that appointment's pre-visit row (body: ``TicketSessionBody``). The kiosk that looked the person up
    is the credential. Name, sex, age, department and doctor are taken from the appointment and are not
    asked. A body without ``lookup_id`` is the staff-started session of the cloud contract."""
    if "lookup_id" not in payload:
        return await staff_start_session(_parsed(StartSession, payload), request, response)
    body = _parsed(TicketSessionBody, payload)
    svc = services(request)
    settings = svc.settings
    # Site N6: a language that is not offered here starts the session in Turkish, and the answer says so
    # (the booth then tells the patient), instead of refusing after the lookup.
    language, fallback = body.language, None
    if language not in languages.enabled(svc.registry, settings):
        language, fallback = "tr", body.language
    async with tx(request) as db:
        sid, resume_until, state, resumed = await _flow(request).start_from_ticket(
            BoothService(services(request)),
            db,
            kiosk_id(request),
            body.lookup_id,
            body.choice_id,
            on_existing=body.on_existing,
            language=language,
            mode=body.mode,
        )
        token = await issue_cookie(db, sid)
    set_booth_cookie(response, token, booth_cookie_secure(request), settings.idle_minutes * 60)
    return {
        "session_id": str(sid),
        "resume_until": iso(resume_until),
        "state": state,
        "resumed": resumed,
        "language_fallback": fallback,
    }


@router.get("/sessions/{session_id}/story", response_model=StoryView)
async def get_story(session_id: uuid.UUID, request: Request) -> dict[str, Any]:
    """The patient's story, ready to be read back once the questions are done. 409 ``story_not_ready``
    before that; 404 for a session that was not started from a lookup."""
    await booth_guard(request, session_id)
    async with tx(request) as db:
        return await _flow(request).story(BoothService(services(request)), db, session_id)


@router.post("/sessions/{session_id}/story/decision", response_model=SessionState)
async def post_story_decision(
    session_id: uuid.UUID, body: StoryDecisionBody, request: Request
) -> dict[str, Any]:
    """The patient approved the story they heard, or finished without approving. 409
    ``story_changed`` when ``story_sha256`` is no longer the story (a fact was corrected since)."""
    await booth_guard(request, session_id)
    svc = BoothService(services(request))
    async with tx(request) as db:
        loaded, triage_before, screen_before = await _flow(request).decide(
            svc, db, session_id, body.decision, body.story_sha256
        )
        return await svc.finish(db, loaded, triage_before, screen_before)


@router.post("/sessions/{session_id}/research/story-chunks", status_code=status.HTTP_202_ACCEPTED)
async def post_story_chunk(
    session_id: uuid.UUID,
    request: Request,
    background: BackgroundTasks,
    audio: Annotated[UploadFile, File()],
    withdrawal_code: Annotated[str, Form(min_length=4, max_length=32)],
    story_sha256: Annotated[str, Form(pattern=r"^[0-9a-f]{64}$")],
    n: Annotated[int, Form(ge=1, le=research_story.MAX_CHUNKS)],
    stt_words: Annotated[str | None, Form(max_length=40_000)] = None,
    words_read: Annotated[int | None, Form(ge=0, le=research_timing.MAX_STT_WORDS)] = None,
) -> dict[str, bool]:
    """One sentence of the story the patient read aloud (16 kHz mono WAV), after they joined the research
    (section 4.3), kept as recorded after the answer. Optional (RB-64): ``stt_words``, the STT relay's word
    times the booth received for the take (JSON), and ``words_read``, how many of the sentence's words
    were read when the patient stopped mid-sentence."""
    await booth_guard(request, session_id)
    svc = BoothService(services(request))
    heard = research_story.parse_stt_words(stt_words)
    data = await audio.read(svc.s.settings.max_audio_bytes + 1)
    async with tx(request) as db:
        job = await research_story.accept_chunk(
            _flow(request),
            svc,
            db,
            session_id,
            withdrawal_code,
            story_sha256,
            n,
            data,
            audio.content_type or "",
            stt_words=heard,
            words_read=words_read,
        )
    background.add_task(research_story.process_chunk, svc.s, job)
    return {"accepted": True}


class StoryAlignBody(BaseModel):
    """``POST /sessions/{id}/research/story-align`` (RB-64): the live word times of one sentence."""

    model_config = ConfigDict(extra="forbid")
    story_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    n: int = Field(ge=1, le=research_story.MAX_CHUNKS)
    duration_ms: int = Field(ge=0, le=600_000)
    stt_words: list[dict[str, Any]] | None = Field(default=None, max_length=research_timing.MAX_STT_WORDS)
    words_read: int | None = Field(default=None, ge=0, le=research_timing.MAX_STT_WORDS)


@router.post("/sessions/{session_id}/research/story-align")
async def post_story_align(session_id: uuid.UUID, request: Request, body: StoryAlignBody) -> dict[str, Any]:
    """The word times of sentence ``n`` for the booth's live highlight while it is read (RB-64): from the
    STT word times the booth has so far, else shared out over ``duration_ms``. Nothing is stored."""
    await booth_guard(request, session_id)
    svc = BoothService(services(request))
    async with tx(request) as db:
        return await research_story.align_live(
            _flow(request),
            svc,
            db,
            session_id,
            body.story_sha256,
            body.n,
            body.duration_ms,
            body.stt_words,
            body.words_read,
        )
