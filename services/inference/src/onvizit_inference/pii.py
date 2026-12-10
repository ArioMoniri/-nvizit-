"""PII scrub applied before any text is sent to an LLM.

Strict anonymiser (owner decision: text may leave Türkiye only anonymised). Removes the patient's
own identifiers (name tokens and protocol number, passed transiently in the request and never stored
or logged), Turkish national id numbers (TC kimlik), any other long digit run (protocol, file or card
numbers), phone numbers, e-mail addresses, street addresses and dates of birth / full dates.
Replacements are bracketed Turkish tags. The scrub keeps an offset map so that
spans the model reports against the scrubbed text can be mapped back onto the original text.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass

_TR_LOWER = str.maketrans({"I": "ı", "İ": "i"})


def tr_lower(text: str) -> str:
    """Turkish-aware, length-preserving lower-casing."""
    return "".join(ch.lower() if len(ch.lower()) == 1 else ch for ch in text.translate(_TR_LOWER))


# Turkish letters (after Turkish lower-casing) and their ASCII base letters. ``ı`` has no Unicode
# decomposition, so a plain NFKD/ASCII strip would drop it instead of folding it to ``i``.
_FOLD = str.maketrans(
    {"ç": "c", "ğ": "g", "ı": "i", "ö": "o", "ş": "s", "ü": "u", "â": "a", "î": "i", "û": "u"}
)


def fold(text: str) -> tuple[str, list[int]]:
    """Turkish-aware lower-casing plus ASCII folding, for matching only (never sent anywhere).

    Returns the folded text and, for each folded character, its index in ``text`` (plus a final
    entry for ``len(text)``). Combining marks (decomposed input) are dropped, so the folded text can
    be shorter than the original; the index map keeps match offsets exact.
    """
    out: list[str] = []
    index: list[int] = []
    for i, ch in enumerate(text):
        low = tr_lower(ch)
        for part in unicodedata.normalize("NFD", low):
            if unicodedata.combining(part):
                continue
            out.append(part.translate(_FOLD))
            index.append(i)
    index.append(len(text))
    return "".join(out), index


_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_TCKN = re.compile(r"(?<!\d)[1-9]\d{10}(?!\d)")
_PHONE = re.compile(
    r"(?<![\d/])(?:\+?90[\s\-.]?)?\(?0?\s?[2-5]\d{2}\)?[\s\-.]?\d{3}[\s\-.]?\d{2}[\s\-.]?\d{2}(?![\d/])"
)
_LONG_NUMBER = re.compile(r"(?<!\d)(?<![.,]\d)\d{7,}(?!\d|[.,]\d)")
_UP = "A-ZÇĞİÖŞÜ"
_LETTER = "A-Za-zÇĞİÖŞÜçğıöşüâîû"
_ADDRESS_KEYWORD = (
    r"(?:mahalle(?:si|sinde|sindeyim|sine)?|mah\.|mh\.|soka(?:k|ğı|ğında|kta)|sok\.|sk\.|"
    r"cadde(?:si|sinde)?|cad\.|cd\.|bulvar(?:ı|ında)?|blv\.|apartman(?:ı|ında)?|apt\.?|"
    r"site(?:si|sinde)|köyü(?:nde)?|ilçesi(?:nde)?)"
)
_ADDRESS_NUMBERS = r"(?:[\s,]*(?:no|numara|kat|daire|d)\s*[:.]?\s*\d+(?:\s*[/\-]\s*\d+)?)*"
# One to three words (capitalised, or a street number like "1453.") before an address keyword.
_ADDRESS = re.compile(
    rf"(?:(?:[{_UP}][{_LETTER}]*|\d+\.?)\s+){{1,3}}{_ADDRESS_KEYWORD}(?![{_LETTER}]){_ADDRESS_NUMBERS}"
    rf"|(?<![{_LETTER}])(?:no|numara)\s*:\s*\d+(?:\s*/\s*\d+)?",
    re.IGNORECASE,
)
_ADDRESS_CASED_PREFIX = re.compile(rf"^(?:[{_UP}]|\d)")
_MONTHS = "ocak|şubat|mart|nisan|mayıs|haziran|temmuz|ağustos|eylül|ekim|kasım|aralık"
_DATE = re.compile(
    r"(?<!\d)(?:\d{1,2}[./\-]\d{1,2}[./\-](?:19|20)\d{2}|(?:19|20)\d{2}[./\-]\d{1,2}[./\-]\d{1,2})(?!\d)"
    rf"|(?<!\d)\d{{1,2}}\s+(?:{_MONTHS})\s+(?:19|20)\d{{2}}(?!\d)",
    re.IGNORECASE,
)
_BIRTH = re.compile(
    r"(?<!\d)(?:19|20)\d{2}\s*(?:yılında\s+)?doğumlu\w*"
    r"|doğum\s+tarih\w*\s*[:\-]?\s*[\w./\- ]{4,20}?(?=[,.;!?]\s|[,.;!?]?$|\s+ve\s)",
    re.IGNORECASE,
)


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


# Word characters of folded text (ASCII letters, digits and any letter folding leaves as is).
_FOLDED_WORD = r"\w"


def _name_pattern(term: str) -> re.Pattern[str] | None:
    """Whole-word match of one name token on folded text (an apostrophe suffix is included)."""
    term = fold(term.strip())[0]
    if len(term) < 2:
        return None
    return re.compile(
        rf"(?<![{_FOLDED_WORD}]){re.escape(term)}(?:['’][{_FOLDED_WORD}]*)?(?![{_FOLDED_WORD}])"
    )


def scrub(text: str, identifiers: Iterable[str] = ()) -> ScrubResult:
    # Names are matched on folded text so "ayse celik" typed without Turkish letters, upper case
    # "AYŞE", or decomposed "s\u0327" all hit "Ayşe Çelik". Only the matched spans change; the rest of
    # the text (clinical words included) is passed on exactly as written.
    folded, index = fold(text)
    matches: list[tuple[int, int, str]] = []
    tokens: set[str] = set()
    for ident in identifiers:
        tokens.update(t for t in re.split(r"\s+", ident) if t)
    for token in sorted(tokens, key=len, reverse=True):
        pattern = _name_pattern(token)
        if pattern is not None:
            matches.extend(
                (index[m.start()], index[m.end()], "[KİŞİSEL BİLGİ]") for m in pattern.finditer(folded)
            )
    matches.extend((m.start(), m.end(), "[E-POSTA]") for m in _EMAIL.finditer(text))
    matches.extend((m.start(), m.end(), "[KİMLİK NO]") for m in _TCKN.finditer(text))
    matches.extend((m.start(), m.end(), "[TELEFON]") for m in _PHONE.finditer(text))
    matches.extend((m.start(), m.end(), "[NUMARA]") for m in _LONG_NUMBER.finditer(text))
    matches.extend((m.start(), m.end(), "[TARİH]") for m in _DATE.finditer(text))
    matches.extend((m.start(), m.end(), "[DOĞUM BİLGİSİ]") for m in _BIRTH.finditer(text))
    for m in _ADDRESS.finditer(text):
        # Case-insensitive search, but the words before the keyword must look like a proper name or a
        # street number, so "sokakta yürürken" is kept while "Gül Sokak No: 5" is removed.
        if _ADDRESS_CASED_PREFIX.match(m.group(0)) or tr_lower(m.group(0)).startswith(("no", "numara")):
            matches.append((m.start(), m.end(), "[ADRES]"))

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
