"""The step tracer in the speech service: lane spans under the api's step, spans back in the response
header, and replays of three past site errors (made-up requests, no patient data) whose origin step the
trace must name: /tts using the wrong adapter, a TTS wire adding fields the hospital refuses, and the
inference log going silent."""

from __future__ import annotations

import logging

import httpx
import pytest
from onvizit_inference import step_wiring
from onvizit_inference.voice.adapters.base import AdapterError
from onvizit_inference.voice.adapters.http_tts import HttpTts, TtsShape
from onvizit_obs import origin, steps

from tests.conftest import AUTH

TTS_URL = "https://api.elevenlabs.io/v1/text-to-speech/NNn9dv8zq2kUo7d3JSGG"
MP3 = b"ID3\x04\x00fake-mpeg-frames"
CALLER_TRACE = "4bf9" + "2f35" * 7  # a made-up trace id, built so no scanner takes it for a key
CALLER_SPAN = "00f067aa0ba902b7"
FROM_API = {
    **AUTH,
    "traceparent": f"00-{CALLER_TRACE}-{CALLER_SPAN}-01",
    "tracestate": "onvizit=s:call.tts",
}


@pytest.fixture(autouse=True)
def fresh() -> None:
    steps.recorder().clear()


@pytest.fixture(autouse=True)
def log_configured():
    """The service's log set up as the pod's launcher sets it: INFO lines reach a handler (the file)."""
    log = logging.getLogger(step_wiring.LOGGER)
    handler, level = logging.StreamHandler(), log.level
    log.addHandler(handler)
    log.setLevel(logging.INFO)
    yield log
    log.removeHandler(handler)
    log.setLevel(level)


def _spans(resp: httpx.Response) -> list[steps.SpanRecord]:
    spans = steps.decode_header(resp.headers.get(steps.HEADER))
    assert spans, "the spans go back to the caller"
    return spans


def test_root_steps_and_classes() -> None:
    assert step_wiring.root_step("/internal/extract") == "lane.extract"
    assert step_wiring.root_step("/internal/rank/plan") == "lane.rank"
    assert step_wiring.root_step("/internal/red-check") == "lane.red_check"
    assert step_wiring.root_step("/tts") == "lane.tts"
    assert step_wiring.root_step("/healthz") is None and step_wiring.root_step("/clips/a.mp3") is None
    req = httpx.Request("POST", "https://x/v1/speech-to-text")
    assert step_wiring.classify("elevenlabs", req) == "adapter.stt"
    assert step_wiring.classify("model", req) == "adapter.model"
    assert step_wiring.classify("api", req) == "call.api"
    assert step_wiring.classify(None, req) is None


def test_lane_span_hangs_under_the_api_and_goes_back(client, router) -> None:
    router.post(TTS_URL).mock(
        return_value=httpx.Response(200, content=MP3, headers={"content-type": "audio/mpeg"})
    )
    resp = client.post("/tts", json={"text_tr": "Merhaba"}, headers=FROM_API)
    assert resp.status_code == 200
    spans = _spans(resp)
    lane = next(s for s in spans if s.step == "lane.tts")
    assert lane.trace_id == CALLER_TRACE and lane.parent_id == CALLER_SPAN and lane.service == "inference"
    adapter = next(s for s in spans if s.step == "adapter.tts")
    assert adapter.parent_id == lane.span_id and adapter.attrs["endpoint"] == "elevenlabs"
    assert resp.headers["traceresponse"].split("-")[1] == CALLER_TRACE
    # Only the registry call the test's api answers 503 (the lane goes on with its defaults) failed.
    assert [s.step for s in spans if s.failed] == ["call.api"] and not [s for s in spans if s.check]


def test_replay_tts_used_the_wrong_adapter(make_client, router) -> None:
    """Site error: on the hospital server /tts spoke through the cloud voice while tts.adapter said http."""
    router.post(TTS_URL).mock(
        return_value=httpx.Response(200, content=MP3, headers={"content-type": "audio/mpeg"})
    )
    client = make_client(deployment="onprem", tts_adapter="http", tts_url="http://127.0.0.1:8792/tts")
    # The regression replayed: the clip service lost its configured adapter and speaks the cloud's voice
    # (#323 made clips follow tts.adapter, so the fault is put back by hand).
    client.app.state.services.clips.set_adapter(None)
    # Viva's line by name: an unnamed live line on the pod is Vela's on-prem voice (#354), not this lane.
    resp = client.post("/tts", json={"text_tr": "Merhaba", "speaker": "viva"}, headers=FROM_API)
    ex = origin.explain(CALLER_TRACE, _spans(resp))
    assert ex.origin_step == "lane.tts"
    assert ex.origin is not None and ex.origin.check == "adapter.matches_config"
    assert ex.origin.attrs["configured"] == "http" and ex.origin.attrs["adapter"] == "elevenlabs"


async def test_replay_tts_wire_added_fields_the_hospital_refuses(monkeypatch) -> None:
    """Site error: the contract wire sent a field the hospital endpoint does not take; it answered 422."""
    real_body = TtsShape.body

    def with_extra(self: TtsShape, *args: object) -> dict[str, object]:
        return {**real_body(self, *args), "speed": 1.0}  # the regression: a field nobody set

    monkeypatch.setattr(TtsShape, "body", with_extra)

    def hospital(request: httpx.Request) -> httpx.Response:
        import json

        body = json.loads(request.content)
        if set(body) - {"text", "language", "voice", "format"}:
            return httpx.Response(422, json={"detail": "extra fields not permitted"})
        return httpx.Response(200, content=MP3, headers={"content-type": "audio/mpeg"})

    names = {"tts.hospital": "tts"}
    inner = httpx.MockTransport(hospital)
    async with httpx.AsyncClient(transport=step_wiring.transport(inner, names)) as client:
        adapter = HttpTts(client, "http://tts.hospital/speak")
        with pytest.raises(AdapterError), steps.step("lane.tts"):
            await adapter.synthesize("Merhaba", language="tr", voice="default", fmt="mp3")
    spans = steps.recorder().recent()
    ex = origin.explain(spans[0].trace_id, spans)
    assert ex.origin_step == "adapter.tts"
    assert ex.origin is not None and ex.origin.check == "wire.fields_allowed"
    assert ex.origin.attrs["wire"] == "tts.contract" and ex.origin.attrs["fields"] == 1
    lane = next(s for s in spans if s.step == "lane.tts")
    assert lane.status == "error" and not lane.origin, "the 422 the lane failed with links to the wire check"


async def test_tts_wire_check_passes_fields_the_settings_add() -> None:
    def ok(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, content=MP3, headers={"content-type": "audio/mpeg"})

    async with httpx.AsyncClient(
        transport=step_wiring.transport(httpx.MockTransport(ok), {"t": "tts"})
    ) as client:
        adapter = HttpTts(client, "http://t/speak", shape=TtsShape(speed=1.2, model="m1"))
        with steps.step("lane.tts"):
            await adapter.synthesize("Merhaba", language="tr", voice="default", fmt="mp3")
    spans = steps.recorder().recent()
    assert not [s for s in spans if s.check], [s.check for s in spans]


def test_replay_inference_log_went_silent(client, router, log_configured) -> None:
    """Site error: var/log/inference.log stopped getting model-call lines (the INFO lines had no handler
    that took them: the logger's level was WARNING)."""
    router.post(TTS_URL).mock(
        return_value=httpx.Response(200, content=MP3, headers={"content-type": "audio/mpeg"})
    )
    log_configured.setLevel(logging.WARNING)
    resp = client.post("/tts", json={"text_tr": "Merhaba"}, headers=FROM_API)
    ex = origin.explain(CALLER_TRACE, _spans(resp))
    assert ex.origin_step == "log.write"
    assert ex.origin is not None and ex.origin.check == "log.reachable"
    assert ex.chain[0].step == "lane.tts"


def test_unknown_internal_path_blames_the_caller(client) -> None:
    resp = client.post("/internal/nothing-here", json={}, headers=FROM_API)
    assert resp.status_code == 404
    ex = origin.explain(CALLER_TRACE, _spans(resp))
    assert ex.origin_step == "call.tts" and ex.origin is not None and ex.origin.check == "openapi.route_known"
