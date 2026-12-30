"""Sim review r28 (main 137e1b8) safety findings, at the protocol level.

- R1: a code derivation never fills an item a RED or YELLOW rule of the pack reads (owner decision 117, "a
  triage input is never covered"): the urology severity "7" is no longer copied into the 0-10 pain score
  that ``y_uncontrolled_colic`` reads. Only a signed decision-table ``implies`` row naming the same source and
  item may fill one. The other packs where a code derivation reached a triage input are pinned below.
- N9 remainder: a bare "düşmedim" denies a fall only (``fall_only_denied``); a sprain or a blow told in the
  story (``injury_verb_told``) is never overturned by it (the API keeps the told yes and asks again).
- R2, signed as revision 28 (decision 128, docs/review/signoff-r28-ped.md): P1 a child's dehydration,
  lethargy, breathing or seizure red flag left unknown is YELLOW ``y_child_red_flag_unknown``
  (``common_cocuk`` 0.1.6); L2 "gözyaşı geliyor" denies the tears part of ``child_dehydration``; V1 "incit" is
  a recent-injury verb. L1 ("su içiyor") was not signed and is not read.
"""

from __future__ import annotations

from typing import Any

import pytest
import yaml
from conftest import REPO_PACKS

from onvizit_protocols import PackRegistry, item_vocab
from onvizit_protocols.answer_support import ItemTerms
from onvizit_protocols.engine import _predicate_items
from onvizit_protocols.narrative_fill import injury_verb_told
from onvizit_protocols.told_derivations import told_derivations, triage_inputs
from onvizit_protocols.triage import evaluate
from onvizit_protocols.understand import fall_only_denied, understand

#: The packs whose signed rules read an item a code derivation used to fill (sim review r28, the R1 sweep):
#: {department: {item: source}}.
AFFECTED = {
    "uroloji": {"pain_score": "severity"},
    "pediatri": {"child_fever": "child_fever_max"},
    # Decision 218: the exertional chest pain rules read the chest pain gate; no code derivation fills it
    # (a pain item, never a derivation's source or target here), so it stays asked.
    "kardiyoloji": {"pain_present": "headache_present", "chest_pain_present": "(none)"},
    "noroloji": {"diabetes": "chronic_illness"},
    "beyin_cerrahisi": {"diabetes": "chronic_illness"},
    "dahiliye": {"abd_vomiting": "dka_vomiting", "dka_vomiting": "abd_vomiting"},
    "endokrinoloji": {"abd_vomiting": "dka_vomiting", "dka_vomiting": "abd_vomiting"},
    # Pack revision 33 (on-site round 4, decision 160): `r_fall_hip_cannot_bear` reads both sites. Only the
    # signed decision-table rows (pain_sites -> pain_location) may still fill them (``signed``).
    "ortopedi": {"pain_location": "pain_sites", "pain_sites": "pain_location"},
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
        ("kardiyoloji", {"pain_present": "yes", "pain_sites": ["gogus"]}, "chest_pain_present"),
        ("noroloji", {"chronic_illness": "no"}, "diabetes"),
        ("beyin_cerrahisi", {"chronic_illness": "no"}, "diabetes"),
        ("dahiliye", {"dka_vomiting": "no"}, "abd_vomiting"),
        ("dahiliye", {"abd_vomiting": "yes"}, "dka_vomiting"),
        ("endokrinoloji", {"dka_vomiting": "no"}, "abd_vomiting"),
        ("ortopedi", {"pain_sites": ["bel"]}, "pain_location"),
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


# --------------------------------------------------------------------------- R2, revision 28

UNKNOWN_FLAGS = ("child_dehydration", "child_lethargy", "child_breathing_difficulty", "child_seizure")


def _dehydration(repo: PackRegistry) -> ItemTerms:
    item = repo.pack("pediatri").items["child_dehydration"]
    return ItemTerms(item_id=item.id, kind="yes_no", red_flag=True, question=item.text_tr)


def _dry_mouth(repo: PackRegistry) -> ItemTerms:
    """Pack revision 31 (decision 134, L1 option b): the second half of the split question."""
    item = repo.pack("pediatri").items["child_dry_mouth"]
    return ItemTerms(item_id=item.id, kind="yes_no", red_flag=True, question=item.text_tr)


def _read(terms: ItemTerms, text: str) -> list[object]:
    return [c.value for c in understand(terms, text).candidates]


def test_p1_the_shipped_pack_raises_the_yellow_for_each_unknown_child_red_flag(repo: PackRegistry) -> None:
    raw = yaml.safe_load((REPO_PACKS / "common_cocuk.yaml").read_text(encoding="utf-8"))
    assert raw["version"] in (
        "0.1.6",
        "0.1.7",
        "0.1.8",
        "0.1.9",
    )  # 0.1.7: pack revision 29 S2, the staff line; test_signoff_r29; 0.1.8: revisions 31 and 33
    # (test_signoff_r31, test_signoff_r33); 0.1.9: the draft revision 38 that reconciles them, see
    # test_signoff_r38
    pack = repo.pack("pediatri")
    for item in UNKNOWN_FLAGS:
        result = evaluate(pack, {item: "unknown", "severity": 5})
        assert result.level == "YELLOW" and "y_child_red_flag_unknown" in result.rules_fired, item
    for item in ("child_stiff_neck", "child_non_fading_rash"):  # as before
        assert "y_child_red_flag_unknown" in evaluate(pack, {item: "unknown", "severity": 5}).rules_fired
    assert evaluate(pack, {"child_dehydration": "no", "severity": 5}).level == "GREEN"


def test_l2_tears_that_come_deny_the_tears_part(repo: PackRegistry) -> None:
    # Pack revision 31 (decision 134, L1 option b): the question is split; the tears are `child_dry_mouth`'s
    # part, the urine `child_dehydration`'s whole question.
    terms = _dehydration(repo)
    assert _read(terms, "çişi normal, ağlayınca gözyaşı geliyor") == ["no"]
    assert all(
        c.confidence == "needs_check"
        for c in understand(terms, "çişi normal, ağlayınca gözyaşı geliyor").candidates
    )
    mouth = _dry_mouth(repo)
    assert _read(mouth, "ağlayınca gözyaşı geliyor") == []  # the mouth part unsaid: no reading
    assert _read(mouth, "ağzı kuru, gözyaşı gelmiyor") in ([], ["yes"])  # never a no
    assert "no" not in _read(mouth, "gözyaşı gelmiyor")
    assert _read(mouth, "ağzı da ıslak, ağlayınca gözyaşı geliyor") == ["no"]  # both parts denied
    assert _read(terms, "çişi normal, ağzı da ıslak") == ["no"]  # W5 as before


def test_l1_water_drunk_denies_nothing_and_the_urine_said_normal_denies_the_urine(repo: PackRegistry) -> None:
    # Pack revision 31 (decision 134, L1 option b): the urine question stands alone, so "çişi normal" answers
    # it (a checked "no"); drinking water still denies nothing.
    assert not hasattr(item_vocab, "R28_WORDS_SIGNED")
    assert all(not ({"su", "suyu", "sivi"} & subject) for _, subject, _ in item_vocab.R28_PART_OPPOSITES)
    terms = _dehydration(repo)
    assert _read(terms, "su içiyor") == []
    assert _read(terms, "çişi normal, su içiyor") == ["no"]
    assert _read(_dry_mouth(repo), "su içiyor") == []


@pytest.mark.parametrize("story", ["ayağımı incittim", "dün dizimi incittim, şişti"])
def test_v1_incit_in_the_story_is_a_told_injury(story: str) -> None:
    assert "incit" in item_vocab.R25_INJURY_VERBS
    assert injury_verb_told(story), story


def test_v1_incit_in_a_reply_to_the_injury_question_is_a_checked_yes() -> None:
    from test_r27_reader import INJURY, read

    assert read(INJURY, "ayağımı incittim") == [("yes", "needs_check")]
    assert read(INJURY, "incitmedim") != [("yes", "needs_check")]
