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


def anonymise(text: str, known_identifiers: Iterable[str] = ()) -> str:
    out = text
    for ident in sorted({i.strip() for i in known_identifiers if i and i.strip()}, key=len, reverse=True):
        out = re.sub(re.escape(ident), PLACEHOLDERS["name"], out, flags=re.IGNORECASE)
    out = _BIRTH.sub(PLACEHOLDERS["date"], out)
    for pattern in _DATES:
        out = pattern.sub(PLACEHOLDERS["date"], out)
    out = _ADDRESS.sub(PLACEHOLDERS["address"], out)
    out = redact_text(out).replace("[redacted]", PLACEHOLDERS["id"])
    return _LONG_NUMBER.sub(PLACEHOLDERS["id"], out)
