"""Sim review r27 reader findings, with the round's real replies.

- N9: the signed injury verbs of revision 24 (decision 114, W4: burkuldu, incindi, sakatlandım,
  çarptım) said in the story with the patient's own body part tell ``recent_injury`` (a told fact for
  the patient's check); a bare "düşmedim" to "… bir düşme, çarpma ya da kazadan sonra mı …?" denies a
  fall only, never the blow or the accident: a checked "no", never a confident one.
"""

from __future__ import annotations

from typing import Any

import pytest
from test_r9_reader import term
from test_r14_facts import _specs

from onvizit_protocols.medicines import load_lexicons
from onvizit_protocols.narrative_fill import cue_facts_from_narrative
from onvizit_protocols.understand import understand

LEX = load_lexicons()
INJURY = term("ortopedi", "recent_injury")


def read(item: Any, text: str) -> list[tuple[object, str]]:
    return [(c.value, c.confidence) for c in understand(item, text, lexicon=LEX).candidates]


def told(dept: str, text: str, pediatric: bool = False) -> dict[str, Any]:
    return {item: value for item, value, *_ in cue_facts_from_narrative(text, _specs(dept), pediatric, "")}


# --------------------------------------------------------------------------- N9


@pytest.mark.parametrize(
    "text",
    [
        "halı sahada dizim burkuldu, şişti",
        "dizim burkuldu",
        "ayağım burkuldu",
        "maçta sakatlandım",
        "dizim incindi",
        "dün merdivende sol bileğim burkuldu",
    ],
)
def test_n9_an_injury_verb_with_the_patients_own_body_part_tells_the_injury(text: str) -> None:
    assert told("ortopedi", text).get("recent_injury") == "yes", text


@pytest.mark.parametrize(
    "text",
    [
        "kalbim çarptı",  # palpitations
        "çarpıntım oluyor",
        "dizim burkulmadı, sadece ağrıyor",  # denied
        "oğlumun dizi burkuldu",  # someone else's
        "dizim burkuldu mu bilmiyorum",  # a question / not known
    ],
)
def test_n9_no_injury_from_a_denied_other_or_unrelated_verb(text: str) -> None:
    assert "recent_injury" not in told("ortopedi", text), text


@pytest.mark.parametrize("text", ["düşmedim", "yok düşmedim", "hayır düşmedim", "düşmedim ki"])
def test_n9_a_bare_fall_denial_is_no_confident_no_to_the_injury_question(text: str) -> None:
    assert "çarpma" in INJURY.question and "kaza" in INJURY.question
    assert read(INJURY, text) == [("no", "needs_check")], text


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("hayır", [("no", "confident")]),
        ("yok", [("no", "confident")]),
        ("düşmedim ama dizim burkuldu", [("yes", "needs_check")]),
    ],
)
def test_n9_a_plain_no_and_a_told_injury_read_as_before(text: str, want: list[tuple[object, str]]) -> None:
    assert read(INJURY, text) == want
