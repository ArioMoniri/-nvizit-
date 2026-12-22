"""Sim review r29 (``docs/handoff/sim-review-r29.md``), the protocol side.

- S3: the F13 derivation ("no long-term illness" ⇒ no diabetes) fills a triage input only once every RED and
  YELLOW rule that reads it is settled false on the confirmed answers (noroloji's diabetes rule needs a
  stroke red flag "yes"); never a number (the r28 R1 urology pain score), never while the rule can fire.
- S1: the signed injury verbs in the signed negative deny the injury itself ("burkmadım"); "düşmedim" never.
"""

from __future__ import annotations

from typing import Any

import pytest
from conftest import REPO_PACKS

from onvizit_protocols import PackRegistry
from onvizit_protocols.told_derivations import settled_input, told_derivations, triage_inputs
from onvizit_protocols.understand import fall_only_denied, injury_denied

STROKE_NO = {"sudden_one_side_weakness": "no", "sudden_speech_difficulty": "no"}


@pytest.fixture(scope="module")
def repo() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


def _state(pack: Any, answers: dict[str, Any]) -> dict[str, Any]:
    return {
        "screen": "question",
        "answers": answers,
        "active_items": list(pack.items),
        "pending_confirmations": [],
        "presented": [],
    }


def _implied(pack: Any, answers: dict[str, Any]) -> dict[str, Any]:
    return {i: v for i, v, _ in told_derivations(pack, _state(pack, answers))}


# --------------------------------------------------------------------------- S3


def test_s3_noroloji_diabetes_is_implied_once_the_stroke_red_flags_are_no(repo: PackRegistry) -> None:
    pack = repo.pack("noroloji")
    assert "diabetes" in triage_inputs(pack)
    assert _implied(pack, {"chronic_illness": "no", **STROKE_NO}).get("diabetes") == "no"


@pytest.mark.parametrize(
    "answers",
    [
        {},
        {"sudden_one_side_weakness": "no"},
        {"sudden_speech_difficulty": "no"},
    ],
)
def test_s3_never_while_the_diabetes_rule_can_still_fire(repo: PackRegistry, answers: dict[str, Any]) -> None:
    pack = repo.pack("noroloji")
    assert not settled_input(pack, "diabetes", answers)
    assert "diabetes" not in _implied(pack, {"chronic_illness": "no", **answers})


def test_s3_beyin_cerrahisi_the_same(repo: PackRegistry) -> None:
    pack = repo.pack("beyin_cerrahisi")
    assert "diabetes" not in _implied(pack, {"chronic_illness": "no"})
    answers = {"chronic_illness": "no", "sudden_one_side_weakness": "no"}
    assert _implied(pack, answers).get("diabetes") == "no"


def test_s3_a_number_is_never_copied_into_a_settled_triage_input(repo: PackRegistry) -> None:
    """The r28 R1 guard holds: with no nausea the colic rule cannot fire, yet the pain score stays asked."""
    pack = repo.pack("uroloji")
    answers = {"severity": 7, "pain_present": "yes", "uro_nausea": "no"}
    assert settled_input(pack, "pain_score", answers)
    assert "pain_score" not in _implied(pack, answers)


def test_s3_an_unknown_rule_input_is_never_settled_by_its_own_value(repo: PackRegistry) -> None:
    """A rule that reads the item as "unknown" (``y_red_flag_unknown``) is open until the item is answered."""
    pack = repo.pack("noroloji")
    assert not settled_input(pack, "sudden_one_side_weakness", {"sudden_speech_difficulty": "no"})


# --------------------------------------------------------------------------- S1


@pytest.mark.parametrize("text", ["burkmadım", "dizim burkulmadı", "incinmedi", "çarpmadım", "incitmedim"])
def test_s1_a_signed_injury_verb_negated_denies_the_injury(text: str) -> None:
    assert injury_denied(text) and not fall_only_denied("recent_injury", text)


@pytest.mark.parametrize("text", ["düşmedim", "yok düşmedim ki", "burktum", "bilmiyorum", "evet burktum"])
def test_s1_a_fall_denial_or_an_affirmed_verb_denies_no_injury(text: str) -> None:
    assert not injury_denied(text)
