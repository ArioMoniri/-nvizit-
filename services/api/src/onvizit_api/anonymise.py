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


#: The shortest identifier token with a digit (a protocol, patient or appointment number) that
#: :func:`scrub_for_record` masks in a kept text.
MIN_NUMBERED_ID = 4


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
    # A numbered identifier of fewer than MIN_NUMBERED_ID characters identifies no one and is the shape of a
    # clinical value ("2 gündür", "3 kez", a score): the appointment service's every field is an identifier
    # here (a queue or room number "2", "B1"), and masking it wiped those from the doctor's note.
    numbered = [
        token
        for i in known_identifiers
        if i
        for token in i.split()
        if any(c.isdigit() for c in token) and len(token) >= MIN_NUMBERED_ID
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
    the text. Nothing else changes: clinical words, durations, doses and dates stay.

    Sim review r30 (T2): also an e-mail address with spaces around "@" or said aloud ("ornek hasta at
    example nokta com"), and a phone or identity number said digit by digit, in groups with a lone digit
    ("0 500 000 00 00") or in number words ("sıfır beş yüz otuz iki …"): :func:`_spoken_contacts`."""
    out = _SPOKEN_EMAIL.sub(PLACEHOLDERS["id"], text)
    out = _SPACED_EMAIL.sub(PLACEHOLDERS["id"], out)
    out = _EMAIL.sub(PLACEHOLDERS["id"], out)
    out = _spoken_contacts(out)
    out = identity_number.mask(out, PLACEHOLDERS["id"])
    out = _TC_KIMLIK.sub(PLACEHOLDERS["id"], out)
    return _PHONE.sub(PLACEHOLDERS["id"], out)


# Sim review r30 (T2): the spellings speech-to-text gives a contact.
#: A top-level domain said or written after a dot ("com", "com tr", "net"); a spaced dot is read only
#: before one of these, so "… example.com. Sonra" never takes the next sentence.
_TLD = r"(?:com|net|org|edu|gov|info|biz|io|co|me|tr)"
_DOT = r"(?:\s*\.\s*|\s+(?:nokta|dot)\s+)"
#: Words that are never the local part of an address said aloud: the contact words and pronouns before it.
_NOT_LOCAL = (
    r"(?!(?:(?:e-?)?mail\w*|e-?posta\w*|posta\w*|adres\w*|benim|bana|bize|şu|su|bu|ve|ya|veya|da|de|ile)"
    r"\b)"
)
_LOCAL_WORD = rf"{_NOT_LOCAL}[\w+-]+"
_LOCAL = rf"{_LOCAL_WORD}(?:(?:\.|\s+(?:nokta|alt\s*tire|tire)\s+|\s+){_LOCAL_WORD}){{0,2}}"
_DOMAIN = rf"[\w-]+(?:{_DOT}(?!{_TLD}\b)[\w-]+)*{_DOT}{_TLD}(?:{_DOT}{_TLD})?\b"
#: "ornek.hasta @ example.com", "ornek @ example . com": spaces around "@" (and a spaced dot before the
#: domain's last part).
_SPACED_EMAIL = re.compile(rf"[\w.+-]+\s*@\s*{_DOMAIN}", re.IGNORECASE)
#: "ornek hasta at example nokta com", "ornekhasta et gmail nokta com nokta tr": "at" / "et" for "@" and
#: "nokta" / "dot" for the dot, read only when the address ends in a top-level domain.
_SPOKEN_EMAIL = re.compile(rf"(?<![\w@]){_LOCAL}\s+(?:at|et|@)\s+{_DOMAIN}", re.IGNORECASE)

#: Turkish number words, folded (``fold_tr``): a phone number said in words ("sıfır beş yüz otuz iki").
_ONES_W = {
    "sifir": 0,
    "bir": 1,
    "iki": 2,
    "uc": 3,
    "dort": 4,
    "bes": 5,
    "alti": 6,
    "yedi": 7,
    "sekiz": 8,
    "dokuz": 9,
}
_TENS_W = {
    "on": 1,
    "yirmi": 2,
    "otuz": 3,
    "kirk": 4,
    "elli": 5,
    "altmis": 6,
    "yetmis": 7,
    "seksen": 8,
    "doksan": 9,
}
#: A digit group or a number word; between two of them only spaces, a dot, a hyphen, brackets, a plus or
#: a comma followed by a space (never "38,5", a slash or a line break: measurements and dates).
_NUM_TOKEN = re.compile(r"\+?\d+|[^\W\d_]+")
_NUM_GAP = re.compile(r"[ \t]*(?:[.\-()]|, )?[ \t]*\(?")


def _phone_or_id(digits: str, first: str) -> bool:
    """A Turkish phone number, with its leading 0, the country code 90 or neither, or an 11-digit identity
    number whose check digits hold. ``first`` is the run's first token: a number without the 0 is read
    only when it opens with its three-digit code ("532 …"), a digit said alone or a number word, so a
    run of measurements ("38 5 120 80 72") is never one."""
    n, head = len(digits), first.lstrip("+")
    if n == 10 and digits[0] in "2345":
        return len(head) in (1, 3) or not head.isdigit()
    if n == 11 and digits[0] == "0":
        return digits[1] in "2345"
    if n == 12 and digits.startswith("90"):
        return digits[2] in "2345"
    if n == 11:
        d = [int(c) for c in digits]
        return d[9] == (7 * sum(d[0:9:2]) - sum(d[1:8:2])) % 10 and d[10] == sum(d[:10]) % 10
    return False


def _groups(words: list[str]) -> list[str] | None:
    """The digits of a run of number words read as spoken groups ("beş yüz otuz iki" → "532", "sıfır" →
    "0", "otuz üç yirmi bir" → "33", "21"); None when a word is no number word."""
    out: list[str] = []
    h = t = o = None  # the hundreds, tens and ones of the group being read

    def close() -> None:
        nonlocal h, t, o
        if h is not None:
            out.append(str(h * 100 + (t or 0) * 10 + (o or 0)))
        elif t is not None or o is not None:
            out.append(str((t or 0) * 10 + (o or 0)))
        h = t = o = None

    for w in words:
        if w == "sifir":
            close()
            out.append("0")
        elif w in _ONES_W:
            if o is not None:
                close()
            o = _ONES_W[w]
        elif w in _TENS_W:
            if t is not None or o is not None:
                close()
            t = _TENS_W[w]
        elif w == "yuz":
            if h is None and t is None:
                h, o = (o if o is not None else 1), None
            elif h is None and o is not None:
                # "doksan beş yüz": no one number; the tens close a group, the digit opens the hundreds.
                hundreds, o = o, None
                close()
                h = hundreds
            else:
                close()
                h = 1
        else:
            return None
    close()
    return out


def _run_digits(run: list[str]) -> str | None:
    """The digits a run of digit groups and number words says, number words read together as spoken
    groups (:func:`_groups`); None when a token is neither."""
    out, words = "", []
    for token in [*run, ""]:
        if token and not token.lstrip("+").isdigit():
            words.append(fold_tr(token))
            continue
        if words:
            read = _groups(words)
            if read is None:
                return None
            out, words = out + "".join(read), []
        out += token.lstrip("+")
    return out


def _spoken_contacts(text: str) -> str:
    """``text`` with a phone or identity number said as a run of digit groups and number words (one digit at
    a time, "0 500 000 00 00", "sıfır beş yüz otuz iki dört yüz on iki otuz üç yirmi bir") replaced by the
    identity placeholder: the longest run of such tokens, from the earliest start, whose digits read as a
    phone or identity number (:func:`_phone_or_id`). A run that holds a date is never read. Ages, durations,
    doses and temperatures are far too short to be one ("3 gündür", "500 mg", "38,5 derece")."""
    tokens = list(_NUM_TOKEN.finditer(text))
    spans: list[tuple[int, int]] = []
    i = 0
    while i < len(tokens):
        best: int | None = None
        for j in range(i, len(tokens)):
            if j > i and not _NUM_GAP.fullmatch(text[tokens[j - 1].end() : tokens[j].start()]):
                break
            digits = _run_digits([t.group() for t in tokens[i : j + 1]])
            if digits is None or len(digits) > 12:
                break
            if len(digits) >= 10 and _phone_or_id(digits, tokens[i].group()):
                best = j
        if best is not None and not any(
            p.search(text[tokens[i].start() : tokens[best].end()]) for p in _DATES
        ):
            spans.append((tokens[i].start(), tokens[best].end()))
            i = best + 1
        else:
            i += 1
    for start, end in reversed(spans):
        text = text[:start] + PLACEHOLDERS["id"] + text[end:]
    return text
