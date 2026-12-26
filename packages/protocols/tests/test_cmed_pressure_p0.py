"""C-MED reader P0 (#271 8016861716 §3 and 8017017400): pressure and "not now but it happens".

``chest_pain_present`` asks «Göğsünüzde ağrı, baskı ya da sıkışma oluyor mu? Şu anda olmasa bile.» and opens
the chest-pain red flags. kardiyoloji's ``pain_present`` is the "pain now" input of the signed
``r_cp_breathless``. A denial followed by a symptom the question names, a "not now" beside a time or place
it happens, or a no taken back with «evet» must read yes (checked) or give no reading. Never a no.
"""

from __future__ import annotations

import pytest
from site_r17_lanes import lanes
from test_r9_reader import term

CASES = [
    ("chest_pain_present", "yok, sadece baskı hissi"),
    ("chest_pain_present", "hayır, baskı gibi bir şey var"),
    ("chest_pain_present", "şu an yok, merdivende oluyor"),
    ("chest_pain_present", "şu an yok, yürüyünce oluyor"),
    ("chest_pain_present", "ağrı değil, baskı"),
    ("chest_pain_present", "göğsümde sıkışma var ama ağrı yok"),
    ("chest_pain_present", "ağrı yok ama baskı var"),
    ("chest_pain_present", "şimdi yok ama dün vardı"),
    ("chest_pain_present", "eskiden vardı şimdi yok"),
    ("chest_pain_present", "yok, hayır, aslında evet"),
    ("pain_present", "ağrı değil, baskı"),
    ("pain_present", "göğsümde sıkışma var ama ağrı yok"),
    ("pain_present", "yok, sadece baskı hissi"),
    ("pain_present", "hayır, baskı gibi bir şey var"),
]


@pytest.mark.parametrize(("item_id", "text"), CASES)
def test_pressure_or_any_time_is_never_a_no(item_id: str, text: str) -> None:
    outcome, found = lanes(term("kardiyoloji", item_id), text)
    assert not any(v == "no" for v, _ in found), (outcome, found)
    assert all(conf != "confident" for v, conf in found if v == "yes"), (outcome, found)


@pytest.mark.parametrize(
    "text",
    ["hayır, baskı da sıkışma da yok", "yok, hiç olmadı", "hayır yok", "şu an yok, hiç olmadı da"],
)
def test_a_plain_denial_of_chest_pain_stays_a_no(text: str) -> None:
    outcome, found = lanes(term("kardiyoloji", "chest_pain_present"), text)
    assert "yes" not in {v for v, _ in found}, (outcome, found)


def test_not_now_on_the_pain_now_question_is_not_turned_into_a_yes() -> None:
    # pain_present asks about now («Şu an, bu anda …»): the any-time rule never applies there.
    outcome, found = lanes(term("kardiyoloji", "pain_present"), "şu an yok, merdivende oluyor")
    assert "yes" not in {v for v, _ in found}, (outcome, found)
