"""Spoken-form normalisers for the non-Turkish patient languages (P12: no digit reaches TTS)."""

from __future__ import annotations

import re

import pytest
from hypothesis import given
from hypothesis import strategies as st

from onvizit_protocols import to_spoken, to_spoken_tr
from onvizit_protocols.spoken_i18n import int_to_words


@pytest.mark.parametrize(
    ("language", "n", "words"),
    [
        ("en", 0, "zero"),
        ("en", 7, "seven"),
        ("en", 15, "fifteen"),
        ("en", 20, "twenty"),
        ("en", 38, "thirty-eight"),
        ("en", 120, "one hundred twenty"),
        ("en", 2026, "two thousand twenty-six"),
        ("ru", 0, "ноль"),
        ("ru", 1, "один"),
        ("ru", 12, "двенадцать"),
        ("ru", 20, "двадцать"),
        ("ru", 45, "сорок пять"),
        ("ru", 200, "двести"),
        ("ru", 1000, "одна тысяча"),
        ("ru", 2000, "две тысячи"),
        ("ru", 5000, "пять тысяч"),
        ("ru", 21000, "двадцать одна тысяча"),
        ("ar", 0, "صفر"),
        ("ar", 3, "ثلاثة"),
        ("ar", 11, "أحد عشر"),
        ("ar", 12, "اثنا عشر"),
        ("ar", 20, "عشرون"),
        ("ar", 21, "واحد وعشرون"),
        ("ar", 100, "مئة"),
        ("ar", 200, "مئتان"),
        ("ar", 120, "مئة وعشرون"),
        ("ar", 2000, "ألفان"),
        ("ar", 3000, "ثلاثة آلاف"),
    ],
)
def test_int_to_words(language: str, n: int, words: str) -> None:
    assert int_to_words(n, language) == words


@pytest.mark.parametrize(
    ("language", "text", "spoken"),
    [
        ("en", "Did it last longer than 20 minutes?", "Did it last longer than twenty minutes?"),
        ("en", "Highest fever: 38.5 degrees.", "Highest fever: thirty-eight point five degrees."),
        ("ru", "Возраст: 45 лет.", "Возраст: сорок пять лет."),
        ("ru", "Температура: 38,5 градуса.", "Температура: тридцать восемь запятая пять градуса."),
        ("ar", "العمر: 45 سنة.", "العمر: خمسة وأربعون سنة."),
        ("ar", "الشدة: 7 / 10.", "الشدة: سبعة من عشرة."),
    ],
)
def test_to_spoken_expands_numbers(language: str, text: str, spoken: str) -> None:
    assert to_spoken(text, language) == spoken


def test_turkish_uses_the_turkish_expander() -> None:
    assert to_spoken("20 dakika", "tr") == to_spoken_tr("20 dakika")


def test_unknown_language_is_refused() -> None:
    with pytest.raises(ValueError):
        to_spoken("1", "de")


@given(
    language=st.sampled_from(["en", "ru", "ar"]),
    n=st.integers(min_value=0, max_value=999_999_999),
    frac=st.none() | st.integers(min_value=0, max_value=99),
)
def test_p12_no_digit_survives(language: str, n: int, frac: int | None) -> None:
    sep = "," if language == "ru" else "."
    number = f"{n}{sep}{frac}" if frac is not None else str(n)
    assert not re.search(r"[0-9٠-٩]", to_spoken(f"x {number} y -{number} {number}%", language))
