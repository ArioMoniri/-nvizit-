"""An identity number in a text, however the patient said it. Every number here is synthetic."""

from __future__ import annotations

import pytest

from onvizit_protocols import identity_number

MASK = "[KİMLİK]"


@pytest.mark.parametrize(
    ("text", "masked"),
    [
        ("kimlik numaram 10000000146 başım ağrıyor", f"kimlik numaram {MASK} başım ağrıyor"),
        ("no:10000000146.", f"no:{MASK}."),
        ("10000000147", MASK),  # eleven digits in a row: no checksum is asked for
        # said in groups, the last two digits are the number's own check digits
        ("numaram 100 000 001 46 başım ağrıyor", f"numaram {MASK} başım ağrıyor"),
        ("100.000.001.46", MASK),
        ("100-000-001-46 ve 100 000 00146", f"{MASK} ve {MASK}"),
        ("100 000 001 46 3 gündür ağrım var", f"{MASK} 3 gündür ağrım var"),
        # said digit by digit
        ("kimlik 1 0 0 0 0 0 0 0 1 4 6", f"kimlik {MASK}"),
        ("9 8 7 6 5 4 3 2 1 0 9 diye", f"{MASK} diye"),
        # after the word for it, groups that are no valid number are masked as well (a misheard digit)
        ("TC 100 000 001 47 başım ağrıyor", f"TC {MASK} başım ağrıyor"),
        ("T.C. kimlik no: 100 000 001 47", f"T.C. kimlik no: {MASK}"),
        ("Kimlik numaram 123 456 789 01", f"Kimlik numaram {MASK}"),
    ],
)
def test_an_identity_number_is_found_however_it_was_said(text: str, masked: str) -> None:
    assert identity_number.found(text)
    assert identity_number.mask(text, MASK) == masked


@pytest.mark.parametrize(
    "text",
    [
        "tansiyonum 120 80 130 85 5 gündür yüksek",  # eleven digits of measurements, no valid number
        "şekerim 110 120 130 140 oldu",
        "D vitamini 300000 ünite, heparin 100000 ünite",
        "05.03.2021 tarihinden beri 3 gündür",
        "16.12.2026, 6/10 ağrı, ateş 38,5",
        "1,5 2,5 3,5 4,5 5,5 6 birim",
        "0532 000 00 00",  # a phone number: another rule's
        "01000000146",
        "100000001467",  # twelve digits in a row
        f"numaram {MASK} tansiyon 120 80 130 85 5 gün",  # the mask is not the word for a number
        "",
    ],
)
def test_measurements_dates_and_other_numbers_are_no_identity_number(text: str) -> None:
    assert not identity_number.found(text)
    assert identity_number.mask(text, MASK) == text


def test_spans_are_the_digits_and_nothing_around_them() -> None:
    text = "no 100 000 001 46, tamam"
    assert [text[a:b] for a, b in identity_number.spans(text)] == ["100 000 001 46"]
