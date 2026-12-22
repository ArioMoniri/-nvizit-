"""Decision-model eval: next-question top-3 accuracy and questions to the stop, before vs after."""

from __future__ import annotations

import pytest
from onvizit_evals.decision import Harness, load_cases, load_scripts, oracle_value, report
from onvizit_protocols.frontier import HISTORY_BLOCK
from onvizit_protocols.narrative_fill import ONSET_ITEM

OWNER = "kardiyo_owner_story"
STROKE_SCREEN = {"sudden_one_side_weakness", "sudden_speech_difficulty"}


@pytest.fixture(scope="module")
def harness() -> Harness:
    return Harness()


@pytest.fixture(scope="module")
def result(harness: Harness) -> dict:
    return report(harness)


def test_datasets_load_and_reference_real_items(harness: Harness) -> None:
    cases, scripts = load_cases(), load_scripts()
    assert len(cases) >= 12 and len(scripts) >= 10
    for case in cases:
        pack = harness.registry.pack(case.department)
        assert 1 <= len(case.expected) <= 3
        assert set(case.expected) | set(case.never) | set(case.answers) <= set(pack.items), case.id
    for script in scripts:
        assert script.department in harness.tables, script.id


def test_top3_accuracy_meets_the_bar(result: dict) -> None:
    assert result["top3_accuracy"] >= 0.75, [c for c in result["cases"] if not c["hit"]]


def test_owner_story_asks_the_exertional_chest_pain_follow_ups(result: dict) -> None:
    by_id = {c["id"]: c for c in result["cases"]}
    assert by_id["kardiyo_owner_after_chest_pain"]["hit"]
    assert by_id["kardiyo_owner_follow_ups"]["hit"]
    owner = next(s for s in result["scripts"] if s["id"] == OWNER)
    asked = owner["after_asked"]
    assert ONSET_ITEM not in asked, "the story said the onset"
    assert not STROKE_SCREEN & set(asked), "no unrelated stroke screening in a cardiology story"
    # Pack revision 11 ("shorten the core"): the signed complaint budget (25) now caps both orders; the
    # booth spends its optional questions on the discriminators instead of generic items.
    # Pack revision 12: a told check is not a new question against the budget, so the screens are at most
    # 25 plus the told checks.
    assert owner["after"] <= owner["before"]
    # Pack revision 23: the family block is asked last in both orders, on top of the budget.
    block = sum(1 for i in asked if i in HISTORY_BLOCK)
    assert owner["before"] - len(owner["before_checked"]) - block <= 25
    assert owner["after"] - len(owner["after_checked"]) - block <= 25
    assert {"cp_character", "cp_radiation"} & set(asked)


def test_site_stairs_story_asks_the_red_flags_and_never_what_was_told(result: dict) -> None:
    """Site walkthrough 2026-12-22: with one refused fact among the story's facts (the RED core's closing
    item), the rest stays told; the red flags are asked, the onset, trigger, relief and length never."""
    by_id = {c["id"]: c for c in result["cases"]}
    assert by_id["kardiyo_site_stairs_two_weeks"]["hit"], by_id["kardiyo_site_stairs_two_weeks"]
    run = next(s for s in result["scripts"] if s["id"] == "kardiyo_site_stairs_two_weeks")
    asked = set(run["after_asked"]) | set(run["after_checked"])
    assert not {"onset", "cp_trigger", "cp_relief_rest", "cp_duration", "red_core_anything_else"} & asked, (
        asked
    )
    assert {"cp_rest_20min", "cp_cold_sweat", "cp_crescendo", "syncope"} <= set(run["after_asked"])


def test_fewer_questions_on_average_and_never_more(result: dict) -> None:
    assert result["mean_questions_after"] < result["mean_questions_before"]
    for run in result["scripts"]:
        assert run["after"] <= run["before"], run["id"]
        assert run["after_stop"] == run["before_stop"] == "summary", run["id"]


def test_onset_said_in_the_story_is_not_asked_again(harness: Harness, result: dict) -> None:
    from onvizit_protocols.narrative_fill import onset_from_narrative

    for script in load_scripts():
        if onset_from_narrative(script.narrative) is None:
            continue
        run = next(r for r in result["scripts"] if r["id"] == script.id)
        assert ONSET_ITEM not in run["after_asked"], script.id


def test_decision_model_never_changes_triage(result: dict) -> None:
    """Same patient, same triage and red result: the model changes the order and the optional tail."""
    for run in result["scripts"]:
        assert run["same_triage"], run["id"]


def test_oracle_gives_neutral_answers(harness: Harness) -> None:
    pack = harness.registry.pack("kardiyoloji")
    assert oracle_value(pack, "syncope", {}) == "no"
    assert oracle_value(pack, "syncope", {"syncope": "yes"}) == "yes"
    assert isinstance(oracle_value(pack, "severity", {}), int)


R8_SCRIPTS = ("r8_p1_exertional_angina", "r8_p2_migraine_aura", "r8_p5_child_fever_ear")


def test_r8_script_facts_are_what_the_rules_fill_tells(harness: Harness) -> None:
    """Sim review r8 (F1, F8): the scripted stories' facts are the rules fill's own reading, so the
    questions-to-stop metric measures the rules-only path the round ran on."""
    from onvizit_protocols.narrative_fill import cue_facts_from_narrative

    scripts = {s.id: s for s in load_scripts()}
    for script_id in R8_SCRIPTS:
        script = scripts[script_id]
        pack = harness.registry.pack(script.department)
        specs = [
            {
                "item_id": i,
                "kind": it.kind,
                "red_flag": it.red_flag,
                "derived_from": it.derived_from,
                "options": [{"code": o.code} for o in it.options],
            }
            for i, it in pack.items.items()
        ]
        pediatric = script.department == "pediatri"
        told = {i: v for i, v, _, _ in cue_facts_from_narrative(script.narrative, specs, pediatric)}
        wanted = {k: v for k, v in script.facts.items() if k != "chief_complaint"}
        assert {k: told.get(k) for k in wanted} == wanted, script_id


def test_r8_told_details_are_not_asked_again(result: dict) -> None:
    """F7/F8: what the story told (and what it implies: a headache is a pain now) is not asked."""
    runs = {r["id"]: r for r in result["scripts"]}
    p2 = runs["r8_p2_migraine_aura"]["after_asked"]
    assert not {"headache_side", "aura_present", "headache_features", "pain_present"} & set(p2)
    p1 = runs["r8_p1_exertional_angina"]["after_asked"]
    assert not {"cp_trigger", "cp_relief_rest"} & set(p1)
    # F9: the fever's "3 gündür" is the onset, not the ear's "dün akşamdan beri" (a required T0 such
    # as the child's fever is still put as a check of what was told, P6/P9).
    p5 = runs["r8_p5_child_fever_ear"]["after_asked"]
    assert ONSET_ITEM not in p5 and "child_fever_max" not in p5


R9_SCRIPTS = ("s9-51", "s9-52", "s9-53", "s9-54")


def test_r9_script_facts_are_what_the_rules_tell(harness: Harness) -> None:
    """Sim review r9 (M7, M10, m6): the scripted stories' facts are what the cue fill and the medicine
    reader tell: the story cue stems (ear pulling, cough, "N yıldır sigara", minutes "geçiyor"), an
    antidiabetic medicine ⇒ diabetes, "ateş düşürücü verdim" ⇒ antipyretic given, "neredeyse her gün" ≈ 25."""
    from onvizit_protocols.medicines import load_lexicons
    from onvizit_protocols.narrative_fill import cue_facts_from_narrative, medicine_facts_from_narrative

    lexicon = load_lexicons()
    scripts = {s.id: s for s in load_scripts()}
    for script_id in R9_SCRIPTS:
        script = scripts[script_id]
        pack = harness.registry.pack(script.department)
        specs = [
            {
                "item_id": i,
                "kind": it.kind,
                "red_flag": it.red_flag,
                "derived_from": it.derived_from,
                "label_tr": it.label_tr,
                "options": [{"code": o.code} for o in it.options],
            }
            for i, it in pack.items.items()
        ]
        pediatric = script.department == "pediatri"
        told = {i: v for i, v, _, _ in cue_facts_from_narrative(script.narrative, specs, pediatric)}
        told |= {
            i: v
            for i, v, _ in medicine_facts_from_narrative(script.narrative, specs, pediatric, lexicon)
            if pack.items[i].kind != "free_text"
        }
        wanted = {k: v for k, v in script.facts.items() if k != "chief_complaint"}
        assert {k: told.get(k) for k in wanted} == wanted, script_id


def test_r9_told_items_plan_their_modules_and_are_not_asked(result: dict) -> None:
    """M9: a told migraine aura in a woman plans the hormonal-contraception question (planning only,
    P2: the told aura reaches no rule before the check). M10: the told story details are not asked."""
    runs = {r["id"]: r for r in result["scripts"]}
    assert "hormonal_contraception" in runs["s9-51"]["after_asked"]
    assert not {"aura_present", "aura_minutes", "analgesic_days_month"} & set(runs["s9-51"]["after_asked"])
    assert "diabetes" not in runs["s9-52"]["after_asked"]
    assert not {"ear_pain", "cough", "antipyretic_given"} & set(runs["s9-53"]["after_asked"])
    assert not {"smoking_years", "cp_duration"} & set(runs["s9-54"]["after_asked"])


def test_r15_m8_reasked_told_items_are_counted_per_session(result: dict) -> None:
    """Sim review r15 M8: the "dedim ya" metric, per scripted session and on average."""
    for run in result["scripts"]:
        assert run["after_reasked_told"] == len(run["after_checked"]), run["id"]
        assert run["before_reasked_told"] == len(run["before_checked"]), run["id"]
    assert result["mean_reasked_told_after"] >= 0


def test_r15_m8_the_knee_told_once_is_put_to_the_patient_once(harness: Harness) -> None:
    """P3: "sag dizim" told; the orthopaedic "where" is checked, the same knee among the pain sites is
    not asked again (it waits for the end check)."""
    from onvizit_evals.decision import Script

    script = Script(
        id="r15_p3_knee",
        department="ortopedi",
        narrative="agrim var. sag dizim. 2 aydir. merdivende beter oluyo",
        facts={"pain_present": "yes", "pain_location": "knee", "pain_sites": ["sag_diz"], "onset": "months"},
        answers={"pain_location": "knee", "pain_sites": ["sag_diz"]},
    )
    run = harness.run(script, decision_model=True)
    assert "pain_sites" not in run.checked and "pain_sites" not in run.asked, run.checked
    assert run.reasked_told == len(run.checked) <= 2, run.checked
