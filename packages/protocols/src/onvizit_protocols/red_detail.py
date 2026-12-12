"""Staff-only detail of a story red flag for the RED handoff (sim review r10 M4).

A TIA story ("bu sabah sağ elim tutmadı, konuşamadım. 15 dakika sürdü sonra geçti") reached staff as
"Tek tarafta ani güçsüzlük veya uyuşma: Evet": no side, no body part, no episode time. From the span
the story reader already recorded for the red-flag fact (or, for a decision-table alert in the words,
the clauses the alert matches), this module gives:

- ``quote``: the patient's own clause(s) holding the red flag ("Hastanın kendi sözleri");
- ``episode``: the episode's time, duration and course in the patient's words, read from the red-flag
  sentence and the sentences right after it that only add time or course ("bu sabah · 15 dakika
  sürdü · geçti");
- ``side``: a side word with its body part ("sağ elim").

Every part is a substring of the patient's text (never model text, never a code); the caller applies
the standard written form. Staff only: never in the patient's views, never triage (P2), never logged.
Deterministic and recomputed from the vaulted story on each read, so nothing new is stored (P15).
"""

from __future__ import annotations

import re
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from onvizit_protocols.answer_support import fold

__all__ = ["RedDetail", "red_detail"]

_MAX = 300
_CLAUSE_BREAK = re.compile(r"[.!?;,\n]")
_SENTENCE_BREAK = re.compile(r"[.!?;\n]")
_WORD = re.compile(r"[^\W_]+")

# Vocabulary (folded words).

_SIDES = frozenset({"sag", "sol"})
_PART = re.compile(
    r"^(?:el(?:im|in|i|imde|imden|ime|imi|inde|de|e|ler\w*)?"
    r"|kol(?:um|un|u|umda|umu|uma|da|a|lar\w*)?"
    r"|baca(?:k|g)\w*|aya(?:k|g)\w*|parma(?:k|g)\w*|bile(?:k|g)\w*"
    r"|yuz(?:um|un|u|umde|umun|unde|de|e)?|go(?:z|zu|zum|zun|zumde|zde|zumun)"
    r"|kula(?:k|g)\w*|taraf\w*|yan(?:im|imda|imdan|i|da|dan)?|yana(?:k|g)\w*"
    r"|om(?:uz|z)\w*|diz\w*|kalca\w*|duda(?:k|g)\w*|agz\w*|agiz)$"
)
_NUMBER = re.compile(
    r"^(?:\d+(?:[.,]\d+)?|bir|iki|uc|dort|bes|alti|yedi|sekiz|dokuz|on|yirmi|otuz|kirk|elli|yarim|birkac)$"
)
_UNIT = re.compile(r"^(?:saniye\w*|sn|dakika\w*|dakka\w*|dk|saat\w*|gun\w*|hafta\w*)$")
_AGO = frozenset({"once", "evvel", "onceydi"})
_LASTED = re.compile(r"^(?:surdu\w*|surmus\w*|kadar)$")
_DAYPART = re.compile(r"^(?:sabah\w*|aksam\w*|ogle\w*|gece\w*|ikindi\w*)$")
_ALONE_WHEN = re.compile(r"^(?:dun\w*|bugun\w*|demin|sabahleyin|aksamustu|gecen)$")
_COURSE = re.compile(r"^(?:gecti\w*|gecmis\w*|gecti|duzeldi\w*|duzelmis\w*|acildi\w*|suruyo\w*)$")
_STILL = frozenset({"hala", "halen"})
_GOES_ON = frozenset({"devam"})
#: Words that may stand in an episode-only sentence without naming another symptom.
_EPISODE_GLUE = frozenset(
    "sonra ama ve de da ki bi bir biraz kadar falan gibi kendiliginden kendi kendine hemen".split()
)


@dataclass(frozen=True)
class RedDetail:
    quote: str | None = None
    episode: str | None = None
    side: str | None = None


@dataclass(frozen=True)
class _Tok:
    start: int
    end: int
    f: str


def _ranges(text: str, breaks: re.Pattern[str]) -> list[tuple[int, int]]:
    out, start = [], 0
    for m in breaks.finditer(text):
        out.append((start, m.start()))
        start = m.end()
    out.append((start, len(text)))
    trimmed = []
    for a, b in out:
        while a < b and text[a].isspace():
            a += 1
        while b > a and text[b - 1].isspace():
            b -= 1
        if a < b:
            trimmed.append((a, b))
    return trimmed


def _tokens(text: str, a: int, b: int) -> list[_Tok]:
    return [_Tok(a + m.start(), a + m.end(), fold(m.group())) for m in _WORD.finditer(text[a:b])]


def _overlaps(r: tuple[int, int], spans: Iterable[tuple[int, int]]) -> bool:
    return any(s < r[1] and r[0] < e for s, e in spans)


def _episode_phrases(text: str, toks: list[_Tok]) -> tuple[list[tuple[int, int, str]], set[int]]:
    """``(start, end, kind)`` of each time, duration or course phrase, and the token indexes used."""
    out: list[tuple[int, int, str]] = []
    used: set[int] = set()
    i = 0
    while i < len(toks):
        t = toks[i]
        nxt = toks[i + 1].f if i + 1 < len(toks) else ""
        if t.f == "bu" and _DAYPART.match(nxt):
            out.append((t.start, toks[i + 1].end, "when"))
            used |= {i, i + 1}
            i += 2
            continue
        if _ALONE_WHEN.match(t.f):
            j = i + 1 if (_DAYPART.match(nxt) or nxt in {"hafta", "gun", "ay"}) else i
            out.append((t.start, toks[j].end, "when"))
            used |= set(range(i, j + 1))
            i = j + 1
            continue
        if t.f == "az" and nxt == "once":
            out.append((t.start, toks[i + 1].end, "when"))
            used |= {i, i + 1}
            i += 2
            continue
        if _NUMBER.match(t.f):
            j = i
            if j + 1 < len(toks) and _NUMBER.match(toks[j + 1].f):  # "on beş"
                j += 1
            if j + 1 < len(toks) and _UNIT.match(toks[j + 1].f):
                j += 1
                kind = "duration"
                if j + 1 < len(toks) and toks[j + 1].f in _AGO:
                    j += 1
                    kind = "when"
                elif j + 1 < len(toks) and _LASTED.match(toks[j + 1].f):
                    j += 1
                out.append((t.start, toks[j].end, kind))
                used |= set(range(i, j + 1))
                i = j + 1
                continue
        if _DAYPART.match(t.f) and t.f.startswith("sabah") and t.f in {"sabah", "sabahleyin"}:
            out.append((t.start, t.end, "when"))
            used.add(i)
            i += 1
            continue
        if _COURSE.match(t.f):
            out.append((t.start, t.end, "course"))
            used.add(i)
            i += 1
            continue
        if t.f in _STILL or t.f in _GOES_ON:
            j = min(i + 2, len(toks) - 1) if t.f in _STILL else min(i + 1, len(toks) - 1)
            out.append((t.start, toks[j].end, "course"))
            used |= set(range(i, j + 1))
            i = j + 1
            continue
        i += 1
    return out, used


def _episode_only(text: str, r: tuple[int, int]) -> bool:
    """A sentence that only adds time or course ("15 dakika sürdü sonra geçti"), no other symptom."""
    toks = _tokens(text, *r)
    phrases, used = _episode_phrases(text, toks)
    if not phrases:
        return False
    rest = [t.f for k, t in enumerate(toks) if k not in used and t.f not in _EPISODE_GLUE]
    return not rest


def _side(text: str, ranges: Iterable[tuple[int, int]]) -> str | None:
    for r in ranges:
        toks = _tokens(text, *r)
        for i, t in enumerate(toks):
            if t.f not in _SIDES:
                continue
            for j in (i + 1, i + 2):
                if j < len(toks) and _PART.match(toks[j].f):
                    return text[t.start : toks[j].end]
    return None


def red_detail(
    text: str,
    spans: Iterable[tuple[int, int]],
    clause_hit: Callable[[str], bool] | None = None,
) -> RedDetail:
    """The staff-only detail of one red flag of a story turn: the clauses holding ``spans`` (else, with
    ``clause_hit``, the clauses it accepts), the episode and the side. Empty when neither finds a
    clause."""
    if not isinstance(text, str) or not text:
        return RedDetail()
    spans = [(a, b) for a, b in spans if isinstance(a, int) and isinstance(b, int) and a < b]
    clauses = _ranges(text, _CLAUSE_BREAK)
    own = [c for c in clauses if _overlaps(c, spans)] if spans else []
    if not own and clause_hit is not None:
        own = [c for c in clauses if clause_hit(text[c[0] : c[1]])]
    if not own:
        return RedDetail()
    quote = " … ".join(text[a:b] for a, b in own)[:_MAX]
    sentences = _ranges(text, _SENTENCE_BREAK)
    held = [k for k, s in enumerate(sentences) if _overlaps(s, own)]
    scope = list(held)
    for k in held:
        n = k + 1
        while n < len(sentences) and n not in scope and _episode_only(text, sentences[n]):
            scope.append(n)
            n += 1
    phrases: list[tuple[int, int, str]] = []
    for k in sorted(scope):
        phrases += _episode_phrases(text, _tokens(text, *sentences[k]))[0]
    order = {"when": 0, "duration": 1, "course": 2}
    words = list(
        dict.fromkeys(text[a:b] for a, b, kind in sorted(phrases, key=lambda p: (order[p[2]], p[0])))
    )
    episode = " · ".join(words)[:_MAX] or None
    side = _side(text, own) or _side(text, [sentences[k] for k in held])
    return RedDetail(quote, episode, side)
