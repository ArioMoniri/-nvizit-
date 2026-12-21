"""Sim review r28 (main 137e1b8) safety findings, at the protocol level.

- R1: a code derivation never fills an item a RED or YELLOW rule of the pack reads (owner decision 117, "a
  triage input is never covered"): the urology severity "7" is no longer copied into the 0-10 pain score
  that ``y_uncontrolled_colic`` reads. Only a signed decision-table ``implies`` row naming the same source and
  item may fill one. The other packs where a code derivation reached a triage input are pinned below.
- N9 remainder: a bare "düşmedim" denies a fall only (``fall_only_denied``); a sprain or a blow told in the
  story (``injury_verb_told``) is never overturned by it (the API keeps the told yes and asks again).
- R2 (DRAFT, not signed): the child red flags left unknown in ``y_child_red_flag_unknown`` and the reader
  words "su içiyor" / "gözyaşı geliyor" are drafts (docs/review/signoff-r28-ped.md). The shipped signed pack
  and reader stay as they are until the clinical owner signs; the draft compiles and does what the list says.
"""

from __future__ import annotations

import shutil
from pathlib import Path
from typing import Any

import pytest
from conftest import REPO_PACKS

from onvizit_protocols import PackRegistry, item_vocab
from onvizit_protocols.answer_support import ItemTerms
from onvizit_protocols.engine import _predicate_items
from onvizit_protocols.narrative_fill import injury_verb_told
from onvizit_protocols.told_derivations import told_derivations, triage_inputs
from onvizit_protocols.triage import evaluate
from onvizit_protocols.understand import fall_only_denied, understand

DRAFT = REPO_PACKS.parents[1] / "docs" / "review" / "signoff-r28-ped" / "common_cocuk.yaml"
#: The packs whose signed rules read an item a code derivation used to fill (sim review r28, the R1 sweep):
#: {department: {item: source}}.
AFFECTED = {
    "uroloji": {"pain_score": "severity"},
    "pediatri": {"child_fever": "child_fever_max"},
    "kardiyoloji": {"pain_present": "headache_present"},
    "noroloji": {"diabetes": "chronic_illness"},
    "beyin_cerrahisi": {"diabetes": "chronic_illness"},
    "dahiliye": {"abd_vomiting": "dka_vomiting", "dka_vomiting": "abd_vomiting"},
    "endokrinoloji": {"abd_vomiting": "dka_vomiting", "dka_vomiting": "abd_vomiting"},
}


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


# --------------------------------------------------------------------------- R1


def test_r1_the_urology_pain_score_is_never_copied_from_the_severity(repo: PackRegistry) -> None:
    pack = repo.pack("uroloji")
    assert "pain_score" in triage_inputs(pack)
    for severity in (7, 5, 9):
        state = _state(pack, {"severity": severity, "pain_present": "yes"})
        assert told_derivations(pack, state) == [], severity


def test_r1_a_pack_whose_rules_do_not_read_the_pain_score_keeps_the_derivation(repo: PackRegistry) -> None:
    pack = repo.pack("dahiliye")
    assert "pain_score" not in triage_inputs(pack)
    state = _state(pack, {"severity": 7, "pain_present": "yes"})
    assert ("pain_score", 7, "severity") in told_derivations(pack, state)


def test_r1_a_signed_implication_naming_the_pair_may_fill_a_triage_input(repo: PackRegistry) -> None:
    pack = repo.pack("uroloji")
    state = _state(pack, {"severity": 7, "pain_present": "yes"})
    got = told_derivations(pack, state, signed={("severity", "pain_score")})
    assert got == [("pain_score", 7, "severity")]


@pytest.mark.parametrize(
    ("dept", "answers", "item"),
    [
        ("uroloji", {"severity": 7, "pain_present": "yes"}, "pain_score"),
        ("pediatri", {"child_fever_max": 39.0}, "child_fever"),
        ("kardiyoloji", {"headache_present": "yes"}, "pain_present"),
        ("noroloji", {"chronic_illness": "no"}, "diabetes"),
        ("beyin_cerrahisi", {"chronic_illness": "no"}, "diabetes"),
        ("dahiliye", {"dka_vomiting": "no"}, "abd_vomiting"),
        ("dahiliye", {"abd_vomiting": "yes"}, "dka_vomiting"),
        ("endokrinoloji", {"dka_vomiting": "no"}, "abd_vomiting"),
    ],
)
def test_r1_no_pack_fills_a_triage_input_by_a_code_derivation(
    repo: PackRegistry, dept: str, answers: dict[str, Any], item: str
) -> None:
    pack = repo.pack(dept)
    assert item in triage_inputs(pack)
    assert item not in {i for i, _, _ in told_derivations(pack, _state(pack, answers))}


def test_r1_the_affected_list_is_the_whole_sweep(repo: PackRegistry) -> None:
    """Every derivation target a RED or YELLOW rule reads, per department, is in ``AFFECTED``: a new rule over
    a derived item shows up here (and stays asked)."""
    targets = {
        "pain_location", "pain_sites", "pain_score", "child_fever", "pain_present", "abdominal_pain",
        "diabetes", "hypertension", "chronic_conditions", "chronic_illness", "chronic_illness_list",
        "digestive_symptoms", "abd_vomiting", "dka_vomiting", "headache_present", "chest_pain_present",
        "high_cholesterol",
    }  # fmt: skip
    for info in repo.departments():
        pack = repo.pack(info.code)
        reads = {i for r in [*pack.red_rules, *pack.yellow_rules] for i in _predicate_items(r.when)}
        hit = {t for t in targets & reads if t in pack.items}
        # abd_vomiting is read in every pack that includes the abdominal set; only dahiliye and endokrinoloji
        # have the second vomiting item that derived it. uroloji's pain_sites comes only from the orthopaedic
        # pain_location, which urology does not have.
        hit -= {"abd_vomiting"} if "dka_vomiting" not in pack.items else set()
        hit -= {"pain_sites"} if "pain_location" not in pack.items else set()
        assert hit == set(AFFECTED.get(info.code, {})), (info.code, hit)


# --------------------------------------------------------------------------- N9 remainder


@pytest.mark.parametrize(
    "story",
    [
        "halı sahada dizim burkuldu, şişti",
        "ayağımı burktum",
        "maçta sakatlandım",
        "kapıya çarptım",
        "kaza geçirdim",
    ],
)
def test_n9_a_sprain_or_blow_told_in_the_story_is_an_injury_no_fall_denies(story: str) -> None:
    assert injury_verb_told(story), story


@pytest.mark.parametrize(
    "story",
    ["dün düştüm", "merdivenden kaydım", "kalbim çarptı", "oğlumun dizi burkuldu", "dizim burkulmadı"],
)
def test_n9_a_fall_another_s_injury_or_a_denied_verb_is_not(story: str) -> None:
    assert not injury_verb_told(story), story


def test_n9_a_child_s_sprain_in_a_parent_s_story_reads_the_third_person() -> None:
    assert injury_verb_told("kızımın ayağı burkuldu dün", pediatric=True)
    assert not injury_verb_told("kızımın ayağı burkuldu dün")


@pytest.mark.parametrize(("text", "want"), [("düşmedim", True), ("yok düşmedim ki", True), ("hayır", False)])
def test_n9_a_bare_fall_denial_is_recognised(text: str, want: bool) -> None:
    assert fall_only_denied("recent_injury", text) is want
    assert not fall_only_denied("fall_fainted", text)


def test_n9_a_fall_denial_beside_the_injury_verb_is_still_a_checked_yes() -> None:
    assert not fall_only_denied("recent_injury", "düşmedim ama dizim burkuldu")


# --------------------------------------------------------------------------- R2 draft


def _dehydration(repo: PackRegistry) -> ItemTerms:
    item = repo.pack("pediatri").items["child_dehydration"]
    return ItemTerms(item_id=item.id, kind="yes_no", red_flag=True, question=item.text_tr)


def _read(terms: ItemTerms, text: str) -> list[object]:
    return [c.value for c in understand(terms, text).candidates]


def test_r2_the_shipped_pack_and_reader_are_unchanged_until_signed(repo: PackRegistry) -> None:
    assert item_vocab.R28_WORDS_SIGNED is False
    pack = repo.pack("pediatri")
    for item in ("child_dehydration", "child_lethargy", "child_breathing_difficulty", "child_seizure"):
        assert evaluate(pack, {item: "unknown"}).level == "GREEN", item
    assert _read(_dehydration(repo), "çişi normal, su içiyor") == []


def test_r2_the_draft_pack_compiles_and_raises_the_yellow_for_each_unknown(tmp_path: Path) -> None:
    packs = tmp_path / "packs"
    shutil.copytree(REPO_PACKS, packs)
    shutil.copy(DRAFT, packs / "common_cocuk.yaml")
    pack = PackRegistry.load(packs).pack("pediatri")
    for item in ("child_dehydration", "child_lethargy", "child_breathing_difficulty", "child_seizure"):
        result = evaluate(pack, {item: "unknown", "severity": 5})
        assert result.level == "YELLOW" and "y_child_red_flag_unknown" in result.rules_fired, item
    assert evaluate(pack, {"child_dehydration": "no", "severity": 5}).level == "GREEN"


def test_r2_the_draft_reader_words_once_signed(repo: PackRegistry, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(item_vocab, "R28_WORDS_SIGNED", True)
    terms = _dehydration(repo)
    assert _read(terms, "çişi normal, su içiyor") == ["no"]  # L1, checked
    assert _read(terms, "çişi normal, ağlayınca gözyaşı geliyor") == ["no"]  # L2, checked
    assert _read(terms, "çişi normal, su içmiyor") == []  # negated: no reading
    assert _read(terms, "su içiyor") == []  # the urine part unsaid
    assert _read(terms, "çişi az ama su içiyor") == ["yes"]
    assert all(c.confidence == "needs_check" for c in understand(terms, "çişi normal, su içiyor").candidates)
