"""Sim review round 9 (2026-12-12): the story path, told facts and the planner (rules only all round).

* M5: a reply's number for the answered item is never another item's ("6 kilo, başta dedim" to the
  weight lost is not the body weight); an adult's told body weight under 25 kg is never taken.
* M7: occasional, as-needed and one-off medicines in the story are no regular use; the occasional one
  is kept for staff ("Ara sıra: ağrı kesici"); a child's antipyretic given is ``antipyretic_given``.
* M9: a module a composite trigger opens on a told fact (aura told by a woman → hormonal
  contraception) is asked once the red flags and T0 questions are done; planning only (P2).
* M10: story cues for ear pulling, cough, smoking years, chest-pain minutes and a known diabetes; an
  antidiabetic implies diabetes; a told onset keeps its amount on the summary.
* m1: a told vomiting → "Kusma" (the conditions list leaves the long-term illness asked, E8).
* m5: the question count counts questions and moves its total smoothly.
* m6: "neredeyse her gün" ≈ 25 days; "tumormu" is a fear; a range of minutes is never collapsed.

Every fill is a pending told fact the patient checks at the end (P2); replay is deterministic (P15).
The quotes are the round-9 phrasing, anonymised.
"""

from __future__ import annotations

from typing import Any

import pytest
from conftest import REPO_PACKS
from eventlog import Log

from onvizit_protocols import EngineState, PackRegistry, SessionEngine
from onvizit_protocols.decision_model import load_tables
from onvizit_protocols.medicines import DIABETES_CLASSES, load_lexicons, medicine_classes
from onvizit_protocols.narrative_fill import (
    ADULT_WEIGHT_MIN_KG,
    ALMOST_EVERY_DAY,
    OCCASIONAL_NOTE,
    alert_fact_from_narrative,
    answered_number,
    concerns_from_narrative,
    cue_facts_from_narrative,
    medicine_facts_from_narrative,
    reply_facts_from_text,
    weight_plausible,
)
from onvizit_protocols.summary import build_patient_summary, told_related_from_pending
from onvizit_protocols.told_derivations import told_derivations

_REPO = PackRegistry.load(REPO_PACKS)
#: The ortopedi decision table's signed ``implies`` pairs, as the booth passes them (sim review r28 R1):
#: since pack revision 33 (decision 160) `pain_location` is read by `r_fall_hip_cannot_bear`, so only these
#: may fill it.
_ORTO_SIGNED = frozenset(
    (i.source, i.item) for i in load_tables(REPO_PACKS.parent / "decision", _REPO)["ortopedi"].implies
)
LEX = load_lexicons()


@pytest.fixture(scope="module")
def engine() -> SessionEngine:
    return SessionEngine(_REPO)


def _specs(dept: str) -> list[dict[str, Any]]:
    return [
        {
            "item_id": i,
            "label_tr": it.label_tr,
            "kind": it.kind,
            "red_flag": it.red_flag,
            "derived_from": it.derived_from,
            "options": [{"code": o.code} for o in it.options],
        }
        for i, it in _REPO.pack(dept).items.items()
    ]


def _cues(text: str, dept: str, pediatric: bool = False, before: str = "") -> dict[str, Any]:
    return {i: v for i, v, _, _ in cue_facts_from_narrative(text, _specs(dept), pediatric, before)}


def _meds(text: str, dept: str, pediatric: bool = False) -> dict[str, Any]:
    return {i: v for i, v, _ in medicine_facts_from_narrative(text, _specs(dept), pediatric, LEX)}


def _fact(fid: str, item: str, value: Any, related: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    return {
        "fact_id": fid,
        "item_id": item,
        "value": value,
        "spans": [{"start": 0, "end": 4}],
        "related": related or [],
    }


def _log(dept: str, facts: list[dict[str, Any]] | None = None, turns: int = 1) -> Log:
    log = Log()
    log.add("session_started", department_booked=dept, language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code=dept)
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=turns, time_cap_s=600)
    log.add("facts_extracted", text_ref="t1", source="typed", facts=facts or [])
    return log


def _state(
    engine: SessionEngine, dept: str, facts: list[dict[str, Any]], answers: dict[str, Any] | None = None
) -> EngineState:
    log = _log(dept, facts)
    for item_id, value in (answers or {}).items():
        log.answer(item_id, value)
    return engine.replay(log.events)


def _default(pack: Any, item_id: str, overrides: dict[str, Any]) -> Any:
    if item_id in overrides:
        return overrides[item_id]
    item = pack.items[item_id]
    if item.kind == "yes_no":
        return "no"
    if item.kind == "single_choice":
        return item.options[0].code
    if item.kind == "multi_choice":
        return [item.options[-1].code]
    if item.kind in ("number", "scale"):
        return item.min if item.min is not None else 1
    return "yok"


def _run(engine: SessionEngine, log: Log, dept: str, overrides: dict[str, Any]) -> list[str]:
    pack = _REPO.pack(dept)
    asked: list[str] = []
    for _ in range(80):
        state = engine.replay(log.events)
        if state.screen != "question":
            break
        item_id = state.question["item_id"]
        asked.append(item_id)
        log.answer(item_id, _default(pack, item_id, overrides))
    return asked


# --------------------------------------------------------------------------- M5


def test_m5_the_answered_number_is_never_another_items() -> None:
    assert answered_number(6, 6) and answered_number(6.0, 6)
    assert not answered_number(70, 6)
    assert not answered_number(True, 1) and not answered_number("6", 6)
    # The rules read nothing else from the reply (the r9 regression came through a number fact).
    specs = [s for s in _specs("dahiliye") if s["item_id"] != "weight_loss_kg"]
    found = reply_facts_from_text("6 kilo, basta dedim", specs, answered="weight_loss_kg")
    assert all(i != "weight_kg" for i, _, _ in found)


@pytest.mark.parametrize(
    ("value", "age", "pediatric", "ok"),
    [
        (6, None, False, False),  # an adult department, no age told: an adult
        (6, 45, False, False),
        (ADULT_WEIGHT_MIN_KG - 1, 18, False, False),
        (ADULT_WEIGHT_MIN_KG, 18, False, True),
        (72, 61, False, True),
        (16, 4, True, True),  # a child
        (16, None, True, True),
        ("x", 45, False, True),  # not a number: the engine decides
    ],
)
def test_m5_body_weight_floor_by_age(value: Any, age: Any, pediatric: bool, ok: bool) -> None:
    assert weight_plausible(value, age, pediatric) is ok


# --------------------------------------------------------------------------- M7


def test_m7_occasional_painkiller_is_no_regular_use_kept_for_staff() -> None:
    found = _meds("agri kesici iciyom arada", "ortopedi")
    assert found["current_medicines"] == "yes"  # pack revision 15, sign-off item 24 (reverses R7-m5)
    assert found["medicine_list"] == f"{OCCASIONAL_NOTE}: ağrı kesici"


def test_m7_regular_and_occasional_together() -> None:
    found = _meds("her gün aspirin içiyorum, ağrı kesici de arada içiyorum", "dahiliye")
    assert found["current_medicines"] == "yes"
    assert "aspirin" in found["medicine_list"] and f"{OCCASIONAL_NOTE}: ağrı kesici" in found["medicine_list"]


def test_m7_one_off_antipyretic_is_not_regular_use() -> None:
    child = _meds("ateş düşürücü şurup verdim", "pediatri", pediatric=True)
    assert child == {"antipyretic_given": "yes"}
    codes = {i for i in _REPO.pack("pediatri").items}
    assert "antipyretic_given" in codes  # an existing pack item only
    adult = _meds("ateş düşürücü verdim", "dahiliye")
    assert "current_medicines" not in adult


def test_m7_regular_use_still_reads_yes() -> None:
    assert _meds("her gün aspirin içiyom", "dahiliye")["current_medicines"] == "yes"


# --------------------------------------------------------------------------- M9


def test_m9_told_aura_in_a_woman_plans_hormonal_contraception(engine: SessionEngine) -> None:
    facts = [
        _fact("c", "chief_complaint", "baş ağrısı"),
        _fact("h", "headache_present", "yes"),
        _fact("a", "aura_present", "yes"),
    ]
    log = _log("noroloji", facts)
    log.add("narrative_finished", reason="patient_done")
    asked = _run(engine, log, "noroloji", {"sex": "kadin", "age_years": 29})
    assert "hormonal_contraception" in asked
    pack = _REPO.pack("noroloji")
    at = asked.index("hormonal_contraception")
    # Asked as soon as the red flags and T0 questions are done, before the optional questions.
    assert all(pack.items[i].tier == "T0" or pack.items[i].red_flag for i in asked[:at])
    state = engine.replay(log.events)
    # P2: the told aura is still a pending fact, never an answer or a triage input.
    assert "aura_present" not in state.answers
    assert "aura_present" in {f["item_id"] for f in state.pending_confirmations}
    assert engine.replay(log.events) == state  # P15


def test_m9_no_aura_no_contraception(engine: SessionEngine) -> None:
    log = _log(
        "noroloji", [_fact("c", "chief_complaint", "baş ağrısı"), _fact("h", "headache_present", "yes")]
    )
    log.add("narrative_finished", reason="patient_done")
    asked = _run(engine, log, "noroloji", {"sex": "kadin", "age_years": 29})
    assert "hormonal_contraception" not in asked
    log = _log("noroloji", [_fact("c", "chief_complaint", "x"), _fact("a", "aura_present", "yes")])
    log.add("narrative_finished", reason="patient_done")
    assert "hormonal_contraception" not in _run(engine, log, "noroloji", {"sex": "erkek", "age_years": 29})


# --------------------------------------------------------------------------- M10


def test_m10_child_ear_pulling_and_cough() -> None:
    found = _cues("oğlumun 3 gündür ateşi var, kulağını çekiştiriyor, öksürüyor da", "pediatri", True)
    assert found["ear_pain"] == "yes" and found["cough"] == "yes"
    assert _cues("kulağını tutuyor sürekli", "pediatri", True)["ear_pain"] == "yes"
    assert "cough" not in _cues("öksürük yok", "pediatri", True)
    assert "cough" not in _cues("öksürük şurubu verdim", "pediatri", True)


@pytest.mark.parametrize(
    ("text", "years"),
    [
        ("kirk senedur sigara iciyom", 40),
        ("40 yıldur sigara içerum, tansiyonum var", 40),
        ("20 yıldır sigara içiyorum", 20),
        ("sigarayı 5 yıl önce bıraktım", None),
        ("2 yıldır şekerim var", None),
        ("babam 40 yıldır sigara içiyor", None),
    ],
)
def test_m10_smoking_years(text: str, years: int | None) -> None:
    assert _cues(text, "kardiyoloji").get("smoking_years") == years


def test_m10_chest_pain_minutes_and_ranges() -> None:
    found = _cues("merdivende göğsüm sıkışıyor, durunca 5 dakikada geçiyor", "kardiyoloji")
    assert found["cp_duration"] == 5
    # A range is never collapsed to one end: the question asks it.
    assert "cp_duration" not in _cues("göğsüm sıkışıyor, bir iki dakikada geçiyor", "kardiyoloji")
    assert "cp_duration" not in _cues("göğsüm sıkışıyor, 5-10 dakikada geçiyor", "kardiyoloji")
    # No chest pain told: the minutes are someone else's symptom.
    assert "cp_duration" not in _cues("nefesim daralıyor, 5 dakikada geçiyor", "kardiyoloji")


@pytest.mark.parametrize(
    ("text", "told"),
    [
        ("şekerim var, metformin içiyorum", True),
        ("şeker hastasıyım", True),
        ("diyabetim var", True),
        ("şekerim yükseldi", False),
        ("babam şeker hastası", False),
        ("şeker hastalığım yok", False),
    ],
)
def test_m10_known_diabetes_from_the_story(text: str, told: bool) -> None:
    assert (_cues(text, "dahiliye").get("diabetes") == "yes") is told


def test_m10_antidiabetic_medicine_implies_diabetes(engine: SessionEngine) -> None:
    assert {"antidiabetic"} <= medicine_classes("metformin kullanıyorum", LEX)
    assert DIABETES_CLASSES & medicine_classes("insülin yapıyorum", LEX)
    assert _meds("her gün metformin kullanıyom", "dahiliye")["diabetes"] == "yes"
    # The told derivation from a medicine list the API read with the lexicon: pending, checked.
    state = _state(engine, "dahiliye", [_fact("c", "chief_complaint", "halsizlik")])
    found = {
        i: (v, s)
        for i, v, s in told_derivations(_REPO.pack("dahiliye"), state, {"medicine_list": {"antidiabetic"}})
    }
    assert found["diabetes"] == ("yes", "medicine_list")
    none = told_derivations(_REPO.pack("dahiliye"), state, {"medicine_list": {"analgesic"}})
    assert all(i != "diabetes" for i, _, _ in none)
    # Never over a told or answered diabetes.
    state = _state(engine, "dahiliye", [_fact("c", "chief_complaint", "x")], {"diabetes": "no"})
    assert all(
        i != "diabetes"
        for i, _, _ in told_derivations(_REPO.pack("dahiliye"), state, {"medicine_list": {"insulin"}})
    )


def test_m10_alert_questions_and_fears_tell_no_flag() -> None:
    cues = [("felc",), ("dilim", "dolas")]
    assert alert_fact_from_narrative("dilim dolaştı sabah", "sudden_speech_difficulty", cues) is not None
    assert alert_fact_from_narrative("felç mi bu?", "sudden_one_side_weakness", cues) is None
    assert alert_fact_from_narrative("felç olmaktan korkuyorum", "sudden_one_side_weakness", cues) is None


def test_m10_told_onset_keeps_its_amount_on_the_summary(engine: SessionEngine) -> None:
    weeks = [{"item_id": "onset_unit", "value": "hafta"}, {"item_id": "onset_amount", "value": 3}]
    state = _state(engine, "genel", [_fact("o", "onset", "weeks", weeks), _fact("c", "chief_complaint", "x")])
    summary = engine.staff_summary(state)
    [row] = [i for s in summary["sections"] for i in s["items"] if i["item_id"] == "onset"]
    assert row["status"] == "told_unconfirmed" and "3 hafta önce" in row["value_tr"]
    # A later turn disagreed: the told display keeps the first clause's amount.
    log = _log("genel", [_fact("o1", "onset", "weeks", weeks)], turns=2)
    log.add("narrative_submitted", text_ref="t2", source="typed")
    log.add("facts_extracted", text_ref="t2", source="typed", facts=[_fact("o2", "onset", "today")])
    state = engine.replay(log.events)
    assert told_related_from_pending(state.pending_confirmations)["onset"] == {
        "onset_unit": "hafta",
        "onset_amount": 3,
    }
    summary = engine.patient_summary(state)
    [row] = [i for s in summary["sections"] for i in s["items"] if i["item_id"] == "onset"]
    assert "3 hafta önce" in row["value_tr"]


def test_m10_summary_without_related_reads_the_bucket() -> None:
    pack = _REPO.pack("genel")
    out = build_patient_summary(pack, ["onset"], {}, [], [], "GREEN", told={"onset": "weeks"})
    [row] = [i for s in out["sections"] for i in s["items"] if i["item_id"] == "onset"]
    assert row["value_tr"].endswith("Birkaç hafta önce")


# --------------------------------------------------------------------------- m1


def test_m1_chronic_conditions_leave_the_general_question_asked(engine: SessionEngine) -> None:
    # Decision table E8 (clinical owner): the department's list never states the general question.
    def derived(answers: dict[str, Any]) -> dict[str, Any]:
        state = _state(engine, "dahiliye", [_fact("c", "chief_complaint", "x")], answers)
        return {i: v for i, v, _ in told_derivations(_REPO.pack("dahiliye"), state)}

    assert "chronic_illness" not in derived({"chronic_conditions": ["none"]})
    assert "chronic_illness" not in derived({"chronic_conditions": ["kidney"]})


def test_m1_told_vomiting_is_kusma_among_digestive_complaints(engine: SessionEngine) -> None:
    state = _state(engine, "dahiliye", [_fact("c", "chief_complaint", "x")], {"dka_vomiting": "yes"})
    found = {i: v for i, v, _ in told_derivations(_REPO.pack("dahiliye"), state)}
    if "digestive_symptoms" in state.active_items:
        assert found["digestive_symptoms"] == ["vomiting"]
    codes = {o.code for o in _REPO.pack("dahiliye").items["digestive_symptoms"].options}
    assert "vomiting" in codes


def test_m1_pain_sites_with_a_leg_still_imply_the_back(engine: SessionEngine) -> None:
    state = _state(engine, "ortopedi", [_fact("s", "pain_sites", ["bel", "sag_bacak"])])
    found = {i: v for i, v, _ in told_derivations(_REPO.pack("ortopedi"), state, signed=_ORTO_SIGNED)}
    assert found["pain_location"] == "back"


# --------------------------------------------------------------------------- m5


def test_m5_progress_counts_questions_and_moves_smoothly(engine: SessionEngine) -> None:
    facts = [
        _fact("c", "chief_complaint", "baş ağrısı"),
        _fact("h", "headache_present", "yes"),
        _fact("a", "aura_present", "yes"),
        _fact("m", "aura_minutes", 20),
    ]
    log = _log("noroloji", facts)
    log.add("narrative_finished", reason="patient_done")
    pack = _REPO.pack("noroloji")
    totals: list[int] = []
    answered: list[int] = []
    for _ in range(60):
        state = engine.replay(log.events)
        if state.screen != "question":
            break
        totals.append(state.progress["estimated_total"])
        answered.append(state.progress["answered"])
        assert state.progress["told"] >= 0
        item_id = state.question["item_id"]
        log.answer(item_id, _default(pack, item_id, {"sex": "kadin", "age_years": 29}))
    # One answer moves the count by at most one; the total by at most two per event (two events).
    assert all(b - a <= 1 for a, b in zip(answered, answered[1:], strict=False))
    assert all(abs(b - a) <= 4 for a, b in zip(totals, totals[1:], strict=False))
    assert all(t > a for t, a in zip(totals, answered, strict=False))
    first = engine.replay(_log("noroloji", facts).add("narrative_finished", reason="patient_done").events)
    assert first.progress["told"] >= 2  # the told facts are counted on their own, not as questions


# --------------------------------------------------------------------------- m6


def test_m6_almost_every_day_is_about_25_days() -> None:
    found = _cues("nerdeyse her gün ağrı kesici içiyorum", "noroloji", before="başım ağrıyor")
    assert found["analgesic_days_month"] == ALMOST_EVERY_DAY
    found = _cues("her gün ağrı kesici içiyorum", "noroloji", before="başım ağrıyor")
    assert found["analgesic_days_month"] == 30


@pytest.mark.parametrize(
    "text",
    ["çok korkuyorum bu tümör mü??", "bu tümör mü??", "bu tumormu acaba", "kanser olmasın"],
)
def test_m6_fears_reach_the_staff_concerns(text: str) -> None:
    assert concerns_from_narrative(text)


def test_m6_aura_minutes_range_is_never_collapsed() -> None:
    found = _cues("gözümde şimşekler çakıyor bir iki dakika", "noroloji", before="başım ağrıyor")
    assert found.get("aura_present") == "yes" and "aura_minutes" not in found
