"""Live speech: lines with no pre-rendered clip (model-phrased follow-ups, the patient story) are
synthesised on request within a deadline, kept in memory for that visit only and removed when it closes."""

from __future__ import annotations

import asyncio
import logging
import time

import httpx
import pytest
from onvizit_devtools.server import StubServer
from onvizit_devtools.tts import SPEECH_PATH, TtsStub
from onvizit_inference.voice.adapters.fake import SilentTts
from onvizit_inference.voice.adapters.http_tts import HttpTts
from onvizit_inference.voice.live import LIVE_CODES, LiveSpeech, LiveSpeechError
from onvizit_inference.voice.tts import TtsError

from tests.conftest import AUTH, BFF_AUTH, spoken_double

LINE = "Ağrınız 3 gündür mü sürüyor?"
SPOKEN = "Ağrınız üç gündür mü sürüyor?"
VISIT = "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0d"
OTHER = "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0e"


def spoken_text(text: str, language: str = "tr") -> str:
    if language != "tr":
        raise TtsError("language_unavailable")
    spoken = spoken_double(text)
    if any(ch.isdigit() for ch in spoken):
        raise TtsError("numeral_after_normalisation")
    return spoken


@pytest.fixture
def tts_stub():
    with StubServer(TtsStub()) as server:
        yield server


def live_for(adapter, **kwargs) -> LiveSpeech:
    return LiveSpeech(adapter, spoken_text, voice="default", fmt="wav", **{"deadline_ms": 2500, **kwargs})


def http_live(client: httpx.AsyncClient, server: StubServer, **kwargs) -> LiveSpeech:
    adapter = HttpTts(client, server.base_url + SPEECH_PATH, wire="audio_speech", timeout_s=4.0)
    return live_for(adapter, **kwargs)


async def code_of(awaitable) -> str:
    with pytest.raises(LiveSpeechError) as raised:
        await awaitable
    assert raised.value.code in LIVE_CODES
    return raised.value.code


async def test_no_numeral_reaches_the_endpoint(tts_stub):
    async with httpx.AsyncClient() as client:
        live = http_live(client, tts_stub)
        line = await live.prepare(VISIT, "fu-1", LINE)
    # the stand-in refuses any digit, so an answer means the text was written out first
    assert tts_stub.stub.received[-1]["chars"] == len(SPOKEN) and tts_stub.stub.served == 1
    assert line.mime == "audio/wav" and line.size > 44
    assert live.get(VISIT, "fu-1").data[:4] == b"RIFF"
    # no speaking rate in the request: rate is a playback property; strict by default, so no field
    # that was not set (the voice is "default", no language is set)
    assert tts_stub.stub.received[-1]["keys"] == ["input", "response_format"]


async def test_text_that_still_holds_a_digit_is_refused_before_any_call(tts_stub):
    async with httpx.AsyncClient() as client:
        live = LiveSpeech(
            HttpTts(client, tts_stub.base_url + SPEECH_PATH, wire="audio_speech"),
            lambda text, language: (_ for _ in ()).throw(TtsError("numeral_after_normalisation")),
            voice="default",
            fmt="wav",
            deadline_ms=2500,
        )
        assert await code_of(live.prepare(VISIT, "fu-1", LINE)) == "numeral_after_normalisation"
        assert await code_of(http_live(client, tts_stub).prepare(VISIT, "fu-1", LINE, "en")) == (
            "language_unavailable"
        )
    assert tts_stub.stub.received == []


async def test_missed_deadline_is_a_closed_code_within_the_budget(tts_stub):
    tts_stub.stub.faults.slow_s = 1.5
    tts_stub.stub.faults.set("slow")
    async with httpx.AsyncClient() as client:
        live = http_live(client, tts_stub, deadline_ms=300)
        started = time.perf_counter()
        assert await code_of(live.prepare(VISIT, "fu-1", LINE)) == "deadline"
        elapsed = time.perf_counter() - started
    assert 0.25 <= elapsed < 0.6, "the caller is told at the deadline, not when the endpoint answers"
    assert live.get(VISIT, "fu-1") is None and live.stored_bytes == 0


async def test_no_endpoint_and_endpoint_errors_are_closed_codes(tts_stub):
    assert await code_of(live_for(None).prepare(VISIT, "fu-1", LINE)) == "not_configured"
    tts_stub.stub.faults.set("error")
    async with httpx.AsyncClient() as client:
        assert await code_of(http_live(client, tts_stub).prepare(VISIT, "fu-1", LINE)) == "http_5xx"
        assert await code_of(HttpTtsLive(client).prepare(VISIT, "fu-1", LINE)) == "not_configured"


def HttpTtsLive(client: httpx.AsyncClient) -> LiveSpeech:  # reads as a constructor
    """The ``http`` adapter with no address set."""
    return live_for(HttpTts(client, ""))


async def test_no_visit_audio_exists_after_the_visit_ends():
    live = live_for(SilentTts())
    await live.prepare(VISIT, "fu-1", LINE)
    await live.prepare(VISIT, "story", "Üç gündür başım ağrıyor.")
    await live.prepare(OTHER, "fu-1", LINE)
    kept = live.get(OTHER, "fu-1").data
    assert live.close_visit(VISIT) == 2
    assert live.get(VISIT, "fu-1") is None and live.get(VISIT, "story") is None
    assert live.stored_bytes == len(kept), "only the other visit's line is left"
    assert live.close_visit(VISIT) == 0


async def test_a_line_that_finishes_after_the_visit_closed_is_not_kept():
    adapter = SilentTts()
    adapter.delay_s = 0.2
    live = live_for(adapter)
    pending = asyncio.create_task(live.prepare(VISIT, "fu-1", LINE))
    await asyncio.sleep(0.05)
    live.close_visit(VISIT)
    assert await code_of(pending) == "cancelled"
    assert live.get(VISIT, "fu-1") is None and live.stored_bytes == 0


async def test_barge_in_cancels_a_line_in_flight_and_drops_a_ready_one():
    adapter = SilentTts()
    live = live_for(adapter)
    await live.prepare(VISIT, "fu-1", LINE)
    assert live.cancel(VISIT, "fu-1") is True and live.get(VISIT, "fu-1") is None
    adapter.delay_s = 0.2
    pending = asyncio.create_task(live.prepare(VISIT, "fu-2", LINE))
    await asyncio.sleep(0.05)
    assert live.cancel(VISIT, "fu-2") is True
    assert await code_of(pending) == "cancelled"
    assert live.cancel(VISIT, "fu-2") is False and live.stored_bytes == 0


async def test_same_line_is_synthesised_once_and_limits_hold():
    adapter = SilentTts()
    live = live_for(adapter, max_lines_per_visit=2)
    first = await live.prepare(VISIT, "fu-1", LINE)
    assert await live.prepare(VISIT, "fu-1", LINE) == first
    await live.prepare(VISIT, "fu-2", LINE)
    assert await code_of(live.prepare(VISIT, "fu-3", LINE)) == "too_many_lines"
    assert await code_of(live.prepare(VISIT, "fu 9/..", LINE)) == "invalid_line"
    # a visit that never closed is swept after the time limit
    assert live.sweep(older_than_s=3600) == 0
    assert live.sweep(older_than_s=0) == 1 and live.stored_bytes == 0


async def test_no_text_in_logs_or_errors(tts_stub, caplog):
    caplog.set_level(logging.DEBUG)
    tts_stub.stub.faults.set("error", times=1)
    async with httpx.AsyncClient() as client:
        live = http_live(client, tts_stub)
        with pytest.raises(LiveSpeechError) as raised:
            await live.prepare(VISIT, "fu-1", LINE)
        await live.prepare(VISIT, "fu-1", LINE)
        live.close_visit(VISIT)
    seen = caplog.text + repr(raised.value) + repr(raised.value.__cause__) + repr(raised.value.__context__)
    assert caplog.records, "the path logs its outcome"
    for secret in (LINE, SPOKEN, "Ağrınız", "sürüyor", VISIT):
        assert secret not in seen


# ── the internal routes services/api calls ──────────────────────────────────────────────────────────


def test_routes_prepare_serve_cancel_and_close(make_client, router):
    client = make_client(tts_adapter="fake")
    body = {"session_id": VISIT, "line_id": "fu-1", "text": LINE, "language": "tr"}
    assert client.post("/internal/speech/live", json=body).status_code == 401
    assert client.post("/internal/speech/live", json=body, headers=BFF_AUTH).status_code == 403
    ready = client.post("/internal/speech/live", json=body, headers=AUTH)
    assert ready.status_code == 200
    assert ready.json() == {"status": "ready", "mime": "audio/wav", "bytes": ready.json()["bytes"]}
    assert client.get(f"/internal/speech/live/{VISIT}/fu-1").status_code == 401
    audio = client.get(f"/internal/speech/live/{VISIT}/fu-1", headers=AUTH)
    assert audio.status_code == 200 and audio.headers["content-type"] == "audio/wav"
    assert (
        audio.headers["cache-control"] == "private, no-store" and len(audio.content) == ready.json()["bytes"]
    )
    # barge-in
    assert client.delete(f"/internal/speech/live/{VISIT}/fu-1", headers=AUTH).json() == {"cancelled": True}
    assert client.get(f"/internal/speech/live/{VISIT}/fu-1", headers=AUTH).status_code == 404
    # visit close
    client.post("/internal/speech/live", json=body, headers=AUTH)
    client.post("/internal/speech/live", json={**body, "line_id": "story"}, headers=AUTH)
    assert client.delete(f"/internal/speech/live/{VISIT}", headers=AUTH).json() == {"removed": 2}
    assert client.get(f"/internal/speech/live/{VISIT}/story", headers=AUTH).status_code == 404


def test_routes_answer_with_closed_codes(make_client, router):
    body = {"session_id": VISIT, "line_id": "fu-1", "text": LINE}
    unset = make_client(tts_adapter="http", tts_url="")
    answer = unset.post("/internal/speech/live", json=body, headers=AUTH)
    assert (answer.status_code, answer.json()) == (503, {"code": "not_configured"})
    other = make_client(tts_adapter="fake")
    answer = other.post("/internal/speech/live", json={**body, "language": "en"}, headers=AUTH)
    assert (answer.status_code, answer.json()) == (422, {"code": "language_unavailable"})
    assert other.post("/internal/speech/live", json={**body, "rate": 1.2}, headers=AUTH).status_code == 422


def test_todays_deployment_speaks_a_live_line_with_the_cloud_voice(client, router):
    route = router.post("https://api.elevenlabs.io/v1/text-to-speech/NNn9dv8zq2kUo7d3JSGG").mock(
        return_value=httpx.Response(200, content=b"ID3-frames", headers={"content-type": "audio/mpeg"})
    )
    body = {"session_id": VISIT, "line_id": "fu-1", "text": LINE}
    assert client.post("/internal/speech/live", json=body, headers=AUTH).json()["mime"] == "audio/mpeg"
    assert "speed" not in route.calls[0].request.content.decode()
    route.mock(return_value=httpx.Response(429))
    answer = client.post("/internal/speech/live", json={**body, "line_id": "fu-2"}, headers=AUTH)
    assert (answer.status_code, answer.json()) == (502, {"code": "quota"})
