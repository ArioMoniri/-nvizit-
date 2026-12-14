"""The booth's "Dinle" (summary read aloud by the speech provider abroad) needs the AI / cross-border
consent of the session: without it the API refuses and no text leaves the pod (owner decision G3)."""

from __future__ import annotations

from pathlib import Path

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


# ---- Other session speech (chat bubbles, RED script fallback): the same rule (owner decision on G14).
# With the AI / abroad consent any text of the session may be spoken; without it only texts of the signed
# static set (content/phrases, pack questions and RED scripts) are, and nothing else is sent.

SIGNED_PHRASE = "Şimdi size birkaç kısa soru soracağım."  # content/phrases ui_phrases_tr.yaml
SESSION_TEXT = "Göğüs ağrısı dediniz, doğru mu?"


def _say(text: str, language: str = "tr") -> dict[str, str]:
    return {"text_tr": text, "language": language}


async def test_session_speech_with_ai_consent_speaks_session_text(app_factory, staff_headers):
    app = app_factory()
    inference = app.state.test_inference
    async with client_for(app) as client:
        sid, _ = await to_questions(client, staff_headers)
        r = await client.post(f"/api/v1/sessions/{sid}/tts", json=_say(SESSION_TEXT))
        assert r.status_code == 200, r.text
        assert r.json()["clip_url"].startswith("/api/v1/clips/")
        assert inference.tts_requests == [{"text_tr": SESSION_TEXT, "language": "tr"}]


async def test_session_speech_without_ai_consent_speaks_only_signed_static_text(app_factory, staff_headers):
    app = app_factory()
    inference = app.state.test_inference
    async with client_for(app) as client:
        sid, _ = await to_questions(client, staff_headers, scopes=[HEALTH_DATA, VOICE])
        r = await client.post(f"/api/v1/sessions/{sid}/tts", json=_say(SESSION_TEXT))
        assert r.status_code == 403 and r.json()["error"]["code"] == "consent_required"
        assert inference.tts_requests == []
        r = await client.post(f"/api/v1/sessions/{sid}/tts", json=_say(f"  {SIGNED_PHRASE} "))
        assert r.status_code == 200, r.text
        assert inference.tts_requests == [{"text_tr": SIGNED_PHRASE, "language": "tr"}]


async def test_session_speech_uses_the_session_language_and_needs_the_cookie(app_factory, staff_headers):
    app = app_factory()
    inference = app.state.test_inference
    async with client_for(app) as client:
        sid, _ = await to_questions(client, staff_headers, scopes=[HEALTH_DATA])
        # A static text of another language does not pass for a Turkish session.
        r = await client.post(
            f"/api/v1/sessions/{sid}/tts", json=_say("Now I will ask you a few short questions.", "en")
        )
        assert r.status_code == 403
        client.cookies.clear()
        r = await client.post(f"/api/v1/sessions/{sid}/tts", json=_say(SIGNED_PHRASE))
        assert r.status_code == 401
        assert inference.tts_requests == []


def test_signed_static_set_holds_pack_and_phrase_texts_but_no_templates():
    from types import SimpleNamespace

    from onvizit_api.static_speech import is_static

    root = Path(__file__).resolve().parents[3] / "content"
    settings = SimpleNamespace(packs_dir=str(root / "packs"), phrases_dir=str(root / "phrases"))
    assert is_static(settings, "tr", "Şikâyetiniz ne zamandır var?")
    assert is_static(settings, "tr", SIGNED_PHRASE)
    assert is_static(
        settings,
        "en",
        "A staff member has been informed. Someone will come to you straight away. "
        "Please sit and rest in the meantime.",
    )
    assert not is_static(settings, "tr", "Anlattığınıza göre: {label}: {value}. Doğru mu?")
    assert not is_static(settings, "tr", "Anlattığınıza göre: Ağrı: Var. Doğru mu?")
    assert not is_static(settings, "en", "Şikâyetiniz ne zamandır var?")
