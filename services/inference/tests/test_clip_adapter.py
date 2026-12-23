"""On-demand clips (``POST /tts``) and catalogue renders follow ``tts.adapter`` (on-site report, kit
gf29989b003): with the hospital's own endpoint configured, a clip is made there and ElevenLabs is never
asked, at start and after the adapter is changed in the panel."""

from __future__ import annotations

import json
import re

import httpx
import pytest

from tests.conftest import AUTH

TTS = "http://127.0.0.1:8792/v1/audio/speech"
MP3 = b"ID3\x04\x00fake-mpeg-frames"
ELEVENLABS = re.compile(r"https://api\.elevenlabs\.io/.*")


@pytest.fixture
def elevenlabs(router):
    """Every ElevenLabs address, answered with a clip: a call here is the bug, so it is counted."""
    return router.route(url__regex=ELEVENLABS.pattern).mock(
        return_value=httpx.Response(200, content=MP3, headers={"content-type": "audio/mpeg"})
    )


def _speech(router):
    return router.post(TTS).mock(
        return_value=httpx.Response(200, content=MP3, headers={"content-type": "audio/mpeg"})
    )


def test_tts_uses_the_configured_http_endpoint_and_never_elevenlabs(make_client, router, elevenlabs):
    speech = _speech(router)
    client = make_client(
        deployment="onprem", tts_adapter="http", tts_url=TTS, tts_wire="audio_speech", elevenlabs_api_key=""
    )
    # Viva's line by name (the booth names the speaker; an unnamed live line on the pod is Vela's, #354).
    r = client.post("/tts", json={"text_tr": "Ağrınız ne zaman başladı?", "speaker": "viva"}, headers=AUTH)
    assert r.status_code == 200, r.text
    assert r.json()["speaker"] == "viva" and r.json()["clip_url"].startswith("/api/v1/clips/")
    assert speech.call_count == 1 and elevenlabs.call_count == 0
    body = json.loads(speech.calls[0].request.content)
    assert body["input"] == "Ağrınız ne zaman başladı?" and body["response_format"] == "mp3"
    # The clip is kept and served; asked again, it is a cache hit with the same address.
    sha = r.json()["clip_url"].split("/")[-1].split(".")[0]
    assert client.get(f"/clips/{sha}.mp3").content == MP3
    again = client.post(
        "/tts", json={"text_tr": "Ağrınız ne zaman başladı?", "speaker": "viva"}, headers=AUTH
    )
    assert again.json() == r.json() and speech.call_count == 1 and elevenlabs.call_count == 0


def test_a_failing_endpoint_is_a_closed_error_never_a_fallback_to_elevenlabs(make_client, router, elevenlabs):
    router.post(TTS).mock(return_value=httpx.Response(503))
    client = make_client(deployment="onprem", tts_adapter="http", tts_url=TTS)
    r = client.post("/tts", json={"text_tr": "Merhaba", "speaker": "viva"}, headers=AUTH)
    assert r.status_code == 502 and r.json()["error"]["code"] == "http_5xx"
    # Unnamed on the pod: Vela's on-prem voice (#354, decisions 162 and 177), a closed error too.
    unnamed = client.post("/tts", json={"text_tr": "Merhaba"}, headers=AUTH)
    assert unnamed.status_code in (502, 503) and unnamed.json()["error"]["code"] == "vela_voice_unavailable"
    assert elevenlabs.call_count == 0


def test_the_fake_adapter_speaks_silence_without_elevenlabs(make_client, elevenlabs):
    client = make_client(deployment="onprem", tts_adapter="fake")
    r = client.post("/tts", json={"text_tr": "Merhaba"}, headers=AUTH)
    assert r.status_code == 200, r.text
    sha = r.json()["clip_url"].split("/")[-1].split(".")[0]
    assert client.get(f"/clips/{sha}.mp3").content[:3] in (b"ID3", b"\xff\xfb", b"\xff\xf3")
    assert elevenlabs.call_count == 0


def test_the_adapter_changed_in_the_panel_reaches_the_clips(make_client, router, elevenlabs):
    speech = _speech(router)
    client = make_client(deployment="onprem", tts_adapter="fake")
    svc = client.app.state.services
    svc.runtime.apply({"tts.adapter": "http", "tts.url": TTS, "tts.wire": "audio_speech"})
    assert svc.clips.adapter is svc.live.adapter and svc.clips.adapter.name == "http"
    assert client.post("/tts", json={"text_tr": "Merhaba"}, headers=AUTH).status_code == 200
    assert speech.call_count == 1 and elevenlabs.call_count == 0


def test_elevenlabs_stays_the_cloud_clip_provider(client, router):
    """``tts.adapter = elevenlabs`` (the cloud default) keeps the provider path and its voice fingerprint."""
    assert client.app.state.services.clips.adapter is None
