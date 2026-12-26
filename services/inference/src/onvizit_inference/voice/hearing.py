"""The hearing service of the STT lane: how well each utterance was heard, as numbers and a verdict.

The relay (``voice/stt.py``) feeds it every 16 kHz PCM16 frame the booth sends and asks it, once per
utterance, what it heard. It measures, over 20 ms windows and with no model and no network:

- ``rms_dbfs``: the level of the speech windows (dB relative to full scale; a full-scale sine is −3).
- ``noise_dbfs``: the room between words, an adaptive floor of the windows that are not speech (it
  falls fast and rises slowly, so a word never raises it).
- ``snr_db``: speech power over that floor, with the floor's own power taken out of the speech
  (``10·log10((P_speech − P_noise) / P_noise)``), capped at 60 dB.
- ``clipping_pct``: the share of samples at or above 99 % of full scale.
- ``speech_ratio``: the share of speech windows between the utterance's first and last speech window
  (a far or broken voice falls in and out of the gate). A pause after a phrase (a quiet stretch of
  ``PAUSE_WINDOWS`` or more after ``PHRASE_WINDOWS`` of speech: a comma, a breath) is not counted in that
  span: a long answer said in phrases is not choppy. A voice that breaks up keeps its gaps: its bursts
  are short.
- ``confidence``: the transcript's own confidence, when the endpoint gives one (a ``confidence`` field,
  the mean word probability, or ``exp`` of the mean segment ``avg_logprob``; see ``http_stt.py``).

The window decision is an energy + zero-crossing voice activity detector: a window is speech when its
energy is ``SPEECH_MARGIN_DB`` over the floor and over ``SPEECH_MIN_DBFS``, and its zero-crossing rate is
under ``ZCR_MAX`` (broadband hiss crosses zero on about every other sample; voiced speech far less).
The same detector runs in the booth (``apps/patient-web/src/lib/vad.ts``); see docs/speech-adapters.md,
"Hearing", for why this one and not a model.

:func:`assess` turns the numbers into a verdict with the ``hearing.*`` thresholds of the admin panel:
``quality`` (``good`` | ``poor``), ``distance`` (``far`` | ``good`` | ``close``) and ``reason``, one word of
:data:`REASONS`. Numbers and words only: no audio, no transcript, nothing that names the patient.
"""

from __future__ import annotations

import array
import math
import sys
from collections import deque
from dataclasses import dataclass, field
from typing import Any

WINDOW_SAMPLES = 320  # 20 ms at 16 kHz
FULL_SCALE = 32768.0
CLIP_LEVEL = 32440  # 99 % of full scale
SPEECH_MARGIN_DB = 9.0
SPEECH_MIN_DBFS = -60.0
ZCR_MAX = 0.42
ONSET_WINDOWS = 2  # 40 ms of speech in a row: one click is not speech
HANGOVER_WINDOWS = 10  # 200 ms of quiet before a stretch of speech ends
#: ``speech_ratio``: a quiet stretch this long (200 ms) after this much speech (300 ms) is a pause between
#: phrases, left out of the span; shorter gaps, and gaps after short bursts, are the voice breaking up.
PAUSE_WINDOWS = 10
PHRASE_WINDOWS = 15
NOISE_START_DBFS = -65.0
MAX_SNR_DB = 60.0
#: After this long without a quiet window the floor is re-anchored to the quietest recent window, so a room
#: that got louder (a fan switched on) is not taken for one endless utterance.
LOCKOUT_WINDOWS = 500
RECENT_WINDOWS = 150
SILENCE_DBFS = -100.0

#: Why an utterance was heard poorly, most important first; ``ok`` when it was not.
REASONS = ("ok", "clipped", "loud", "quiet", "noisy", "choppy", "low_confidence")


def _dbfs(power: float) -> float:
    """Mean square of samples (in sample units²) as dB relative to full scale."""
    if power <= 0:
        return SILENCE_DBFS
    return max(SILENCE_DBFS, 10 * math.log10(power / (FULL_SCALE * FULL_SCALE)))


def _power(db: float) -> float:
    return (FULL_SCALE * FULL_SCALE) * 10 ** (db / 10)


@dataclass(frozen=True)
class HearingThresholds:
    """The ``hearing.*`` settings (Settings › Speech to text); every one live."""

    #: Speech under this level is too quiet: the patient is too far from the microphone.
    quiet_dbfs: float = -34.0
    #: Speech over this level is too loud: the patient is too close.
    loud_dbfs: float = -8.0
    #: Speech less than this far over the room is heard poorly.
    min_snr_db: float = 12.0
    #: More clipped samples than this (percent) is too close or shouting.
    max_clipping_pct: float = 1.0
    #: A voice that is speech for less than this share of its own span keeps dropping out.
    min_speech_ratio: float = 0.35
    #: A transcript the endpoint is less sure of than this is checked with the patient.
    min_confidence: float = 0.55


@dataclass(frozen=True)
class UtteranceQuality:
    duration_ms: int
    speech_ms: int
    rms_dbfs: float
    noise_dbfs: float
    snr_db: float
    clipping_pct: float
    speech_ratio: float
    confidence: float | None = None

    def with_confidence(self, confidence: float | None) -> UtteranceQuality:
        return UtteranceQuality(**{**self.__dict__, "confidence": confidence})


@dataclass(frozen=True)
class Verdict:
    quality: str  # good | poor
    distance: str  # far | good | close
    reason: str  # one of REASONS


def assess(q: UtteranceQuality, t: HearingThresholds) -> Verdict:
    """The verdict on one utterance. ``distance`` reads level and SNR together: a voice that is quiet, or
    only a little over a noisy room at a modest level, is far; a loud or clipped one is close."""
    clipped = q.clipping_pct > t.max_clipping_pct
    loud = q.rms_dbfs > t.loud_dbfs
    quiet = q.rms_dbfs < t.quiet_dbfs
    noisy = q.snr_db < t.min_snr_db
    choppy = q.speech_ratio < t.min_speech_ratio
    unsure = q.confidence is not None and q.confidence < t.min_confidence
    if clipped or loud:
        distance = "close"
    elif quiet or (noisy and q.rms_dbfs < t.quiet_dbfs + 10):
        distance = "far"
    else:
        distance = "good"
    flags = {"clipped": clipped, "loud": loud, "quiet": quiet, "noisy": noisy, "choppy": choppy}
    flags["low_confidence"] = unsure
    reason = next((r for r in REASONS[1:] if flags[r]), "ok")
    return Verdict(quality="good" if reason == "ok" else "poor", distance=distance, reason=reason)


def window_features(samples: array.array[int]) -> tuple[float, float, int]:
    """Mean square, zero-crossing rate (crossings per sample) and clipped samples of one window."""
    n = len(samples)
    if n == 0:
        return 0.0, 0.0, 0
    power = sum(s * s for s in samples) / n
    crossings = sum(1 for a, b in zip(samples, samples[1:], strict=False) if (a < 0) != (b < 0))
    clipped = sum(1 for s in samples if s >= CLIP_LEVEL or s <= -CLIP_LEVEL)
    return power, crossings / max(1, n - 1), clipped


@dataclass
class _Utterance:
    windows: int = 0
    speech_windows: int = 0
    speech_power: float = 0.0
    clipped: int = 0
    samples: int = 0
    first_speech: int | None = None
    last_speech: int | None = None
    phrase: int = 0  # speech windows since the last quiet stretch of PAUSE_WINDOWS or more
    paused: int = 0  # windows of pauses between phrases, left out of the speech_ratio span


@dataclass
class HearingMeter:
    """Window-level voice activity and the running numbers of the utterance in progress.

    ``feed`` takes any number of bytes (a part window is kept for the next call); ``take`` returns the
    numbers of everything fed since the last ``take`` and starts the next utterance, or None when no
    speech was heard in it. The noise floor carries over: it is the room's, not the utterance's.
    """

    noise_dbfs: float = NOISE_START_DBFS
    in_speech: bool = False
    _carry: bytes = b""
    _run: int = 0  # loud windows in a row (onset) or quiet ones (hangover)
    _voiced_run: int = 0
    _recent: deque[float] = field(default_factory=lambda: deque(maxlen=RECENT_WINDOWS))
    _u: _Utterance = field(default_factory=_Utterance)

    def feed(self, pcm16: bytes) -> None:
        data = self._carry + pcm16
        step = WINDOW_SAMPLES * 2
        whole = len(data) - len(data) % step
        if whole:
            samples = array.array("h")
            samples.frombytes(data[:whole])
            if sys.byteorder == "big":
                samples.byteswap()
            for i in range(0, len(samples), WINDOW_SAMPLES):
                self._window(samples[i : i + WINDOW_SAMPLES])
        self._carry = data[whole:]

    def _is_speech(self, db: float, zcr: float) -> bool:
        return db > max(SPEECH_MIN_DBFS, self.noise_dbfs + SPEECH_MARGIN_DB) and zcr < ZCR_MAX

    def _window(self, samples: array.array[int]) -> None:
        power, zcr, clipped = window_features(samples)
        db = _dbfs(power)
        self._recent.append(db)
        voiced = self._is_speech(db, zcr)
        self._voiced_run = self._voiced_run + 1 if voiced else 0
        if self._voiced_run >= LOCKOUT_WINDOWS:
            self.noise_dbfs, self._voiced_run = min(self._recent), 0
        if not self.in_speech:
            self._run = self._run + 1 if voiced else 0
            if self._run >= ONSET_WINDOWS:
                self.in_speech, self._run = True, 0
        else:
            self._run = 0 if voiced else self._run + 1
            if self._run >= HANGOVER_WINDOWS:
                self.in_speech, self._run = False, 0
        if not voiced:
            # The floor follows the room: down at once, up slowly (an onset never lifts it).
            rate = 0.3 if db < self.noise_dbfs else 0.05
            self.noise_dbfs = _dbfs(_power(self.noise_dbfs) + rate * (power - _power(self.noise_dbfs)))
        u = self._u
        index = u.windows
        u.windows += 1
        u.samples += len(samples)
        u.clipped += clipped
        if voiced and (self.in_speech or self._run > 0):
            if u.last_speech is not None and (gap := index - u.last_speech - 1) >= PAUSE_WINDOWS:
                if u.phrase >= PHRASE_WINDOWS:
                    u.paused += gap
                u.phrase = 0
            u.phrase += 1
            u.speech_windows += 1
            u.speech_power += power
            u.first_speech = index if u.first_speech is None else u.first_speech
            u.last_speech = index

    def take(self, confidence: float | None = None) -> UtteranceQuality | None:
        u, self._u = self._u, _Utterance()
        if u.first_speech is None or u.last_speech is None or u.speech_windows < ONSET_WINDOWS:
            return None
        span = max(u.speech_windows, u.last_speech - u.first_speech + 1 - u.paused)
        speech_power = u.speech_power / u.speech_windows
        noise_power = _power(self.noise_dbfs)
        signal = speech_power - noise_power
        snr = MAX_SNR_DB if noise_power <= 0 else 10 * math.log10(max(signal, 1e-9) / noise_power)
        return UtteranceQuality(
            duration_ms=u.windows * 20,
            speech_ms=u.speech_windows * 20,
            rms_dbfs=round(_dbfs(speech_power), 1),
            noise_dbfs=round(self.noise_dbfs, 1),
            snr_db=round(max(-20.0, min(MAX_SNR_DB, snr)), 1),
            clipping_pct=round(100 * u.clipped / max(1, u.samples), 2),
            speech_ratio=round(u.speech_windows / span, 2),
            confidence=None if confidence is None else round(confidence, 3),
        )


def confidence_of(words: Any, given: float | None = None) -> float | None:
    """The endpoint's own confidence, else the mean probability of the words that carry one."""
    if given is not None:
        return given
    probs = [w["p"] for w in words or () if isinstance(w, dict) and isinstance(w.get("p"), int | float)]
    return sum(probs) / len(probs) if probs else None


def event(q: UtteranceQuality, verdict: Verdict, run_id: str, utterance: int) -> dict[str, Any]:
    """The ``hearing`` event the booth gets after an utterance's ``final`` (api.md, STT protocol)."""
    return {
        "type": "hearing",
        "stt_run_id": run_id,
        "utterance": utterance,
        "rms_dbfs": q.rms_dbfs,
        "noise_dbfs": q.noise_dbfs,
        "snr_db": q.snr_db,
        "clipping_pct": q.clipping_pct,
        "speech_ratio": q.speech_ratio,
        "speech_ms": q.speech_ms,
        "confidence": q.confidence,
        "quality": verdict.quality,
        "distance": verdict.distance,
        "reason": verdict.reason,
    }
