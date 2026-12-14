"""The booth's "Dinle" (summary read aloud by the speech provider abroad) needs the AI / cross-border
consent of the session: without it the API refuses and no text leaves the pod (owner decision G3)."""

from __future__ import annotations

from onvizit_api.consent import AI_CROSS_BORDER, HEALTH_DATA, VOICE
from tests.conftest import client_for
from tests.flows import answer_all, to_questions


async def _at_summary(client, staff_headers, scopes):
    sid, state = await to_questions(client, staff_headers, scopes=scopes)
    state = await answer_all(client, sid, state)
    assert state["screen"] == "summary"
    return sid


async def test_listen_reads_the_signed_summary_text_with_ai_consent(app_factory, staff_headers):
    app = app_factory()
    inference = app.state.test_inference
    async with client_for(app) as client:
        sid = await _at_summary(client, staff_headers, [HEALTH_DATA, AI_CROSS_BORDER, VOICE])
        summary = (await client.get(f"/api/v1/sessions/{sid}/summary")).json()
        r = await client.post(f"/api/v1/sessions/{sid}/summary/tts", json={})
        assert r.status_code == 200, r.text
        assert r.json()["clip_url"].startswith("/api/v1/clips/")
        # The API reads its own summary text: the client cannot choose what is sent abroad.
        assert inference.tts_requests == [{"text_tr": summary["readback_text_tr"], "language": "tr"}]
        assert inference.headers[-1]["x-onvizit-actor-role"] == "api"


async def test_listen_is_refused_without_ai_consent_and_nothing_is_sent(app_factory, staff_headers):
    app = app_factory()
    inference = app.state.test_inference
    async with client_for(app) as client:
        sid = await _at_summary(client, staff_headers, [HEALTH_DATA])
        r = await client.post(f"/api/v1/sessions/{sid}/summary/tts", json={})
        assert r.status_code == 403, r.text
        err = r.json()["error"]
        assert err["code"] == "consent_required"
        assert inference.tts_requests == []
        assert "/tts" not in inference.paths()


async def test_listen_is_refused_after_the_ai_consent_is_withdrawn(app_factory, staff_headers):
    app = app_factory()
    inference = app.state.test_inference
    async with client_for(app) as client:
        sid = await _at_summary(client, staff_headers, [HEALTH_DATA, AI_CROSS_BORDER])
        r = await client.post(f"/api/v1/sessions/{sid}/consent/withdraw", json={"scopes": [AI_CROSS_BORDER]})
        assert r.status_code == 200, r.text
        r = await client.post(f"/api/v1/sessions/{sid}/summary/tts", json={})
        assert r.status_code == 403 and r.json()["error"]["code"] == "consent_required"
        assert inference.tts_requests == []


async def test_listen_is_only_offered_on_the_summary_screens(app_factory, staff_headers):
    app = app_factory()
    inference = app.state.test_inference
    async with client_for(app) as client:
        sid, _ = await to_questions(client, staff_headers)
        r = await client.post(f"/api/v1/sessions/{sid}/summary/tts", json={})
        assert r.status_code == 409 and r.json()["error"]["code"] == "invalid_screen"
        assert inference.tts_requests == []


async def test_listen_reports_an_unavailable_speech_service(app_factory, staff_headers):
    app = app_factory(inference_url="http://inference-down.test")
    async with client_for(app) as client:
        sid = await _at_summary(client, staff_headers, [HEALTH_DATA, AI_CROSS_BORDER])
        r = await client.post(f"/api/v1/sessions/{sid}/summary/tts", json={})
        assert r.status_code == 503, r.text
        assert r.json()["error"]["code"] == "voice_unavailable"
