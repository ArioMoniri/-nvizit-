"""The generic HTTP speech adapters against loopback services of every request mode and answer shape the
admin panel can describe (docs/contracts/onprem-v1.md 7.4): the hospital's own services each answer in
their own shape."""

from __future__ import annotations

import base64
import os
from pathlib import Path

import httpx
import pytest
from onvizit_inference.voice.adapters import shapes
from onvizit_inference.voice.adapters.base import AdapterError, pcm16_wav
from onvizit_inference.voice.adapters.http_stt import HttpStt, SttShape
from onvizit_inference.voice.adapters.http_tts import HttpTts, TtsShape
from starlette.responses import JSONResponse, PlainTextResponse, Response

from tests.fakes.speech_servers import Seen, SpeechServer, wav_bytes

PCM = b"\x10\x00" * 1600
SILENCE = pcm16_wav(b"\x00\x00" * 16000)


# --- shapes ---------------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("body", "path", "text"),
    [
        ({"text": "üç gün"}, "text", "üç gün"),
        ({"transcript": "ağrı"}, "transcript", "ağrı"),
        ({"result": {"text": "baş"}}, "result.text", "baş"),
        ({"segments": [{"text": " baş "}, {"text": "ağrıyor"}]}, "segments[].text", "baş ağrıyor"),
        ({"segments": []}, "segments[].text", ""),
    ],
)
def test_the_transcript_is_found_among_the_common_keys(body, path, text):
    assert shapes.find_text(body) == (text, path)


def test_a_configured_path_wins_and_a_missing_one_is_a_bad_response():
    body = {"text": "wrong", "outputs": [{"utterance": "right"}]}
    assert shapes.find_text(body, "outputs.0.utterance") == ("right", "outputs.0.utterance")
    with pytest.raises(AdapterError) as raised:
        shapes.find_text({"nothing": 1})
    assert raised.value.code == "bad_response"
    assert shapes.valid_path("segments[].text") and not shapes.valid_path("a..b")


def test_audio_is_named_by_its_first_bytes():
    assert shapes.sniff(wav_bytes()) == "wav"
    assert shapes.sniff(b"ID3\x04rest") == "mp3" and shapes.sniff(b"\xff\xfb\x90") == "mp3"
    assert shapes.sniff(b"OggS....") == "ogg" and shapes.sniff(b"fLaC....") == "flac"
    assert shapes.sniff(b'{"audio": 1}') is None


@pytest.mark.parametrize(
    ("body", "found"),
    [
        ({"audio": "UklG"}, ("base64", "audio", "UklG")),
        ({"result": {"wav": "UklG"}}, ("base64", "result.wav", "UklG")),
        ({"url": "/a.wav"}, ("url", "url", "/a.wav")),
        ({"path": "/srv/out/a.wav"}, ("file", "path", "/srv/out/a.wav")),
        ({"file": "http://h/a.wav"}, ("url", "file", "http://h/a.wav")),
    ],
)
def test_audio_is_found_among_the_common_keys(body, found):
    assert shapes.find_audio(body) == found


# --- speech to text -------------------------------------------------------------------------------------


def _json(body: object, status: int = 200) -> JSONResponse:
    return JSONResponse(body, status_code=status)


async def _stt(server: SpeechServer, path: str, shape: SttShape, **kw) -> str:
    async with httpx.AsyncClient() as client:
        adapter = HttpStt(client, server.url(path), shape=shape, **kw)
        (final,) = await adapter.transcribe(pcm16_wav(PCM), "tr")
        return final.text


async def test_multipart_with_its_field_name_and_extra_fields():
    def answer(seen: Seen) -> Response:
        return _json({"text": "üç gündür ağrı"}) if "audio" in seen.files else _json({}, 422)

    with SpeechServer({"/transcribe": answer}) as server:
        shape = SttShape(wire="multipart", file_field="audio", form_fields={"task": "transcribe"})
        assert await _stt(server, "/transcribe", shape) == "üç gündür ağrı"
        seen = server.seen[-1]
        name, ctype, data = seen.files["audio"]
        assert (name, ctype, shapes.sniff(data)) == ("utterance.wav", "audio/wav", "wav")
        assert seen.form == {"language": "tr", "task": "transcribe"}


async def test_raw_body_with_its_content_type_and_query_fields():
    def answer(seen: Seen) -> Response:
        return _json({"result": {"transcript": "baş ağrısı"}})

    with SpeechServer({"/transcribe": answer}) as server:
        shape = SttShape(wire="raw", content_type="application/octet-stream", form_fields={"lang": "tr"})
        assert await _stt(server, "/transcribe", shape) == "baş ağrısı"
        seen = server.seen[-1]
        assert seen.headers["content-type"] == "application/octet-stream"
        assert seen.query == {"lang": "tr"} and shapes.sniff(seen.body) == "wav"


async def test_segments_are_joined_and_a_plain_text_answer_is_the_transcript():
    with SpeechServer(
        {
            "/seg": lambda s: _json({"segments": [{"text": "boğazım"}, {"text": "yanıyor"}]}),
            "/plain": lambda s: PlainTextResponse(" öksürük var \n"),
        }
    ) as server:
        multipart = SttShape(wire="multipart")
        assert await _stt(server, "/seg", multipart) == "boğazım yanıyor"
        assert await _stt(server, "/plain", multipart) == "öksürük var"


async def test_a_dotted_path_overrides_detection():
    body = {"text": "not this", "outputs": [{"utterance": "bu"}]}
    with SpeechServer({"/t": lambda s: _json(body)}) as server:
        assert await _stt(server, "/t", SttShape(wire="multipart", text_path="outputs.0.utterance")) == "bu"
        with pytest.raises(AdapterError) as raised:
            await _stt(server, "/t", SttShape(wire="multipart", text_path="outputs.0.missing"))
        assert raised.value.code == "bad_response"


async def test_audio_is_converted_to_the_format_the_endpoint_takes():
    with SpeechServer({"/t": lambda s: _json({"text": "tamam"})}) as server:
        assert await _stt(server, "/t", SttShape(wire="multipart", audio_format="flac")) == "tamam"
        name, ctype, data = server.seen[-1].files["file"]
        assert (name, ctype, shapes.sniff(data)) == ("utterance.flac", "audio/flac", "flac")


async def test_the_key_goes_in_the_configured_header():
    with SpeechServer({"/t": lambda s: _json({"text": "x"})}) as server:
        await _stt(server, "/t", SttShape(wire="multipart", auth_header="X-Api-Key"), api_key="k1")
        assert server.seen[-1].headers["x-api-key"] == "k1" and "authorization" not in server.seen[-1].headers
        await _stt(server, "/t", SttShape(wire="multipart"), api_key="k2")
        assert server.seen[-1].headers["authorization"] == "Bearer k2"


async def test_the_probe_finds_the_shape_the_endpoint_takes():
    """Configured ``contract``; the service only takes a multipart ``file``: the probe says so and where the
    transcript was found, so the panel can offer to keep both."""

    def answer(seen: Seen) -> Response:
        if "file" not in seen.files:
            return _json({"detail": [{"loc": ["body", "file"], "msg": "field required"}]}, 422)
        return _json({"result": {"text": ""}, "language": "tr"})

    with SpeechServer({"/transcribe": answer}) as server:
        async with httpx.AsyncClient() as client:
            adapter = HttpStt(client, server.url("/transcribe"))
            report = await adapter.inspect(SILENCE, "tr")
    assert report["ok"] and report["code"] is None and report["configured"] is False
    assert report["request"] == {"wire": "multipart", "audio_format": "wav16k", "file_field": "file"}
    assert report["response"]["text_path"] == "result.text"
    assert {"result", "result.text", "language"} <= set(report["response"]["keys"])


async def test_the_probe_stops_at_a_refused_key_and_names_unknown_answers():
    with SpeechServer(
        {"/k": lambda s: _json({}, 401), "/odd": lambda s: _json({"words_only": []})}
    ) as server:
        async with httpx.AsyncClient() as client:
            refused = await HttpStt(client, server.url("/k"), wire="multipart").inspect(SILENCE, "tr")
            assert (refused["ok"], refused["code"]) == (False, "unauthorized")
            assert len(server.seen) == 1, "a refused key is not retried with other shapes"
            odd = await HttpStt(client, server.url("/odd"), wire="multipart").inspect(SILENCE, "tr")
    assert (odd["code"], odd["response"]["text_path"], odd["response"]["keys"]) == (
        "bad_response",
        None,
        ["words_only"],
    )


# --- text to speech -------------------------------------------------------------------------------------


async def _tts(server: SpeechServer, path: str, shape: TtsShape, fmt: str = "wav", **kw):
    async with httpx.AsyncClient() as client:
        adapter = HttpTts(client, server.url(path), shape=shape, **kw)
        return await adapter.synthesize("Merhaba", language="tr", voice="default", fmt=fmt)


async def test_raw_audio_by_content_type_or_by_its_bytes():
    wav = wav_bytes()
    with SpeechServer(
        {
            "/typed": lambda s: Response(wav, media_type="audio/wav"),
            "/octet": lambda s: Response(wav, media_type="application/octet-stream"),
            "/bare": lambda s: Response(wav, media_type="text/html"),
        }
    ) as server:
        for path in ("/typed", "/octet", "/bare"):
            audio = await _tts(server, path, TtsShape())
            assert (audio.mime, audio.data) == ("audio/wav", wav)


async def test_wav_is_normalised_to_mp3_for_the_clip_store():
    with SpeechServer({"/s": lambda s: Response(wav_bytes(), media_type="audio/wav")}) as server:
        audio = await _tts(server, "/s", TtsShape(), fmt="mp3")
    assert audio.mime == "audio/mpeg" and shapes.sniff(audio.data) == "mp3"


@pytest.mark.parametrize("key", ["audio", "audio_base64", "wav", "data", "b64"])
async def test_json_with_base64_audio_under_each_common_key(key):
    encoded = base64.b64encode(wav_bytes()).decode()
    with SpeechServer({"/s": lambda s: _json({key: encoded, "sample_rate": 16000})}) as server:
        audio = await _tts(server, "/s", TtsShape())
    assert shapes.sniff(audio.data) == "wav"


async def test_base64_as_a_data_uri_and_under_a_configured_path():
    encoded = "data:audio/wav;base64," + base64.b64encode(wav_bytes()).decode()
    with SpeechServer({"/s": lambda s: _json({"output": {"clip": encoded}})}) as server:
        with pytest.raises(AdapterError):
            await _tts(server, "/s", TtsShape(response="base64", audio_path="output.missing"))
        audio = await _tts(server, "/s", TtsShape(response="base64", audio_path="output.clip"))
    assert shapes.sniff(audio.data) == "wav"


async def test_a_url_is_fetched_from_the_same_host_only():
    wav = wav_bytes()
    with SpeechServer(
        {
            "/s": lambda s: _json({"audio_url": "/files/out.wav"}),
            "/abs": lambda s: _json({"url": "http://10.9.9.9:1/out.wav"}),
            "/files/out.wav": lambda s: Response(wav, media_type="audio/wav"),
        }
    ) as server:
        assert (await _tts(server, "/s", TtsShape())).data == wav
        assert server.seen[-1].method == "GET" and server.seen[-1].path == "/files/out.wav"
        with pytest.raises(AdapterError) as raised:
            await _tts(server, "/abs", TtsShape())
        assert raised.value.code == "not_audio"
        assert server.seen[-1].path == "/abs", "another host is never called"


async def test_a_file_path_is_read_only_under_the_allowed_folder(tmp_path: Path):
    allowed, other = tmp_path / "tts-out", tmp_path / "elsewhere"
    allowed.mkdir()
    other.mkdir()
    (allowed / "a.wav").write_bytes(wav_bytes())
    (other / "b.wav").write_bytes(wav_bytes())
    os.symlink(other / "b.wav", allowed / "link.wav")
    paths = {"/in": allowed / "a.wav", "/out": other / "b.wav", "/link": allowed / "link.wav"}
    with SpeechServer({p: (lambda s, f=f: _json({"path": str(f)})) for p, f in paths.items()}) as server:
        audio = await _tts(server, "/in", TtsShape(file_root=str(allowed)))
        assert shapes.sniff(audio.data) == "wav"
        for path in ("/out", "/link"):
            with pytest.raises(AdapterError) as raised:
                await _tts(server, path, TtsShape(file_root=str(allowed)))
            assert raised.value.code == "not_audio"
        with pytest.raises(AdapterError):
            await _tts(server, "/in", TtsShape(response="file"))  # no folder allowed: no file is read


async def test_a_template_body_carries_extra_fields_and_the_text():
    with SpeechServer({"/s": lambda s: Response(wav_bytes(), media_type="audio/wav")}) as server:
        template = {"text": "{text}", "speaker": "{voice}", "speed": 1.1, "denoise": True}
        audio = await _tts(server, "/s", TtsShape(wire="template", body_template=template))
        assert server.seen[-1].json == {
            "text": "Merhaba",
            "speaker": "default",
            "speed": 1.1,
            "denoise": True,
        }
        plain = await _tts(server, "/s", TtsShape())
    assert audio.fingerprint != plain.fingerprint, "another template is another voice"


async def test_the_secondary_endpoint_answers_when_the_primary_fails():
    with SpeechServer(
        {
            "/a": lambda s: _json({"error": "busy"}, 503),
            "/b": lambda s: _json({"wav": base64.b64encode(wav_bytes()).decode()}),
        }
    ) as server:
        async with httpx.AsyncClient() as client:
            adapter = HttpTts(client, server.url("/a"), secondary_url=server.url("/b"))
            adapter.set_secondary_shape(body_template={"prompt": "{text}"}, audio_path="")
            audio = await adapter.synthesize("Merhaba", language="tr", voice="default", fmt="wav")
            assert [s.path for s in server.seen] == ["/a", "/b"]
            assert server.seen[-1].json == {"prompt": "Merhaba"}
            alone = HttpTts(
                client, server.url("/b"), shape=TtsShape(wire="template", body_template={"prompt": "{text}"})
            )
            same = await alone.synthesize("Merhaba", language="tr", voice="default", fmt="wav")
            assert audio.fingerprint != same.fingerprint, "a fallback clip is never taken for the primary's"
            adapter.set_secondary_url("")
            with pytest.raises(AdapterError) as raised:
                await adapter.synthesize("Merhaba", language="tr", voice="default", fmt="wav")
    assert raised.value.code == "http_5xx"


async def test_the_probe_reports_what_it_found():
    encoded = base64.b64encode(wav_bytes(1.0)).decode()
    with SpeechServer({"/s": lambda s: _json({"result": {"audio": encoded}, "sr": 16000})}) as server:
        async with httpx.AsyncClient() as client:
            report = await HttpTts(client, server.url("/s"), fmt="mp3").inspect("primary")
            missing = await HttpTts(client, server.url("/s")).inspect("secondary")
    assert report["ok"] and server.seen[-1].json["text"] == "Merhaba"
    assert report["request"] == {"wire": "contract", "fields": ["format", "language", "text", "voice"]}
    assert (report["response"]["kind"], report["response"]["audio_path"]) == ("base64", "result.audio")
    assert report["audio"]["format"] == "wav" and report["audio"]["output"] == "mp3"
    assert 950 <= report["audio"]["duration_ms"] <= 1100
    assert missing == {"ok": False, "code": "not_configured", "latency_ms": 0}
