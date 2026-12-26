"""C-MED R14 (demo 12-24, session 841): «Sağ kolumu kaldıramıyorum» in ortopedi, the planner added the back
questions and the first two questions were the cauda equina flags. The planner never opens a module that
only the pain site opens (back pain); the site answer does."""

from __future__ import annotations

from typing import Any

import pytest
from conftest import REPO_PACKS
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols.frontier import site_gated_modules

REG = PackRegistry.load(REPO_PACKS)
ENGINE = SessionEngine(REG)
BACK_ADDED = [
    "leg_weakness",
    "leg_numbness",
    "bladder_bowel_change",
    "saddle_anaesthesia",
    "back_pain_aggravating",
]
BACK_ITEMS = {i for i, it in REG.pack("ortopedi").items.items() if it.module == "back_pain"}


def _value(item_id: str, given: dict[str, Any]) -> Any:
    if item_id in given:
        return given[item_id]
    it = REG.pack("ortopedi").items[item_id]
    if it.kind == "yes_no":
        return "no"
    if it.kind == "single_choice":
        return it.options[-1].code
    if it.kind == "multi_choice":
        return [it.options[-1].code]
    if it.kind in ("number", "scale"):
        return it.min if it.min is not None else 1
    return "metin"


def _visit(given: dict[str, Any], planner: list[str] = BACK_ADDED, limit: int = 60) -> list[str]:
    log = Log()
    log.add("session_started", department_booked="ortopedi", language="tr", flow=2)
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("identity_verified", age_years=45, sex="kadin")
    log.add("department_set", code="ortopedi")
    log.add("narrative_submitted", text_ref="t1", source="voice", max_turns=1, time_cap_s=600)
    log.add("facts_extracted", text_ref="t1", source="voice", facts=[])
    log.add("narrative_finished", reason="patient_done")
    log.add("plan_merged", added=planner, run_id="r1")
    state = ENGINE.replay(log.events)
    asked: list[str] = []
    for _ in range(limit):
        if state.screen == "confirm":
            for f in state.pending_confirmations:
                log.add("fact_decided", fact_id=f["fact_id"], decision="confirm")
        elif state.screen == "question" and state.question:
            item = state.question["item_id"]
            asked.append(item)
            log.answer(item, _value(item, given))
        else:
            break
        state = ENGINE.replay(log.events)
    return asked


def test_back_pain_is_a_site_gated_module() -> None:
    assert "back_pain" in site_gated_modules(REG.pack("ortopedi"))
    assert not any(m.startswith("stroke") for m in site_gated_modules(REG.pack("noroloji")))


@pytest.mark.parametrize("site", ["shoulder", "knee", "hand_wrist"])
def test_r14c_an_upper_or_lower_limb_site_never_asks_the_back_questions(site: str) -> None:
    asked = _visit({"pain_location": site})
    assert not BACK_ITEMS & set(asked), asked


def test_r14c_the_back_asks_the_cauda_equina_flags_first() -> None:
    asked = _visit({"pain_location": "back"})
    back = [i for i in asked if i in BACK_ITEMS]
    assert back[:2] == ["bladder_bowel_change", "saddle_anaesthesia"], asked


def test_r14b_the_site_comes_before_any_back_question() -> None:
    asked = _visit({"pain_location": "back"})
    assert asked.index("pain_location") < min(asked.index(i) for i in asked if i in BACK_ITEMS), asked


# ----------------------------------------------------------------- C-MED gate of d6f8c0a1b: two more tests

CAUDA_TOLD = [
    {"fact_id": "s0", "item_id": "bladder_bowel_change", "value": "yes", "spans": [{"start": 0, "end": 20}]},
    {"fact_id": "s1", "item_id": "saddle_anaesthesia", "value": "yes", "spans": [{"start": 21, "end": 40}]},
]


def _told_cauda(site: str) -> tuple[Any, list[tuple[str, bool]], list[str]]:
    """«İdrarımı tutamıyorum, kasıklarım uyuşuyor» in ortopedi, no site told; the site answered ``site``."""
    log = Log()
    log.add("session_started", department_booked="ortopedi", language="tr", flow=2)
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="ortopedi")
    log.add("identity_verified", age_years=45, sex="kadin")
    log.add("narrative_submitted", text_ref="t1", source="voice", max_turns=1, time_cap_s=600)
    log.add("facts_extracted", text_ref="t1", source="voice", facts=CAUDA_TOLD)
    log.add("narrative_finished", reason="patient_done")
    log.add("plan_merged", added=BACK_ADDED, run_id="r1")
    state = ENGINE.replay(log.events)
    asked: list[tuple[str, bool]] = []
    confirmed: list[str] = []
    for _ in range(80):
        if state.screen == "confirm":
            for f in state.pending_confirmations:
                confirmed.append(f["item_id"])
                log.add("fact_decided", fact_id=f["fact_id"], decision="confirm")
        elif state.screen == "question" and state.question:
            q = state.question
            asked.append((q["item_id"], bool(q.get("told"))))
            log.answer(
                q["item_id"],
                q["told"]["value"] if q.get("told") else _value(q["item_id"], {"pain_location": site}),
            )
        else:
            break
        state = ENGINE.replay(log.events)
    return state, asked, confirmed


def test_cmed_r14_told_cauda_with_a_back_site_comes_right_after_the_site_as_told_checks() -> None:
    state, asked, _ = _told_cauda("back")
    ids = [i for i, _ in asked]
    site = ids.index("pain_location")
    assert not BACK_ITEMS & set(ids[:site]), ids
    assert asked[site + 1 : site + 3] == [("bladder_bowel_change", True), ("saddle_anaesthesia", True)], asked
    assert {m["rule_id"] for m in state.red_marks} >= {"r_bladder_bowel_change", "r_saddle_anaesthesia"}


def test_cmed_r14_told_cauda_with_a_limb_site_is_never_dropped() -> None:
    """A knee: the back questions stay closed, but the told bladder and saddle facts are checked with the
    patient and reach the RED check (never dropped because back pain stayed closed)."""
    state, asked, confirmed = _told_cauda("knee")
    assert not BACK_ITEMS & {i for i, _ in asked}, asked
    assert {"bladder_bowel_change", "saddle_anaesthesia"} <= set(confirmed)
    assert state.answers["bladder_bowel_change"]["value"] == "yes"
    assert state.answers["saddle_anaesthesia"]["value"] == "yes"
    assert {m["rule_id"] for m in state.red_marks} >= {"r_bladder_bowel_change", "r_saddle_anaesthesia"}


def _neuro(
    planner: list[str], gate: bool, dept: str = "noroloji", site: list[str] | None = None, pain: bool = False
) -> list[str]:
    import onvizit_protocols.frontier as frontier

    real = frontier.site_gated_modules
    if not gate:
        frontier.site_gated_modules = lambda pack: frozenset()
    try:
        engine = SessionEngine(REG)
        pack = REG.pack(dept)
        log = Log()
        log.add("session_started", department_booked=dept, language="tr", flow=2)
        log.add("consent_given", scopes=["care"], terms_version="v1")
        log.add("department_set", code=dept)
        log.add("identity_verified", age_years=60, sex="erkek")
        log.add("narrative_submitted", text_ref="t1", source="voice", max_turns=1, time_cap_s=600)
        story = [
            {
                "fact_id": "f0",
                "item_id": "chief_complaint",
                "value": "dizim ağrıyor, bacaklarımda güçsüzlük var"
                if pain
                else "bacaklarımda güçsüzlük var",
                "spans": [],
            }
        ]
        if pain:
            story.append({"fact_id": "f1", "item_id": "pain_present", "value": "yes", "spans": []})
        log.add("facts_extracted", text_ref="t1", source="voice", facts=story)
        log.add("narrative_finished", reason="patient_done")
        if planner:
            log.add("plan_merged", added=planner, run_id="r1")
        state = engine.replay(log.events)
        asked: list[str] = []
        for _ in range(40):
            if state.screen == "confirm":
                for f in state.pending_confirmations:
                    log.add("fact_decided", fact_id=f["fact_id"], decision="confirm")
            elif state.screen == "question" and state.question:
                item = pack.items[state.question["item_id"]]
                asked.append(item.id)
                value: Any = "no" if item.kind == "yes_no" else None
                if item.id == "pain_sites" and site is not None:
                    value = site
                elif item.kind == "single_choice":
                    value = item.options[-1].code
                elif item.kind == "multi_choice":
                    value = [item.options[-1].code]
                elif value is None:
                    value = item.min if item.min is not None else "metin"
                log.answer(item.id, value)
            else:
                break
            state = engine.replay(log.events)
        return asked
    finally:
        frontier.site_gated_modules = real


@pytest.mark.parametrize(
    "planner",
    [
        [],
        ["worst_headache", "ha_thunderclap"],
        ["weakness_progressive", "bladder_bowel_change", "saddle_anaesthesia"],
    ],
)
def test_cmed_r14_a_neuro_leg_weakness_with_no_site_keeps_the_planner_order(planner: list[str]) -> None:
    """noroloji, «bacaklarımda güçsüzlük var», no site ever asked: the stroke flags and every planner
    addition (the cauda and progressive-weakness flags too) are asked as without the site gate."""
    asked = _neuro(planner, gate=True)
    assert asked == _neuro(planner, gate=False)
    assert asked[:2] == ["sudden_one_side_weakness", "sudden_speech_difficulty"] or asked[:3] == [
        "sudden_one_side_weakness",
        "weakness_progressive",
        "sudden_speech_difficulty",
    ], asked
    assert set(planner) <= set(asked)


@pytest.mark.parametrize("dept", ["noroloji", "beyin_cerrahisi", "fiziksel_tip_rehabilitasyon"])
def test_cmed_r14_a_knee_site_outside_ortopedi_keeps_every_planner_flag(dept: str) -> None:
    """C-MED ruling 2026-12-26: the site gate is ortopedi's only. Knee pain with new leg weakness in noroloji
    (beyin cerrahisi, FTR): the planner's progressive weakness, bladder and saddle flags are asked, the same
    as without the gate."""
    planner = ["weakness_progressive", "bladder_bowel_change", "saddle_anaesthesia"]
    asked = _neuro(planner, gate=True, dept=dept, site=["sag_diz"], pain=True)
    assert asked == _neuro(planner, gate=False, dept=dept, site=["sag_diz"], pain=True)
    assert set(planner) <= set(asked), asked


def test_cmed_r14_the_site_gate_is_ortopedi_only() -> None:
    from onvizit_protocols.frontier import site_gated_modules

    assert site_gated_modules(REG.pack("ortopedi"))
    for dept in ("noroloji", "beyin_cerrahisi", "fiziksel_tip_rehabilitasyon"):
        assert site_gated_modules(REG.pack(dept)) == frozenset(), dept
