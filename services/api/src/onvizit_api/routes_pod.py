"""Booth endpoints of the pod only (docs/contracts/onprem-v1.md, sections 5.4 and 10.6): a session
started from a lookup ticket, and the read-back and approval of the patient story.

This router is mounted in the on-prem profile and nowhere else. There ``POST /booth/sessions`` takes a
lookup ticket (the pod has no staff sign-in, so the staff-started route of the cloud profile is not
mounted); in the cloud profile that path keeps its staff-started meaning, unchanged.
"""

from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Request, Response, status

from onvizit_api.booth_service import BoothService, not_found
from onvizit_api.canonical import iso
from onvizit_api.deps import booth_guard, issue_cookie, kiosk_id, services, set_booth_cookie, tx
from onvizit_api.previsit_flow import PrevisitFlow
from onvizit_api.schemas import (
    SessionState,
    StoryDecisionBody,
    StoryView,
    TicketSessionBody,
    TicketSessionCreated,
)

router = APIRouter(prefix="/api/v1", tags=["booth"])
#: The path this router takes over on the pod; the staff-started route on it is left out there.
START_PATH = "/api/v1/booth/sessions"


def _flow(request: Request) -> PrevisitFlow:
    flow = services(request).previsit
    if flow is None:
        raise not_found()
    return flow


@router.post("/booth/sessions", status_code=status.HTTP_201_CREATED, response_model=TicketSessionCreated)
async def start_session_from_lookup(
    body: TicketSessionBody, request: Request, response: Response
) -> dict[str, Any]:
    """The patient confirmed the verification screen: a session for the chosen appointment, bound to
    that appointment's pre-visit row. The kiosk that looked the person up is the credential. Name, sex,
    age, department and doctor are taken from the appointment and are not asked."""
    settings = services(request).settings
    async with tx(request) as db:
        sid, resume_until, state, resumed = await _flow(request).start_from_ticket(
            BoothService(services(request)),
            db,
            kiosk_id(request),
            body.lookup_id,
            body.choice_id,
            on_existing=body.on_existing,
            language=body.language,
            mode=body.mode,
        )
        token = await issue_cookie(db, sid)
    set_booth_cookie(response, token, settings.cookie_secure, settings.idle_minutes * 60)
    return {"session_id": str(sid), "resume_until": iso(resume_until), "state": state, "resumed": resumed}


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
