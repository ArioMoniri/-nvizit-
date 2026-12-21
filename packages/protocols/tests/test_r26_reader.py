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
