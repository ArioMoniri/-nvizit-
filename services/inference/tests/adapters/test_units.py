"""Adapter behaviour the contract kits do not reach: closed codes, the in-process adapters, settings."""

from __future__ import annotations

import httpx
import pytest
from onvizit_devtools.server import StubServer
from onvizit_inference.config import Settings, load_settings
from onvizit_inference.egress import EgressPolicy
from onvizit_inference.voice.adapters import build_stt, build_tts
from onvizit_inference.voice.adapters.base import ADAPTER_ERROR_CODES, AdapterError, status_error
from onvizit_inference.voice.adapters.elevenlabs import (
    ElevenLabsTts,
    ElevenLabsTtsAdapter,
    Voice,
    closed_code,
)
from onvizit_inference.voice.adapters.fake import ScriptedStt, SilentTts
from onvizit_inference.voice.adapters.http_stt import HttpStt, parse_answer
from onvizit_inference.voice.adapters.http_tts import HttpTts

from tests.adapters.conformance import one_utterance
from tests.adapters.contract_servers import CONTRACT_TTS_PATH, ContractTtsStub

PCM = b"\x10\x00" * 1600


def test_an_error_carries_one_closed_code_and_nothing_else():
    with pytest.raises(ValueError, match="closed set"):
        AdapterError("Ağrınız ne zaman başladı?")
    exc = AdapterError("quota", detail="quota_exceeded")
    assert (str(exc), exc.args, exc.detail) == ("quota", ("quota",), "quota_exceeded")


@pytest.mark.parametrize(
    ("status", "body", "code"),
    [
        (429, {}, "quota"),
        (415, {}, "not_audio"),
        (404, {}, "http_4xx"),
        (503, {}, "http_5xx"),
        (302, {}, "bad_response"),
        (422, {"error": {"code": "language_unavailable"}}, "language_unavailable"),
        (400, {"code": "not_audio"}, "not_audio"),
        (400, {"error": {"code": "something we do not know"}}, "http_4xx"),
    ],
)
def test_status_to_closed_code(status, body, code):
    error = status_error(httpx.Response(status, json=body))
    assert error is not None and error.code == code
    assert status_error(httpx.Response(200, content=b"x")) is None


async def test_http_tts_names_an_unavailable_language_and_reports_health():
    with StubServer(ContractTtsStub()) as server:
        async with httpx.AsyncClient() as client:
            adapter = HttpTts(client, server.base_url + CONTRACT_TTS_PATH, fmt="wav")
            with pytest.raises(AdapterError) as raised:
                await adapter.synthesize("merhaba", language="en", voice="default")
            assert raised.value.code == "language_unavailable"
            health = await adapter.health()
            assert health.ok and health.code is None
            assert server.stub.received[-1]["chars"] == len("merhaba"), "the probe is a fixed word"
            server.stub.faults.set("error")
            down = await adapter.health()
            assert (down.ok, down.code) == (False, "http_5xx")
            assert not HttpTts(client, "").configured
            assert (await HttpTts(client, "").health()).code == "unreachable"


def test_unknown_wire_or_mode_fails_at_start():
    with pytest.raises(ValueError, match="wire or mode"):
        HttpStt(httpx.AsyncClient(), "http://127.0.0.1:1/x", wire="soap")
    with pytest.raises(ValueError, match="wire"):
        HttpTts(httpx.AsyncClient(), "http://127.0.0.1:1/x", wire="soap")


@pytest.mark.parametrize(
    "resp",
    [
        httpx.Response(200, json={"words": []}),
        httpx.Response(200, json=["evet"]),
        httpx.Response(200, content=b"", headers={"content-type": "application/x-ndjson"}),
        httpx.Response(
            200,
            content=b'{"type": "final", "text": "a"}\n{"type": "partial", "text": "b"}\n',
            headers={"content-type": "application/x-ndjson"},
        ),
    ],
)
def test_an_answer_without_exactly_one_closing_final_is_bad_response(resp):
    with pytest.raises(AdapterError) as raised:
        parse_answer(resp)
    assert raised.value.code == "bad_response"


def test_word_times_are_kept_and_junk_words_dropped():
    words = [{"w": "üç", "start_ms": 1.0, "end_ms": 90, "p": 2}, {"w": 3}, "x", {"w": "gün", "p": 0.5}]
    (final,) = parse_answer(httpx.Response(200, json={"text": "üç gün", "words": words}))
    assert final.words == (
        {"w": "üç", "start_ms": 1, "end_ms": 90},
        {"w": "gün", "start_ms": None, "end_ms": None, "p": 0.5},
    )


async def test_in_process_stt_answers_only_what_was_registered():
    adapter = ScriptedStt()
    assert [e.text for e in await one_utterance(adapter, PCM, "tr")] == [""]
    adapter.register(PCM, "evet var")
    assert [(e.type, e.text) for e in await one_utterance(adapter, PCM, "tr")] == [
        ("partial", "evet"),
        ("final", "evet var"),
    ]
    session = adapter.session(language="tr")
    with pytest.raises(AdapterError):
        await session.send(b"\x00")
    adapter.fail_with = "timeout"
    with pytest.raises(AdapterError) as raised:
        await one_utterance(adapter, PCM, "tr")
    assert raised.value.code == "timeout"


async def test_in_process_tts_is_silence_that_follows_the_text():
    adapter = SilentTts()
    short = await adapter.synthesize("evet", language="tr", voice="default")
    long = await adapter.synthesize("evet " * 20, language="tr", voice="default")
    assert short.mime == "audio/wav" and short.data[:4] == b"RIFF" and len(long.data) > len(short.data)
    assert set(short.data[44:]) == {0}
    assert (await adapter.health()).ok
    adapter.fail_with = "quota"
    assert (await adapter.health()).code == "quota"
    with pytest.raises(AdapterError):
        await adapter.synthesize("evet", language="tr", voice="default")


async def test_elevenlabs_behind_the_tts_contract(router):
    url = "https://api.elevenlabs.io/v1/text-to-speech"
    route = router.post(f"{url}/other").mock(
        return_value=httpx.Response(200, content=b"ID3", headers={"content-type": "audio/mpeg"})
    )
    async with httpx.AsyncClient() as client:
        configured = Voice("configured", "eleven_v4")
        adapter = ElevenLabsTtsAdapter(
            ElevenLabsTts(client, "https://api.elevenlabs.io", "k"), lambda: configured
        )
        audio = await adapter.synthesize("merhaba", language="tr", voice="other", fmt="wav")
        assert (audio.data, audio.mime) == (b"ID3", "audio/mpeg") and route.called
        assert audio.fingerprint == Voice("other", "eleven_v4").fingerprint
        router.post(f"{url}/configured").mock(return_value=httpx.Response(500))
        with pytest.raises(AdapterError) as raised:
            await adapter.synthesize("merhaba", language="tr", voice="default")
        assert raised.value.code == "http_5xx"
        assert (await adapter.health()).ok
        keyless = ElevenLabsTtsAdapter(
            ElevenLabsTts(client, "https://api.elevenlabs.io", ""), lambda: configured
        )
        assert (await keyless.health()).code == "unreachable"
        with pytest.raises(AdapterError) as raised:
            await keyless.synthesize("merhaba", language="tr", voice="default")
        assert raised.value.code == "unreachable"
    for legacy in ("http_429", "http_503", "http_401", "not_audio", "no_api_key", "unreachable"):
        assert closed_code(legacy) in ADAPTER_ERROR_CODES
    assert (closed_code("http_429"), closed_code("http_401")) == ("quota", "http_4xx")


def test_settings_keep_todays_provider_unless_told(monkeypatch):
    for name in ("ONVIZIT_STT_ADAPTER", "ONVIZIT_TTS_ADAPTER", "ONVIZIT_STT_URL", "ONVIZIT_TTS_URL"):
        monkeypatch.delenv(name, raising=False)
    s = load_settings()
    assert (s.stt_adapter, s.tts_adapter, s.stt_url, s.tts_url) == ("elevenlabs", "elevenlabs", "", "")
    assert (s.stt_mode, s.stt_silence_commit_ms, s.tts_live_deadline_ms) == ("buffered", 700, 2500)
    monkeypatch.setenv("ONVIZIT_STT_ADAPTER", "http")
    monkeypatch.setenv("ONVIZIT_STT_URL", "http://127.0.0.1:8791/transcribe")
    monkeypatch.setenv("ONVIZIT_STT_SILENCE_COMMIT_MS", "900")
    s = load_settings()
    assert (s.stt_adapter, s.stt_silence_commit_ms) == ("http", 900)
    monkeypatch.setenv("ONVIZIT_TTS_ADAPTER", "cloud")
    with pytest.raises(ValueError, match="ONVIZIT_TTS_ADAPTER"):
        load_settings()
    monkeypatch.setenv("ONVIZIT_TTS_ADAPTER", "fake")
    monkeypatch.setenv("ONVIZIT_TTS_LIVE_DEADLINE_MS", "50")
    with pytest.raises(ValueError, match="ONVIZIT_TTS_LIVE_DEADLINE_MS"):
        load_settings()


def test_speech_endpoints_are_reachable_only_for_the_http_adapters():
    urls = {"stt_url": "http://stt.pod.invalid:8791/t", "tts_url": "http://tts.pod.invalid:8792/s"}
    cloud = EgressPolicy.from_settings(Settings(**urls))
    assert not cloud.is_allowed("stt.pod.invalid") and not cloud.is_allowed("tts.pod.invalid")
    pod = EgressPolicy.from_settings(Settings(stt_adapter="http", tts_adapter="http", **urls))
    assert pod.is_allowed("stt.pod.invalid") and pod.is_allowed("tts.pod.invalid")


def test_adapters_are_picked_from_settings():
    client = httpx.AsyncClient()
    policy = EgressPolicy([])
    legacy = ElevenLabsTts(client, "https://api.elevenlabs.io", "k")
    picked = {
        name: (
            build_stt(Settings(stt_adapter=name), client, policy, "k").name,
            build_tts(Settings(tts_adapter=name), client, legacy).name,
        )
        for name in ("elevenlabs", "http", "fake")
    }
    assert picked == {
        "elevenlabs": ("elevenlabs", "elevenlabs"),
        "http": ("http", "http"),
        "fake": ("fake", "fake"),
    }
    assert build_stt(Settings(stt_adapter="elevenlabs"), client, policy, "k").streaming is True
    assert build_stt(Settings(stt_adapter="http"), client, policy, "k").streaming is False
