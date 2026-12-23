"""Letter-level timing of a spoken clip: when each character of the spoken text is said.

The booth's read-along lights the letters the voice has reached (apps/patient-web/src/lib/charAlign.ts).
Every clip gets its times from one of three sources, recorded with them:

- ``provider``: ElevenLabs answers ``POST /v1/text-to-speech/{voice}/with-timestamps`` with the audio and
  ``alignment`` (``characters``, ``character_start_times_seconds``, ``character_end_times_seconds``) of the
  text it was sent. Every clip rendered since this module exists asks for it (``ClipService``, clipbuild,
  scripts/media/render-clip-requests.py).
- ``forced``: clips rendered before (the r27/r28 voice packs) have no stored alignment. ``align_clips``
  computes it offline in the bundle build: a CTC acoustic model (torchaudio's ``MMS_FA``, wav2vec2 trained
  for forced alignment, 1100+ languages over romanised letters) scores the audio frame by frame and
  :func:`ctc_viterbi` finds the most likely path through the letters of the known text. The pod never
  runs it and needs no network for it: the sidecars travel in the media pack.
- ``estimated``: the on-prem voice (HTTP TTS) answers with audio only. The booth shares the clip's length
  out over the letters by :func:`estimate` (vowel-weighted, since a Turkish syllable is one vowel), so the
  highlight still moves; it is marked ``estimated``. ``charAlign.ts`` has the same model.

The file next to a clip (``<sha>.align.json``) is :meth:`CharAlignment.as_json`. It holds the clip's spoken
text, as the clip's audio does; a session clip's file lives and dies with the clip.
"""

from __future__ import annotations

import bisect
import math
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

FORMAT = "onvizit.char-alignment"
VERSION = 1
SOURCES = ("provider", "forced", "estimated")
#: Longest clip a file may describe (10 minutes); anything past it is malformed.
MAX_MS = 600_000
MAX_CHARS = 4000


class AlignmentError(ValueError):
    """An alignment that cannot be used; the message is safe to log."""


@dataclass(frozen=True)
class CharAlignment:
    source: str
    text: str
    starts_ms: tuple[int, ...]
    ends_ms: tuple[int, ...]
    model: str | None = None

    def __post_init__(self) -> None:
        if self.source not in SOURCES:
            raise AlignmentError("unknown source")
        n = len(self.text)
        if not 0 < n <= MAX_CHARS or len(self.starts_ms) != n or len(self.ends_ms) != n:
            raise AlignmentError("times do not match the text")
        last = 0
        for s, e in zip(self.starts_ms, self.ends_ms, strict=True):
            if not (0 <= s <= e <= MAX_MS) or s < last:
                raise AlignmentError("times are not in order")
            last = s

    @property
    def duration_ms(self) -> int:
        return max(self.ends_ms) if self.ends_ms else 0

    def char_at(self, ms: float) -> int:
        """Index of the character being said ``ms`` into the clip: the last that has started; -1 before."""
        return bisect.bisect_right(self.starts_ms, ms) - 1

    def as_json(self) -> dict[str, Any]:
        return {
            "format": FORMAT,
            "version": VERSION,
            "source": self.source,
            "model": self.model,
            "text": self.text,
            "starts_ms": list(self.starts_ms),
            "ends_ms": list(self.ends_ms),
            "duration_ms": self.duration_ms,
        }

    @classmethod
    def from_json(cls, body: Mapping[str, Any]) -> CharAlignment:
        if body.get("format") != FORMAT or body.get("version") != VERSION:
            raise AlignmentError("not a char alignment")
        starts, ends, text = body.get("starts_ms"), body.get("ends_ms"), body.get("text")
        if not isinstance(text, str) or not isinstance(starts, list) or not isinstance(ends, list):
            raise AlignmentError("malformed alignment")
        if not all(isinstance(v, int) and not isinstance(v, bool) for v in [*starts, *ends]):
            raise AlignmentError("times must be whole milliseconds")
        model = body.get("model")
        return cls(
            str(body.get("source")),
            text,
            tuple(starts),
            tuple(ends),
            model if isinstance(model, str) else None,
        )


def from_elevenlabs(alignment: Mapping[str, Any], text: str, model: str | None = None) -> CharAlignment:
    """The provider's ``alignment`` of ``text`` (the spoken text it was sent), in whole milliseconds.

    The provider's characters are the text's own; a reply for another text is refused rather than lit on
    the wrong letters."""
    chars = alignment.get("characters")
    starts = alignment.get("character_start_times_seconds")
    ends = alignment.get("character_end_times_seconds")
    if not isinstance(chars, list) or not isinstance(starts, list) or not isinstance(ends, list):
        raise AlignmentError("malformed provider alignment")
    if "".join(str(c) for c in chars) != text or not len(chars) == len(starts) == len(ends):
        raise AlignmentError("provider alignment is for another text")
    s_ms: list[int] = []
    e_ms: list[int] = []
    last = 0
    for s, e in zip(starts, ends, strict=True):
        if not isinstance(s, int | float) or not isinstance(e, int | float) or isinstance(s, bool):
            raise AlignmentError("malformed provider alignment")
        start = max(last, round(float(s) * 1000))
        s_ms.append(start)
        e_ms.append(max(start, round(float(e) * 1000)))
        last = start
    return CharAlignment("provider", text, tuple(s_ms), tuple(e_ms), model)


# ---- the estimate (no timestamps: the on-prem voice) ------------------------------------------------------

#: Vowels of the booth's languages once accents are dropped (Turkish, English, Russian, Arabic long vowels).
_VOWELS = frozenset("aeıiouöüâîûаеёиоуыэюяاوي")
#: Weights of the estimate, in "consonant units". A Turkish syllable is one vowel: the vowel carries most of
#: its length. Kept equal to ``ESTIMATE`` in apps/patient-web/src/lib/charAlign.ts.
W_VOWEL = 1.6
W_CONSONANT = 1.0
W_SPACE = 0.4
W_COMMA = 3.0
W_STOP = 5.0
#: Silence before the first and after the last letter: a share of the clip, capped.
LEAD_SHARE, LEAD_MAX_MS = 0.03, 120
TAIL_SHARE, TAIL_MAX_MS = 0.05, 250


#: Turkish lower case of the two letters ``str.lower`` gets wrong for Turkish.
_TR_LOWER = {"İ": "i", "I": "ı"}


def char_weight(ch: str) -> float:
    if ch.isspace():
        return W_SPACE
    if ch in ",;:—–":
        return W_COMMA
    if ch in ".!?…":
        return W_STOP
    low = _TR_LOWER.get(ch, ch.lower())
    if low in _VOWELS:
        return W_VOWEL
    if unicodedata.category(ch).startswith(("L", "N")):
        return W_CONSONANT
    return 0.0


def estimate(text: str, duration_ms: float) -> CharAlignment:
    """Letter times shared out over a clip ``duration_ms`` long by :func:`char_weight` (``estimated``)."""
    d = max(0.0, float(duration_ms))
    lead = min(LEAD_MAX_MS, d * LEAD_SHARE)
    tail = min(TAIL_MAX_MS, d * TAIL_SHARE)
    span = max(0.0, d - lead - tail)
    weights = [char_weight(c) for c in text]
    # Added up one by one, as charAlign.ts does (``sum`` compensates the rounding since Python 3.12): the
    # booth's estimate and this one are the same to the millisecond.
    total = 0.0
    for w in weights:
        total += w
    total = total or 1.0
    starts: list[int] = []
    ends: list[int] = []
    at = lead
    for w in weights:
        nxt = at + span * w / total
        starts.append(math.floor(at))
        ends.append(max(math.floor(at), math.floor(nxt)))
        at = nxt
    return CharAlignment("estimated", text, tuple(starts), tuple(ends), "vowel-weighted-v1")


# ---- forced alignment (bundle build, offline) -------------------------------------------------------------

#: Turkish (and other accented Latin) letters as the romanised alphabet of the acoustic model spells them.
_ROMAN = {"ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ş": "s", "ü": "u", "â": "a", "î": "i", "û": "u"}


def romanise(ch: str) -> str:
    """One character as a letter of the model's alphabet (``a``-``z``), or "" when it is not spoken alone."""
    low = ch.lower()
    if low == "i̇":
        return "i"
    low = _ROMAN.get(low, low)
    base = "".join(c for c in unicodedata.normalize("NFKD", low) if not unicodedata.combining(c))
    return base if len(base) == 1 and "a" <= base <= "z" else ""


def ctc_viterbi(
    log_probs: Sequence[Sequence[float]], tokens: Sequence[int], blank: int = 0
) -> list[tuple[int, int]]:
    """The most likely CTC path of ``tokens`` through ``log_probs`` (frames x labels, log probabilities).

    Returns, per token, its (first, last) frame on that path. Pure Python: the bundle build aligns a few
    hundred short clips, and the same code runs in the tests without the acoustic model."""
    n_frames, n_tok = len(log_probs), len(tokens)
    if n_tok == 0:
        return []
    ext = [blank]
    for t in tokens:
        ext += [t, blank]
    n_ext = len(ext)
    repeats = sum(1 for a, b in zip(tokens, tokens[1:], strict=False) if a == b)
    if n_frames < n_tok + repeats:
        raise AlignmentError("the audio is too short for its text")
    neg = -math.inf
    score = [neg] * n_ext
    score[0] = log_probs[0][ext[0]]
    score[1] = log_probs[0][ext[1]]
    back: list[list[int]] = [[0] * n_ext]
    for f in range(1, n_frames):
        row = log_probs[f]
        new = [neg] * n_ext
        came = [0] * n_ext
        # a state can only be reached once enough frames are left for the rest of the path
        lo = max(0, n_ext - 2 * (n_frames - f) - 1)
        hi = min(n_ext, 2 * f + 2)
        for s in range(lo, hi):
            best, step = score[s], 0
            if s > 0 and score[s - 1] > best:
                best, step = score[s - 1], 1
            if s > 1 and ext[s] != blank and ext[s] != ext[s - 2] and score[s - 2] > best:
                best, step = score[s - 2], 2
            if best == neg:
                continue
            new[s] = best + row[ext[s]]
            came[s] = step
        score = new
        back.append(came)
    s = n_ext - 1 if score[n_ext - 1] >= score[n_ext - 2] else n_ext - 2
    if score[s] == neg:
        raise AlignmentError("no path through the text")
    path = [0] * n_frames
    for f in range(n_frames - 1, -1, -1):
        path[f] = s
        s -= back[f][s]
    spans: list[list[int]] = [[-1, -1] for _ in tokens]
    for f, st in enumerate(path):
        if st % 2 == 1:
            k = st // 2
            if spans[k][0] < 0:
                spans[k][0] = f
            spans[k][1] = f
    return [(a, b) for a, b in spans]


def forced(
    text: str,
    log_probs: Sequence[Sequence[float]],
    frame_ms: float,
    labels: Mapping[str, int],
    *,
    blank: int = 0,
    model: str | None = None,
    duration_ms: float | None = None,
) -> CharAlignment:
    """Letter times of ``text`` from the acoustic model's frame scores (``forced``).

    Letters the model spells get the frames of their path; anything else (spaces, punctuation, a letter
    outside the alphabet) starts where the next spoken letter starts, so the highlight never runs ahead of
    the voice. A letter lasts until the next one starts, except before a pause (a gap longer than
    ``PAUSE_MS``), where it ends with its own frames."""
    spoken = [(i, labels[r]) for i, ch in enumerate(text) if (r := romanise(ch)) and r in labels]
    if not spoken:
        raise AlignmentError("nothing in the text is spoken")
    spans = ctc_viterbi(log_probs, [tok for _, tok in spoken], blank)
    n = len(text)
    starts: list[float | None] = [None] * n
    own_end: list[float | None] = [None] * n
    for (i, _), (a, b) in zip(spoken, spans, strict=True):
        starts[i] = a * frame_ms
        own_end[i] = (b + 1) * frame_ms
    end_all = duration_ms if duration_ms is not None else len(log_probs) * frame_ms
    nxt = end_all
    for i in range(n - 1, -1, -1):  # unspoken characters start with the next spoken one
        if starts[i] is None:
            starts[i] = nxt
        else:
            nxt = starts[i]  # type: ignore[assignment]
    s_ms = [round(s or 0.0) for s in starts]
    for i in range(1, n):  # keep them in order
        s_ms[i] = max(s_ms[i], s_ms[i - 1])
    e_ms: list[int] = []
    for i in range(n):
        follow = s_ms[i + 1] if i + 1 < n else round(end_all)
        mine = own_end[i]
        if mine is not None and follow - mine > PAUSE_MS:
            e_ms.append(max(s_ms[i], round(mine)))
        else:
            e_ms.append(max(s_ms[i], follow))
    return CharAlignment("forced", text, tuple(s_ms), tuple(e_ms), model)


PAUSE_MS = 250


EmissionFn = Callable[[bytes], tuple[list[list[float]], float]]
