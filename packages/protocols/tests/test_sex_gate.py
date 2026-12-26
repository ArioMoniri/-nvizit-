"""Owner bug of 2026-12-26 (relayed by the orchestrator): "should not ask it for men at all, now it asks
sometimes." When the appointment service says male (flow 2, the pod) or the patient answered «Erkek», the
pregnancy question, its re-ask and every question only a pregnancy opens are never asked, never checked at
the end and never answered; a man's words of a pregnancy reach the staff line only.

The paths that leaked before (each a test below):

- m1: a story fact ``sex`` "kadin" ("hamileyim" read as a woman's, a parent's "kızım") overrode the
  appointment's "erkek" at the end check, and the pregnancy question followed;
- m2: a story fact ``pregnancy`` "yes" was checked at the end, its "Evet" opened the obstetric history
  (gravida, parite …), the week and, in kadın doğum, the obstetric red flags (no trigger reads the sex);
- m3: a told week or obstetric red flag alone was checked at the end;
- m4: a reply stating a pregnancy, the model's or the rules', the same;
- m5: a man who answers «Erkek» after telling a pregnancy (flow 1) kept the pending pregnancy fact;
- m6: nothing refused a question or an answer of those items for a man.
"""

from __future__ import annotations

from typing import Any

import pytest
from conftest import REPO_PACKS
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols.sex_gate import pregnancy_items
from onvizit_protocols.understand import pregnancy_said

REG = PackRegistry.load(REPO_PACKS)
ENGINE = SessionEngine(REG)
DEPARTMENTS = sorted(d.code for d in REG.departments())
WORDS = "Eşim hamile, ben de çok yoruldum"


def _fact(item_id: str, value: Any, n: int = 0, **extra: Any) -> dict[str, Any]:
    return {
        "fact_id": f"{item_id}-{n}",
        "item_id": item_id,
        "value": value,
        "spans": [{"start": 0, "end": 5}],
        **extra,
    }


def _safe(question: dict[str, Any]) -> Any:
    kind = question["kind"]
    if question["item_id"] == "pregnancy_stated_verify":
        return "yes"  # he confirms his own statement (the note stays)
    if kind == "yes_no":
        return "no"
    if kind == "single_choice":
        return question["options"][0]["code"]
    if kind == "multi_choice":
        return [question["options"][0]["code"]]
    if kind in ("number", "scale"):
        return question.get("min") if question.get("min") is not None else 1
    return "txt-1"


def _pod(department: str, facts: list[dict[str, Any]], reply: list[dict[str, Any]] | None = None) -> Log:
    log = Log()
    log.add("session_started", department_booked=department, language="tr", flow=2)
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code=department)
    log.add("identity_verified", age_years=30, sex="erkek")
    log.add("narrative_submitted", text_ref="narr-1", source="typed")
    log.add("facts_extracted", facts=facts, yellow_review=[])
    return log


def _finish(log: Log, reply: list[dict[str, Any]] | None = None) -> tuple[Any, list[str], list[str]]:
    """Answer every question and confirm every check; ``reply`` is told with the second answer."""
    state = ENGINE.replay(log.events)
    asked: list[str] = []
    checked: list[str] = []
    for _ in range(250):
        if state.screen == "confirm":
            for fact in state.pending_confirmations:
                checked.append(fact["item_id"])
                log.add("fact_decided", fact_id=fact["fact_id"], decision="confirm")
        elif state.screen == "question":
            item = ENGINE.static_next(state)
            if item is None:
                break
            item_id = item if isinstance(item, str) else item["item_id"]
            asked.append(item_id)
            log.add("question_presented", item_id=item_id, chosen_by="static")
            log.add("answer_recorded", item_id=item_id, value=_safe(ENGINE.replay(log.events).question))
            if reply and len(asked) == 2:
                log.add("facts_extracted", origin="reply", text_ref="r1", facts=reply, yellow_review=[])
        else:
            break
        state = ENGINE.replay(log.events)
    return state, asked, checked


STORIES = {
    "m1_sex_kadin": [_fact("sex", "kadin")],
    "m2_pregnancy": [_fact("pregnancy", "yes"), _fact("sex", "kadin")],
    "m3_week": [_fact("gestation_weeks", 24)],
    "m3_bleeding": [_fact("preg_vaginal_bleeding", "yes")],
}


@pytest.mark.parametrize("department", DEPARTMENTS)
@pytest.mark.parametrize("story", sorted(STORIES))
def test_m1_m3_a_mans_story_never_opens_a_pregnancy_question(department: str, story: str) -> None:
    pack = REG.pack(department)
    facts = [f for f in STORIES[story] if f["item_id"] in pack.items]
    if not facts:
        pytest.skip("no such item in this pack")
    state, asked, checked = _finish(_pod(department, facts))
    excluded = pregnancy_items(pack)
    assert not excluded & set(asked), f"asked a man: {sorted(excluded & set(asked))}"
    assert not (excluded | {"sex"}) & set(checked), f"checked with a man: {checked}"
    assert state.answers["sex"]["value"] == "erkek" and state.answers["sex"]["source"] == "appointment"
    assert not excluded & set(state.answers)


@pytest.mark.parametrize("department", DEPARTMENTS)
def test_m4_a_mans_reply_reaches_the_staff_line_only(department: str) -> None:
    pack = REG.pack(department)
    if not {"pregnancy", "pregnancy_stated_outside"} <= set(pack.items):
        pytest.skip("no pregnancy item or staff line (paediatrics)")
    reply = [
        _fact(
            "pregnancy",
            "yes",
            9,
            told_part="restated",
            related=[{"item_id": "pregnancy_stated_outside", "value": WORDS}],
        ),
        *([_fact("gestation_weeks", 24, 9)] if "gestation_weeks" in pack.items else []),
    ]
    state, asked, checked = _finish(_pod(department, []), reply)
    excluded = pregnancy_items(pack)
    assert not excluded & set(asked) and not excluded & set(checked)
    assert "pregnancy" not in state.answers
    assert state.answers["pregnancy_stated_outside"]["value"] == WORDS
    assert {"reason": "male_patient"}.items() <= next(
        r for r in state.rejected_events if r.get("reason") == "male_patient"
    ).items()


def test_m5_a_man_who_answers_erkek_after_telling_a_pregnancy_is_never_checked_on_it() -> None:
    log = Log()
    log.add("session_started", department_booked="dahiliye", language="tr", flow=1)
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="dahiliye")
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=1, time_cap_s=600)
    log.add("facts_extracted", text_ref="t1", source="typed", facts=[_fact("pregnancy", "yes")])
    log.answer("sex", "erkek")
    log.answer("age_years", 30)
    state, asked, checked = _finish(log)
    excluded = pregnancy_items(REG.pack("dahiliye"))
    assert not excluded & set(asked) and "pregnancy" not in checked and "pregnancy" not in state.answers


def test_m6_a_question_or_an_answer_of_a_pregnancy_item_is_refused_for_a_man() -> None:
    log = _pod("kadin_dogum", [])
    log.add("question_presented", item_id="pregnancy", chosen_by="static")
    log.add("answer_recorded", item_id="preg_vaginal_bleeding", value="yes")
    state = ENGINE.replay(log.events)
    assert [r["reason"] for r in state.rejected_events[-2:]] == ["male_patient", "male_patient"]
    assert (
        "preg_vaginal_bleeding" not in state.answers and state.staff_triage["clinical_severity"] == "non_red"
    )


def test_the_items_never_put_to_a_man_are_read_from_the_pack() -> None:
    excluded = pregnancy_items(REG.pack("kadin_dogum"))
    assert {"pregnancy", "gestation_weeks", "pregnancy_confirmed"} <= excluded
    assert {"preg_vaginal_bleeding", "obs_severe_headache_vision"} <= excluded
    # The staff lines are how a man's words are kept: never excluded.
    assert not {"pregnancy_stated_outside", "pregnancy_stated_later"} & excluded
    # Nothing a man is asked anyway.
    assert not {"sex", "age_years", "chief_complaint", "allergies"} & excluded
    assert {"gravida", "parite"} <= pregnancy_items(REG.pack("dahiliye"))


def test_a_woman_of_the_pod_is_still_asked_the_pregnancy_question() -> None:
    log = Log()
    log.add("session_started", department_booked="dahiliye", language="tr", flow=2)
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="dahiliye")
    log.add("identity_verified", age_years=30, sex="kadin")
    log.add("narrative_submitted", text_ref="narr-1", source="typed")
    log.add("facts_extracted", facts=[], yellow_review=[])
    _, asked, _ = _finish(log)
    assert "pregnancy" in asked


@pytest.mark.parametrize(
    ("text", "said"),
    [("Eşim hamile", True), ("hamileyim", True), ("26 haftalık gebeyim", True), ("başım ağrıyor", False)],
)
def test_a_mans_words_of_a_pregnancy_are_anyones(text: str, said: bool) -> None:
    assert pregnancy_said(text) is said


# ------------------------------------------------------------------- verifier findings (flow 1, the booth)


def _booth(department: str, facts: list[dict[str, Any]]) -> Log:
    log = Log()
    log.add("session_started", department_booked=department, language="tr", flow=1)
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code=department)
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=1, time_cap_s=600)
    log.add("facts_extracted", text_ref="t1", source="typed", facts=facts)
    return log


def _answer_all(
    log: Log, sex: str, decide: str = "confirm", limit: int = 250
) -> tuple[Any, list[str], list[str]]:
    """The booth's patient: the sex asked is ``sex``, a told check is answered as told, the end check is
    ``decide``d for a told sex and confirmed otherwise."""
    state = ENGINE.replay(log.events)
    asked: list[str] = []
    checked: list[str] = []
    for _ in range(limit):
        if state.screen == "confirm":
            for fact in state.pending_confirmations:
                checked.append(fact["item_id"])
                decision = decide if fact["item_id"] == "sex" else "confirm"
                log.add("fact_decided", fact_id=fact["fact_id"], decision=decision)
        elif state.screen == "question" and state.question:
            q = state.question
            asked.append(q["item_id"])
            if q["item_id"] == "sex":
                value: Any = sex
            elif q["item_id"] == "age_years":
                value = 30
            elif q.get("told"):
                value = q["told"]["value"]
            else:
                value = _safe(q)
            log.answer(q["item_id"], value)
        else:
            break
        state = ENGINE.replay(log.events)
    return state, asked, checked


BOOTH_STORIES = {
    "pregnancy": [_fact("pregnancy", "yes")],
    "pregnancy_bleeding": [_fact("pregnancy", "yes"), _fact("preg_vaginal_bleeding", "yes")],
    "told_erkek": [_fact("sex", "erkek"), _fact("pregnancy", "yes")],
    "gravida": [_fact("gravida", 2)],
}


@pytest.mark.parametrize("department", ["dahiliye", "kadin_dogum", "kardiyoloji"])
@pytest.mark.parametrize("story", sorted(BOOTH_STORIES))
def test_f1_the_booth_asks_the_sex_before_a_told_pregnancy(department: str, story: str) -> None:
    # Verifier F1: the told check came before the sex, and its answers stayed after «Erkek».
    state, asked, checked = _answer_all(_booth(department, BOOTH_STORIES[story]), "erkek")
    excluded = pregnancy_items(REG.pack(department))
    assert not excluded & set(asked), asked
    assert not excluded & set(checked), checked
    assert not excluded & set(state.answers)
    assert state.triage["level"] != "RED"


def test_f1_a_woman_is_asked_the_sex_first_then_her_told_red_flag() -> None:
    log = _booth("kadin_dogum", BOOTH_STORIES["pregnancy_bleeding"])
    state, asked, _ = _answer_all(log, "kadin")
    assert asked[:3] == ["sex", "pregnancy", "preg_vaginal_bleeding"], asked
    assert state.triage["level"] == "RED"


def test_f1_a_told_erkek_corrected_checks_the_pregnancy_after() -> None:
    state, asked, checked = _answer_all(_booth("dahiliye", BOOTH_STORIES["told_erkek"]), "kadin", "reject")
    assert checked[0] == "sex" and "pregnancy" in checked and "sex" in asked
    assert state.answers["pregnancy"]["value"] == "yes"


def test_f2_kadin_dogum_obstetric_history_is_never_put_to_a_man() -> None:
    excluded = pregnancy_items(REG.pack("kadin_dogum"))
    assert {"gravida", "parite", "abortus", "living_children", "father_blood_group"} <= excluded


def test_f6_a_sex_corrected_to_a_womans_restores_her_told_pregnancy() -> None:
    log = _booth("dahiliye", [_fact("pregnancy", "yes")])
    log.answer("sex", "erkek")
    log.answer("sex", "kadin")
    state = ENGINE.replay(log.events)
    told = [f for f in state.pending_confirmations if f["item_id"] == "pregnancy"]
    asked_told = (state.question or {}).get("item_id") == "pregnancy"
    assert told or asked_told


def test_f8_a_summary_edit_of_a_pregnancy_item_is_refused_for_a_man() -> None:
    log = _pod("dahiliye", [])
    log.add("summary_edited", item_id="pregnancy", value="yes")
    state = ENGINE.replay(log.events)
    assert state.rejected_events[-1]["reason"] == "male_patient" and "pregnancy" not in state.answers


# ------------------------------------------------------------------- C-MED gate m3 (someone else's pregnancy)


@pytest.mark.parametrize("department", ["dahiliye", "kadin_dogum", "kardiyoloji"])
@pytest.mark.parametrize(
    "text", ["Eşim hamile, ona da bakılsın", "kızım gebe, 20 haftalık", "annem hamileyken"]
)
def test_cmed_m3_someone_elses_pregnancy_fills_nothing(department: str, text: str) -> None:
    from test_r14_facts import _specs

    from onvizit_protocols.narrative_fill import cue_facts_from_narrative

    cues = {i for i, *_ in cue_facts_from_narrative(text, _specs(department), False, "")}
    assert not cues & (pregnancy_items(REG.pack(department)) | {"sex"}), cues


def test_cmed_m3_the_patients_own_words_do_fill_it() -> None:
    from test_r14_facts import _specs

    from onvizit_protocols.narrative_fill import cue_facts_from_narrative

    cues = {i: v for i, v, *_ in cue_facts_from_narrative("hamileyim", _specs("kadin_dogum"), False, "")}
    assert cues.get("pregnancy") == "yes"


def test_cmed_an_appointment_woman_keeps_her_told_red_flag_at_question_two() -> None:
    # C-MED (sex-first condition): the sex is pinned first only while it is unknown; with the appointment's
    # sex kadın the told pregnancy and its red flag come first, RED at the second question.
    log = Log()
    log.add("session_started", department_booked="kadin_dogum", language="tr", flow=2)
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="kadin_dogum")
    log.add("identity_verified", age_years=30, sex="kadin")
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=1, time_cap_s=600)
    log.add("facts_extracted", text_ref="t1", source="typed", facts=BOOTH_STORIES["pregnancy_bleeding"])
    asked: list[str] = []
    state = ENGINE.replay(log.events)
    while len(asked) < 2 and state.screen == "question" and state.question:
        asked.append(state.question["item_id"])
        log.answer(asked[-1], "yes")
        state = ENGINE.replay(log.events)
    assert asked == ["pregnancy", "preg_vaginal_bleeding"], asked
    # flow 2 records RED (no RED screen): held from the second answer
    assert [m["rule_id"] for m in state.red_marks] == ["r_preg_vaginal_bleeding"]


# ------------------------------------------------------------------- owner ruling: verify once (C-MED v1-v8)


def _verify_visit(answer: Any, *, again: bool = False) -> tuple[Any, list[str], dict[str, Any] | None]:
    """A man of the pod (dahiliye) states «hamileyim» in his second reply (the booth's own-statement fact);
    the check is answered ``answer`` (None: never answered, the visit ends there); ``again``: he says it
    again after the check."""
    log = _pod("dahiliye", [])
    state = ENGINE.replay(log.events)
    asked: list[str] = []
    shown: dict[str, Any] | None = None
    said = again_said = False
    for _ in range(250):
        if state.screen == "confirm":
            for fact in state.pending_confirmations:
                log.add("fact_decided", fact_id=fact["fact_id"], decision="confirm")
        elif state.screen == "question" and state.question:
            q = state.question
            asked.append(q["item_id"])
            if q["item_id"] == "pregnancy_stated_verify":
                shown = q
                if answer is None:
                    break  # no answer: the visit ends there (a timeout); the note stays
                log.answer(q["item_id"], answer)
            else:
                log.answer(q["item_id"], _safe(q))
            note = (state.answers.get("pregnancy_stated_outside") or {}).get("value")
            if not said and len(asked) == 2:
                said = True
                log.add(
                    "facts_extracted",
                    origin="reply",
                    text_ref="r1",
                    yellow_review=[],
                    facts=[
                        _fact(
                            "pregnancy",
                            "yes",
                            9,
                            told_part="restated",
                            related=[{"item_id": "pregnancy_stated_outside", "value": "hamileyim"}],
                        )
                    ],
                )
            elif again and not again_said and "pregnancy_stated_verify" in asked[:-1]:
                again_said = True
                words = f"{note}; hamileyim dedim" if note else "hamileyim dedim"
                log.add(
                    "facts_extracted",
                    origin="reply",
                    text_ref="r2",
                    yellow_review=[],
                    facts=[
                        _fact(
                            "pregnancy",
                            "yes",
                            11,
                            told_part="restated",
                            related=[{"item_id": "pregnancy_stated_outside", "value": words}],
                        )
                    ],
                )
        else:
            break
        state = ENGINE.replay(log.events)
    return state, asked, shown


@pytest.mark.parametrize(("answer", "note"), [("yes", True), ("no", False), ("unknown", True), (None, True)])
def test_v8_a_mans_own_statement_is_checked_once(answer: Any, note: bool) -> None:
    state, asked, shown = _verify_visit(answer)
    assert asked.count("pregnancy_stated_verify") == 1, asked
    assert shown is not None and shown["quote_tr"] == "hamileyim"
    assert shown["text_tr"] == "Hamile olduğunuzu söylediniz; doğru anladım mı?"
    assert not pregnancy_items(REG.pack("dahiliye")) & set(asked)
    assert ("pregnancy_stated_outside" in state.answers) is note
    assert state.answers["sex"]["value"] == "erkek" and "pregnancy" not in state.answers
    assert not state.red_marks


def test_v3_a_repeated_statement_is_never_checked_again() -> None:
    state, asked, _ = _verify_visit("yes", again=True)
    assert asked.count("pregnancy_stated_verify") == 1, asked
    assert "hamileyim dedim" in state.answers["pregnancy_stated_outside"]["value"]


def test_v8_a_woman_never_sees_the_check() -> None:
    _, asked, _ = _finish(_womans_pod())
    assert "pregnancy_stated_verify" not in asked


def _womans_pod() -> Log:
    log = Log()
    log.add("session_started", department_booked="dahiliye", language="tr", flow=2)
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="dahiliye")
    log.add("identity_verified", age_years=30, sex="kadin")
    log.add("narrative_submitted", text_ref="narr-1", source="typed")
    log.add("facts_extracted", facts=[_fact("pregnancy", "yes")], yellow_review=[])
    return log


@pytest.mark.parametrize("sex", ["erkek", "kadin"])
@pytest.mark.parametrize("department", [d.code for d in REG.departments() if "sex" in REG.pack(d.code).items])
def test_an_appointment_sex_is_never_asked_again(department: str, sex: str) -> None:
    """Owner (2026-12-26): the sex is asked only when the appointment has none; erkek or kadın from the
    appointment, it is never put to the patient."""
    log = _pod(department, [])
    log.events[3]["sex"] = sex
    _, asked, _ = _finish(log)
    assert "sex" not in asked
