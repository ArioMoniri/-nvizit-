"""Turkish number words and digits, both ways (onvizit_protocols.numbers_tr). The first cases are the
three misses of the on-site speech round trip (on-prem TTS → on-prem STT, 12 clinical sentences): each
was a number spelled in the line and written in digits by the endpoint."""

from __future__ import annotations

import pytest

from onvizit_protocols.numbers_tr import canonical_numbers, digits_to_words, number_tokens, words_to_digits

# (what the line said, what the endpoint wrote)
ROUND_TRIP_MISSES = [
    ("Ağrınızı sıfır ile on arasında puanlar mısınız?", "Ağrınızı 0 ile 10 arasında puanlar mısınız?"),
    ("Ağrım yedi.", "Ağrım 7."),
    ("Ateşim otuz dokuz derece.", "Ateşim 39 derece."),
]


@pytest.mark.parametrize(("said", "heard"), ROUND_TRIP_MISSES)
def test_the_round_trip_misses_meet_in_both_directions(said, heard):
    assert words_to_digits(said) == heard
    assert digits_to_words(heard) == said
    assert canonical_numbers(said) == canonical_numbers(heard)


@pytest.mark.parametrize(
    ("words", "digits"),
    [
        ("on iki", "12"),
        ("yüz on", "110"),
        ("iki yüz otuz dokuz", "239"),
        ("bin dokuz yüz seksen", "1980"),
        ("iki bin yirmi altı", "2026"),
        ("bir milyon iki yüz bin", "1200000"),
        ("otuz yedi buçuk derece", "37,5 derece"),
        ("otuz yedi virgül beş", "37,5"),
        ("Yedi, sekiz gün oldu", "7, 8 gün oldu"),
        ("Yüz yirmi", "120"),
    ],
)
def test_spelled_numbers_become_digits(words, digits):
    assert words_to_digits(words) == digits


def test_what_is_not_surely_a_number_stays_a_word():
    # The article, a suffixed word, and words that only look like numbers.
    assert words_to_digits("bir haftadır başım ağrıyor") == "bir haftadır başım ağrıyor"
    assert words_to_digits("onda biri") == "onda biri"
    assert words_to_digits("Onlar geldi") == "Onlar geldi"
    # A unit after a unit is the next number: "bir yetmiş beş" (a height) is 1 and 75.
    assert number_tokens("bir yetmiş beş") == ["bir", 75]
    assert number_tokens("1 75") == [1, 75]
    assert canonical_numbers("bir yetmiş beş") == canonical_numbers("1 75")


def test_digits_become_words_but_not_inside_words():
    assert digits_to_words("37,5 derece") == "otuz yedi virgül beş derece"
    assert digits_to_words("1 hafta") == "bir hafta"
    assert digits_to_words("3'ten fazla, B12 ve 05") == "3'ten fazla, B12 ve sıfır beş"


def test_the_article_and_a_lone_one_meet():
    assert canonical_numbers("Bir hafta önce") == canonical_numbers("1 hafta önce") == "bir hafta önce"
