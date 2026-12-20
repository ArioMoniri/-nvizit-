from __future__ import annotations

import re

import httpx
import pytest
from onvizit_inference.config import load_settings

from tests.conftest import AUTH, BFF_AUTH, METRICS_AUTH, medlog_bodies

STS_URL = "https://api.elevenlabs.io/v1/voice-changer/NNn9dv8zq2kUo7d3JSGG"
PATH = "/internal/voice/anonymise"
WEBM = b"\x1a\x45\xdf\xa3fake-webm-opus"
MP3 = b"ID3\x04\x00converted-mpeg-frames"


def _post(client, body: bytes = WEBM, content_type: str = "audio/webm;codecs=opus", headers=AUTH):
    return client.post(PATH, content=body, headers={**headers, "Content-Type": content_type})


def _parts(request: httpx.Request) -> dict[str, bytes]:
    """Multipart fields by name (value bytes), parsed from the raw request body."""
    boundary = request.headers["content-type"].split("boundary=")[1].encode()
    out: dict[str, bytes] = {}
    for chunk in request.content.split(b"--" + boundary):
        head, sep, value = chunk.partition(b"\r\n\r\n")
        name = re.search(rb'name="([^"]+)"', head)
        if sep and name:
            out[name.group(1).decode()] = value.removesuffix(b"\r\n")
    return out


def test_converts_voice_via_elevenlabs_speech_to_speech(client, router):
    route = router.post(STS_URL).mock(
        return_value=httpx.Response(200, content=MP3, headers={"content-type": "audio/mpeg"})
    )
    resp = _post(client)
    assert resp.status_code == 200
    assert resp.content == MP3
    assert resp.headers["content-type"] == "audio/mpeg"
    assert resp.headers["x-onvizit-run-id"]
    req = route.calls[0].request
    assert req.headers["xi-api-key"] == "el-key"
    assert req.url.params["output_format"] == "mp3_44100_128"
    parts = _parts(req)
    assert parts["audio"] == WEBM
    assert parts["model_id"] == b"eleven_multilingual_sts_v2"
    assert parts["remove_background_noise"] == b"true"
    assert b'filename="audio.webm"' in req.content and b"Content-Type: audio/webm" in req.content
    # MEDLOG: model id and byte sizes only; never audio, hashes of audio or transcripts.
    (record,) = [b for b in medlog_bodies(router) if b["lane"] == "voice_anonymise"]
    assert record["model_id"] == "eleven_multilingual_sts_v2"
    assert record["input_ref"] == f"bytes:{len(WEBM)}"
    assert record["output_ref"] == f"bytes:{len(MP3)}"
    assert record["outcome"] == "ok" and record["schema_valid"] is True
    assert record["run_id"] == resp.headers["x-onvizit-run-id"]
    metrics = client.get("/metrics").text
    assert 'onvizit_inference_voice_anonymise_total{outcome="ok"} 1.0' in metrics
    assert 'onvizit_inference_voice_anonymise_duration_seconds_count{outcome="ok"} 1.0' in metrics


def test_uses_configured_research_voice(make_client, router):
    route = router.post("https://api.elevenlabs.io/v1/voice-changer/research-voice").mock(
        return_value=httpx.Response(200, content=MP3, headers={"content-type": "audio/mpeg"})
    )
    c = make_client(research_voice_id="research-voice")
    assert _post(c, content_type="audio/ogg").status_code == 200
    assert b'filename="audio.ogg"' in route.calls[0].request.content


def test_research_voice_defaults_to_tts_voice(monkeypatch):
    monkeypatch.setenv("ONVIZIT_TTS_VOICE_ID", "tts-voice")
    monkeypatch.delenv("ONVIZIT_RESEARCH_VOICE_ID", raising=False)
    assert load_settings().research_voice == "tts-voice"
    monkeypatch.setenv("ONVIZIT_RESEARCH_VOICE_ID", "research-voice")
    monkeypatch.setenv("ONVIZIT_VOICE_ANONYMISE_MAX_BYTES", "2048")
    s = load_settings()
    assert s.research_voice == "research-voice" and s.voice_anonymise_max_bytes == 2048


def test_no_elevenlabs_key_is_unavailable(make_client, router):
    route = router.post(STS_URL)
    c = make_client(elevenlabs_api_key="")
    resp = _post(c)
    assert resp.status_code == 503
    assert resp.json() == {"code": "voice_anonymiser_unavailable"}
    assert not route.called
    assert 'onvizit_inference_voice_anonymise_total{outcome="unavailable"} 1.0' in c.get("/metrics").text


@pytest.mark.parametrize(
    "upstream",
    [
        httpx.Response(500, json={"detail": "boom"}),
        httpx.Response(200, content=b"{}", headers={"content-type": "application/json"}),
        httpx.Response(200, content=b"", headers={"content-type": "audio/mpeg"}),
        httpx.ConnectError("down"),
        httpx.ReadTimeout("slow"),
    ],
)
def test_upstream_failure_is_502(client, router, upstream):
    if isinstance(upstream, Exception):
        router.post(STS_URL).mock(side_effect=upstream)
    else:
        router.post(STS_URL).mock(return_value=upstream)
    resp = _post(client)
    assert resp.status_code == 502
    assert resp.json() == {"code": "voice_anonymiser_failed"}
    (record,) = [b for b in medlog_bodies(router) if b["lane"] == "voice_anonymise"]
    assert record["outcome"] in ("error", "timeout") and record["schema_valid"] is False
    assert record["input_ref"] == f"bytes:{len(WEBM)}" and record["output_ref"] == "bytes:0"
    assert record["run_id"] == resp.headers["x-onvizit-run-id"]
    assert 'onvizit_inference_voice_anonymise_total{outcome="failed"} 1.0' in client.get("/metrics").text


def test_only_the_api_caller_may_anonymise(client, router):
    route = router.post(STS_URL)
    assert _post(client, headers=BFF_AUTH).status_code == 403
    assert _post(client, headers=METRICS_AUTH).status_code == 403
    assert _post(client, headers={}).status_code == 401
    forged = {**AUTH, "X-Onvizit-Actor-Role": "metrics"}
    assert _post(client, headers=forged).status_code == 403
    assert not route.called


@pytest.mark.parametrize("content_type", ["audio/wav", "application/octet-stream", "text/plain", ""])
def test_unsupported_media_type_is_415(client, router, content_type):
    route = router.post(STS_URL)
    resp = _post(client, content_type=content_type)
    assert resp.status_code == 415
    assert resp.json() == {"code": "unsupported_media_type"}
    assert not route.called
    assert 'onvizit_inference_voice_anonymise_total{outcome="rejected"} 1.0' in client.get("/metrics").text


def test_size_limits(make_client, router):
    route = router.post(STS_URL).mock(
        return_value=httpx.Response(200, content=MP3, headers={"content-type": "audio/mpeg"})
    )
    c = make_client(voice_anonymise_max_bytes=16)
    too_big = _post(c, body=b"x" * 17, content_type="audio/mpeg")
    assert too_big.status_code == 413 and too_big.json() == {"code": "payload_too_large"}
    # A lying Content-Length cannot smuggle more bytes past the cap.
    streamed = c.post(
        PATH,
        content=iter([b"x" * 10, b"x" * 10]),
        headers={**AUTH, "Content-Type": "audio/mpeg"},
    )
    assert streamed.status_code == 413
    empty = _post(c, body=b"", content_type="audio/mpeg")
    assert empty.status_code == 422 and empty.json() == {"code": "empty_audio"}
    assert not route.called
    assert _post(c, body=b"x" * 16, content_type="audio/mpeg").status_code == 200


def test_the_pod_never_sends_a_voice_off_it(make_client, router):
    """On the pod the api keeps the original voice (owner decision 96); the lane sends nothing anywhere."""
    route = router.post(STS_URL).mock(return_value=httpx.Response(200, content=MP3))
    client = make_client(deployment="onprem")
    resp = _post(client)
    assert resp.status_code == 503
    assert resp.json()["code"] == "voice_anonymiser_unavailable"
    assert not route.called
