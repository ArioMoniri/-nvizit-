"""RB-67: the rest of each endpoint's request is set in the admin panel. Speech to text and text to
speech take a model, a language, a speed and an answer format; the model endpoint takes its key header and
its call timeouts. Nothing new is sent while a setting is blank, so an endpoint set up before keeps working
as it was."""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace
from typing import Any

import httpx
import pytest
from onvizit_inference.config import Settings
from onvizit_inference.connections import Endpoints
from onvizit_inference.egress import EgressPolicy
from onvizit_inference.metrics import Metrics
from onvizit_inference.model.base import ModelRequest
from onvizit_inference.model.gateway import ModelGateway
from onvizit_inference.registry import (
    OPENAI_COMPATIBLE,
    OPENAI_RESPONSES,
    LaneConfig,
    ModelRegistry,
    ResolvedLane,
    lane_headers,
)
from onvizit_inference.runtime_settings import ENDPOINT_KEYS, apply_settings, parse
from onvizit_inference.voice.adapters.base import AdapterError, pcm16_wav
from onvizit_inference.voice.adapters.http_stt import HttpStt, SttShape
from onvizit_inference.voice.adapters.http_tts import HttpTts, TtsShape
from starlette.responses import JSONResponse, Response

from tests.fakes.speech_servers import Seen, SpeechServer, wav_bytes

PCM = b"\x10\x00" * 1600
NEW_KEYS = ("stt.model", "stt.language", "stt.response_format", "tts.model", "tts.language", "tts.speed")


# --- speech to text -------------------------------------------------------------------------------------


async def _stt(server: SpeechServer, shape: SttShape, language: str = "tr") -> str:
    async with httpx.AsyncClient() as client:
        (final,) = await HttpStt(client, server.url("/v1/audio/transcriptions"), shape=shape).transcribe(
            pcm16_wav(PCM), language
        )
        return final.text


async def test_transcriptions_get_the_model_the_format_and_the_language_set_in_the_panel():
    def answer(seen: Seen) -> Response:
        return JSONResponse({"text": "üç gündür"})

    with SpeechServer({"/v1/audio/transcriptions": answer}) as server:
        shape = SttShape(
            wire="multipart",
            form_fields={"model": "from-fields", "temperature": "0"},
            model="stt-model",
            response_format="json",
            language="tr",
        )
        assert await _stt(server, shape, language="tr") == "üç gündür"
        # The named settings win over a form field of the same name; the language code is the visit's.
        assert server.seen[-1].form == {
            "language": "tr",
            "model": "stt-model",
            "response_format": "json",
            "temperature": "0",
        }
        assert set(server.seen[-1].files) == {"file"}
        # A code of another language is never sent for an Arabic visit: it is transcribed in Arabic.
        await _stt(server, shape, language="ar")
        assert server.seen[-1].form["language"] == "ar"
        # `stt.languages` names the code per visit language; `stt.language` only fits its own language.
        regional = dataclasses.replace(shape, language="tr-TR", languages={"ar": "ar-SA", "en": "en-GB"})
        for visit, sent in (("ar", "ar-SA"), ("en", "en-GB"), ("tr", "tr-TR"), ("ru", "ru")):
            await _stt(server, regional, language=visit)
            assert server.seen[-1].form["language"] == sent


async def test_a_blank_model_format_and_language_send_nothing_new():
    with SpeechServer({"/s": lambda s: JSONResponse({"text": "baş"})}) as server:
        async with httpx.AsyncClient() as client:
            await HttpStt(client, server.url("/s"), shape=SttShape(wire="multipart")).transcribe(
                pcm16_wav(PCM), "ar"
            )
            assert server.seen[-1].form == {"language": "ar"}
            await HttpStt(
                client, server.url("/s"), shape=SttShape(model="m", response_format="text")
            ).transcribe(pcm16_wav(PCM), "tr")
            assert server.seen[-1].query == {"language": "tr", "model": "m", "response_format": "text"}


async def test_the_probe_shows_the_model_and_format_it_sent():
    with SpeechServer({"/s": lambda s: JSONResponse({"text": ""})}) as server:
        async with httpx.AsyncClient() as client:
            shape = SttShape(wire="multipart", model="stt-model", response_format="json")
            report = await HttpStt(client, server.url("/s"), shape=shape).inspect(pcm16_wav(PCM), "tr")
    assert report["ok"] and report["request"]["model"] == "stt-model"
    assert report["request"]["response_format"] == "json"


# --- text to speech -------------------------------------------------------------------------------------


async def _tts(server: SpeechServer, shape: TtsShape, language: str = "tr"):
    async with httpx.AsyncClient() as client:
        adapter = HttpTts(client, server.url("/v1/audio/speech"), shape=shape)
        return await adapter.synthesize("Merhaba", language=language, voice="v1", fmt="wav")


async def test_audio_speech_gets_the_model_speed_and_language_set_in_the_panel():
    with SpeechServer(
        {"/v1/audio/speech": lambda s: Response(wav_bytes(), media_type="audio/wav")}
    ) as server:
        plain = await _tts(server, TtsShape(wire="audio_speech", strict_fields=False))
        assert server.seen[-1].json == {
            "input": "Merhaba",
            "language": "tr",
            "voice": "v1",
            "response_format": "wav",
        }
        shaped = await _tts(
            server,
            TtsShape(
                wire="audio_speech", model="tts-model", speed=1.1, language="tr-TR", strict_fields=False
            ),
            "tr",
        )
        assert server.seen[-1].json == {
            "input": "Merhaba",
            "language": "tr-TR",
            "voice": "v1",
            "response_format": "wav",
            "model": "tts-model",
            "speed": 1.1,
        }
        templated = await _tts(
            server, TtsShape(wire="template", body_template={"t": "{text}", "m": "{model}"}, model="x")
        )
        assert server.seen[-1].json == {"t": "Merhaba", "m": "x"}
    # Another model or speed is another sound: its clips are never taken for the old ones.
    assert len({plain.fingerprint, shaped.fingerprint, templated.fingerprint}) == 3


def _strict_server(seen: Seen) -> Response:
    """An OpenAI-style speech server: a field it does not know is a 400, as the hospital's is."""
    known = {"model", "input", "response_format", "voice", "speed"}
    if set(seen.json) - known or "input" not in seen.json:
        return JSONResponse({"error": {"message": "unknown field"}}, status_code=400)
    return Response(wav_bytes(), media_type="audio/wav")


async def test_audio_speech_sends_only_the_fields_that_are_set_by_default():
    """On-site report: the hospital's speech server refused every line (400) because the body always
    carried ``language`` and ``voice``."""
    with SpeechServer({"/v1/audio/speech": _strict_server}) as server:
        async with httpx.AsyncClient() as client:
            adapter = HttpTts(client, server.url("/v1/audio/speech"), wire="audio_speech")
            assert adapter.shape.strict_fields is True
            audio = await adapter.synthesize("Merhaba", language="tr", voice="default", fmt="wav")
            assert audio.data and server.seen[-1].json == {"input": "Merhaba", "response_format": "wav"}
            adapter.set_shape(model="tts-1")
            await adapter.synthesize("Merhaba", language="tr", voice="default", fmt="wav")
            assert server.seen[-1].json == {"input": "Merhaba", "response_format": "wav", "model": "tts-1"}
            # A voice named in the panel (not "default") and a speed are sent; the language only when set.
            adapter.set_shape(speed=1.2)
            await adapter.synthesize("Merhaba", language="tr", voice="alloy", fmt="wav")
            assert server.seen[-1].json == {
                "input": "Merhaba",
                "response_format": "wav",
                "model": "tts-1",
                "voice": "alloy",
                "speed": 1.2,
            }
            adapter.set_shape(language="tr")
            with pytest.raises(AdapterError) as refused:  # this server knows no language field
                await adapter.synthesize("Merhaba", language="tr", voice="alloy", fmt="wav")
            assert refused.value.code == "http_4xx"
            # Off: the earlier body, which this server refuses; a template stays the way to send anything.
            adapter.set_shape(language="", strict_fields=False)
            with pytest.raises(AdapterError):
                await adapter.synthesize("Merhaba", language="tr", voice="alloy", fmt="wav")
            adapter.set_shape(wire="template", body_template={"input": "{text}", "model": "{model}"})
            await adapter.synthesize("Merhaba", language="tr", voice="alloy", fmt="wav")
            assert server.seen[-1].json == {"input": "Merhaba", "model": "tts-1"}


def test_strict_fields_is_a_setting_the_speech_service_applies():
    good, bad = parse({"tts.strict_fields": False})
    assert good == {"tts.strict_fields": False} and not bad
    assert parse({"tts.strict_fields": "no"})[1] == ["tts.strict_fields"]
    assert "tts.strict_fields" in ENDPOINT_KEYS
    assert Settings().tts_strict_fields is True


async def test_a_blank_model_and_speed_keep_the_fingerprint_of_clips_made_before():
    with SpeechServer(
        {"/v1/audio/speech": lambda s: Response(wav_bytes(), media_type="audio/wav")}
    ) as server:
        before = await _tts(server, TtsShape())
        after = await _tts(server, TtsShape(model="", speed=0.0, language=""))
    assert before.fingerprint == after.fingerprint


def test_a_speed_out_of_bounds_is_refused_by_the_shape():
    with pytest.raises(ValueError):
        TtsShape(speed=5.0)


# --- the settings reach the adapters --------------------------------------------------------------------


def test_the_new_keys_are_checked_like_the_panel_checks_them():
    good, bad = parse(
        {
            "stt.model": "a/b-1",
            "stt.language": "en-GB",
            "stt.response_format": "verbose_json",
            "tts.model": "",
            "tts.language": "",
            "tts.speed": 1.25,
            "model.auth_header": "X-Api-Key",
            "model.timeout_ms.interactive": 9000,
            "model.timeout_ms.background": 30000,
        }
    )
    assert not bad and len(good) == 9
    _, bad = parse(
        {
            "stt.model": "two words",
            "stt.language": "Turkish",
            "tts.speed": True,
            "model.auth_header": "Bad Header",
            "model.timeout_ms.interactive": 100,
        }
    )
    assert sorted(bad) == sorted(
        ["stt.model", "stt.language", "tts.speed", "model.auth_header", "model.timeout_ms.interactive"]
    )
    assert parse({"tts.speed": 4.5})[1] == ["tts.speed"]
    assert parse({"tts.speed": 1})[0] == {"tts.speed": 1}
    assert set(NEW_KEYS) | {"model.auth_header"} <= set(ENDPOINT_KEYS)


def _endpoints(relay: Any, live: Any, registry: Any) -> Endpoints:
    return Endpoints({}, EgressPolicy(()), registry, relay, live, None, {})


async def test_the_panel_values_are_handed_to_the_adapters_and_the_registry():
    async with httpx.AsyncClient() as client:
        relay = SimpleNamespace(adapter=HttpStt(client, "http://127.0.0.1:9/stt"))
        live = SimpleNamespace(adapter=HttpTts(client, "http://127.0.0.1:9/tts"))
        registry = ModelRegistry(Settings(), client, Metrics(), remote=False)
        _endpoints(relay, live, registry).apply(
            {
                "stt.model": "stt-model",
                "stt.language": "tr",
                "stt.response_format": "json",
                "tts.model": "tts-model",
                "tts.language": "tr",
                "tts.speed": 1.2,
                "model.auth_header": "X-Api-Key",
            }
        )
    stt, tts = relay.adapter.shape, live.adapter.shape
    assert (stt.model, stt.language, stt.response_format) == ("stt-model", "tr", "json")
    assert (tts.model, tts.language, tts.speed) == ("tts-model", "tr", 1.2)
    assert registry.auth_header == "X-Api-Key"
    lane = await registry.resolve("planner")
    assert lane is not None and lane.auth_header == "X-Api-Key"


def _lane(key: str, header: str = "Authorization") -> ResolvedLane:
    return ResolvedLane(LaneConfig("planner", OPENAI_RESPONSES, "", "m", 20000), "", key, False, header)


def test_the_model_key_goes_in_the_header_set_in_the_panel():
    assert lane_headers(_lane("k")) == {"Authorization": "Bearer k"}
    assert lane_headers(_lane("Basic abc")) == {"Authorization": "Basic abc"}
    assert lane_headers(_lane("k", "X-Api-Key")) == {"X-Api-Key": "k"}
    assert lane_headers(_lane("", "X-Api-Key")) == {}


@pytest.mark.parametrize("provider", [OPENAI_RESPONSES, OPENAI_COMPATIBLE])
async def test_a_model_call_carries_the_header_and_the_class_timeout(provider: str):
    seen: list[httpx.Request] = []
    timeouts: list[Any] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        timeouts.append(request.extensions.get("timeout"))
        if provider == OPENAI_RESPONSES:
            return httpx.Response(200, json={"output_text": "ok"})
        return httpx.Response(200, json={"choices": [{"message": {"content": "ok"}}], "model": "m"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        gateway = ModelGateway(client, Settings(), Metrics())
        t = SimpleNamespace(gateway=gateway, relay=SimpleNamespace(), live=SimpleNamespace())
        apply_settings(
            {"model.timeout_ms.interactive": 9000, "model.timeout_ms.background": 45000},
            gateway=t.gateway,
            relay=t.relay,
            live=t.live,
        )
        lane = ResolvedLane(
            LaneConfig("followup", provider, "http://127.0.0.1:9/v1", "m", 20000),
            "http://127.0.0.1:9/v1",
            "secret-value",
            False,
            "X-Api-Key",
        )
        await gateway.chat(lane, [{"role": "user", "content": "x"}])
        await gateway.chat(lane, [{"role": "user", "content": "x"}], priority="background")
        await gateway.chat(lane, [{"role": "user", "content": "x"}], timeout_s=2.0)
    assert all(r.headers["x-api-key"] == "secret-value" and "authorization" not in r.headers for r in seen)
    assert [t["read"] for t in timeouts] == [9.0, 45.0, 2.0], "a lane's own deadline still wins"


async def test_without_a_panel_timeout_the_lane_timeout_stays():
    timeouts: list[Any] = []

    def handler(request: httpx.Request) -> httpx.Response:
        timeouts.append(request.extensions["timeout"]["read"])
        return httpx.Response(200, json={"output_text": "ok"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        gateway = ModelGateway(client, Settings(), Metrics())
        lane = ResolvedLane(
            LaneConfig("planner", OPENAI_RESPONSES, "", "m", 20000), "http://127.0.0.1:9/v1", "", False
        )
        await gateway.complete(lane, ModelRequest(job="planner", instructions="i", input="x"))
    assert timeouts == [20.0]


def test_a_pin_set_in_the_panel_reaches_the_egress_transport_for_that_endpoint_only():
    """``stt.tls_pin_sha256`` (and the model's and the voice's): the key an endpoint may keep using
    once its certificate has expired (onvizit_obs.tlspin), by its host and port."""
    from onvizit_inference.runtime_settings import parse

    pin, other = "a" * 64, "b" * 64
    policy = EgressPolicy(())
    endpoints = Endpoints({}, policy, SimpleNamespace(), None, None, None, {})
    endpoints.apply({"stt.url": "https://stt.example/v1/audio/transcriptions", "stt.tls_pin_sha256": pin})
    assert policy.pins() == {"stt.example:443": pin}
    endpoints.apply({"tts.url": "https://10.0.0.5:8443/tts", "tts.tls_pin_sha256": other})
    assert policy.pins() == {"stt.example:443": pin, "10.0.0.5:8443": other}
    endpoints.apply({"stt.tls_pin_sha256": ""})
    assert policy.pins() == {"10.0.0.5:8443": other}
    good, bad = parse({"stt.tls_pin_sha256": pin, "model.tls_pin_sha256": "A" * 64, "tts.tls_pin_sha256": ""})
    assert good == {"stt.tls_pin_sha256": pin, "tts.tls_pin_sha256": ""} and bad == ["model.tls_pin_sha256"]
    assert {"stt.tls_pin_sha256", "tts.tls_pin_sha256", "model.tls_pin_sha256"} <= set(ENDPOINT_KEYS)


def test_the_egress_transport_pins_by_default():
    from onvizit_inference.egress import EgressGuardTransport
    from onvizit_obs.onnet import OnNetBackend
    from onvizit_obs.tlspin import PinnedTransport

    inner = EgressGuardTransport(EgressPolicy(()))._inner
    # The pin transport, its connections made by the on-pod address check (onvizit_obs.onnet).
    assert isinstance(inner.inner, PinnedTransport)
    assert isinstance(inner.inner._pool._network_backend.inner, OnNetBackend)


# --- the visit's language: a code and a voice per booth language --------------------------------------


async def test_each_line_is_spoken_in_its_own_language_with_its_own_voice():
    from onvizit_inference.voice.live import LiveSpeech

    with SpeechServer(
        {"/v1/audio/speech": lambda s: Response(wav_bytes(), media_type="audio/wav")}
    ) as server:
        async with httpx.AsyncClient() as client:
            shape = TtsShape(wire="audio_speech", language="tr-TR", languages={"en": "en-GB"})
            adapter = HttpTts(client, server.url("/v1/audio/speech"), shape=shape)
            live = LiveSpeech(
                adapter,
                lambda text, language: text,
                voice="default",
                fmt="wav",
                deadline_ms=2500,
                languages=("tr", "en", "ar", "ru"),
            )
            live.voices = {"tr": "tr-voice", "en": "en-voice", "ar": "ar-voice"}
            sent = {}
            for n, lang in enumerate(("tr", "en", "ar", "ru")):
                await live.prepare("visit1", f"line{n}", "Merhaba", lang)
                body = server.seen[-1].json
                # tts.strict_fields (on by default) sends no voice for ``default``: the service's own.
                sent[lang] = (body["language"], body.get("voice", "default"))
    # An Arabic or Russian line is never sent as Turkish; a language with no voice of its own uses tts.voice.
    assert sent == {
        "tr": ("tr-TR", "tr-voice"),
        "en": ("en-GB", "en-voice"),
        "ar": ("ar", "ar-voice"),
        "ru": ("ru", "default"),
    }
    assert live.voice_notes() == ["ru: no voice in tts.voices; spoken with tts.voice"]


def test_the_probe_names_the_voice_of_each_language_and_notes_a_language_without_one():
    from onvizit_inference.connections import voices_of

    live = SimpleNamespace(
        adapter=SimpleNamespace(shape=TtsShape(languages={"ar": "ar-SA"})),
        languages=("tr", "ar"),
        voices={"tr": "tr-voice"},
        voice="default",
    )
    live.voice_for = lambda lang: live.voices.get(lang) or live.voice
    live.voice_notes = lambda: ["ar: no voice in tts.voices; spoken with tts.voice"]
    assert voices_of(live) == {
        "languages": {
            "tr": {"voice": "tr-voice", "own_voice": True, "language": "tr"},
            "ar": {"voice": "default", "own_voice": False, "language": "ar-SA"},
        },
        "notes": ["ar: no voice in tts.voices; spoken with tts.voice"],
    }


def test_per_language_speech_settings_are_checked_and_applied():

    good, bad = parse(
        {
            "stt.languages": {"en": "en-GB", "ar": "ar-SA"},
            "tts.languages": {"de": "de-DE"},
            "tts.voices": {"ru": "bad voice"},
        }
    )
    assert good == {"stt.languages": {"en": "en-GB", "ar": "ar-SA"}}
    assert sorted(bad) == ["tts.languages", "tts.voices"]
    live = SimpleNamespace(voices={}, adapter=None)
    gateway = SimpleNamespace(
        set_queue_timeouts=lambda **kw: None, breaker_limits=(1, 1), responses=SimpleNamespace(retries=0)
    )
    apply_settings({"tts.voices": {"ar": "ar-voice"}}, gateway=gateway, relay=SimpleNamespace(), live=live)
    assert live.voices == {"ar": "ar-voice"}
