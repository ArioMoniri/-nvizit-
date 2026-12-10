"""PII scrub applied before any text is sent to an LLM.

Removes the patient's own identifiers (name tokens and protocol number, passed transiently in the
request and never stored or logged), Turkish national id numbers (TC kimlik), phone numbers and
e-mail addresses. Replacements are bracketed Turkish tags. The scrub keeps an offset map so that
spans the model reports against the scrubbed text can be mapped back onto the original text.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass

_TR_LOWER = str.maketrans({"I": "ı", "İ": "i"})


def tr_lower(text: str) -> str:
    """Turkish-aware, length-preserving lower-casing."""
    return "".join(ch.lower() if len(ch.lower()) == 1 else ch for ch in text.translate(_TR_LOWER))


_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_TCKN = re.compile(r"(?<!\d)[1-9]\d{10}(?!\d)")
_PHONE = re.compile(
    r"(?<![\d/])(?:\+?90[\s\-.]?)?\(?0?\s?[2-5]\d{2}\)?[\s\-.]?\d{3}[\s\-.]?\d{2}[\s\-.]?\d{2}(?![\d/])"
)
_WORD_CHARS = r"0-9a-zçğıöşüâîû"


@dataclass(frozen=True)
class _Segment:
    scrub_start: int
    scrub_end: int
    orig_start: int
    orig_end: int
    redacted: bool


@dataclass(frozen=True)
class ScrubResult:
    text: str
    original: str
    segments: tuple[_Segment, ...]
    redaction_count: int

    def to_original(self, start: int, end: int) -> tuple[int, int]:
        """Map a [start, end) span in the scrubbed text to the original text."""
        return self._map(start, is_end=False), self._map(end, is_end=True)

    def _map(self, pos: int, *, is_end: bool) -> int:
        for seg in self.segments:
            inside = seg.scrub_start < pos < seg.scrub_end
            at_edge = pos == (seg.scrub_end if is_end else seg.scrub_start)
            if inside or at_edge:
                if seg.redacted:
                    return seg.orig_end if is_end else seg.orig_start
                return seg.orig_start + (pos - seg.scrub_start)
        return len(self.original) if is_end else 0

    def span_touches_redaction(self, start: int, end: int) -> bool:
        return any(seg.redacted and seg.scrub_start < end and start < seg.scrub_end for seg in self.segments)


def _name_pattern(term: str) -> re.Pattern[str] | None:
    term = tr_lower(term.strip())
    if len(term) < 2:
        return None
    return re.compile(rf"(?<![{_WORD_CHARS}]){re.escape(term)}(?:['’][{_WORD_CHARS}]*)?(?![{_WORD_CHARS}])")


def scrub(text: str, identifiers: Iterable[str] = ()) -> ScrubResult:
    lowered = tr_lower(text)
    matches: list[tuple[int, int, str]] = []
    tokens: set[str] = set()
    for ident in identifiers:
        tokens.update(t for t in re.split(r"\s+", ident) if t)
    for token in sorted(tokens, key=len, reverse=True):
        pattern = _name_pattern(token)
        if pattern is not None:
            matches.extend((m.start(), m.end(), "[KİŞİSEL BİLGİ]") for m in pattern.finditer(lowered))
    matches.extend((m.start(), m.end(), "[E-POSTA]") for m in _EMAIL.finditer(text))
    matches.extend((m.start(), m.end(), "[KİMLİK NO]") for m in _TCKN.finditer(text))
    matches.extend((m.start(), m.end(), "[TELEFON]") for m in _PHONE.finditer(text))

    # Resolve overlaps: earliest start wins, then the longest.
    matches.sort(key=lambda m: (m[0], -(m[1] - m[0])))
    chosen: list[tuple[int, int, str]] = []
    cursor = -1
    for start, end, tag in matches:
        if start >= cursor:
            chosen.append((start, end, tag))
            cursor = end

    out: list[str] = []
    segments: list[_Segment] = []
    orig_pos = 0
    scrub_pos = 0
    for start, end, tag in chosen:
        if start > orig_pos:
            chunk = text[orig_pos:start]
            segments.append(_Segment(scrub_pos, scrub_pos + len(chunk), orig_pos, start, False))
            out.append(chunk)
            scrub_pos += len(chunk)
        segments.append(_Segment(scrub_pos, scrub_pos + len(tag), start, end, True))
        out.append(tag)
        scrub_pos += len(tag)
        orig_pos = end
    if orig_pos < len(text) or not segments:
        chunk = text[orig_pos:]
        segments.append(_Segment(scrub_pos, scrub_pos + len(chunk), orig_pos, len(text), False))
        out.append(chunk)
    return ScrubResult("".join(out), text, tuple(segments), len(chosen))
