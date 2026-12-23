"""Pack revision 9 (2026-12-12): the owner-approved defaults of
docs/review/clinical-signoff-r4-defaults-2026-12-12.md. Every new RED and YELLOW rule fires on its
answer, not on the opposite answer, and an unknown red-flag answer raises the unknown YELLOW (P6)."""

from __future__ import annotations

import re
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from conftest import REPO_PACKS

from onvizit_protocols import PackRegistry
from onvizit_protocols.answer_support import item_terms
from onvizit_protocols.decision_model import dedupe_actions, deny_cues, load_tables, table_terms
from onvizit_protocols.engine import STORY_CONFLICT_CODE, _conflict
from onvizit_protocols.narrative_fill import cue_facts_from_narrative
from onvizit_protocols.triage import evaluate
from onvizit_protocols.understand import understand

DECISION = REPO_PACKS.parent / "decision"


@pytest.fixture(scope="module")
def repo() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


@pytest.fixture(scope="module")
def tables() -> dict[str, Any]:
    return load_tables(DECISION)


def fired(repo: PackRegistry, dept: str, answers: dict[str, Any]) -> tuple[str, set[str]]:
    got = evaluate(repo.pack(dept), answers)
    return got.level, set(got.rules_fired)


# --------------------------------------------------------------------------- new RED flags (P6)

RED = [
    ("kardiyoloji", "cp_cold_sweat", "r_cp_cold_sweat", "y_red_flag_unknown"),
    # cp_breathless: scoped in pack revision 10 (round-8 F1), see test_signoff_r10.py.
    ("kardiyoloji", "cp_crescendo", "r_cp_crescendo", "y_red_flag_unknown"),
    ("ortopedi", "saddle_anaesthesia", "r_saddle_anaesthesia", "y_red_flag_unknown"),
    ("ortopedi", "weakness_progressive", "r_weakness_progressive", "y_red_flag_unknown"),
    ("dahiliye", "rapid_breathing", "r_rapid_breathing", "y_red_flag_unknown"),
    ("dahiliye", "drowsy_confused", "r_drowsy_confused", "y_red_flag_unknown"),
    ("endokrinoloji", "rapid_breathing", "r_rapid_breathing", "y_red_flag_unknown"),
    ("endokrinoloji", "drowsy_confused", "r_drowsy_confused", "y_red_flag_unknown"),
    ("pediatri", "child_stiff_neck", "r_child_stiff_neck", "y_child_red_flag_unknown"),
    ("pediatri", "child_non_fading_rash", "r_child_non_fading_rash", "y_child_red_flag_unknown"),
]


@pytest.mark.parametrize(("dept", "item_id", "rule", "unknown"), RED)
def test_new_red_flag_fires_red_on_yes(
    repo: PackRegistry, dept: str, item_id: str, rule: str, unknown: str
) -> None:
    item = repo.pack(dept).items[item_id]
    assert item.red_flag and item.tier in {"T0", "T1"} and item.kind == "yes_no"
    level, rules = fired(repo, dept, {item_id: "yes"})
    assert level == "RED" and rule in rules


@pytest.mark.parametrize(("dept", "item_id", "rule", "unknown"), RED)
def test_new_red_flag_is_green_on_no(
    repo: PackRegistry, dept: str, item_id: str, rule: str, unknown: str
) -> None:
    level, rules = fired(repo, dept, {item_id: "no"})
    assert level == "GREEN" and not rules


@pytest.mark.parametrize(("dept", "item_id", "rule", "unknown"), RED)
def test_new_red_flag_unknown_is_yellow(
    repo: PackRegistry, dept: str, item_id: str, rule: str, unknown: str
) -> None:
    level, rules = fired(repo, dept, {item_id: "unknown"})
    assert level == "YELLOW" and unknown in rules


def test_a1_the_combined_item_is_gone(repo: PackRegistry) -> None:
    pack = repo.pack("kardiyoloji")
    assert "cp_sweat_breath" not in pack.items
    assert pack.items["cp_cold_sweat"].module == pack.items["cp_breathless"].module == "chest_pain"


# --------------------------------------------------------------------------- new YELLOW rules

YELLOW = [
    ("dahiliye", {"dka_vomiting": "yes"}, {"dka_vomiting": "no"}, "y_dka_vomiting"),
    ("endokrinoloji", {"dka_vomiting": "yes"}, {"dka_vomiting": "no"}, "y_dka_vomiting"),
    (
        "dahiliye",
        {"polyuria": "yes", "weight_loss": "yes"},
        {"polyuria": "yes", "weight_loss": "no", "polydipsia": "no"},
        "y_hyperglycaemia_pattern",
    ),
    (
        "endokrinoloji",
        {"polyuria": "yes", "polydipsia": "yes"},
        {"polyuria": "yes", "polydipsia": "no"},
        "y_hyperglycaemia_pattern",
    ),
    ("ortopedi", {"leg_numbness": "yes"}, {"leg_numbness": "no", "leg_weakness": "no"}, "y_leg_weakness"),
    ("ortopedi", {"leg_weakness": "yes"}, {"leg_weakness": "no"}, "y_leg_weakness"),
    ("ortopedi", {"fever": "yes"}, {"fever": "no"}, "y_back_pain_fever"),
    ("ortopedi", {"weight_loss": "yes"}, {"weight_loss": "no"}, "y_back_pain_weight_loss"),
    ("ortopedi", {"cancer_history": "yes"}, {"cancer_history": "no"}, "y_back_pain_cancer_history"),
    ("noroloji", {"aura_type": ["his"]}, {"aura_type": ["gorme"]}, "y_aura_sensory_speech"),
    ("noroloji", {"aura_type": ["konusma", "gorme"]}, {"aura_type": ["diger"]}, "y_aura_sensory_speech"),
]


@pytest.mark.parametrize(("dept", "yes", "no", "rule"), YELLOW)
def test_new_yellow_rules(repo: PackRegistry, dept: str, yes: dict, no: dict, rule: str) -> None:
    level, rules = fired(repo, dept, yes)
    assert level == "YELLOW" and rule in rules
    level, rules = fired(repo, dept, no)
    assert rule not in rules and level == "GREEN"


def test_a13_staff_note_is_on_the_rule_only(repo: PackRegistry) -> None:
    for dept in ("dahiliye", "endokrinoloji"):
        rule = next(r for r in repo.pack(dept).yellow_rules if r.id == "y_hyperglycaemia_pattern")
        assert rule.staff_note_tr == "Kapiller kan şekeri"
    # Pack revision 10 (round-8 F1) adds y_cp_exertional_breathless's note (test_signoff_r10.py).
    assert all(
        r.staff_note_tr is None
        for r in repo.pack("kardiyoloji").yellow_rules
        # Revision 11: the abdominal-pain set's YELLOWs (in every adult department) carry their own notes.
        # Revision 15 (sign-off item 1): the common allergy-group clash YELLOW carries its staff note.
        if r.id
        not in {
            "y_cp_exertional_breathless",
            "y_abd_obstruction_pattern",
            "y_abd_possible_pregnancy",
            "y_allergy_group_clash",
            # Revision 16: the raised-pressure (item 2), appendicitis-pattern (item 12) and
            # allergy-reaction (item 15) YELLOWs of the common and complaint sets carry their notes.
            "y_ha_new_pattern_raised_pressure",
            "y_abd_rlq_pattern",
            "y_allergy_drug_reaction",
            # Revision 29 (decision 130, S2): the unanswered red flag YELLOWs carry
            # "Yanıtlanmadı: {yanitlar}".
            "y_red_flag_unknown",
            "y_allergy_reaction_unknown",
            "y_cp_ddx_red_flag_unknown",
            "y_ha_ddx_red_flag_unknown",
            "y_abd_ddx_red_flag_unknown",
        }
    )


# --------------------------------------------------------------------------- B18: infant fever 39


def test_b18_infant_fever_39_fires(repo: PackRegistry) -> None:
    answers = {"age_years": 0, "infant_under_3_months": "no", "child_fever": "yes", "child_fever_max": 39.0}
    level, rules = fired(repo, "pediatri", answers)
    assert level == "YELLOW" and "y_infant_fever_39" in rules


def test_b18_not_at_38_9(repo: PackRegistry) -> None:
    answers = {"age_years": 0, "infant_under_3_months": "no", "child_fever": "yes", "child_fever_max": 38.9}
    assert "y_infant_fever_39" not in fired(repo, "pediatri", answers)[1]


def test_b18_not_at_age_one(repo: PackRegistry) -> None:
    answers = {"age_years": 1, "child_fever": "yes", "child_fever_max": 40.0}
    assert "y_infant_fever_39" not in fired(repo, "pediatri", answers)[1]


def test_b18_under_three_months_stays_red(repo: PackRegistry) -> None:
    answers = {"age_years": 0, "infant_under_3_months": "yes", "child_fever": "yes", "child_fever_max": 39.5}
    level, rules = fired(repo, "pediatri", answers)
    assert level == "RED" and "r_infant_fever" in rules and "y_infant_fever_39" not in rules


def test_b18_item_bounds(repo: PackRegistry) -> None:
    item = repo.pack("pediatri").items["child_fever_max"]
    assert (item.tier, item.min, item.max, item.unit.code) == ("T1", 34, 43, "celsius")


# --------------------------------------------------------------------------- B9, B4, C1


def test_b9_known_glucose(repo: PackRegistry) -> None:
    for dept in ("dahiliye",):
        item = repo.pack(dept).items["known_glucose"]
        assert (item.tier, item.min, item.max, item.unit.code, item.allow_skip) == (
            "T2",
            20,
            600,
            "mg_dl",
            True,
        )
        assert item.module == "hyperglycaemia"
        level, rules = fired(repo, dept, {"known_glucose": 650 - 600})
        assert level == "GREEN" and not rules  # no triage rule


def test_c1_severity_peak_is_derived_and_read_by_no_rule(repo: PackRegistry) -> None:
    for dept in ("genel", "pediatri"):
        pack = repo.pack(dept)
        assert pack.items["severity_peak"].derived_from == "severity"
        assert fired(repo, dept, {"severity_peak": 10}) == ("GREEN", set())


def test_r7_4_severity_wording(repo: PackRegistry) -> None:
    assert "olabilecek en kötü" in repo.pack("genel").items["severity"].text_tr
    assert "dayanılmaz" not in repo.pack("genel").items["severity"].text_tr
    assert repo.pack("pediatri").items["severity"].text_tr.startswith("Gördüğünüz kadarıyla")


# --------------------------------------------------------------------------- A2 / R7-1 deny cues


def _terms(repo: PackRegistry, tables: dict[str, Any], dept: str, item_id: str):
    return table_terms(tables[dept], item_terms(repo.pack(dept), item_id))


def _read(terms, text: str) -> tuple[list[tuple[str, str]], str | None]:
    got = understand(terms, text)
    return [(c.value, c.confidence) for c in got.candidates], got.abstain


def test_a2_deny_cues_are_in_the_table(tables: dict[str, Any]) -> None:
    cues, findings = deny_cues(tables["kardiyoloji"], "cp_rest_20min")
    assert ("durunca", "gec") in cues and ("merdivende",) not in cues
    assert ("gecmedi",) in findings


@pytest.mark.parametrize(
    ("text", "want"),
    [
        # r6 P1: the stable pattern beside the denial supports the "no" (still checked).
        ("yok. merdivende geliyi, durunca geciyi bes dakkada", ([("no", "needs_check")], None)),
        # Semantics 2: a negated cue does not count.
        ("yok, durunca da gecmez, merdivende", ([], "episodic")),
        # Semantics 3: the flag's own finding keeps the abstention.
        ("yok, durunca geciyor ama yarim saat surdu", ([], "episodic")),
        # Semantics 1: a cue never makes a "no" out of a "yes".
        ("evet, durunca geciyor", ([("yes", "needs_check")], None)),
    ],
)
def test_a2_deny_cue_semantics(repo: PackRegistry, tables: dict[str, Any], text: str, want: tuple) -> None:
    got, abstain = _read(_terms(repo, tables, "kardiyoloji", "cp_rest_20min"), text)
    if want[1] is None and want[0][0][0] == "yes":
        assert got and got[0][0] == "yes"
    else:
        assert (got, abstain) == want


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("yok, hep boyle geliyo", ([("no", "needs_check")], None)),
        # Stricter rule 3: a finding word, negated or not, keeps the abstention.
        ("yok birden baslamadi, hep boyle geliyo zaten, en kotusu degil", ([], "episodic")),
        ("yok ilk defa degil, hep boyle", ([], "episodic")),
    ],
)
def test_r7_1_worst_headache_deny_cues(
    repo: PackRegistry, tables: dict[str, Any], text: str, want: tuple
) -> None:
    assert _read(_terms(repo, tables, "noroloji", "worst_headache"), text) == want


# --------------------------------------------------------------------------- R7-2, D1, R7-3


def test_r7_2_pain_sites_implies_pain_present(repo: PackRegistry, tables: dict[str, Any]) -> None:
    pack = repo.pack("ortopedi")
    state = SimpleNamespace(
        red=None,
        final_check=False,
        screen="question",
        answers={},
        pending_confirmations=[{"item_id": "pain_sites", "value": ["bel"]}],
        active_items=list(pack.items),
        presented=[],
        waived={},
        skipped=[],
    )
    _, implied = dedupe_actions(tables["ortopedi"], pack, state)
    assert ("pain_present", "yes", "pain_sites") in implied
    state.pending_confirmations = [{"item_id": "pain_sites", "value": []}]
    assert dedupe_actions(tables["ortopedi"], pack, state)[1] == []


def test_d1_headache_features_cover_pain_qualities(tables: dict[str, Any]) -> None:
    covers = {(c.item, c.by) for c in tables["noroloji"].covers}
    assert ("pain_qualities", ("headache_features",)) in covers


def test_r7_3_back_screens_come_before_joint_questions(repo: PackRegistry) -> None:
    pack = repo.pack("ortopedi")
    for back in ("leg_weakness", "saddle_anaesthesia", "fever", "weight_loss", "cancer_history"):
        assert back in pack.predecessors["hot_swollen_joint"], back
        assert back in pack.predecessors["morning_stiffness"], back


# --------------------------------------------------------------------------- B3 laterality, A8, B6


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("sol kol", "left_arm"),
        ("sağ kol", "right_arm"),
        ("iki kolum", "both_arms"),
        ("kollarıma vuruyor", "both_arms"),
        ("çeneme", "jaw"),
    ],
)
def test_b3_reply_reads_the_side(repo: PackRegistry, text: str, code: str) -> None:
    got = understand(item_terms(repo.pack("kardiyoloji"), "cp_radiation"), text).candidates
    assert [c.value for c in got] == [code]


def _specs(repo: PackRegistry, dept: str) -> list[dict[str, Any]]:
    pack = repo.pack(dept)
    return [
        {
            "item_id": i,
            "kind": it.kind,
            "red_flag": it.red_flag,
            "derived_from": it.derived_from,
            "options": [{"code": o.code, "text_tr": o.text_tr} for o in it.options or ()],
        }
        for i, it in pack.items.items()
    ]


@pytest.mark.parametrize(
    ("dept", "text", "item_id", "value"),
    [
        ("kardiyoloji", "merdivende gogsum sikisiyo, sol koluma vuruyo", "cp_radiation", "left_arm"),
        ("kardiyoloji", "merdivende gogsum sikisiyo, iki koluma da vuruyo", "cp_radiation", "both_arms"),
        ("ortopedi", "belim agriyo, sol bacagim uyusuyo", "leg_numbness", "yes"),
        ("dahiliye", "cok sik tuvalete gidiyom", "polyuria", "yes"),
    ],
)
def test_story_cues_fill_the_split_items(
    repo: PackRegistry, dept: str, text: str, item_id: str, value: str
) -> None:
    got = {i: v for i, v, _, _ in cue_facts_from_narrative(text, _specs(repo, dept))}
    assert got.get(item_id) == value


def test_story_arm_without_a_side_is_not_filled(repo: PackRegistry) -> None:
    got = {
        i: v
        for i, v, _, _ in cue_facts_from_narrative(
            "gogsum sikisiyo, koluma vuruyo", _specs(repo, "kardiyoloji")
        )
    }
    assert "cp_radiation" not in got


# --------------------------------------------------------------------------- E1


def test_e1_story_yes_then_no_adds_the_review_code(repo: PackRegistry) -> None:
    pack = repo.pack("kardiyoloji")
    fact = SimpleNamespace(item_id="cp_cold_sweat", value="yes", origin="narrative", parts=[])
    acc = SimpleNamespace(facts={"f1": fact}, answers={"cp_cold_sweat": {"value": "no"}})
    assert _conflict(acc, pack) == [STORY_CONFLICT_CODE]
    acc.answers = {"cp_cold_sweat": {"value": "yes"}}
    assert _conflict(acc, pack) == []
    fact.item_id, acc.answers = "smoking", {"smoking": {"value": "no"}}
    assert _conflict(acc, pack) == []  # not a red flag
    result = evaluate(pack, {"cp_cold_sweat": "no"}, [STORY_CONFLICT_CODE])
    assert result.level == "GREEN" and result.yellow_review == (STORY_CONFLICT_CODE,)


# --------------------------------------------------------------------------- record


def test_revision_9_is_recorded(repo: PackRegistry) -> None:
    signoff = (REPO_PACKS / "SIGNOFF.md").read_text(encoding="utf-8")
    row = next(line for line in signoff.splitlines() if line.startswith("| 9 |"))
    assert "docs/review/clinical-signoff-r4-defaults-2026-12-12.md" in row
    assert "`Vivax Teknoloji`, 2026-12-12, on the clinical owner's instruction" in row
    assert re.search(
        r"\*\*Signed \(revision (9|1\d|2[0-589]|3[012]|3[45])\)\.\*\*", signoff
    )  # or a later revision
    assert "## Lexicons, decision tables, staff text and UI strings — revision 9" in signoff
    for pmid in ("9786377", "16304077", "20036454", "26547467", "39052901"):
        assert pmid in signoff, pmid
    assert repo.unsigned_values() == []
    assert Path(DECISION / "kardiyoloji.yaml").read_text(encoding="utf-8").count("PMID") == 4
