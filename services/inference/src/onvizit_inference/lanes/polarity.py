"""Polarity post-validation for extracted yes/no facts (precision first).

The model proposes facts the patient then confirms. Its typical precision error is reading an item
the patient never mentioned as "no" or "unknown". A ``"no"`` is therefore kept only when its quote
holds a negation in the session language, an ``"unknown"`` only when its quote holds an uncertainty
cue. Anything else is dropped; an unstated item is asked later by the scripted questions.

Matching runs on ``answer_support.fold`` (lower case, no diacritics, ı→i, Arabic hamza forms
unified), so "Değilim", "degilim" and "DEĞİLİM" are the same cue.
"""

from __future__ import annotations

import re
from typing import Any

from onvizit_protocols.answer_support import fold

# Whole words or word starts, on folded text.
_NEGATION: dict[str, re.Pattern[str]] = {
    "tr": re.compile(
        r"\b(?:yok\w*|degil\w*|hayir|olmadi\w*|olmuyo\w*)\b"
        # negative verb forms: ağrı-mı-yor / kullan-mı-yorum, bayıl-ma-dım, iç-me-dim, ol-maz, iç-mez
        r"|\b\w{2,}m[iu]yo(?:r\w*)?\b"
        r"|\b\w{2,}m[ae](?:d[iu]\w*|z\w*)\b"
        r"|\b\w{2,}m[ae]m[iu]s\w*\b"
    ),
    "en": re.compile(
        r"\b(?:no|not|never|without|none|nor|cannot)\b"
        r"|\w+n't\b"
        r"|\b(?:dont|didnt|doesnt|havent|hasnt|hadnt|isnt|wasnt|arent|werent|cant|wont)\b"
    ),
    # و/ف prefix: "ولا", "فلم".
    "ar": re.compile(r"(?<!\w)[وف]?(?:لا|ليس|ليست|لست|لم|لن|ما|بدون)(?!\w)"),
    "ru": re.compile(r"(?<!\w)(?:нет|не|ни|без|никогда|ничего)(?!\w)"),
}

_UNCERTAINTY: dict[str, re.Pattern[str]] = {
    "tr": re.compile(
        r"\b(?:bilmiyo\w*|bilmem\w*|emin degil\w*|hatirlamiyo\w*|olabilir\w*|belki|sanmiyo\w*|galiba"
        r"|herhalde|sanirim)"
    ),
    "en": re.compile(
        r"\b(?:not sure|unsure|not certain|don'?t know|do not know|didn'?t know|maybe|perhaps"
        r"|don'?t remember|do not remember|can'?t remember)\b"
    ),
    "ar": re.compile(r"(?:لا اعرف|لا ادري|لست متاكد|ربما|مش متاكد)"),
    "ru": re.compile(r"(?<!\w)(?:не знаю|не уверен\w*|может быть|не помню|возможно)(?!\w)"),
}


def _folded(text: str) -> str:
    return fold(text).replace("’", "'")


def has_negation(quote: str, language: str) -> bool:
    pattern = _NEGATION.get(language, _NEGATION["tr"])
    return bool(pattern.search(_folded(quote)))


def has_uncertainty(quote: str, language: str) -> bool:
    pattern = _UNCERTAINTY.get(language, _UNCERTAINTY["tr"])
    return bool(pattern.search(_folded(quote)))


def polarity_drop_reason(value: Any, quote: str, language: str) -> str | None:
    """Reason code when a yes/no ``value`` is not backed by its quote, else ``None``."""
    if value == "no" and not has_negation(quote, language):
        return "no_without_negation"
    if value == "unknown" and not has_uncertainty(quote, language):
        return "unknown_without_uncertainty"
    return None
