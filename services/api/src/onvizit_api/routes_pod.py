"""Booth endpoints of the pod only (docs/contracts/onprem-v1.md, sections 4.3, 5.4 and 10.6): a session
started from a lookup ticket, the read-back and approval of the patient story, and the story read aloud
for research.

It also answers the two booth paths that the patient web server answers itself in the cloud and that the
static booth on the pod sends to this api through the gateway: ``POST /api/v1/tts`` (speech of a text,
for the session of the booth cookie) and ``GET /api/v1/clips/<sha>.mp3`` (the clip, from the speech
service). Without them the booth on the pod hears nothing.

This router is mounted in the on-prem profile and nowhere else, in front of the booth router. There
``POST /booth/sessions`` with a ``lookup_id`` starts a session from a lookup ticket; any other body is
handed to the staff-started route unchanged (the fallback when the appointment service is down). In
the cloud profile this router does not exist and that path is the staff-started route alone.
"""

from __future__ import annotations

import re
import uuid
from typing import Annotated, Any

from fastapi import APIRouter, BackgroundTasks, Body, File, Form, Request, Response, UploadFile, status
from fastapi.exceptions import RequestValidationError
from onvizit_obs import SafeError
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from onvizit_api import booth_phrase_clips, languages, research_story, research_timing
from onvizit_api.booth_lookup import LookupLimits, RateLimiter
from onvizit_api.booth_service import BoothService, not_found
from onvizit_api.canonical import iso, utcnow
from onvizit_api.deps import (
    booth_cookie_session,
    booth_guard,
    issue_cookie,
    kiosk_id,
    services,
    set_booth_cookie,
    tx,
)
from onvizit_api.previsit_flow import PrevisitFlow
from onvizit_api.routes_booth import booth
from onvizit_api.routes_booth import start_session as staff_start_session
from onvizit_api.schemas import (
    SessionState,
    SpeechBody,
    SpeechClip,
    StartSession,
    StoryDecisionBody,
    StoryView,
    TicketSessionBody,
    TicketSessionCreated,
)

router = APIRouter(prefix="/api/v1", tags=["booth"])

_CLIP_FILE = re.compile(r"^[0-9a-f]{64}\.mp3$")
#: Headers of the speech service's clip answer passed on to the booth (cache rules and validators).
_CLIP_HEADERS = ("content-type", "content-length", "cache-control", "etag")


def clip_not_found() -> SafeError:
    """A clip the speech service does not hold (not a session problem: the booth falls back to live
    speech)."""
    return SafeError("clip_not_found", "Ses dosyası bulunamadı.", status_code=404)


_RANGE = re.compile(r"^bytes=(\d*)-(\d*)$")


def _clip_answer(answer: Any, request: Request) -> Response:
    """The speech service's clip answer passed on to the booth, with byte ranges: WebKit (Safari, iOS) plays
    an audio element only from a server that answers ``Range`` with 206, so every clip answer says
    ``Accept-Ranges: bytes`` and a single range is served as 206 (416 when it lies past the end)."""
    if answer.status_code not in (200, 304):
        raise clip_not_found()
    headers = {h: answer.headers[h] for h in _CLIP_HEADERS if h in answer.headers}
    headers["accept-ranges"] = "bytes"
    if answer.status_code == 304:
        return Response(b"", 304, headers)
    body: bytes = answer.content
    size = len(body)
    found = _RANGE.match((request.headers.get("range") or "").strip())
    if found is None or not (found.group(1) or found.group(2)):
        headers["content-length"] = str(size)
        return Response(body, 200, headers)
    first, last = found.group(1), found.group(2)
    if first:
        start, end = int(first), (min(int(last), size - 1) if last else size - 1)
    else:  # a suffix range: the last N bytes
        start, end = max(size - int(last), 0), size - 1
    if start >= size or start > end:
        headers.pop("content-length", None)
        headers["content-range"] = f"bytes */{size}"
        return Response(b"", 416, headers)
    headers["content-range"] = f"bytes {start}-{end}/{size}"
    headers["content-length"] = str(end - start + 1)
    return Response(body[start : end + 1], 206, headers)


@router.post("/tts", response_model=SpeechClip)
async def post_booth_tts(body: SpeechBody, request: Request) -> dict[str, str]:
    """Speech of a booth text for the session of the booth cookie: the cloud booth's web server route,
    answered here on the pod. The same rules as ``POST /sessions/{id}/tts``: a signed static text is
    spoken without the AI consent, any other text only with it."""
    session_id = await booth_cookie_session(request)
    async with tx(request) as db:
        text, language = await booth(request).session_speech(db, session_id, body.text_tr)
        return await booth(request).speak(
            db, session_id, text, language, live=body.live, speaker=body.speaker
        )


@router.get("/clips/{file}")
async def get_booth_clip(file: str, request: Request) -> Response:
    """A clip of the speech service for a booth with a live session cookie (the cloud web server's clip
    route, answered here on the pod)."""
    if not _CLIP_FILE.match(file):
        raise clip_not_found()
    await booth_cookie_session(request)
    answer = await services(request).inference.clip(file, request.headers.get("if-none-match"))
    if answer is None:
        raise SafeError(
            "voice_unavailable", "Ses dosyası şu anda alınamıyor.", status_code=503, retryable=True
        )
    return _clip_answer(answer, request)


#: The T.C. screen's clips are limited per kiosk (a screen says at most a few lines a minute).
PHRASE_LIMITS = LookupLimits(
    ticket_ttl_s=0, per_kiosk_per_min=30, per_kiosk_per_hour=600, global_per_min=1200
)
_phrase_calls = RateLimiter()


@router.get("/booth/phrase-clips/{key}")
async def get_booth_phrase_clip(key: str, request: Request, language: str = "tr") -> Response:
    """The stored clip of one signed line of the T.C. screen, by phrase key, before any session (#425).
    No session, no free text and no speech synthesis: a key that is not one of those lines, or whose clip
    is not on this pod, answers 404 (``booth_phrase_clips``). Limited per kiosk."""
    svc = services(request)
    if _phrase_calls.acquire(kiosk_id(request), utcnow().timestamp(), PHRASE_LIMITS) is not None:
        raise SafeError("rate_limited", "Çok fazla istek. Lütfen biraz bekleyin.", status_code=429)
    sha = booth_phrase_clips.clip_of(svc.settings, svc.catalogue, key, language)
    if sha is None:
        raise clip_not_found()
    answer = await svc.inference.clip(f"{sha}.mp3", request.headers.get("if-none-match"))
    if answer is None:
        raise SafeError(
            "voice_unavailable", "Ses dosyası şu anda alınamıyor.", status_code=503, retryable=True
        )
    return _clip_answer(answer, request)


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
            consent_sha256=body.consent_sha256,
        )
        token = await issue_cookie(db, sid)
    set_booth_cookie(response, token, settings.cookie_secure, settings.idle_minutes * 60)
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
