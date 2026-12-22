"""Unit words that agree with their number, per booth language (CLDR plural rules).

A signed unit has one form per language (``unit`` in the pack translation: "дней", "يوم", "days"). Read with
a number it must agree: "1 день", "2 дня", "5 дней", "21 день"; "1 يوم", "2 يومان", "3 أيام", "11 يومًا";
"1 day".
The signed word is the key; the forms below are the grammatical forms of that same word (no new wording). A
word not listed, and Turkish (whose noun never takes a plural after a number), stay as signed.

Categories are CLDR's: ``one``, ``two``, ``few``, ``many``, ``other`` (``zero`` reads as ``other``). Arabic
has two forms of the dual: ``two`` after a number as a value ("يومان") and ``two_gen`` after a preposition
("قبل يومين"). A number with a fraction is ``other`` in every language.
"""

from __future__ import annotations

from collections.abc import Mapping

__all__ = ["UNIT_FORMS", "category", "unit_forms", "unit_word"]


def category(n: float, language: str) -> str:
    """The CLDR plural category of ``n`` in ``language`` (``other`` for a fraction or an unknown language)."""
    if isinstance(n, bool) or not isinstance(n, int | float) or n != int(n) or n < 0:
        return "other"
    i = int(n)
    if language == "en":
        return "one" if i == 1 else "other"
    if language == "ru":
        if i % 10 == 1 and i % 100 != 11:
            return "one"
        if 2 <= i % 10 <= 4 and not 12 <= i % 100 <= 14:
            return "few"
        return "many"
    if language == "ar":
        if i == 0:
            return "zero"
        if i in (1, 2):
            return "one" if i == 1 else "two"
        if 3 <= i % 100 <= 10:
            return "few"
        if 11 <= i % 100 <= 99:
            return "many"
        return "other"
    return "other"


def _en(one: str, other: str) -> dict[str, str]:
    return {"one": one, "other": other}


def _ru(one: str, few: str, many: str) -> dict[str, str]:
    # A fraction takes the genitive singular, which is the "few" form ("2,5 дня").
    return {"one": one, "few": few, "many": many, "other": few}


def _ar(one: str, two: str, two_gen: str, few: str, many: str) -> dict[str, str]:
    # 0, 100 and above, and a fraction take the singular ("100 يوم").
    return {"zero": one, "one": one, "two": two, "two_gen": two_gen, "few": few, "many": many, "other": one}


#: ``UNIT_FORMS[language][signed unit word][category]``: every number unit of the signed packs.
UNIT_FORMS: Mapping[str, Mapping[str, Mapping[str, str]]] = {
    "en": {
        "minutes": _en("minute", "minutes"),
        "kilograms": _en("kilogram", "kilograms"),
        "hours": _en("hour", "hours"),
        "weeks": _en("week", "weeks"),
        "times": _en("time", "times"),
        "nights": _en("night", "nights"),
        "degrees": _en("degree", "degrees"),
        "years": _en("year", "years"),
        "centimetres": _en("centimetre", "centimetres"),
        "days": _en("day", "days"),
        "cigarettes": _en("cigarette", "cigarettes"),
        "months": _en("month", "months"),
        "pads or tampons": _en("pad or tampon", "pads or tampons"),
        "milligrams per decilitre": _en("milligram per decilitre", "milligrams per decilitre"),
    },
    "ru": {
        "минут": _ru("минута", "минуты", "минут"),
        "часов": _ru("час", "часа", "часов"),
        "недель": _ru("неделя", "недели", "недель"),
        "раз": _ru("раз", "раза", "раз"),
        "ночей": _ru("ночь", "ночи", "ночей"),
        "градусов": _ru("градус", "градуса", "градусов"),
        "лет": _ru("год", "года", "лет"),
        "дней": _ru("день", "дня", "дней"),
        "сигарет": _ru("сигарета", "сигареты", "сигарет"),
        "месяцев": _ru("месяц", "месяца", "месяцев"),
        "штук": _ru("штука", "штуки", "штук"),
        "миллиграммов на децилитр": _ru(
            "миллиграмм на децилитр", "миллиграмма на децилитр", "миллиграммов на децилитр"
        ),
    },
    "ar": {
        "دقيقة": _ar("دقيقة", "دقيقتان", "دقيقتين", "دقائق", "دقيقةً"),
        "كيلوغرام": _ar("كيلوغرام", "كيلوغرامان", "كيلوغرامين", "كيلوغرامات", "كيلوغرامًا"),
        "ساعة": _ar("ساعة", "ساعتان", "ساعتين", "ساعات", "ساعةً"),
        "أسبوع": _ar("أسبوع", "أسبوعان", "أسبوعين", "أسابيع", "أسبوعًا"),
        "مرة": _ar("مرة", "مرتان", "مرتين", "مرات", "مرةً"),
        "ليلة": _ar("ليلة", "ليلتان", "ليلتين", "ليالٍ", "ليلةً"),
        "درجة": _ar("درجة", "درجتان", "درجتين", "درجات", "درجةً"),
        "سنة": _ar("سنة", "سنتان", "سنتين", "سنوات", "سنةً"),
        "سنتيمتر": _ar("سنتيمتر", "سنتيمتران", "سنتيمترين", "سنتيمترات", "سنتيمترًا"),
        "يوم": _ar("يوم", "يومان", "يومين", "أيام", "يومًا"),
        "سيجارة": _ar("سيجارة", "سيجارتان", "سيجارتين", "سجائر", "سيجارةً"),
        "شهر": _ar("شهر", "شهران", "شهرين", "أشهر", "شهرًا"),
        "فوطة أو سدادة": _ar(
            "فوطة أو سدادة", "فوطتان أو سدادتان", "فوطتين أو سدادتين", "فوط أو سدادات", "فوطةً أو سدادةً"
        ),
    },
}


def unit_forms(word: str, language: str) -> dict[str, str] | None:
    """Every form of the signed unit ``word`` in ``language`` by category (the booth picks one with
    ``Intl.PluralRules``); None for a word that never changes."""
    forms = UNIT_FORMS.get(language, {}).get(word)
    return {k: v for k, v in forms.items() if k != "two_gen"} if forms else None


def unit_word(word: str, n: float, language: str, *, after_preposition: bool = False) -> str:
    """The form of the signed unit ``word`` that agrees with ``n``; ``word`` itself when it never changes."""
    forms = UNIT_FORMS.get(language, {}).get(word)
    if not forms:
        return word
    found = category(n, language)
    if found == "two" and after_preposition:
        found = "two_gen"
    return forms.get(found, forms.get("other", word))
