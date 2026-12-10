"""Turkish number and unit expander.

``to_spoken_tr`` rewrites every numeral in a Turkish text into words so that no digit reaches
text-to-speech (safety property P12). It handles integers, thousands groups, decimals, percentages,
clock times, dates, ranges, ratios, negative values and common clinical units.
"""

from __future__ import annotations

import re
import unicodedata

__all__ = ["int_to_words_tr", "read_digit_string_tr", "to_spoken_tr"]

_ONES = ["", "bir", "iki", "üç", "dört", "beş", "altı", "yedi", "sekiz", "dokuz"]
_TENS = ["", "on", "yirmi", "otuz", "kırk", "elli", "altmış", "yetmiş", "seksen", "doksan"]
_SCALES = ["", "bin", "milyon", "milyar", "trilyon", "katrilyon", "kentilyon"]
_DIGIT_WORDS = ["sıfır", *_ONES[1:]]
_MAX_WORDED_DIGITS = 3 * len(_SCALES)

_MONTHS = [
    "Ocak",
    "Şubat",
    "Mart",
    "Nisan",
    "Mayıs",
    "Haziran",
    "Temmuz",
    "Ağustos",
    "Eylül",
    "Ekim",
    "Kasım",
    "Aralık",
]

# Longest alternatives first so that "mmHg" wins over "mm" and "°C" over "°".
_UNIT_WORDS: dict[str, str] = {
    "mmHg": "milimetre cıva",
    "mcg": "mikrogram",
    "µg": "mikrogram",
    "mg": "miligram",
    "ml": "mililitre",
    "mL": "mililitre",
    "kg": "kilogram",
    "cm": "santimetre",
    "mm": "milimetre",
    "°C": "derece santigrat",
    "°": "derece",
    "dk": "dakika",
    "sn": "saniye",
    "lt": "litre",
    "g": "gram",
    "/dk": "bölü dakika",
}
_SEPARATOR_WORDS = {".": "nokta", "/": "bölü", ":": "iki nokta"}

_NUM = r"(?:[0-9]{1,3}(?:\.[0-9]{3})+(?:,[0-9]+)?|[0-9]+(?:[.,][0-9]+)?)"
_UNIT = (
    r"(?:\s?(?:" + "|".join(re.escape(u) for u in sorted(_UNIT_WORDS, key=len, reverse=True)) + r")(?!\w))"
)

_MASTER = re.compile(
    "|".join(
        [
            r"(?P<date>(?P<d>[0-9]{1,2})(?P<ds>[./])(?P<m>[0-9]{1,2})(?P=ds)(?P<y>[0-9]{4})(?![0-9]))",
            r"(?P<time>(?P<h>[0-9]{1,2}):(?P<mi>[0-9]{2})(?![0-9]))",
            rf"(?P<pctpre>%\s?(?P<pn>{_NUM}))",
            rf"(?P<range>(?P<r1>{_NUM})\s?[-–]\s?(?P<r2>{_NUM})(?P<ru>{_UNIT})?)",
            rf"(?P<ratio>(?P<q1>{_NUM})/(?P<q2>{_NUM})(?P<qu>{_UNIT})?)",
            rf"(?P<neg>(?<!\w)-(?P<nn>{_NUM})(?P<nu>{_UNIT})?)",
            rf"(?P<num>(?P<n>{_NUM})(?:\s?(?P<pct>%)|(?P<u>{_UNIT}))?)",
        ]
    )
)
_ANY_DIGIT = re.compile(r"[0-9]")


def int_to_words_tr(n: int) -> str:
    """Spell a non-negative integer in Turkish ("bin", not "bir bin"; "yüz", not "bir yüz")."""
    if n < 0:
        raise ValueError("negative numbers are spelled by the caller with 'eksi'")
    if n == 0:
        return "sıfır"
    if len(str(n)) > _MAX_WORDED_DIGITS:
        return " ".join(_DIGIT_WORDS[int(c)] for c in str(n))
    words: list[str] = []
    scale = 0
    while n:
        n, group = divmod(n, 1000)
        if group:
            group_words = _three_digits(group)
            if scale == 1 and group == 1:
                group_words = []
            words = group_words + ([_SCALES[scale]] if scale else []) + words
        scale += 1
    return " ".join(words)


def _three_digits(n: int) -> list[str]:
    hundreds, rest = divmod(n, 100)
    tens, ones = divmod(rest, 10)
    out: list[str] = []
    if hundreds:
        out += ([_ONES[hundreds]] if hundreds > 1 else []) + ["yüz"]
    if tens:
        out.append(_TENS[tens])
    if ones:
        out.append(_ONES[ones])
    return out


def read_digit_string_tr(digits: str) -> str:
    """Read a digit string, spelling leading zeros one by one ("05" → "sıfır beş")."""
    stripped = digits.lstrip("0")
    zeros = len(digits) - len(stripped)
    if not stripped:
        return " ".join(["sıfır"] * len(digits))
    head = ["sıfır"] * zeros
    return " ".join([*head, int_to_words_tr(int(stripped))])


def _number(token: str) -> str:
    if re.fullmatch(r"[0-9]{1,3}(?:\.[0-9]{3})+(?:,[0-9]+)?", token):
        whole, _, frac = token.replace(".", "").partition(",")
        spoken = int_to_words_tr(int(whole))
        return f"{spoken} virgül {read_digit_string_tr(frac)}" if frac else spoken
    for sep, word in ((",", "virgül"), (".", "nokta")):
        if sep in token:
            whole, frac = token.split(sep, 1)
            return f"{read_digit_string_tr(whole)} {word} {read_digit_string_tr(frac)}"
    return read_digit_string_tr(token)


def _unit(raw: str | None) -> str:
    if not raw:
        return ""
    return " " + _UNIT_WORDS[raw.strip()]


def _expand(m: re.Match[str]) -> str:
    g = m.group
    if g("date"):
        day, month, year = int(g("d")), int(g("m")), int(g("y"))
        if 1 <= day <= 31 and 1 <= month <= 12:
            return f"{int_to_words_tr(day)} {_MONTHS[month - 1]} {int_to_words_tr(year)}"
        sep = _SEPARATOR_WORDS[g("ds")]
        return f"{_number(g('d'))} {sep} {_number(g('m'))} {sep} {_number(g('y'))}"
    if g("time"):
        hour, minute = int(g("h")), int(g("mi"))
        if hour <= 23 and minute <= 59:
            return f"{int_to_words_tr(hour)} {read_digit_string_tr(g('mi'))}"
        return f"{_number(g('h'))} {_SEPARATOR_WORDS[':']} {_number(g('mi'))}"
    if g("pctpre"):
        return f"yüzde {_number(g('pn'))}"
    if g("range"):
        return f"{_number(g('r1'))} ila {_number(g('r2'))}{_unit(g('ru'))}"
    if g("ratio"):
        return f"{_number(g('q1'))} bölü {_number(g('q2'))}{_unit(g('qu'))}"
    if g("neg"):
        return f"eksi {_number(g('nn'))}{_unit(g('nu'))}"
    if g("pct"):
        return f"yüzde {_number(g('n'))}"
    return f"{_number(g('n'))}{_unit(g('u'))}"


def _ascii_digits(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    out = []
    for ch in text:
        if not ("0" <= ch <= "9") and unicodedata.decimal(ch, None) is not None:
            out.append(str(unicodedata.decimal(ch)))
        else:
            out.append(ch)
    return "".join(out)


def to_spoken_tr(text: str) -> str:
    """Return ``text`` with every numeral and clinical unit written out in Turkish words."""
    text = _ascii_digits(text)

    def replace(m: re.Match[str]) -> str:
        spoken = _expand(m)
        before = text[m.start() - 1] if m.start() > 0 else ""
        after = text[m.end()] if m.end() < len(text) else ""
        if before.isalpha():
            spoken = " " + spoken
        if after.isalpha():
            spoken = spoken + " "
        return spoken

    spoken = _MASTER.sub(replace, text)
    # Defensive net: the master pattern consumes every digit run, this keeps P12 unconditional.
    return _ANY_DIGIT.sub(lambda m: _DIGIT_WORDS[int(m.group())], spoken)
