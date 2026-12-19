"""Tiny audio helpers for the speech stand-ins: a tone as 16-bit mono PCM, with or without a WAV header."""

from __future__ import annotations

import io
import math
import struct
import wave

SAMPLE_RATE = 16000


def tone_pcm(seconds: float, *, sample_rate: int = SAMPLE_RATE, hz: float = 220.0) -> bytes:
    frames = max(1, round(seconds * sample_rate))
    return b"".join(
        struct.pack("<h", round(6000 * math.sin(2 * math.pi * hz * i / sample_rate))) for i in range(frames)
    )


def tone_wav(seconds: float, *, sample_rate: int = SAMPLE_RATE, hz: float = 220.0) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as wav:
        wav.setnchannels(1)
        wav.setsampwidth(2)
        wav.setframerate(sample_rate)
        wav.writeframes(tone_pcm(seconds, sample_rate=sample_rate, hz=hz))
    return out.getvalue()


def wav_seconds(data: bytes) -> float:
    with wave.open(io.BytesIO(data)) as wav:
        return wav.getnframes() / wav.getframerate()
