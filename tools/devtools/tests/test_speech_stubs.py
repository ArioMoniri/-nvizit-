"""The STT and TTS stand-ins: one test per behaviour."""

from __future__ import annotations

import io
import json
import wave

import httpx
import pytest
from onvizit_devtools.audio import tone_pcm, tone_wav, wav_seconds
from onvizit_devtools.server import StubServer
from onvizit_devtools.stt import DEFAULT_TRANSCRIPT, SttStub, filename_for
from onvizit_devtools.tts import TtsStub

AUDIO = tone_wav(0.3)


def transcribe(
    server: StubServer, audio: bytes = AUDIO, name: str = "a.wav", timeout: float = 5, **form: str
):
    return httpx.post(
        f"{server.base_url}/v1/audio/transcriptions",
        files={"file": (name, audio, "audio/wav")},
        data={"language": "tr", **form},
        timeout=timeout,
    )


def speak(server: StubServer, timeout: float = 5, **body: object) -> httpx.Response:
    payload = {"input": "merhaba", "voice": "v", "response_format": "wav", **body}
    return httpx.post(f"{server.base_url}/v1/audio/speech", json=payload, timeout=timeout)


# ── audio helpers ────────────────────────────────────────────────────────────────────────────────────


def test_tone_is_a_readable_mono_16_bit_wav_of_the_asked_length() -> None:
    with wave.open(io.BytesIO(tone_wav(0.5, sample_rate=16000))) as wav:
        assert (wav.getnchannels(), wav.getsampwidth(), wav.getframerate()) == (1, 2, 16000)
        assert wav.getnframes() == 8000
    assert wav_seconds(tone_wav(0.25)) == pytest.approx(0.25)


# ── STT ──────────────────────────────────────────────────────────────────────────────────────────────


def test_stt_returns_the_transcript_registered_for_the_audio() -> None:
    stub = SttStub()
    stub.register(AUDIO, "üç gündür başım ağrıyor")
    with StubServer(stub) as server:
        answer = transcribe(server)
        other = transcribe(server, audio=tone_wav(0.2))
    assert answer.json() == {"text": "üç gündür başım ağrıyor", "language": "tr"}
    assert other.json()["text"] == DEFAULT_TRANSCRIPT


def test_stt_reads_the_transcript_from_the_file_name() -> None:
    name = filename_for("evet, ateşim var")
    assert name.startswith("say--") and name.endswith(".wav") and " " not in name
    with StubServer(SttStub()) as server:
        assert transcribe(server, name=name).json()["text"] == "evet, ateşim var"


def test_stt_silence_gives_an_empty_text() -> None:
    stub = SttStub()
    stub.faults.set("silence")
    with StubServer(stub) as server:
        assert transcribe(server).json()["text"] == ""


def test_stt_stream_gives_growing_partials_then_one_final() -> None:
    stub = SttStub()
    stub.register(AUDIO, "karnım çok ağrıyor")
    with StubServer(stub) as server:
        answer = transcribe(server, stream="true")
    assert answer.headers["content-type"].startswith("application/x-ndjson")
    events = [json.loads(line) for line in answer.text.splitlines()]
    assert [e["type"] for e in events] == ["partial", "partial", "final"]
    assert [e["text"] for e in events] == ["karnım", "karnım çok", "karnım çok ağrıyor"]


def test_stt_refuses_a_request_without_audio() -> None:
    with StubServer(SttStub()) as server:
        no_file = httpx.post(f"{server.base_url}/v1/audio/transcriptions", data={"language": "tr"}, timeout=5)
        not_audio = httpx.post(
            f"{server.base_url}/v1/audio/transcriptions",
            files={"file": ("a.txt", b"plain words", "text/plain")},
            timeout=5,
        )
        mislabelled = httpx.post(
            f"{server.base_url}/v1/audio/transcriptions",
            files={"file": ("a.wav", b"\x00", "audio/wav")},
            timeout=5,
        )
        raw = httpx.post(
            f"{server.base_url}/v1/audio/transcriptions",
            files={"file": ("a.pcm", tone_pcm(0.1), "audio/pcm")},
            timeout=5,
        )
    assert mislabelled.status_code == 415 and raw.status_code == 200
    assert no_file.status_code == 400 and no_file.json()["error"]["code"] == "invalid_request"
    assert not_audio.status_code == 415 and not_audio.json()["error"]["code"] == "not_audio"


def test_stt_slow_error_and_malformed() -> None:
    stub = SttStub()
    stub.faults.slow_s = 0.5
    stub.faults.set("slow", times=1)
    stub.faults.set("error", times=1)
    stub.faults.set("malformed", times=1)
    with StubServer(stub) as server:
        with pytest.raises(httpx.ReadTimeout):
            transcribe(server, timeout=0.1)
        assert transcribe(server).status_code == 503
        broken = transcribe(server)
        assert broken.status_code == 200
        with pytest.raises(ValueError):
            broken.json()
        assert transcribe(server).status_code == 200


def test_stt_counts_what_it_heard_without_keeping_the_audio() -> None:
    stub = SttStub()
    with StubServer(stub) as server:
        transcribe(server, model="m1")
    assert stub.received == [{"bytes": len(AUDIO), "language": "tr", "model": "m1", "stream": False}]


# ── TTS ──────────────────────────────────────────────────────────────────────────────────────────────


def test_tts_returns_wav_whose_length_follows_the_text() -> None:
    with StubServer(TtsStub()) as server:
        short = speak(server, input="evet")
        long = speak(server, input="evet " * 20)
    assert short.headers["content-type"] == "audio/wav"
    assert short.content[:4] == b"RIFF"
    assert wav_seconds(long.content) > wav_seconds(short.content) > 0


def test_tts_same_text_gives_the_same_bytes() -> None:
    with StubServer(TtsStub()) as server:
        assert speak(server).content == speak(server).content


def test_tts_pcm_format_is_raw_samples() -> None:
    with StubServer(TtsStub()) as server:
        answer = speak(server, response_format="pcm")
    assert answer.headers["content-type"] == "audio/pcm"
    assert answer.content[:4] != b"RIFF" and len(answer.content) % 2 == 0


def test_tts_refuses_text_with_a_digit() -> None:
    stub = TtsStub()
    with StubServer(stub) as server:
        answer = speak(server, input="saat 3 gibi")
    assert answer.status_code == 422
    assert answer.json()["error"]["code"] == "numeral_in_text"
    assert stub.served == 0


@pytest.mark.parametrize(
    ("body", "code"),
    [
        ({"input": ""}, "invalid_request"),
        ({"input": 5}, "invalid_request"),
        ({"response_format": "mp3"}, "unsupported_format"),
        ({"speed": 1.2}, "rate_not_supported"),
        ({"rate": 1.2}, "rate_not_supported"),
    ],
)
def test_tts_refuses_bad_requests(body: dict[str, object], code: str) -> None:
    with StubServer(TtsStub()) as server:
        answer = speak(server, **body)
    assert answer.status_code == 400
    assert answer.json()["error"]["code"] == code


def test_tts_not_audio_is_a_200_with_a_json_body() -> None:
    stub = TtsStub()
    stub.faults.set("not_audio")
    with StubServer(stub) as server:
        answer = speak(server)
    assert answer.status_code == 200
    assert answer.headers["content-type"].startswith("application/json")


def test_tts_slow_and_error() -> None:
    stub = TtsStub()
    stub.faults.slow_s = 0.5
    stub.faults.set("slow", times=1)
    stub.faults.set("error", times=1)
    with StubServer(stub) as server:
        with pytest.raises(httpx.ReadTimeout):
            speak(server, timeout=0.1)
        assert speak(server).status_code == 503
        assert speak(server).status_code == 200


def test_tts_keeps_the_request_keys_but_not_the_text() -> None:
    stub = TtsStub()
    with StubServer(stub) as server:
        speak(server, language="tr")
    assert stub.received == [
        {"keys": ["input", "language", "response_format", "voice"], "chars": 7, "voice": "v", "format": "wav"}
    ]
    assert stub.served == 1
