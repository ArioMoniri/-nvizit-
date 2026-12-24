"""Kit 3f.2e (owner test): one onset question; its single answer carries the count and unit."""

from __future__ import annotations

import pytest

from onvizit_protocols.understand import _related_onset, parse_duration


@pytest.mark.parametrize(
    ("said", "unit", "amount"),
    [
        ("iki gündür", "gun", 2),
        ("üç gün önce başladı", "gun", 3),
        ("2 gündr", "gun", 2),
        ("geçen hafta", "hafta", 1),
        ("dün akşam", "gun", 1),
        ("3 days ago", "gun", 3),
        ("two weeks", "hafta", 2),
        ("3 дня назад", "gun", 3),
        ("منذ ثلاثة أيام", "gun", 3),
    ],
)
def test_one_onset_answer_gives_count_and_unit(said: str, unit: str, amount: int) -> None:
    d = parse_duration(said)
    assert d is not None, said
    assert dict(_related_onset(d)) == {"onset_unit": unit, "onset_amount": amount}


def test_years_without_a_number_keep_the_unit_only() -> None:
    d = parse_duration("yıllardır")
    assert d is not None and dict(_related_onset(d)) == {"onset_unit": "yil"}


@pytest.mark.parametrize("said", ["3 saat önce", "bu sabah"])
def test_hours_are_today_with_no_count_unit(said: str) -> None:
    d = parse_duration(said)
    assert d is not None and d.unit == "hour" and _related_onset(d) == ()


def test_a_fraction_keeps_the_unit_and_never_an_invented_count() -> None:
    """C-MED: when unsure keep the unit and the patient's words (the form notes «1,5 ay» as said)."""
    d = parse_duration("1,5 ay")
    assert d is not None and dict(_related_onset(d)) == {"onset_unit": "ay"}
