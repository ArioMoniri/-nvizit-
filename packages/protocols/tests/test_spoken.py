import re

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from onvizit_protocols.spoken import int_to_words_tr, to_spoken_tr

DIGIT = re.compile(r"[0-9]")


@pytest.mark.parametrize(
    ("n", "words"),
    [
        (0, "sıfır"),
        (1, "bir"),
        (7, "yedi"),
        (10, "on"),
        (11, "on bir"),
        (20, "yirmi"),
        (82, "seksen iki"),
        (100, "yüz"),
        (101, "yüz bir"),
        (200, "iki yüz"),
        (999, "dokuz yüz doksan dokuz"),
        (1000, "bin"),
        (1001, "bin bir"),
        (2026, "iki bin yirmi altı"),
        (10000, "on bin"),
        (100000, "yüz bin"),
        (1000000, "bir milyon"),
        (2500000, "iki milyon beş yüz bin"),
        (1000000000, "bir milyar"),
    ],
)
def test_int_to_words(n: int, words: str) -> None:
    assert int_to_words_tr(n) == words


def test_int_to_words_rejects_negative() -> None:
    with pytest.raises(ValueError):
        int_to_words_tr(-1)


@pytest.mark.parametrize(
    ("text", "spoken"),
    [
        ("3 gün", "üç gün"),
        ("2,5 mg", "iki virgül beş miligram"),
        ("2,05", "iki virgül sıfır beş"),
        ("%82", "yüzde seksen iki"),
        ("% 5", "yüzde beş"),
        ("40%", "yüzde kırk"),
        ("saat 14:20", "saat on dört yirmi"),
        ("14:05", "on dört sıfır beş"),
        ("12.03.2026", "on iki Mart iki bin yirmi altı"),
        ("1/1/2025", "bir Ocak iki bin yirmi beş"),
        ("5-10 mg", "beş ila on miligram"),
        ("5–10 dk", "beş ila on dakika"),
        ("120/80 mmHg", "yüz yirmi bölü seksen milimetre cıva"),
        ("38,5 °C", "otuz sekiz virgül beş derece santigrat"),
        ("38°C", "otuz sekiz derece santigrat"),
        ("70 kg", "yetmiş kilogram"),
        ("170 cm", "yüz yetmiş santimetre"),
        ("10 ml", "on mililitre"),
        ("20 dk", "yirmi dakika"),
        ("2 saat", "iki saat"),
        ("1.500 mg", "bin beş yüz miligram"),
        ("-5 °C", "eksi beş derece santigrat"),
        ("007", "sıfır sıfır yedi"),
        ("Ağrınız 20 dakikadan uzun mu sürdü?", "Ağrınız yirmi dakikadan uzun mu sürdü?"),
        ("rakam yok", "rakam yok"),
        ("500 mcg", "beş yüz mikrogram"),
        ("2 g", "iki gram"),
        ("99.99.2026", "doksan dokuz nokta doksan dokuz nokta iki bin yirmi altı"),
        ("25:99", "yirmi beş iki nokta doksan dokuz"),
        ("1,5-2 saat", "bir virgül beş ila iki saat"),
    ],
)
def test_examples(text: str, spoken: str) -> None:
    assert to_spoken_tr(text) == spoken


def test_very_long_number_is_read_digit_by_digit() -> None:
    out = to_spoken_tr("1" * 30)
    assert not DIGIT.search(out)
    assert out.split() == ["bir"] * 30


def test_unicode_digits_are_normalised() -> None:
    out = to_spoken_tr("２ mg ve ³")
    assert not DIGIT.search(out)
    assert out.startswith("iki miligram")


@settings(max_examples=500)
@given(st.text())
def test_p12_no_digit_survives_arbitrary_text(text: str) -> None:
    assert not DIGIT.search(to_spoken_tr(text))


number_like = st.one_of(
    st.integers(min_value=-(10**25), max_value=10**25).map(str),
    st.decimals(allow_nan=False, allow_infinity=False, places=3).map(lambda d: str(d).replace(".", ",")),
    st.tuples(st.integers(0, 30), st.integers(0, 12), st.integers(1900, 2100)).map(
        lambda t: f"{t[0]}.{t[1]}.{t[2]}"
    ),
    st.tuples(st.integers(0, 99), st.integers(0, 99)).map(lambda t: f"{t[0]}:{t[1]:02d}"),
    st.integers(0, 1000).map(lambda n: f"%{n}"),
)
units = st.sampled_from(
    ["", " mg", "mg", " ml", " mmHg", " °C", "°C", " kg", " cm", " dk", " saat", " gün", "/dk", "%"]
)


@settings(max_examples=500)
@given(st.lists(st.tuples(number_like, units, st.sampled_from([" ", "-", "/", ", ", ""])), max_size=6))
def test_p12_no_digit_survives_clinical_strings(parts: list[tuple[str, str, str]]) -> None:
    text = "".join(a + b + c for a, b, c in parts)
    assert not DIGIT.search(to_spoken_tr(text))


def test_non_ascii_decimal_digits_are_read() -> None:
    assert to_spoken_tr("٣ gün") == "üç gün"
