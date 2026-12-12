"""Sim review round 8, F17: a number said as a range or a bound ("20 günden fazla, neredeyse her gün")
is never read as exactly that number without a check."""

from __future__ import annotations

import pytest

from onvizit_protocols.answer_support import ItemTerms
from onvizit_protocols.understand import bounded_number, understand

DAYS = ItemTerms(
    item_id="analgesic_days_month",
    kind="number",
    labels=("Ayda ağrı kesici alınan gün",),
    unit="gun",
    min=0,
    max=31,
)


@pytest.mark.parametrize(
    "text",
    [
        "20 günden fazla, neredeyse her gün",
        "20den fazla",
        "en az 20",
        "en fazla 20",
        "20 günün üzerinde",
        "20 günü aşkın",
        "20den az",
        "more than 20",
    ],
)
def test_a_bound_is_checked_and_keeps_the_words(text: str) -> None:
    assert bounded_number(text)
    found = understand(DAYS, text).candidates
    assert found and all(c.confidence == "needs_check" for c in found)
    assert all(c.quote == text.strip() for c in found)


@pytest.mark.parametrize(
    "text", ["20 gün", "ayda 20 gün", "20", "her gün", "on beş dakika kadar", "yaklaşık 20", "10 üzerinden 7"]
)
def test_a_plain_number_is_not_a_bound(text: str) -> None:
    assert not bounded_number(text)
