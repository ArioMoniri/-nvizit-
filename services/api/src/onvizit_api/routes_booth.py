"""Booth endpoints (docs/contracts/api.md §Booth)."""

from __future__ import annotations

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, BackgroundTasks, File, Form, Query, Request, Response, UploadFile, status
from onvizit_obs import SafeError

from onvizit_api import answerer as answerer_view
from onvizit_api import (
    consent,
    consent_texts,
    hearing_events,
    languages,
    metrics,
    patient_records,
    research,
    research_readalong,
    traces,
)
from onvizit_api.booth_service import BoothService, conflict, not_found
from onvizit_api.canonical import iso, utcnow
from onvizit_api.deps import (
    booth_cookie_secure,
    booth_guard,
    booth_token,
    clear_booth_cookie,
    destroy_cookies,
    end_booth_cookie,
    issue_cookie,
    kiosk_id,
    services,
    set_booth_cookie,
    staff_principal,
    tx,
)
from onvizit_api.engine_adapter import departments_list
from onvizit_api.metrics import ANSWER_NEXT_QUESTION
from onvizit_api.projections import get_projection
from onvizit_api.schemas import (
    AnswerBody,
    AnswererAppointmentBody,
    AnswererBody,
    ApproveBody,
    BoothReset,
    ClarifyBody,
    ClarifyStep,
    ConfirmationsBody,
    ConfirmationsState,
    ConsentBody,
    CorrectAnswerBody,
    Department,
    DepartmentBody,
    DoneResult,
    FinishEarlyBody,
    IntakeRecordingResult,
    InterpretBody,
    InterpretResult,
    Language,
    LineReportBody,
    LocaliseBody,
    LookupBody,
    LookupResponse,
    ModeBody,
    NarrativeBody,
    PatientRecords,
    Phrases,
    ReadbackResult,
    ResearchBody,
    ResearchPassageResult,
    ResearchResult,
    ResearchWithdrawBody,
    SessionCreated,
    SessionState,
    SignatureBody,
    SignatureResult,
    SiteAskBody,
    SpeechBody,
    SpeechClip,
    StaffSummary,
    StartSession,
    Strict,
    SummaryEditBody,
    TimingsBody,
    WarmResult,
    WithdrawBody,
)

router = APIRouter(prefix="/api/v1", tags=["booth"])
STAFF_ROLES = ("booth_staff",)


def booth(request: Request) -> BoothService:
    return BoothService(services(request))


def cookie_age(request: Request) -> int:
    return services(request).settings.idle_minutes * 60


@router.get("/booth/departments", response_model=list[Department])
async def list_departments(request: Request) -> list[dict[str, Any]]:
    return departments_list(services(request).registry)


@router.get("/booth/languages", response_model=list[Language])
async def list_languages(request: Request) -> list[dict[str, Any]]:
    """Patient languages offered now, in the order tr, en, ar, ru."""
    svc = services(request)
    return languages.listing(svc.registry, svc.settings)


#: ``lang`` of the booth text endpoints: the four patient languages, declared in the schema only. The check
#: stays the endpoint's own, so a code that is not offered right now (or not a code) keeps answering 422
#: ``language_unavailable``, which the booth falls back to Turkish on.
BoothLang = Annotated[str, Query(json_schema_extra={"enum": list(languages.ORDER)})]
LANG_ERRORS: dict[int | str, dict[str, Any]] = {
    422: {"description": "language_unavailable: the language is not offered on this booth right now"},
}


@router.get(
    "/booth/phrases",
    response_model=Phrases,
    responses={**LANG_ERRORS, 503: {"description": "phrases_unavailable: the texts could not be read"}},
)
async def booth_phrases(request: Request, lang: BoothLang = "tr") -> dict[str, Any]:
    """Assistant phrases for the chat-style booth, ``{id: text}`` in ``lang`` (spoken via POST /tts)."""
    svc = services(request)
    if lang not in languages.enabled(svc.registry, svc.settings):
        raise SafeError("language_unavailable", "Bu dil şu anda kullanılamıyor.", status_code=422)
    try:
        found = languages.phrases(svc.settings, lang)
    except (OSError, ValueError):
        raise SafeError("phrases_unavailable", "Metinler şu anda yüklenemedi.", status_code=503) from None
    return {"lang": lang, "phrases": found}


@router.get(
    "/booth/consent-texts",
    responses={
        **LANG_ERRORS,
        503: {"description": "consent_texts_unavailable: the consent texts are missing or unreadable"},
    },
)
async def booth_consent_texts(request: Request, lang: BoothLang = "tr") -> dict[str, Any]:
    """The consent texts this booth shows in ``lang``, by sha256 (``{"terms_version", "text_sha256":
    {scope: sha256}}``): the only hashes ``POST /sessions/{id}/consent`` accepts. Scripted clients (the
    go-live check) consent with these, never a placeholder of their own."""
    svc = services(request)
    if lang not in languages.enabled(svc.registry, svc.settings):
        raise SafeError("language_unavailable", "Bu dil şu anda kullanılamıyor.", status_code=422)
    try:
        return consent_texts.shown(svc.settings, lang)
    except (OSError, ValueError):
        raise SafeError(
            "consent_texts_unavailable", "Onay metinleri şu anda yüklenemedi.", status_code=503
        ) from None


@router.post("/booth/lookup", response_model=LookupResponse)
async def booth_lookup(body: LookupBody, request: Request) -> dict[str, Any]:
    """TC in, today's appointment(s) out for the verification screen (onprem-v1 section 5.3). No second
    factor and nothing masked, by owner decision; the limits are per kiosk. The number comes in the body
    only and is never part of the answer."""
    return await services(request).lookup.lookup(kiosk_id(request), body.tc.get_secret_value())


@router.post("/booth/lookup/{lookup_id}/reject", status_code=status.HTTP_204_NO_CONTENT)
async def booth_lookup_reject(lookup_id: uuid.UUID, request: Request) -> Response:
    """ "This is not me" on the verification screen: the ticket is deleted, nothing is created."""
    await services(request).lookup.reject(kiosk_id(request), lookup_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/sessions/{session_id}/red/acknowledge", response_model=SessionState)
async def acknowledge_red(session_id: uuid.UUID, request: Request) -> dict[str, Any]:
    """Staff action: the staff JWT is the credential (the booth cookie is not required)."""
    staff = await staff_principal(request, *STAFF_ROLES)
    async with tx(request) as db:
        return await booth(request).acknowledge_red(db, session_id, staff.sub)


@router.post("/sessions/{session_id}/red/core/stop", response_model=SessionState)
async def stop_red_core(session_id: uuid.UUID, request: Request) -> dict[str, Any]:
    """The patient stops the RED core questions to wait for staff (owner instruction 2026-12-12): the
    booth goes to the RED screen. Staff were alerted when RED was decided; this changes no alert."""
    await booth_guard(request, session_id)
    async with tx(request) as db:
        return await booth(request).stop_red_core(db, session_id)


@router.get("/sessions/{session_id}/staff-summary", response_model=StaffSummary)
async def staff_summary(session_id: uuid.UUID, request: Request) -> dict[str, Any]:
    """Staff view (R2-C2): what the patient told, confirmed or not (unconfirmed facts are marked
    "Hasta anlattı (doğrulanmadı)"), the RED trigger and story/answer conflicts. The staff JWT is the
    credential (audited as ``session.staff_summary_viewed``); the patient's ``/summary`` is unchanged."""
    staff = await staff_principal(request, *STAFF_ROLES)
    async with tx(request) as db:
        return await booth(request).staff_summary(db, session_id, staff.sub)


@router.get("/sessions/{session_id}/records", response_model=PatientRecords)
async def session_records(session_id: uuid.UUID, request: Request) -> dict[str, Any]:
    """Staff: the patient's acceptance (each consent entry with terms version, time and language) and
    signature for this session, each verified again (audit chain, Ed25519, event chain), and its
    retention due date. The staff JWT is the credential (audited as ``session.records_viewed``)."""
    staff = await staff_principal(request, *STAFF_ROLES)
    async with tx(request) as db:
        found = await patient_records.records(services(request), db, session_id, staff.sub)
    if found is None:
        raise not_found()
    return found


@router.post("/booth/warm", status_code=status.HTTP_202_ACCEPTED, response_model=WarmResult)
async def warm_ai(request: Request) -> dict[str, Any]:
    """Staff action (booth app load / identity screen): warm the on-demand GPU early. Idempotent,
    carries no patient data; at most one warm request per ONVIZIT_AI_WARM_INTERVAL_S reaches inference."""
    await staff_principal(request, *STAFF_ROLES)
    ai = services(request).ai
    await ai.warm()
    return {"ai": (await ai.current()).as_dict()}


@router.post("/sessions/{session_id}/ai-wait/skip", response_model=SessionState)
async def skip_ai_wait(session_id: uuid.UUID, request: Request) -> dict[str, Any]:
    """Staff override: stop waiting for the AI; the interview goes on with the deterministic fallback.
    The staff JWT is the credential (audited as ``session.ai_wait_skipped``)."""
    staff = await staff_principal(request, *STAFF_ROLES)
    async with tx(request) as db:
        return await booth(request).skip_ai_wait(db, session_id, staff.sub)


@router.post("/booth/reset", response_model=BoothReset)
async def reset_booth(request: Request, response: Response) -> dict[str, Any]:
    """End of a patient's turn at the booth (done, idle, "not me", staff reset): the booth cookie sent, and
    every other cookie of its session, stop working at once, so a replayed request gets 401. Answers 200
    with or without a cookie; it never says whether one was live."""
    async with tx(request) as db:
        await end_booth_cookie(db, booth_token(request), "reset")
    clear_booth_cookie(response, booth_cookie_secure(request))
    response.headers["Cache-Control"] = "no-store"
    return {"ok": True}


@router.post("/booth/sessions", status_code=status.HTTP_201_CREATED, response_model=SessionCreated)
async def start_session(body: StartSession, request: Request, response: Response) -> dict[str, Any]:
    staff = await staff_principal(request, *STAFF_ROLES)
    async with tx(request) as db:
        sid, resume_until, state = await booth(request).start(
            db,
            staff.sub,
            body.first_name,
            body.last_name,
            body.protocol_no,
            body.language,
            body.booked_department,
            body.mode,
        )
        token = await issue_cookie(db, sid)
    set_booth_cookie(response, token, booth_cookie_secure(request), cookie_age(request))
    return {"session_id": str(sid), "resume_until": iso(resume_until), "state": state}


@router.post("/booth/sessions/{session_id}/resume", response_model=SessionState)
async def resume_session(session_id: uuid.UUID, request: Request, response: Response) -> dict[str, Any]:
    staff = await staff_principal(request, *STAFF_ROLES)
    svc = booth(request)
    async with tx(request) as db:
        loaded = await svc.load_open(db, session_id)
        projection = await get_projection(db, session_id)
        if projection is None or utcnow() > projection.resume_until or loaded.signed:
            raise SafeError("resume_window_closed", "Bu oturum artık sürdürülemez.", status_code=410)
        token = await issue_cookie(db, session_id)
        from onvizit_api import audit

        await audit.write(
            db,
            audit.DATA_ACCESS,
            actor_sub=staff.sub,
            actor_realm="staff",
            action="session.resumed",
            target_type="session",
            target_id=str(session_id),
        )
        state = await svc.render_state(db, loaded)
    set_booth_cookie(response, token, booth_cookie_secure(request), cookie_age(request))
    return state


@router.get("/sessions/{session_id}/state", response_model=SessionState)
async def get_state(session_id: uuid.UUID, request: Request) -> dict[str, Any]:
    await booth_guard(request, session_id)
    async with tx(request) as db:
        return await booth(request).state(db, session_id)


@router.post("/sessions/{session_id}/consent", response_model=SessionState)
async def post_consent(session_id: uuid.UUID, body: ConsentBody, request: Request) -> dict[str, Any]:
    await booth_guard(request, session_id)
    async with tx(request) as db:
        return await booth(request).give_consent(
            db,
            session_id,
            body.terms_version,
            list(body.scopes),
            body.text_sha256,
            research_interest=body.research_interest,
        )


@router.post("/sessions/{session_id}/consent/withdraw", response_model=SessionState)
async def withdraw_consent(
    session_id: uuid.UUID, body: WithdrawBody, request: Request, response: Response
) -> dict[str, Any]:
    await booth_guard(request, session_id)
    async with tx(request) as db:
        state = await booth(request).withdraw_consent(db, session_id, list(body.scopes))
        if consent.HEALTH_DATA in body.scopes:
            await destroy_cookies(db, session_id, "consent_withdrawn")
    if consent.HEALTH_DATA in body.scopes:
        clear_booth_cookie(response, booth_cookie_secure(request))
    return state


@router.post("/sessions/{session_id}/department", response_model=SessionState)
async def post_department(session_id: uuid.UUID, body: DepartmentBody, request: Request) -> dict[str, Any]:
    await booth_guard(request, session_id)
    async with tx(request) as db:
        return await booth(request).set_department(db, session_id, body.code)


@router.post("/sessions/{session_id}/narrative", response_model=SessionState)
async def post_narrative(session_id: uuid.UUID, body: NarrativeBody, request: Request) -> dict[str, Any]:
    await booth_guard(request, session_id)
    async with tx(request) as db:
        return await booth(request).narrative(
            db, session_id, body.text, body.source, body.stt_run_id, body.done
        )


@router.post("/sessions/{session_id}/confirmations", response_model=ConfirmationsState)
async def post_confirmations(
    session_id: uuid.UUID, body: ConfirmationsBody, request: Request
) -> dict[str, Any]:
    await booth_guard(request, session_id)
    async with tx(request) as db:
        return await booth(request).confirm(db, session_id, [d.model_dump() for d in body.decisions])


@router.post("/sessions/{session_id}/answers", response_model=SessionState)
async def post_answer(session_id: uuid.UUID, body: AnswerBody, request: Request) -> dict[str, Any]:
    await booth_guard(request, session_id)
    with ANSWER_NEXT_QUESTION.time():  # the admin panel's "answer submitted -> next question ready"
        return await _answer(session_id, body, request)


async def _answer(session_id: uuid.UUID, body: AnswerBody, request: Request) -> dict[str, Any]:
    async with tx(request) as db:
        return await booth(request).answer(
            db,
            session_id,
            body.item_id,
            body.value,
            body.mode,
            body.client_ts,
            body.skipped,
            body.text,
            [e.model_dump() for e in body.entries] if body.entries is not None else None,
            body.earlier_text,
            body.premise,
        )


@router.post("/sessions/{session_id}/timings", status_code=status.HTTP_202_ACCEPTED)
async def post_timings(session_id: uuid.UUID, body: TimingsBody, request: Request) -> dict[str, Any]:
    """RB-57: latencies the booth measured for lines (time to first audio, a speech-to-text turn), kept in
    the session's anonymised trace; nothing when there is none. Never changes the session."""
    await booth_guard(request, session_id)
    async with tx(request) as db:
        svc = booth(request)
        loaded = await svc.load(db, session_id)
        await traces.timings(svc, db, loaded, [x.model_dump() for x in body.samples])
    return {"accepted": len(body.samples)}


class HearingBody(Strict):
    """Issue 396: the hearing prompt the booth showed, by kind only (no audio, no words, nothing more)."""

    kind: Literal["far", "close", "noisy", "unclear"]


@router.post("/sessions/{session_id}/hearing", status_code=status.HTTP_202_ACCEPTED)
async def post_hearing(session_id: uuid.UUID, body: HearingBody, request: Request) -> dict[str, Any]:
    """Issue 396: one hearing prompt, counted per kiosk and minute for the panel's İzleme (hearing_events)."""
    await booth_guard(request, session_id)
    async with tx(request) as db:
        await hearing_events.record(db, body.kind, kiosk_id(request))
    # Voice P0 (kit 3f.1): the kind also counts in the api's metrics (``onvizit_api_hearing_prompts_total``).
    metrics.HEARING_PROMPTS.labels(kind=body.kind).inc()
    return {"counted": True}


@router.post("/sessions/{session_id}/line-reports", status_code=status.HTTP_201_CREATED)
async def post_line_report(session_id: uuid.UUID, body: LineReportBody, request: Request) -> dict[str, Any]:
    """RB-57: a problem with the line just spoken (the line's ids, the trace id, a de-identified note)."""
    await booth_guard(request, session_id)
    async with tx(request) as db:
        svc = booth(request)
        await traces.report(svc, db, await svc.load(db, session_id), body.model_dump())
    return {"reported": True}


@router.put("/sessions/{session_id}/answers/{item_id}", response_model=SessionState)
async def put_answer(
    session_id: uuid.UUID, item_id: str, body: CorrectAnswerBody, request: Request
) -> dict[str, Any]:
    """Correct an answer already confirmed; triage re-runs, RED stays latched."""
    await booth_guard(request, session_id)
    async with tx(request) as db:
        return await booth(request).correct_answer(
            db, session_id, item_id, body.value, body.mode, body.client_ts
        )


@router.post("/sessions/{session_id}/answers/{item_id}/interpret", response_model=InterpretResult)
async def interpret_answer(
    session_id: uuid.UUID, item_id: str, body: InterpretBody, request: Request
) -> dict[str, Any]:
    """Free-text answer → candidate codes/values to confirm. Nothing is recorded here."""
    await booth_guard(request, session_id)
    async with tx(request) as db:
        return await booth(request).interpret(
            db,
            session_id,
            item_id,
            body.text,
            [w.model_dump() for w in body.stt_words],
            check_shown=body.check_shown,
        )


@router.post("/sessions/{session_id}/answers/{item_id}/clarify", response_model=ClarifyStep)
async def clarify_medicine(
    session_id: uuid.UUID, item_id: str, body: ClarifyBody, request: Request
) -> dict[str, Any]:
    """The next step of clarifying one medicine of a list answer (ONVIZIT_MED_CLARIFY): lexicon names
    to pick, a narrowing question or the end. Nothing is recorded here."""
    await booth_guard(request, session_id)
    async with tx(request) as db:
        return await booth(request).clarify(
            db,
            session_id,
            item_id,
            body.entry.model_dump(),
            [t.model_dump(exclude_none=True) for t in body.history],
            body.mode,
        )


@router.post("/sessions/{session_id}/finish-early", response_model=SessionState)
async def post_finish_early(session_id: uuid.UUID, body: FinishEarlyBody, request: Request) -> dict[str, Any]:
    await booth_guard(request, session_id)
    async with tx(request) as db:
        return await booth(request).finish_early(db, session_id, body.reason)


@router.post("/sessions/{session_id}/site", response_model=SessionState)
async def post_site(session_id: uuid.UUID, body: SiteAskBody, request: Request) -> dict[str, Any]:
    """The booth's site question answered (ONVIZIT_SITE_ASK, default off: 404): pending told facts."""
    await booth_guard(request, session_id)
    async with tx(request) as db:
        return await booth(request).site_answer(db, session_id, body.ask, body.keys)


@router.post("/sessions/{session_id}/localise", response_model=SessionState)
async def post_localise(session_id: uuid.UUID, body: LocaliseBody, request: Request) -> dict[str, Any]:
    """RB-58/59/60: the booth's place question answered (settings ``localisation.*`` off or drafts
    unsigned: 404): told facts for the pack's location items and the place for the record."""
    await booth_guard(request, session_id)
    async with tx(request) as db:
        return await booth(request).localise_answer(db, session_id, body)


@router.post("/sessions/{session_id}/mode", response_model=SessionState)
async def post_mode(session_id: uuid.UUID, body: ModeBody, request: Request) -> dict[str, Any]:
    await booth_guard(request, session_id)
    async with tx(request) as db:
        return await booth(request).set_mode(db, session_id, body.mode)


@router.post("/sessions/{session_id}/answerer", response_model=SessionState)
async def post_answerer(session_id: uuid.UUID, body: AnswererBody, request: Request) -> dict[str, Any]:
    """Who answers in a paediatric visit (RB-47): the choice at the start, a switch from the menu or the
    parent taking over for the parent check. 404 ``answerer_not_applicable`` outside a child pack or with
    child mode off; 422 ``answerer_not_offered`` for an option the state does not list."""
    await booth_guard(request, session_id)
    async with tx(request) as db:
        return await answerer_view.choose(booth(request), db, session_id, body.answerer, body.reason)


@router.post("/sessions/{session_id}/answerer/appointment", response_model=SessionState)
async def post_answerer_appointment(
    session_id: uuid.UUID, body: AnswererAppointmentBody, request: Request
) -> dict[str, Any]:
    """The age of the appointment the patient confirmed, read from this kiosk's lookup ticket (the client
    sends no age). It decides the child-mode age band; 404 for a ticket that is gone or another kiosk's."""
    await booth_guard(request, session_id)
    async with tx(request) as db:
        return await answerer_view.bind_appointment(
            booth(request), db, session_id, body.lookup_id, body.choice_id, kiosk_id(request)
        )


@router.post("/sessions/{session_id}/parent-check", response_model=SessionState)
async def post_parent_check(session_id: uuid.UUID, request: Request) -> dict[str, Any]:
    """A parent confirms the child's red-flag, medicine and allergy answers as they stand
    (``child.confirm_with_parent``). A correction is made first, through ``/summary/edits``."""
    await booth_guard(request, session_id)
    async with tx(request) as db:
        return await answerer_view.confirm_parent_check(booth(request), db, session_id)


@router.get("/sessions/{session_id}/summary")
async def get_summary(session_id: uuid.UUID, request: Request) -> dict[str, Any]:
    await booth_guard(request, session_id)
    async with tx(request) as db:
        return await booth(request).patient_summary(db, session_id)


@router.post("/sessions/{session_id}/summary/tts", response_model=SpeechClip)
async def post_summary_tts(session_id: uuid.UUID, request: Request) -> dict[str, str]:
    """ "Dinle": the read-back spoken by the speech service. 403 ``consent_required`` without the AI /
    cross-border consent (no text is sent); 503 ``voice_unavailable`` when the speech service fails."""
    await booth_guard(request, session_id)
    async with tx(request) as db:
        text, language = await booth(request).readback_speech(db, session_id)
        return await booth(request).speak(db, session_id, text, language)


@router.post("/sessions/{session_id}/tts", response_model=SpeechClip)
async def post_session_tts(session_id: uuid.UUID, body: SpeechBody, request: Request) -> dict[str, str]:
    """Other booth speech of this session (chat bubbles, RED script fallback), in the session language.
    Without the AI / cross-border consent only a signed static text is spoken; any other text is refused
    with 403 ``consent_required`` and nothing is sent."""
    await booth_guard(request, session_id)
    async with tx(request) as db:
        text, language = await booth(request).session_speech(db, session_id, body.text_tr)
        return await booth(request).speak(
            db, session_id, text, language, speaker=body.speaker, live=body.live
        )


@router.post("/sessions/{session_id}/summary/edits")
async def post_summary_edit(session_id: uuid.UUID, body: SummaryEditBody, request: Request) -> dict[str, Any]:
    await booth_guard(request, session_id)
    async with tx(request) as db:
        return await booth(request).edit_summary(
            db,
            session_id,
            body.item_id,
            body.value,
            [e.model_dump() for e in body.entries] if body.entries is not None else None,
        )


@router.post("/sessions/{session_id}/summary/approve", response_model=SessionState)
async def post_summary_approve(session_id: uuid.UUID, body: ApproveBody, request: Request) -> dict[str, Any]:
    await booth_guard(request, session_id)
    async with tx(request) as db:
        return await booth(request).approve(db, session_id, body.section_ids, body.document_hash)


@router.post("/sessions/{session_id}/readback", response_model=ReadbackResult)
async def post_readback(
    session_id: uuid.UUID,
    request: Request,
    audio: Annotated[UploadFile, File()],
    document_hash: Annotated[str, Form(pattern=r"^[0-9a-f]{64}$")],
    duration_ms: Annotated[int, Form(ge=0, le=3_600_000)],
    transcript: Annotated[str | None, Form(max_length=20000)] = None,
) -> dict[str, Any]:
    await booth_guard(request, session_id)
    limit = services(request).settings.max_audio_bytes
    data = await audio.read(limit + 1)
    async with tx(request) as db:
        return await booth(request).readback(
            db, session_id, data, audio.content_type or "", document_hash, duration_ms, transcript
        )


@router.post(
    "/sessions/{session_id}/recordings/intake",
    status_code=status.HTTP_201_CREATED,
    response_model=IntakeRecordingResult,
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {t: {"schema": {"type": "string", "format": "binary"}} for t in research.AUDIO_TYPES},
        }
    },
)
async def post_intake_recording(session_id: uuid.UUID, request: Request) -> dict[str, Any]:
    await booth_guard(request, session_id)
    limit = services(request).settings.max_audio_bytes
    data = bytearray()
    async for chunk in request.stream():
        data += chunk
        if len(data) > limit:
            break
    async with tx(request) as db:
        return await booth(request).intake_recording(
            db, session_id, bytes(data), request.headers.get("content-type", "")
        )


@router.post("/sessions/{session_id}/signature", response_model=SignatureResult)
async def post_signature(session_id: uuid.UUID, body: SignatureBody, request: Request) -> dict[str, Any]:
    await booth_guard(request, session_id)
    async with tx(request) as db:
        return await booth(request).sign(
            db,
            session_id,
            body.document_hash,
            list(body.attestations),
            body.signature_png_b64,
            body.signed_at_client,
        )


@router.post("/sessions/{session_id}/research", response_model=ResearchResult)
async def post_research(
    session_id: uuid.UUID, body: ResearchBody, request: Request, background: BackgroundTasks
) -> dict[str, Any]:
    await booth_guard(request, session_id)
    svc = booth(request)
    async with tx(request) as db:
        result, job = await svc.research(
            db,
            session_id,
            body.consent,
            body.terms_version,
            body.text_sha256,
            body.passage_consent,
            body.passage_text_sha256,
        )
    # anonymisation, voice conversion and raw-audio deletion run after the answer is committed
    background.add_task(research.process, svc, job)
    return result


@router.post(
    "/sessions/{session_id}/research/passage",
    status_code=status.HTTP_202_ACCEPTED,
    response_model=ResearchPassageResult,
)
async def post_research_passage(
    session_id: uuid.UUID,
    request: Request,
    background: BackgroundTasks,
    audio: Annotated[UploadFile, File()],
    withdrawal_code: Annotated[str, Form(min_length=4, max_length=32)],
    passage_id: Annotated[str, Form(pattern=r"^[a-z0-9][a-z0-9-]{0,39}$")],
    passage_version: Annotated[str, Form(pattern=r"^[A-Za-z0-9][A-Za-z0-9.-]{0,15}$")],
    duration_ms: Annotated[int | None, Form(ge=0, le=600_000)] = None,
) -> dict[str, Any]:
    await booth_guard(request, session_id)
    svc = booth(request)
    data = await audio.read(svc.s.settings.max_audio_bytes + 1)
    async with tx(request) as db:
        job = await svc.research_passage(
            db,
            session_id,
            withdrawal_code,
            passage_id,
            passage_version,
            duration_ms,
            data,
            audio.content_type or "",
        )
    # voice conversion and storage under the research id run after the upload is answered
    background.add_task(research.process_passage, svc, job)
    return {"accepted": True}


@router.post("/sessions/{session_id}/research/readalong", status_code=status.HTTP_202_ACCEPTED)
async def post_research_readalong(
    session_id: uuid.UUID, body: research_readalong.ReadalongBody, request: Request
) -> dict[str, int]:
    """How the patient listened to and read each spoken line (research_readalong.py), sent once they have
    joined the research, with the withdrawal code just shown. 403 ``research_consent_required`` without an
    active ``research`` consent of this visit; nothing is stored then."""
    await booth_guard(request, session_id)
    async with tx(request) as db:
        kept = await research_readalong.store(
            db, session_id, body.withdrawal_code, body.readings, services(request).code_hasher
        )
    return {"stored": kept}


@router.post("/research/withdraw")
async def research_withdraw(body: ResearchWithdrawBody, request: Request) -> dict[str, bool]:
    async with tx(request) as db:
        hasher = services(request).code_hasher
        sid = await consent.session_for_withdrawal_code(db, body.withdrawal_code, hasher)
        if sid is None:
            raise SafeError("withdrawal_code_unknown", "Kod bulunamadı.", status_code=404)
        if consent.RESEARCH not in await consent.current_scopes(db, sid):
            raise conflict("already_withdrawn")
        await consent.record(db, sid, consent.RESEARCH, "withdrawn", actor="patient_code")
        if consent.RESEARCH_PASSAGE in await consent.current_scopes(db, sid):
            await consent.record(db, sid, consent.RESEARCH_PASSAGE, "withdrawn", actor="patient_code")
        await research.withdraw_record(db, services(request).storage, body.withdrawal_code, hasher)
    return {"withdrawn": True}


@router.get("/sessions/{session_id}/done", response_model=DoneResult)
async def get_done(session_id: uuid.UUID, request: Request, response: Response) -> dict[str, Any]:
    await booth_guard(request, session_id)
    async with tx(request) as db:
        result = await booth(request).done(db, session_id)
        await destroy_cookies(db, session_id, "done")
    clear_booth_cookie(response, booth_cookie_secure(request))
    return result
