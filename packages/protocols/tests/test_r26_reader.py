"""Sim review r26 reader findings, with the round's real replies.

- N2: the signed injury verbs of revision 24 (W4: burk-, incin-, sakatlan-, çarp-) answer only the
  recent-injury question, never the fainting question that also starts "Düşmeden …".
"""

from __future__ import annotations

import pytest
from test_r9_reader import term

from onvizit_protocols.medicines import load_lexicons
from onvizit_protocols.understand import understand

LEX = load_lexicons()
INJURY = term("ortopedi", "recent_injury")
FAINTED = term("ortopedi", "fall_fainted")


def read(item, text: str) -> list[object]:
    return [c.value for c in understand(item, text, lexicon=LEX).candidates]


@pytest.mark.parametrize(
    "text",
    [
        "yok düşmedim ki, sadece ayağım burkuldu. kafamı vurmadım",
        "düşmedim, ayağım burkuldu",
        "düşmedim ama maçta sakatlandım",
        "yok düşmedim, kapıya çarptım",
    ],
)
def test_n2_an_injury_verb_never_answers_the_fainting_question(text: str) -> None:
    assert "Düşmeden" in FAINTED.question
    assert "yes" not in read(FAINTED, text), text
    assert read(INJURY, text) == ["yes"], text  # W4 still answers the injury question


def test_n2_a_denied_faint_is_still_a_no() -> None:
    assert read(FAINTED, "hayır bayılmadım, başım dönmedi") == ["no"]


# --------------------------------------------------------------------------- N4


@pytest.mark.parametrize(
    ("text", "kept"),
    [
        ("uykularım kaçtı, çok gerginim", "uykularım kaçtı, çok gerginim"),
        ("uykum kaçtı, çok gerginim", "uykum kaçtı, çok gerginim"),
        ("uykularım kaçtı, çok gerginim, bir aydır böyle", "uykularım kaçtı, çok gerginim, bir aydır böyle"),
    ],
)
def test_n4_the_complaint_keeps_a_clause_that_tells_a_change_in_the_patient(text: str, kept: str) -> None:
    from onvizit_protocols.narrative_fill import complaint_from_narrative

    got = complaint_from_narrative(text)
    assert got is not None and got[0] == kept, got


def test_n4_filler_before_the_complaint_is_still_left_out() -> None:
    from onvizit_protocols.narrative_fill import complaint_from_narrative

    got = complaint_from_narrative("o olmasa gelemezdim valla. 3 gündür başım ağrıyor")
    assert got is not None and got[0] == "3 gündür başım ağrıyor", got
