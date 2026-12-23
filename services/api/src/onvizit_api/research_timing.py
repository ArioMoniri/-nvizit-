"""Word timings of the research read-aloud (RB-64, docs/contracts/onprem-v1.md section 4.3).

A story sentence is split into words on white space (:func:`words`); ``word_index`` counts from 0 in that
list, the same list ``GET /sessions/{id}/story`` gives the booth (``sentences[].words``). For one take of a
sentence, :func:`align` gives each word read its start and end in the take, in milliseconds:

- ``stt``: from the speech-to-text word times the booth received for the take (the STT relay's ``words``,
  ``{"w", "start_ms", "end_ms"}``), matched to the sentence's words by their letters; a word the STT did
  not give is placed between its matched neighbours by its weight;
- ``proportional``: no usable STT words: the take's length shared out over the words by their weight.

A word's weight is how long it takes to say: its syllables (one per vowel, two per digit, at least one)
and the pause after it (a comma one, the end of a sentence two). The booth's reading guide shares a
sentence out the same way (``apps/patient-web/src/stage/readAlong.ts``).

Only times and indexes are kept, never the words heard. Nothing here touches the visit or a person.
"""

from __future__ import annotations

import difflib
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from typing import Any

__all__ = ["MAX_STT_WORDS", "SOURCES", "align", "normal", "pause_after", "syllables", "words"]

SOURCES = ("stt", "proportional")
#: The most STT words one take may carry (a sentence is short).
MAX_STT_WORDS = 400
_TR = str.maketrans({"İ": "i", "I": "ı"})
#: Vowels of the booth's languages without accents (Turkish and English, Russian, Arabic long vowels).
_VOWELS = frozenset("aeıiouаеиоуыэюяاوي")
_CLOSERS = "\"'”’)»"


def words(text: str) -> list[str]:
    """The words of a sentence as the booth highlights them: split on white space, punctuation kept."""
    return text.split()


def normal(word: str) -> str:
    """A word as it is matched: Turkish lower case, letters and digits only, no accents but ı."""
    lowered = word.translate(_TR).lower()
    out = []
    for ch in unicodedata.normalize("NFKD", lowered):
        if unicodedata.combining(ch):
            continue
        if ch.isalnum():
            out.append(ch)
    return "".join(out)


def syllables(word: str) -> int:
    """How long a word takes to say: one per vowel, two per digit (said as a number word), at least one."""
    return max(1, sum(2 if ch.isdigit() else 1 if ch in _VOWELS else 0 for ch in normal(word)))


def pause_after(word: str) -> int:
    """The pause a reader makes after a word: a comma one, the end of a sentence two."""
    tail = word.rstrip(_CLOSERS)
    if tail.endswith((".", "!", "?", "…")):
        return 2
    return 1 if tail.endswith((",", ";", ":")) else 0


def _weights(tokens: Sequence[str]) -> list[int]:
    return [syllables(t) + pause_after(t) for t in tokens]


def _spread(start: int, end: int, weights: Sequence[int]) -> list[tuple[int, int]]:
    """``[start, end)`` shared out over ``weights`` in order."""
    total = sum(weights) or 1
    out, at = [], float(start)
    for w in weights:
        nxt = at + (end - start) * w / total
        out.append((round(at), round(nxt)))
        at = nxt
    return out


def _stt(raw: Iterable[Any], duration_ms: int) -> list[tuple[str, int, int]]:
    """The usable STT words: a text and whole, ordered times inside the take."""
    out: list[tuple[str, int, int]] = []
    last = 0
    for w in list(raw)[:MAX_STT_WORDS]:
        if not isinstance(w, Mapping) or not isinstance(w.get("w"), str):
            continue
        s, e = w.get("start_ms"), w.get("end_ms")
        if not all(isinstance(v, int) and not isinstance(v, bool) for v in (s, e)):
            continue
        s, e = max(s, last), min(max(e, s), duration_ms)
        if s > duration_ms or not normal(w["w"]):
            continue
        out.append((normal(w["w"]), s, e))
        last = e
    return out


def align(
    tokens: Sequence[str],
    duration_ms: int,
    stt_words: Iterable[Any] | None = None,
    words_read: int | None = None,
) -> tuple[str, int, list[dict[str, int]]]:
    """``(source, words read, [{"word_index", "start_ms", "end_ms"}])`` for one take of ``tokens``.

    ``words_read`` is how many of the sentence's words the patient read (the booth's count when they
    stopped mid-sentence); left out, it is every word, or with STT words up to the last word matched."""
    duration_ms = max(0, int(duration_ms))
    n = len(tokens)
    heard = _stt(stt_words or (), duration_ms)
    times: dict[int, tuple[int, int]] = {}
    if heard and n:
        matcher = difflib.SequenceMatcher(
            a=[normal(t) for t in tokens], b=[w for w, _, _ in heard], autojunk=False
        )
        for block in matcher.get_matching_blocks():
            for k in range(block.size):
                _, s, e = heard[block.b + k]
                times[block.a + k] = (s, e)
    source = "stt" if times else "proportional"
    if words_read is None:
        words_read = (max(times) + 1) if times else n
    read = max(0, min(n, int(words_read)))
    if read == 0:
        return source, 0, []
    weights = _weights(tokens[:read])
    if not times:
        spans = _spread(0, duration_ms, weights)
    else:
        spans = [times.get(i, (-1, -1)) for i in range(read)]
        i = 0
        while i < read:
            if spans[i][0] >= 0:
                i += 1
                continue
            j = i
            while j < read and spans[j][0] < 0:
                j += 1
            start = spans[i - 1][1] if i > 0 else 0
            end = spans[j][0] if j < read else max(start, duration_ms)
            spans[i:j] = _spread(start, max(start, end), weights[i:j])
            i = j
    out, last = [], 0
    for idx, (s, e) in enumerate(spans):
        s = min(max(s, last), duration_ms)
        e = min(max(e, s), duration_ms)
        out.append({"word_index": idx, "start_ms": s, "end_ms": e})
        last = s
    return source, read, out
