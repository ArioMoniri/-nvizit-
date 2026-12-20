"""The pod's research voice transform (RB-37): local, no outbound call, 16 kHz mono WAV in and out."""

from __future__ import annotations

import io
import math
import struct
import wave

import pytest
from onvizit_inference.voice.local import LocalVoiceError, transform_wav

from tests.conftest import API, AUTH

PATH = "/internal/voice/anonymise"
RATE = 16000


def tone(hz: float, seconds: float = 1.0, rate: int = RATE, channels: int = 1, width: int = 2) -> bytes:
    n = int(rate * seconds)
    frames = bytearray()
    for i in range(n):
        v = int(12000 * math.sin(2 * math.pi * hz * i / rate))
        sample = struct.pack("<h", v) if width == 2 else struct.pack("<B", (v >> 8) + 128)
        frames += sample * channels
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(channels)
        w.setsampwidth(width)
        w.setframerate(rate)
        w.writeframes(bytes(frames))
    return buf.getvalue()


def read(data: bytes) -> tuple[int, int, int, bytes]:
    with wave.open(io.BytesIO(data), "rb") as w:
        return w.getnchannels(), w.getsampwidth(), w.getframerate(), w.readframes(w.getnframes())


def dominant_hz(data: bytes) -> float:
    """The strongest period of the middle half of a clip, by autocorrelation (50-1000 Hz)."""
    _, _, rate, frames = read(data)
    x = struct.unpack(f"<{len(frames) // 2}h", frames)
    x = x[len(x) // 4 : 3 * len(x) // 4]
    lags = range(rate // 1000, rate // 50)
    scores = [sum(a * b for a, b in zip(x, x[lag:], strict=False)) / (len(x) - lag) for lag in lags]
    top = max(scores)
    # The first peak near the top: the period, not one of its multiples.
    for i in range(1, len(scores) - 1):
        if scores[i] >= 0.9 * top and scores[i - 1] <= scores[i] >= scores[i + 1]:
            return rate / lags[i]
    return rate / lags[scores.index(top)]


def test_the_pitch_moves_and_the_length_stays():
    src = tone(220.0)
    out = transform_wav(src, semitones=-4.0)
    channels, width, rate, frames = read(out)
    assert (channels, width, rate) == (1, 2, RATE)
    assert len(frames) == len(read(src)[3])
    expected = 220.0 * 2 ** (-4 / 12)
    assert dominant_hz(out) == pytest.approx(expected, rel=0.05)
    assert out != src


def test_the_same_input_gives_the_same_output():
    src = tone(180.0, 0.5)
    assert transform_wav(src, semitones=-4.0) == transform_wav(src, semitones=-4.0)


@pytest.mark.parametrize(
    "bad",
    [
        b"not a wav",
        tone(220.0, 0.2, rate=44100),
        tone(220.0, 0.2, channels=2),
        tone(220.0, 0.2, width=1),
        tone(220.0, 0.0),
    ],
)
def test_only_16khz_mono_pcm_is_taken(bad: bytes):
    with pytest.raises(LocalVoiceError):
        transform_wav(bad, semitones=-4.0)


def test_the_pod_lane_answers_wav_without_any_outbound_call(make_client, router):
    client = make_client(voice_anonymise_backend="local")
    src = tone(200.0, 0.5)
    resp = client.post(PATH, content=src, headers={**AUTH, "Content-Type": "audio/wav"})
    assert resp.status_code == 200, resp.text
    assert resp.headers["content-type"] == "audio/wav"
    assert read(resp.content)[:3] == (1, 2, RATE) and resp.content != src
    # Nothing left the pod: every request made went to the api.
    assert all(str(c.request.url).startswith(API) for c in router.calls)
    metrics = client.get("/metrics").text
    assert 'onvizit_inference_voice_anonymise_total{outcome="ok"} 1.0' in metrics


def test_the_pod_lane_refuses_what_it_cannot_transform(make_client, router):
    client = make_client(voice_anonymise_backend="local")
    resp = client.post(PATH, content=b"\x1a\x45\xdf\xa3webm", headers={**AUTH, "Content-Type": "audio/webm"})
    assert resp.status_code == 415
    resp = client.post(
        PATH, content=tone(200.0, 0.2, rate=8000), headers={**AUTH, "Content-Type": "audio/wav"}
    )
    assert resp.status_code == 502 and resp.json()["code"] == "voice_anonymiser_failed"
    assert all(str(c.request.url).startswith(API) for c in router.calls)


def test_the_pod_profile_defaults_to_the_local_lane(monkeypatch):
    from onvizit_inference.config import load_settings

    monkeypatch.setenv("ONVIZIT_DEPLOYMENT", "onprem")
    assert load_settings().voice_anonymise_backend == "local"
    monkeypatch.setenv("ONVIZIT_DEPLOYMENT", "cloud")
    assert load_settings().voice_anonymise_backend == "elevenlabs"
