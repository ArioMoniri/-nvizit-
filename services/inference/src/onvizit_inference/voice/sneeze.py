"""Is this utterance only a sneeze? A small detector of the STT relay, standard library only.

Owner feature for v1.0.1 (2026-12-26): when the patient sneezes, Viva says «Çok yaşayın!» and the same
question stays open. The relay (``voice/stt.py``) feeds this detector every 20 ms window its gate hands to
the endpoint; at the end of the utterance, :meth:`SneezeDetector.verdict` says whether it was a sneeze and
nothing else. Every utterance is still posted to the speech-to-text endpoint: the client gets
``{"type": "sound", "kind": "sneeze"}`` only when the detector took it for a sneeze and the endpoint heard no
words in it. No audio is ever dropped here, so the detector can never lose an answer (C-MED, #271).

What a sneeze looks like, window by window (no model, no spectrum):

- one burst: a run of windows that are broadband (a zero-crossing rate of ``BURST_ZCR`` or more: hiss crosses
  zero on about every other sample, a voice far less) and within ``BURST_SPAN_DB`` of the utterance's loudest
  window, ``BURST_MIN_MS`` to ``BURST_MAX_MS`` long;
- loud: the burst peaks ``PEAK_OVER_ROOM_DB`` or more over the room's noise floor and over ``PEAK_MIN_DBFS``;
- sudden: it rises ``ATTACK_DB`` or more within ``ATTACK_MS`` (a long "şşşt" or a rustle builds up slowly);
- alone: the loudest window is in the burst, there is one such burst (a cough comes in a run of them; the run
  is counted over a wider span, ``COUNT_SPAN_DB``, since its later bursts are often quieter), at most
  ``VOICE_MAX_MS`` of voiced sound comes before it and at most ``AFTER_MAX_MS`` after. A sneeze after a voiced
  "haa-" is therefore not taken for one: missing a blessing is cheap, blessing over an answer is not.

Measured on the synthetic sounds of ``tests/sounds.py`` (seeded, license-free): see docs/speech-adapters.md,
"Sneezes". A cough can still be taken for a sneeze; Viva then blesses a cough, which changes nothing else.
Numbers only: no audio is kept, nothing is logged.
"""

from __future__ import annotations

import array
import math
import sys
from dataclasses import dataclass

WINDOW_MS = 20
BURST_ZCR = 0.40
BURST_SPAN_DB = 12.0
#: Bursts are counted over this span under the peak and this zero-crossing rate: one burst, not a run.
COUNT_SPAN_DB = 24.0
COUNT_ZCR = 0.30
#: A sneeze's tail flickers; a cough's bursts are 100 ms or more apart.
COUNT_GAP = 4
BURST_MIN_MS = 100
BURST_MAX_MS = 700
PEAK_MIN_DBFS = -32.0
PEAK_OVER_ROOM_DB = 25.0
ATTACK_DB = 12.0
ATTACK_MS = 60
#: Voiced sound (over the room, not broadband) allowed before the burst: none to speak of (C-MED, #271). Two
#: windows (40 ms) of voice may be a word («evet», «hayır» said just before the sneeze): then it is no sneeze,
#: and Viva never blesses an utterance a patient may have answered in. The breath in is mostly unvoiced.
VOICE_MAX_MS = 20
#: Voiced windows allowed after it: a word said after a sneeze makes the utterance speech.
AFTER_MAX_MS = 20
#: A window is sound at all when it is this far over the room.
SOUND_OVER_ROOM_DB = 9.0
VOICED_ZCR = 0.20


def _runs(mask: list[bool], gap: int = 1) -> list[tuple[int, int]]:
    """Runs of True windows (start, end): gaps of up to ``gap`` windows inside a run are closed, runs of one
    window left out."""
    runs: list[tuple[int, int]] = []
    start = None
    for i, on in enumerate([*mask, False]):
        if on and start is None:
            start = i
        elif not on and start is not None:
            if runs and start - runs[-1][1] <= gap:
                runs[-1] = (runs[-1][0], i)
            else:
                runs.append((start, i))
            start = None
    return [r for r in runs if r[1] - r[0] >= 2]


def window_features(window: bytes) -> tuple[float, float]:
    """Level (dBFS, -100 for digital silence) and zero-crossing rate of 16-bit little-endian samples."""
    samples = array.array("h")
    samples.frombytes(window)
    if sys.byteorder == "big":
        samples.byteswap()
    n = len(samples)
    if not n:
        return -100.0, 0.0
    power = sum(s * s for s in samples) / n
    level = max(-100.0, 10 * math.log10(power / (32768 * 32768))) if power > 0 else -100.0
    crossings = sum(1 for a, b in zip(samples, samples[1:], strict=False) if (a < 0) != (b < 0))
    return level, crossings / max(1, n - 1)


@dataclass(frozen=True)
class SneezeVerdict:
    sneeze: bool
    #: Why not (empty when it is a sneeze): a word for tests and counters, never shown.
    reason: str
    #: Where the burst starts in the utterance (ms), when there is one.
    at_ms: int | None = None


class SneezeDetector:
    """Fed the windows of one utterance; :meth:`verdict` at its end, :meth:`reset` before the next."""

    def __init__(self) -> None:
        self._levels: list[float] = []
        self._zcrs: list[float] = []
        self._carry = b""
        self.room_dbfs = -65.0

    def reset(self, room_dbfs: float | None = None) -> None:
        self._levels.clear()
        self._zcrs.clear()
        self._carry = b""
        if room_dbfs is not None:
            self.room_dbfs = room_dbfs

    @property
    def ms(self) -> int:
        return len(self._levels) * WINDOW_MS

    def feed(self, pcm16: bytes) -> None:
        data = self._carry + pcm16
        size = 16000 * 2 * WINDOW_MS // 1000
        whole = len(data) - len(data) % size
        for offset in range(0, whole, size):
            level, zcr = window_features(data[offset : offset + size])
            self._levels.append(level)
            self._zcrs.append(zcr)
        self._carry = data[whole:]

    def verdict(self) -> SneezeVerdict:
        levels, zcrs, room = self._levels, self._zcrs, self.room_dbfs
        if not levels:
            return SneezeVerdict(False, "empty")
        peak = max(levels)
        if peak < PEAK_MIN_DBFS or peak - room < PEAK_OVER_ROOM_DB:
            return SneezeVerdict(False, "quiet")
        runs = _runs(
            [lv >= peak - BURST_SPAN_DB and z >= BURST_ZCR for lv, z in zip(levels, zcrs, strict=True)]
        )
        if not runs:
            return SneezeVerdict(False, "no_burst")
        # A cough comes in a run of bursts, the later ones often quieter: counted with a wider span.
        wide = [lv >= peak - COUNT_SPAN_DB and z >= COUNT_ZCR for lv, z in zip(levels, zcrs, strict=True)]
        if len(runs) > 1 or len(_runs(wide, COUNT_GAP)) > 1:
            return SneezeVerdict(False, "bursts")
        first, end = runs[0]
        span = (end - first) * WINDOW_MS
        if span < BURST_MIN_MS:
            return SneezeVerdict(False, "short")
        if span > BURST_MAX_MS:
            return SneezeVerdict(False, "long")
        top = max(range(len(levels)), key=levels.__getitem__)
        if not first <= top < end:
            return SneezeVerdict(False, "peak_outside")
        steps = ATTACK_MS // WINDOW_MS
        before = levels[first - steps] if first >= steps else room
        if max(levels[first : first + steps]) - max(before, room) < ATTACK_DB:
            return SneezeVerdict(False, "slow")
        sound = room + SOUND_OVER_ROOM_DB
        voiced = [lv >= sound and z < VOICED_ZCR for lv, z in zip(levels, zcrs, strict=True)]
        if sum(voiced[:first]) * WINDOW_MS > VOICE_MAX_MS or sum(voiced[end:]) * WINDOW_MS > AFTER_MAX_MS:
            return SneezeVerdict(False, "speech")
        return SneezeVerdict(True, "", first * WINDOW_MS)
