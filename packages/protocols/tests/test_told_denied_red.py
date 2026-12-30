"""C-MED proposal 8026271250 (owner-approved, behind ``TOLD_DENIED_RED``): eight RED rules may read the
story's told «evet» of an input the patient then answered «hayır», only when every other input they read is
the patient's own answer. Escalation only; the stored answer stays as given; the told input gets the staff
«Çelişki» line (``told_denied_marks`` with the ``rule``). Off: as before. No database."""

from __future__ import annotations

import datetime as dt
from typing import Any

import pytest
from conftest import REPO_PACKS

from onvizit_protocols import PackRegistry, SessionEngine, previsit
from onvizit_protocols import engine as eng

REG = PackRegistry.load(REPO_PACKS)
LAST_EVENTS: list[dict[str, Any]] = []
T0 = dt.datetime(2026, 12, 10, 9, 0, 0, tzinfo=dt.UTC)

# rule → (department, told story facts (item, value, words), the patient's answers, age)
CASES: dict[str, tuple[str, list[tuple[str, Any, str]], dict[str, Any], int]] = {
    "r_fall_hip_cannot_bear": (
        "ortopedi",
        [("recent_injury", "yes", "düştüm")],
        {"recent_injury": "no", "cannot_bear_weight": "hic", "pain_location": "hip"},
        70,
    ),
    "r_septic_joint": (
        "ortopedi",
        [("joint_fever", "yes", "ateşim de var")],
        {"joint_fever": "no", "hot_swollen_joint": "yes"},
        40,
    ),
    "r_uro_fever_colic": (
        "uroloji",
        [("fever_present", "yes", "ateşim var")],
        {"fever_present": "no", "chills": "yes", "pain_present": "yes", "pain_sites": ["bel"]},
        40,
    ),
    "r_infant_fever": (
        "pediatri",
        [("child_fever", "yes", "ateşi var")],
        {"child_fever": "no", "infant_under_3_months": "yes"},
        0,
    ),
    "r_low_urine": (
        "dahiliye",
        [("fever_present", "yes", "ateşim var")],
        {"fever_present": "no", "low_urine": "yes"},
        50,
    ),
    "r_cp_breathless": (
        "kardiyoloji",
        [("pain_present", "yes", "ağrım var")],
        # Decision 218: an old pain, so the new exertional chest pain rule is not what fires here.
        {"pain_present": "no", "chest_pain_present": "yes", "cp_breathless": "yes", "onset": "months"},
        60,
    ),
    "r_ectopic_signs": (
        "kadin_dogum",
        [("abdominal_pain", "yes", "karnım ağrıyor"), ("abd_period_late", "yes", "adetim gecikti")],
        {"abd_period_late": "no", "shoulder_tip_pain": "yes", "abdominal_pain": "yes", "sex": "kadin"},
        28,
    ),
    "r_reliever_failing_severe": (
        "gogus_hastaliklari",
        [("reliever_failing", "yes", "fısfısım işe yaramıyor")],
        {"reliever_failing": "no", "night_waking_per_week": 3},
        40,
    ),
}


@pytest.fixture
def switch(monkeypatch: pytest.MonkeyPatch):
    def set_(on: bool) -> SessionEngine:
        monkeypatch.setattr(eng, "TOLD_DENIED_RED", on)
        return SessionEngine(REG)  # a fresh engine: no replay snapshot from the other setting

    return set_


def visit(
    engine: SessionEngine,
    dept: str,
    told: list[tuple[str, Any, str]],
    answers: dict[str, Any],
    age: int,
    flow: int | None = None,
) -> tuple[Any, list[str]]:
    pack = REG.pack(dept)
    events: list[dict[str, Any]] = []

    def add(type_: str, **fields: Any) -> None:
        at = (T0 + dt.timedelta(seconds=5 * len(events))).isoformat()
        events.append({"type": type_, "seq": len(events) + 1, "at": at, **fields})

    add("session_started", department_booked=dept, language="tr", **({"flow": flow} if flow else {}))
    add("consent_given", scopes=["care"], terms_version="eval")
    add("department_set", code=dept)
    text = " ".join(words for _, _, words in told)
    add("narrative_submitted", text_ref="n1", source="typed", max_turns=4, time_cap_s=180)
    facts = []
    for n, (item, value, words) in enumerate(told):
        start = text.index(words)
        spans = [{"start": start, "end": start + len(words)}]
        facts.append({"fact_id": f"f{n}", "item_id": item, "value": value, "spans": spans})
    add("facts_extracted", facts=facts, yellow_review=[], text_ref="n1")
    add("narrative_finished", reason="patient_done")
    asked: list[str] = []
    for _ in range(90):
        state = engine.replay(events)
        if state.screen != "question":
            break
        item_id = engine.static_next(state)
        if item_id is None:
            break
        asked.append(item_id)
        it = pack.items[item_id]
        value = answers.get(item_id)
        if value is None:
            if item_id == "age_years":
                value = age
            elif it.kind == "yes_no":
                value = "no"
            elif it.kind == "multi_choice":
                value = [it.options[0].code]
            elif it.kind == "single_choice":
                value = it.options[0].code
            elif it.kind in ("number", "scale"):
                value = it.min or 1
            else:
                value = "Yok."
        add("question_presented", item_id=item_id, chosen_by="static")
        add("answer_recorded", item_id=item_id, value=value)
    LAST_EVENTS[:] = events
    return engine.replay(events), asked


@pytest.mark.parametrize("rule_id", sorted(CASES))
def test_off_the_denied_told_input_never_makes_the_rule_fire(switch, rule_id: str) -> None:
    dept, told, answers, age = CASES[rule_id]
    state, _ = visit(switch(False), dept, told, answers, age)
    assert state.triage["level"] != "RED", (rule_id, state.triage)
    assert state.red is None


@pytest.mark.parametrize("rule_id", sorted(CASES))
def test_on_the_rule_reads_the_told_yes_and_the_staff_get_the_line(switch, rule_id: str) -> None:
    dept, told, answers, age = CASES[rule_id]
    state, asked = visit(switch(True), dept, told, answers, age)
    assert state.triage["level"] == "RED", (rule_id, state.triage, asked)
    assert state.triage["rules_fired"][0] == rule_id, state.triage
    denied = next(i for i, v in answers.items() if v == "no" and any(t[0] == i for t in told))
    assert state.answers[denied]["value"] == "no"  # the stored answer stays as given
    marks = [m for m in state.told_denied_marks if m["item_id"] == denied]
    assert marks and marks[0]["rule"] == rule_id, state.told_denied_marks
    assert denied not in {m["item_id"] for m in state.told_denied_gate_marks}  # one line, not two
    entries = previsit.told_denied(REG.pack(dept), state.told_denied_marks)
    assert [e["item_id"] for e in entries if e["item_id"] == denied] == [denied], entries


def test_the_70_year_old_who_said_duestuem_then_duesmedim_is_red_for_the_hip(switch) -> None:
    dept, told, answers, age = CASES["r_fall_hip_cannot_bear"]
    state, _ = visit(switch(True), dept, told, answers, age)
    assert state.triage["rules_fired"][0] == "r_fall_hip_cannot_bear"
    assert state.answers["recent_injury"]["value"] == "no"


def test_the_pod_records_the_rule_in_its_red_marks(switch) -> None:
    dept, told, answers, age = CASES["r_fall_hip_cannot_bear"]
    state, _ = visit(switch(True), dept, told, answers, age, flow=2)
    marks = {m["rule_id"]: m for m in state.red_marks}
    assert "r_fall_hip_cannot_bear" in marks, state.red_marks
    assert "recent_injury" in marks["r_fall_hip_cannot_bear"]["items"]
    assert state.staff_triage["clinical_severity"] == "red"
    state_off, _ = visit(switch(False), dept, told, answers, age, flow=2)
    assert "r_fall_hip_cannot_bear" not in {m["rule_id"] for m in state_off.red_marks}


def test_the_other_inputs_must_still_be_yes(switch) -> None:
    dept, told, answers, age = CASES["r_low_urine"]
    state, _ = visit(switch(True), dept, told, {**answers, "low_urine": "no"}, age)
    assert state.triage["level"] != "RED", state.triage


def test_a_rule_the_answers_fire_alone_is_unchanged(switch) -> None:
    dept, told, answers, age = CASES["r_fall_hip_cannot_bear"]
    state, _ = visit(switch(True), dept, told, {**answers, "recent_injury": "yes"}, age)
    assert state.triage["rules_fired"][0] == "r_fall_hip_cannot_bear"
    assert not [m for m in state.told_denied_marks if m.get("rule")], state.told_denied_marks


def test_only_the_eight_listed_rules() -> None:
    names = {r.id for d in REG.departments() for r in REG.pack(d.code).red_rules}
    assert eng.TOLD_DENIED_RED_RULES <= names
    assert len(eng.TOLD_DENIED_RED_RULES) == 8
    assert eng.TOLD_DENIED_RED is True  # on: C-MED gate, #271 8028086632


def test_denied_told_inputs_alone_are_no_red_only_the_lines(switch) -> None:
    """C-MED decision A (#271 8028086632): «az idrara çıkıyorum, ateşim var», both denied. No own answer
    of the rule holds it up, so no RED; both told inputs keep their staff «Çelişki» line."""
    told = [("low_urine", "yes", "az idrara çıkıyorum"), ("fever_present", "yes", "ateşim var")]
    answers = {"low_urine": "no", "fever_present": "no"}
    state, asked = visit(switch(True), "dahiliye", told, answers, 50)
    assert state.triage["level"] != "RED", (state.triage, asked)
    assert state.red is None
    marks = {m["item_id"]: m for m in state.told_denied_marks}
    assert "low_urine" in marks and not marks["low_urine"].get("rule"), marks
    assert state.answers["low_urine"]["value"] == "no"


def test_nefroloji_single_input_low_urine_denied_is_no_red(switch) -> None:
    """C-MED decision A: nefroloji's r_low_urine reads low urine alone; told then denied, it is no RED."""
    told = [("low_urine", "yes", "az idrara çıkıyorum")]
    state, asked = visit(switch(True), "nefroloji", told, {"low_urine": "no"}, 50)
    assert state.triage["level"] != "RED", (state.triage, asked)
    assert state.red is None
    assert "low_urine" in {m["item_id"] for m in state.told_denied_marks}, state.told_denied_marks
    assert not [m for m in state.told_denied_marks if m.get("rule")], state.told_denied_marks


def test_the_replay_cache_never_resumes_across_the_switch(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = SessionEngine(REG)
    dept, told, answers, age = CASES["r_fall_hip_cannot_bear"]
    monkeypatch.setattr(eng, "TOLD_DENIED_RED", False)
    first, _ = visit(engine, dept, told, answers, age)
    events = list(LAST_EVENTS)
    assert first.triage["level"] != "RED"
    monkeypatch.setattr(eng, "TOLD_DENIED_RED", True)
    assert engine.replay(events).triage["level"] == "RED"
    monkeypatch.setattr(eng, "TOLD_DENIED_RED", False)
    again = engine.replay(events)
    assert again.triage["level"] != "RED" and again.red is None
