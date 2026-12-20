"""The pod's research voice transform (RB-37): a local pitch and formant shift, no outbound call.

In the on-prem profile the research lane must not send a patient's voice off the pod, so the
ElevenLabs voice changer (voice/anonymise.py) is replaced by this transform. It takes the booth's
16 kHz mono 16-bit PCM WAV and returns the same format, the same length, every frequency (pitch and
formants alike) moved by ``semitones``.

Method: a two-tap delay-line pitch shifter. Each tap reads the input through a delay that sweeps over a
40 ms window at ``1 - ratio`` samples per sample; the taps are half a window apart and cross-faded
with a sine-squared gain, so one is always silent where its delay wraps. Pure Python on purpose: no
new dependency on the pod, and a minute of speech takes about a second.
"""

from __future__ import annotations

import io
import math
import wave
from array import array

RATE = 16000
WINDOW_S = 0.04


class LocalVoiceError(Exception):
    """The input is not 16 kHz mono 16-bit PCM WAV with at least one frame."""


def _pcm(data: bytes) -> array:
    try:
        with wave.open(io.BytesIO(data), "rb") as w:
            if (w.getnchannels(), w.getsampwidth(), w.getframerate()) != (1, 2, RATE):
                raise LocalVoiceError("format")
            frames = w.readframes(w.getnframes())
    except (wave.Error, EOFError) as exc:
        raise LocalVoiceError("not_wav") from exc
    samples = array("h")
    samples.frombytes(frames)
    if not samples:
        raise LocalVoiceError("empty")
    return samples


def transform_wav(data: bytes, semitones: float) -> bytes:
    """The voice of ``data`` moved by ``semitones`` (negative: lower), as 16 kHz mono PCM WAV."""
    x = _pcm(data)
    n = len(x)
    ratio = 2.0 ** (semitones / 12.0)
    window = int(RATE * WINDOW_S)
    step = 1.0 - ratio
    out = array("h", bytes(2 * n))
    delay = 0.0
    for i in range(n):
        acc = 0.0
        for offset in (0.0, window / 2):
            d = (delay + offset) % window
            gain = math.sin(math.pi * d / window) ** 2
            pos = i - d
            j = math.floor(pos)
            if j < 0:
                continue
            frac = pos - j
            a = x[j]
            b = x[j + 1] if j + 1 < n else a
            acc += gain * (a + (b - a) * frac)
        out[i] = max(-32768, min(32767, round(acc)))
        delay = (delay + step) % window
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(out.tobytes())
    return buf.getvalue()
