"""Anonymiser applied to every text sent to the inference service (KVKK md.9 cross-border transfer).

Removes the patient's own identifiers (names, protocol number), TC kimlik numbers, phone numbers,
e-mail addresses, postal addresses, dates of birth / full calendar dates and name-like word sequences.
Durations and clinical words stay ("2 gündür", "göğüs ağrısı").
"""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable

from onvizit_obs.redaction import _EMAIL, _NAME_LIKE, _PHONE, _TC_KIMLIK, REDACTED
from onvizit_protocols import identity_number

#: Bumped whenever a rule below changes; stored with each research record (ops "Araştırma" screen).
ANONYMISER_VERSION = "text-anon.v1"
#: The redaction rules, in the order they run. Counts per rule are recorded, never the matched text.
RULES = (
    "patient_identifier",
    "birth_date",
    "date",
    "address",
    "email",
    "tc_kimlik",
    "phone",
    "name_like",
    "long_number",
)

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
#: A long number that is an amount of something ("300000 ünite", "1200000 IU") is a dose, not a number
#: of the patient's: the record keeps it.
_DOSE_UNIT = r"(?:ünite|unite|iü|iu|ü|u|mcg|µg|mikrogram|mg|ml)"
_LONG_NUMBER_NO_DOSE = re.compile(rf"\b\d{{6,}}\b(?!\s*{_DOSE_UNIT}\b)", re.IGNORECASE)


# Turkish-aware lowercasing plus ASCII folding, one character in, one character out, so offsets in the
# folded text are offsets in the original ("İ" → "i", "I" → "ı" → "i", "ş" → "s", …).
_FOLD = str.maketrans(
    "İIıÇçĞğÖöŞşÜüÂâÎîÛû",
    "iiiccggoossuuaaiiuu",
)


def fold_tr(text: str) -> str:
    folded = text.translate(_FOLD)
    return "".join(c.lower() if len(c.lower()) == 1 else c for c in folded)


def _scrub_identifiers(text: str, identifiers: Iterable[str]) -> tuple[str, int]:
    """Replace whole-word occurrences of the patient's identifiers, matched diacritic- and
    case-insensitively ("Ayşe Çelik" also removes "AYSE celik"). Multi-word identifiers are split."""
    tokens = {fold_tr(t) for i in identifiers if i for t in re.split(r"\s+", i.strip()) if len(t) >= 2}
    if not tokens:
        return text, 0
    folded = fold_tr(text)
    spans: list[tuple[int, int]] = []
    for token in sorted(tokens, key=len, reverse=True):
        for m in re.finditer(rf"(?<!\w){re.escape(token)}(?!\w)", folded):
            if not any(a < m.end() and m.start() < b for a, b in spans):
                spans.append((m.start(), m.end()))
    out = text
    for start, end in sorted(spans, reverse=True):
        out = out[:start] + PLACEHOLDERS["name"] + out[end:]
    return out, len(spans)


def anonymise_report(text: str, known_identifiers: Iterable[str] = ()) -> tuple[str, Counter[str]]:
    """The anonymised text and how many times each rule (:data:`RULES`) replaced something."""
    hits: Counter[str] = Counter()
    out, hits["patient_identifier"] = _scrub_identifiers(text, known_identifiers)
    out, hits["birth_date"] = _BIRTH.subn(PLACEHOLDERS["date"], out)
    for pattern in _DATES:
        out, n = pattern.subn(PLACEHOLDERS["date"], out)
        hits["date"] += n
    out, hits["address"] = _ADDRESS.subn(PLACEHOLDERS["address"], out)
    # onvizit_obs.redaction.redact_text, rule by rule so each is counted
    for rule, pattern in (
        ("email", _EMAIL),
        ("tc_kimlik", _TC_KIMLIK),
        ("phone", _PHONE),
        ("name_like", _NAME_LIKE),
    ):
        out, hits[rule] = pattern.subn(REDACTED, out)
    out = out.replace(REDACTED, PLACEHOLDERS["id"])
    out, hits["long_number"] = _LONG_NUMBER.subn(PLACEHOLDERS["id"], out)
    return out, +hits


def anonymise(text: str, known_identifiers: Iterable[str] = ()) -> str:
    return anonymise_report(text, known_identifiers)[0]


def scrub_for_record(text: str, known_identifiers: Iterable[str] = (), *, keep_numbers: bool = False) -> str:
    """``text`` as the pre-visit row keeps it: no identity number, phone number, e-mail address or other
    long number, and none of the patient's identifiers that carry a digit (a protocol or patient number).

    The row stays in the hospital and its page shows the patient's name, so this is not the cross-border
    scrub of :func:`anonymise`: capitalised words, clinical terms and a date the patient gave are kept
    ("Sol Bacak ağrısı", "05.03.2021 tarihinden beri"). The page must never show a TC number, so one
    said in groups or digit by digit is masked as well (``identity_number``).

    A dose is never masked: a long number followed by a unit is kept in every text, and with
    ``keep_numbers`` (a medicine or allergy fact, ``previsit.states_a_dose``) the long-number rule does
    not run at all. The other rules always run."""
    numbered = [
        token for i in known_identifiers if i for token in i.split() if any(c.isdigit() for c in token)
    ]
    out = text
    for token in sorted(numbered, key=len, reverse=True):
        out = re.sub(rf"(?<!\w){re.escape(token)}(?!\w)", PLACEHOLDERS["id"], out, flags=re.IGNORECASE)
    out = _EMAIL.sub(PLACEHOLDERS["id"], out)
    out = identity_number.mask(out, PLACEHOLDERS["id"])
    out = _PHONE.sub(PLACEHOLDERS["id"], out)
    return out if keep_numbers else _LONG_NUMBER_NO_DOSE.sub(PLACEHOLDERS["id"], out)


def mask_contacts(text: str) -> str:
    """Sim review r29 (R4): ``text`` as the patient's free text is stored (the vault, the complaint, the staff
    story) and as a trace keeps it: every e-mail address, phone number and TC-like 11-digit or identity
    number (also said in groups or digit by digit) replaced by the identity placeholder, which is kept in
    the text. Nothing else changes: clinical words, durations, doses and dates stay."""
    out = _EMAIL.sub(PLACEHOLDERS["id"], text)
    out = identity_number.mask(out, PLACEHOLDERS["id"])
    out = _TC_KIMLIK.sub(PLACEHOLDERS["id"], out)
    return _PHONE.sub(PLACEHOLDERS["id"], out)
