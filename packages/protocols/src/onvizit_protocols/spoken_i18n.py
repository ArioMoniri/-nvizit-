"""Spoken-form normalisers for every patient language (P12: no digit reaches text-to-speech).

``to_spoken(text, language)`` expands numerals into words: Turkish uses the full Turkish expander
(``to_spoken_tr``); English, Russian and Arabic expand integers, decimals, ratios ("7 / 10"),
percentages and a leading minus. Pack translations write numbers in words already, so these
expanders mostly serve dynamic text (the summary read-back: ages, temperatures, durations).
Russian and Arabic use the masculine nominative cardinal for free-standing numbers.
"""

from __future__ import annotations

import re
import unicodedata

from .spoken import to_spoken_tr

__all__ = ["SPOKEN_LANGUAGES", "int_to_words", "to_spoken"]

SPOKEN_LANGUAGES = ("tr", "en", "ar", "ru")

# ---------------------------------------------------------------- English
_EN_SMALL = (
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
    "sixteen seventeen eighteen nineteen"
).split()
_EN_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
_EN_SCALES = ["", "thousand", "million", "billion"]


def _en_below_1000(n: int) -> str:
    hundreds, rest = divmod(n, 100)
    parts = [f"{_EN_SMALL[hundreds]} hundred"] if hundreds else []
    if rest >= 20:
        tens, ones = divmod(rest, 10)
        parts.append(_EN_TENS[tens] + (f"-{_EN_SMALL[ones]}" if ones else ""))
    elif rest or not parts:
        parts.append(_EN_SMALL[rest])
    return " ".join(parts)


def _en(n: int) -> str:
    if n == 0:
        return "zero"
    parts: list[str] = []
    for scale, group in reversed(list(enumerate(_groups(n)))):
        if group:
            parts.append(_en_below_1000(group) + (f" {_EN_SCALES[scale]}" if scale else ""))
    return " ".join(parts)


# ---------------------------------------------------------------- Russian
_RU_ONES_M = ["", "один", "два", "три", "четыре", "пять", "шесть", "семь", "восемь", "девять"]
_RU_ONES_F = ["", "одна", "две", *_RU_ONES_M[3:]]
_RU_TEENS = (
    "десять одиннадцать двенадцать тринадцать четырнадцать пятнадцать шестнадцать семнадцать "
    "восемнадцать девятнадцать"
).split()
_RU_TENS = ["", "", "двадцать", "тридцать", "сорок", "пятьдесят", "шестьдесят", "семьдесят", "восемьдесят"]
_RU_TENS.append("девяносто")
_RU_HUNDREDS = ["", "сто", "двести", "триста", "четыреста", "пятьсот", "шестьсот", "семьсот", "восемьсот"]
_RU_HUNDREDS.append("девятьсот")
# Scale words per Russian plural form, and whether the scale noun is feminine.
_RU_SCALES = [
    ("", "", "", False),
    ("тысяча", "тысячи", "тысяч", True),
    ("миллион", "миллиона", "миллионов", False),
    ("миллиард", "миллиарда", "миллиардов", False),
]


def _ru_plural(n: int, one: str, few: str, many: str) -> str:
    if 11 <= n % 100 <= 14:
        return many
    if n % 10 == 1:
        return one
    return few if 2 <= n % 10 <= 4 else many


def _ru_below_1000(n: int, feminine: bool) -> str:
    hundreds, rest = divmod(n, 100)
    tens, ones = divmod(rest, 10)
    parts = [_RU_HUNDREDS[hundreds]] if hundreds else []
    if tens == 1:
        parts.append(_RU_TEENS[ones])
    else:
        if tens:
            parts.append(_RU_TENS[tens])
        if ones:
            parts.append((_RU_ONES_F if feminine else _RU_ONES_M)[ones])
    return " ".join(parts)


def _ru(n: int) -> str:
    if n == 0:
        return "ноль"
    parts: list[str] = []
    for scale, group in reversed(list(enumerate(_groups(n)))):
        if not group:
            continue
        one, few, many, feminine = _RU_SCALES[scale]
        parts.append(_ru_below_1000(group, feminine))
        if scale:
            parts.append(_ru_plural(group, one, few, many))
    return " ".join(parts)


# ---------------------------------------------------------------- Arabic (Modern Standard)
_AR_ONES = ["صفر", "واحد", "اثنان", "ثلاثة", "أربعة", "خمسة", "ستة", "سبعة", "ثمانية", "تسعة"]
_AR_TEENS = ["عشرة", "أحد عشر", "اثنا عشر", *[f"{w} عشر" for w in _AR_ONES[3:]]]
_AR_TENS = ["", "", "عشرون", "ثلاثون", "أربعون", "خمسون", "ستون", "سبعون", "ثمانون", "تسعون"]
_AR_HUNDREDS = ["", "مئة", "مئتان", "ثلاثمئة", "أربعمئة", "خمسمئة", "ستمئة", "سبعمئة", "ثمانمئة", "تسعمئة"]
# (one, two, plural 3-10, singular 11+)
_AR_SCALES = [
    ("", "", "", ""),
    ("ألف", "ألفان", "آلاف", "ألف"),
    ("مليون", "مليونان", "ملايين", "مليون"),
    ("مليار", "ملياران", "مليارات", "مليار"),
]


def _ar_below_1000(n: int) -> str:
    hundreds, rest = divmod(n, 100)
    parts = [_AR_HUNDREDS[hundreds]] if hundreds else []
    if rest:
        tens, ones = divmod(rest, 10)
        if rest < 10:
            parts.append(_AR_ONES[rest])
        elif rest < 20:
            parts.append(_AR_TEENS[ones])
        else:
            parts.append(f"{_AR_ONES[ones]} و{_AR_TENS[tens]}" if ones else _AR_TENS[tens])
    return " و".join(parts)


def _ar(n: int) -> str:
    if n == 0:
        return _AR_ONES[0]
    parts: list[str] = []
    for scale, group in reversed(list(enumerate(_groups(n)))):
        if not group:
            continue
        if not scale:
            parts.append(_ar_below_1000(group))
            continue
        one, two, plural, singular = _AR_SCALES[scale]
        if group == 1:
            parts.append(one)
        elif group == 2:
            parts.append(two)
        elif group <= 10:
            parts.append(f"{_ar_below_1000(group)} {plural}")
        else:
            parts.append(f"{_ar_below_1000(group)} {singular}")
    return " و".join(parts)


# ---------------------------------------------------------------- shared
def _groups(n: int) -> list[int]:
    out: list[int] = []
    while n:
        n, group = divmod(n, 1000)
        out.append(group)
    if len(out) > 4:
        raise ValueError("number too large to read aloud")
    return out


_WORDS = {"en": _en, "ru": _ru, "ar": _ar}
_POINT = {"en": "point", "ru": "запятая", "ar": "فاصلة"}
_MINUS = {"en": "minus", "ru": "минус", "ar": "سالب"}
_PERCENT = {"en": "percent", "ru": "процентов", "ar": "بالمئة"}
_OUT_OF = {"en": "out of", "ru": "из", "ar": "من"}
_ARABIC_INDIC = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_NUMBER = r"(?P<neg>(?<![\w])-)?(?<![\d])(?P<int>\d{1,3}(?:,\d{3})+|\d+)(?:[.,](?P<frac>\d+))?"
_NUMBER_RE = re.compile(_NUMBER + r"(?P<pct>\s?%)?")
_RATIO_RE = re.compile(r"(?<![\d.,])(\d+)\s?/\s?(\d+)(?!\d|[.,]\d)")


def int_to_words(n: int, language: str) -> str:
    """Cardinal ``n`` (0 ≤ n < 10¹²) in words."""
    if n < 0:
        raise ValueError("negative numbers are read with the minus word")
    return _WORDS[language](n)


def _read_fraction(digits: str, language: str) -> str:
    if digits.startswith("0"):
        return " ".join(int_to_words(int(d), language) for d in digits)
    return int_to_words(int(digits), language)


def _expand(m: re.Match[str], language: str) -> str:
    raw_int = m.group("int")
    frac = m.group("frac")
    if "," in raw_int and language != "en":
        # "1,5" in ru/ar is a decimal; thousands groups with commas are English only.
        raw_int, frac = raw_int.split(",", 1)[0], raw_int.split(",", 1)[1] + (frac or "")
    words = int_to_words(int(raw_int.replace(",", "")), language)
    if frac:
        words += f" {_POINT[language]} {_read_fraction(frac, language)}"
    if m.group("neg"):
        words = f"{_MINUS[language]} {words}"
    if m.group("pct"):
        words += f" {_PERCENT[language]}"
    return words


def to_spoken(text: str, language: str) -> str:
    """The spoken form of patient text in ``language``: every numeral expanded to words."""
    if language == "tr":
        return to_spoken_tr(text)
    if language not in _WORDS:
        raise ValueError(f"no spoken normaliser for language '{language}'")
    out = unicodedata.normalize("NFC", text).translate(_ARABIC_INDIC)
    out = _RATIO_RE.sub(
        lambda m: (
            f"{int_to_words(int(m.group(1)), language)} {_OUT_OF[language]} "
            f"{int_to_words(int(m.group(2)), language)}"
        ),
        out,
    )
    return _NUMBER_RE.sub(lambda m: _expand(m, language), out)
