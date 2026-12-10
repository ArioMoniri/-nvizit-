"""Anonymiser applied to every text sent to the inference service (KVKK md.9 cross-border transfer).

Removes the patient's own identifiers (names, protocol number), TC kimlik numbers, phone numbers,
e-mail addresses, postal addresses, dates of birth / full calendar dates and name-like word sequences.
Durations and clinical words stay ("2 gündür", "göğüs ağrısı").
"""

from __future__ import annotations

import re
from collections.abc import Iterable

from onvizit_obs.redaction import redact_text

PLACEHOLDERS = {
    "name": "[AD]",
    "id": "[KİMLİK]",
    "date": "[TARİH]",
    "address": "[ADRES]",
}
_MONTHS = "ocak|şubat|mart|nisan|mayıs|haziran|temmuz|ağustos|eylül|ekim|kasım|aralık"
_DATES = (
    re.compile(r"\b\d{1,2}[./-]\d{1,2}[./-](?:19|20)\d{2}\b"),
    re.compile(r"\b(?:19|20)\d{2}[./-]\d{1,2}[./-]\d{1,2}\b"),
    re.compile(rf"\b\d{{1,2}}\s+(?:{_MONTHS})\s+(?:19|20)\d{{2}}\b", re.IGNORECASE),
)
_BIRTH = re.compile(r"\b(?:doğum\s+tarihi[m]?|d\.\s?t\.)\s*:?\s*\S+", re.IGNORECASE)
_ADDRESS_WORDS = (
    r"mahallesi|mah\.|sokağı|sokak|sok\.|caddesi|cadde|cad\.|bulvarı|blv\.|apartmanı|apt\.|"
    r"site(?:si)?|blok|daire|kat\s*:|no\s*:"
)
_ADDRESS = re.compile(rf"(?:\b[\wçğıöşüÇĞİÖŞÜ.]+\s+)?(?:{_ADDRESS_WORDS})\s*[\w/.:-]*", re.IGNORECASE)
_LONG_NUMBER = re.compile(r"\b\d{6,}\b")


# Turkish-aware lowercasing plus ASCII folding, one character in, one character out, so offsets in the
# folded text are offsets in the original ("İ" → "i", "I" → "ı" → "i", "ş" → "s", …).
_FOLD = str.maketrans(
    "İIıÇçĞğÖöŞşÜüÂâÎîÛû",
    "iiiccggoossuuaaiiuu",
)


def fold_tr(text: str) -> str:
    folded = text.translate(_FOLD)
    return "".join(c.lower() if len(c.lower()) == 1 else c for c in folded)


def _scrub_identifiers(text: str, identifiers: Iterable[str]) -> str:
    """Replace whole-word occurrences of the patient's identifiers, matched diacritic- and
    case-insensitively ("Ayşe Çelik" also removes "AYSE celik"). Multi-word identifiers are split."""
    tokens = {fold_tr(t) for i in identifiers if i for t in re.split(r"\s+", i.strip()) if len(t) >= 2}
    if not tokens:
        return text
    folded = fold_tr(text)
    spans: list[tuple[int, int]] = []
    for token in sorted(tokens, key=len, reverse=True):
        for m in re.finditer(rf"(?<!\w){re.escape(token)}(?!\w)", folded):
            if not any(a < m.end() and m.start() < b for a, b in spans):
                spans.append((m.start(), m.end()))
    out = text
    for start, end in sorted(spans, reverse=True):
        out = out[:start] + PLACEHOLDERS["name"] + out[end:]
    return out


def anonymise(text: str, known_identifiers: Iterable[str] = ()) -> str:
    out = _scrub_identifiers(text, known_identifiers)
    out = _BIRTH.sub(PLACEHOLDERS["date"], out)
    for pattern in _DATES:
        out = pattern.sub(PLACEHOLDERS["date"], out)
    out = _ADDRESS.sub(PLACEHOLDERS["address"], out)
    out = redact_text(out).replace("[redacted]", PLACEHOLDERS["id"])
    return _LONG_NUMBER.sub(PLACEHOLDERS["id"], out)
