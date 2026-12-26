"""Flow 2 (the pod; docs/contracts/onprem-v1.md): a session started from an appointment lookup.

Red is only recorded and the interview goes on to its end (owner decision: red is one value in the
database, no staff alert, no stop); what the appointment gave is never asked; the patient hears their
story and decides on it in place of the summary and the signature. A log without ``flow`` is flow 1
and replays as before."""

from __future__ import annotations

from typing import Any

import pytest
from conftest import REPO_PACKS
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine

REG = PackRegistry.load(REPO_PACKS)
ENGINE = SessionEngine(REG)
SHA = "a" * 64
RED_RULES = [(d.code, rule.id) for d in REG.departments() for rule in REG.pack(d.code).red_rules]


def start(department: str = "dahiliye", flow: int | None = 2, **identity: Any) -> Log:
    log = Log()
    fields: dict[str, Any] = {"department_booked": department, "language": "tr"}
    if flow is not None:
        fields["flow"] = flow
    log.add("session_started", **fields)
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code=department)
    if flow == 2:
        log.add("identity_verified", **(identity or {"age_years": 47, "sex": "kadin"}))
    log.add("narrative_submitted", text_ref="narr-1", source="typed")
    log.add("facts_extracted", facts=[], yellow_review=[])
    return log


def safe(question: dict[str, Any]) -> Any:
    kind = question["kind"]
    if kind == "yes_no":
        return "no"
    if kind == "single_choice":
        return question["options"][0]["code"]
    if kind == "multi_choice":
        return [question["options"][0]["code"]]
    if kind in ("number", "scale"):
        return question.get("min") if question.get("min") is not None else 1
    return "txt-1"


def step(log: Log, state: Any, asked: list[str]) -> Any:
    """One step in the engine's static order: the next question answered, or the end check confirmed."""
    if state.screen == "confirm":
        for fact in state.pending_confirmations:
            log.add("fact_decided", fact_id=fact["fact_id"], decision="confirm")
        return ENGINE.replay(log.events)
    item = ENGINE.static_next(state)
    assert item is not None
    item_id = item if isinstance(item, str) else item["item_id"]
    asked.append(item_id)
    log.add("question_presented", item_id=item_id, chosen_by="static")
    question = ENGINE.replay(log.events).question
    log.add("answer_recorded", item_id=item_id, value=safe(question))
    return ENGINE.replay(log.events)


def finish(log: Log, limit: int = 200) -> Any:
    """Answer every question the engine still has and pass the end check."""
    state = ENGINE.replay(log.events)
    asked: list[str] = []
    while state.screen in ("question", "confirm") and len(asked) < limit:
        state = step(log, state, asked)
    return state, asked


def test_what_the_appointment_gave_is_an_answer_and_is_never_asked() -> None:
    log = start()
    state = ENGINE.replay(log.events)
    assert state.flow == 2 and state.screen == "question"
    assert state.answers["age_years"]["value"] == 47 and state.answers["sex"]["value"] == "kadin"
    assert state.answers["age_years"]["source"] == "appointment"
    assert not {"age_years", "sex"} & set(state.eligible)
    state, asked = finish(log)
    assert not {"age_years", "sex"} & set(asked)
    assert state.rejected_events == []


def test_the_prefilled_sex_and_age_still_open_the_pregnancy_question() -> None:
    _, asked = finish(start("dahiliye", age_years=30, sex="kadin"))
    assert "pregnancy" in asked
    _, asked = finish(start("dahiliye", age_years=30, sex="erkek"))
    assert "pregnancy" not in asked


def test_an_age_outside_the_pack_is_passed_over_and_not_asked() -> None:
    log = start("pediatri", age_years=40, sex="erkek")
    state = ENGINE.replay(log.events)
    assert "age_years" not in state.answers and "age_years" in state.skipped
    _, asked = finish(log)
    assert "age_years" not in asked


def test_identity_verified_is_recorded_in_flow_1_too() -> None:
    """Gap (b), owner 2026-12-26: the booth's bound appointment gives the age and the sex as in flow 2."""
    log = start(flow=1)
    log.add("identity_verified", age_years=47, sex="kadin")
    state = ENGINE.replay(log.events)
    assert state.answers["age_years"]["value"] == 47 and state.answers["age_years"]["source"] == "appointment"
    assert state.answers["sex"]["value"] == "kadin"
    _, asked = finish(log)
    assert "age_years" not in asked and "sex" not in asked


def test_red_is_recorded_and_the_interview_continues_to_its_end() -> None:
    log = start().answer("severe_bleeding", "yes")
    state = ENGINE.replay(log.events)
    # Nothing the patient is shown changes: no RED screen, no script, no level, the questions go on.
    assert state.screen == "question" and state.red is None and state.red_core is None
    # Owner decision 145: the pod has no level; its severity is ``staff_triage``.
    assert state.triage == {"level": None, "rules_fired": [], "yellow_review": []}
    assert state.eligible and state.stop is False
    marks = state.red_marks
    assert [m["rule_id"] for m in marks] and "severe_bleeding" in marks[0]["items"]
    assert marks[0]["seq"] == log.events[-1]["seq"] and marks[0]["at"] == log.events[-1]["at"]
    state, asked = finish(log)
    assert state.screen == "story" and asked
    assert [m["rule_id"] for m in state.red_marks][: len(marks)] == [m["rule_id"] for m in marks]


def test_the_same_answers_end_the_questions_in_flow_1() -> None:
    for flow in (1, None):
        state = ENGINE.replay(start(flow=flow).answer("severe_bleeding", "yes").events)
        assert state.flow == 1 and state.screen == "red" and state.red is not None
        assert state.triage["level"] == "RED" and state.red_marks == [] and state.eligible == []


def test_red_stays_recorded_when_the_answer_is_corrected() -> None:
    log = start().answer("severe_bleeding", "yes")
    first = ENGINE.replay(log.events).red_marks
    log.add("summary_edited", item_id="severe_bleeding", value="no")
    state = ENGINE.replay(log.events)
    assert state.answers["severe_bleeding"]["value"] == "no"
    assert state.red_marks == first and state.screen == "question"


@pytest.mark.parametrize(("department", "rule_id"), RED_RULES)
def test_every_signed_red_rule_marks_and_never_stops(department: str, rule_id: str) -> None:
    """One case per RED rule of every pack: its condition met through recorded answers gives a mark at
    that event and leaves the questions open."""
    from onvizit_protocols.triage import evaluate_predicate

    pack = REG.pack(department)
    rule = next(r for r in pack.red_rules if r.id == rule_id)
    values = _satisfying(pack, rule.when)
    if values is None:
        pytest.skip("no single-answer assignment found for this rule's condition")
    if any(pack.is_derived(item_id) for item_id in values):
        # A derived item is recorded only from its source answer's words (r_cp_told_20min_onset_unknown
        # reads cp_told_20min: test_told_duration_check covers its mark).
        pytest.skip("reads a derived item, never answered directly")
    assert evaluate_predicate(rule.when, values)
    log = start(department, age_years=None, sex=None)
    for item_id, value in values.items():
        log.add("summary_edited", item_id=item_id, value=value)  # ignored until answered
        log.add("answer_recorded", item_id=item_id, value=value)
    state = ENGINE.replay(log.events)
    assert rule_id in [m["rule_id"] for m in state.red_marks]
    assert state.red is None and state.screen not in ("red", "red_core")
    assert state.triage["level"] is None and state.staff_triage["clinical_severity"] == "red"


def _satisfying(pack: Any, predicate: Any) -> dict[str, Any] | None:
    """Answers that satisfy ``predicate``: found by trying, for each item it reads, the values the item
    takes (small packs, small rules; a rule this search cannot satisfy is skipped, not failed)."""
    import itertools

    from onvizit_protocols.triage import evaluate_predicate

    items: list[str] = []

    def walk(p: Any) -> None:
        for child in [*(p.all_ or []), *(p.any_ or [])]:
            walk(child)
        if getattr(p, "not_", None) is not None:
            walk(p.not_)
        if p.item is not None and p.item not in items:
            items.append(p.item)

    walk(predicate)
    choices: list[list[Any]] = []
    for item_id in items:
        item = pack.items.get(item_id)
        if item is None:
            return None
        if item.kind == "yes_no":
            choices.append(["yes", "no", "unknown"] if item.allow_unknown else ["yes", "no"])
        elif item.kind == "single_choice":
            choices.append([o.code for o in item.options])
        elif item.kind == "multi_choice":
            choices.append([[o.code] for o in item.options])
        elif item.kind in ("number", "scale"):
            low = int(item.min if item.min is not None else 0)
            high = int(item.max if item.max is not None else low + 200)
            choices.append(sorted({low, high, (low + high) // 2, *range(low, min(high, low + 12) + 1)}))
        else:
            return None
    if len(items) > 6:
        return None
    for combo in itertools.product(*choices):
        values = dict(zip(items, combo, strict=True))
        if evaluate_predicate(predicate, values):
            return values
    return None


def test_the_story_decision_ends_the_session_and_an_edit_takes_it_back() -> None:
    log = start()
    state, _ = finish(log)
    assert state.screen == "story" and state.story_decision is None
    log.add("story_decided", decision="approved", story_sha256=SHA)
    state = ENGINE.replay(log.events)
    assert state.screen == "done" and state.story_decision == {"decision": "approved", "story_sha256": SHA}
    # A fact corrected after the patient heard the story: that approval is not of the new story.
    log.add("summary_edited", item_id="severe_bleeding", value="no")
    state = ENGINE.replay(log.events)
    assert state.story_decision is None and state.screen == "story"
    log.add("story_decided", decision="not_approved", story_sha256=SHA)
    assert ENGINE.replay(log.events).screen == "done"


def test_a_story_decision_before_the_questions_end_is_refused() -> None:
    log = start()
    log.add("story_decided", decision="approved", story_sha256=SHA)
    state = ENGINE.replay(log.events)
    assert state.story_decision is None and state.rejected_events[-1]["reason"] == "story_not_ready"
    flow1 = start(flow=1)
    flow1.add("story_decided", decision="approved", story_sha256=SHA)
    assert ENGINE.replay(flow1.events).rejected_events[-1]["reason"] == "story_not_ready"


def test_flow_2_never_shows_the_summary_or_the_signature() -> None:
    log = start()
    seen = set()
    state = ENGINE.replay(log.events)
    while state.screen in ("question", "confirm"):
        state = step(log, state, [])
        seen.add(state.screen)
    assert seen <= {"question", "confirm", "story"} and "story" in seen


def test_no_event_of_flow_2_holds_an_identifier() -> None:
    log = start()
    finish(log)
    for event in log.events:
        assert not {"tc", "first_name", "last_name", "appointment_id", "doctor"} & set(event)


def test_a_planner_item_of_a_module_the_answers_shut_is_never_active() -> None:
    """Site retest 2026-12-22 (v4): kardiyoloji, "no" to chest pain; the planner's chest-pain timing is
    not asked (its module's only opener answered "no"), while a planner item no trigger opens still is."""
    from pathlib import Path

    from onvizit_protocols import PackRegistry
    from onvizit_protocols.frontier import module_shut

    pack = PackRegistry.load(Path(__file__).resolve().parents[3] / "content" / "packs").pack("kardiyoloji")
    assert module_shut(pack, {"chest_pain_present": "no"}, "cp_trigger")
    assert not module_shut(pack, {}, "cp_trigger")  # the opener is still to be asked
    assert not module_shut(pack, {"chest_pain_present": "yes"}, "cp_trigger")
    assert not module_shut(pack, {"chest_pain_present": "no"}, "smoking")  # no trigger opens it


def test_a_planner_item_opened_only_by_a_shut_item_is_shut_too() -> None:
    from pathlib import Path

    from onvizit_protocols import PackRegistry
    from onvizit_protocols.frontier import module_shut

    pack = PackRegistry.load(Path(__file__).resolve().parents[3] / "content" / "packs").pack("kardiyoloji")
    assert module_shut(pack, {"chest_pain_present": "no"}, "cp_relief_rest")
    assert not module_shut(pack, {"chest_pain_present": "yes"}, "cp_relief_rest")
    assert not module_shut(pack, {"chest_pain_present": "yes", "cp_trigger": "exertion"}, "cp_relief_rest")
    assert module_shut(pack, {"chest_pain_present": "yes", "cp_trigger": "rest"}, "cp_relief_rest")


TOLD_DENIED_CASES = [
    (d.code, item_id)
    for d in REG.departments()
    for item_id, item in REG.pack(d.code).items.items()
    if item.red_flag and item.kind == "yes_no"
]


def _gates(code: str) -> list[str]:
    from onvizit_protocols.engine import red_flag_gates

    pack = REG.pack(code)
    return sorted(i for i in red_flag_gates(pack) if not pack.items[i].red_flag)


#: Every red-flag gate that is no red flag itself (kardiyoloji's chest pain opens the chest-pain red flags,
#: site round 5) of every department.
GATE_CASES = [(d.code, item_id) for d in REG.departments() for item_id in _gates(d.code)]


@pytest.mark.parametrize(("department", "item_id"), TOLD_DENIED_CASES)
def test_a_told_red_flag_then_denied_is_marked_non_red_and_named_in_every_department(
    department: str, item_id: str
) -> None:
    """Owner (site retest 2026-12-22, k1/k2b): a red flag the story told as "yes" and the patient then
    answered "no" stays non-red and is marked (``told_denied_marks``) for the staff line and the audit
    entry, for every yes/no red flag of every department."""
    from onvizit_protocols import previsit

    log = start(department)
    log.events[-1]["facts"] = [{"fact_id": "told-1", "item_id": item_id, "value": "yes", "spans": []}]
    log.answer(item_id, "no")
    state = ENGINE.replay(log.events)
    assert [m["item_id"] for m in state.told_denied_marks] == [item_id], (department, item_id)
    assert state.staff_triage["clinical_severity"] == "non_red"
    assert state.staff_triage["told_then_denied"] == [item_id]
    pack = REG.pack(department)
    (entry,) = previsit.told_denied(pack, state.told_denied_marks)
    assert (entry["kind"], entry["item_id"], entry["answer"]) == ("told_denied", item_id, "Hayır")
    assert entry["label"] == pack.items[item_id].label_tr
    (line,) = previsit.told_denied_lines([entry])
    assert line["rule_id"] == f"told_denied_{item_id}" and not line["rule_id"].startswith("y_")
    assert line["text_tr"] == f"Şikâyette anlatıldı: {pack.items[item_id].label_tr}. Soruya yanıtı: hayır."


def test_a_told_red_flag_answered_yes_is_no_told_denied_mark() -> None:
    log = start("dahiliye")
    log.events[-1]["facts"] = [{"fact_id": "t", "item_id": "blood_vomit_stool", "value": "yes", "spans": []}]
    log.answer("blood_vomit_stool", "yes")
    state = ENGINE.replay(log.events)
    assert state.told_denied_marks == [] and state.staff_triage["clinical_severity"] == "red"


def test_the_told_denied_template_is_the_signed_one() -> None:
    """Owner decision 148: the staff line's words are exactly those signed (content/packs/SIGNOFF.md)."""
    import hashlib

    from onvizit_protocols import previsit

    signed = previsit.TOLD_DENIED_SIGNOFF
    assert (signed["role"], signed["at"], signed["decision"]) == ("clinician", "2026-12-22", "148")
    words = previsit.TOLD_DENIED_TEMPLATE_TR.encode("utf-8")
    assert hashlib.sha256(words).hexdigest() == signed["approved_sha256"]
    signoff = (REPO_PACKS / "SIGNOFF.md").read_text(encoding="utf-8")
    assert signed["approved_sha256"] in signoff and previsit.TOLD_DENIED_TEMPLATE_TR in signoff


#: Site round 5 (2026-12-23): the chest pain told in the past, as it comes and goes, or of the heart.
ROUND5_TOLD = [
    "Göğsümde sıkışma oluyor ama şimdi yok, dün akşam oldu",
    "Dün akşam göğsümde baskı oldu, şimdi geçti",
    "Göğsüm ara ara sıkışıyor, şu an yok",
    "Göğsümde yanma oluyor bazen",
    "Kalbimin üstünde sıkışma oluyor",
    "Göğsümde ağırlık vardı, geçti",
    "Göğsüm sıkıştı dün gece",
    "Göğsümde sıkışma olmuştu, şimdi yok",
]
#: A chest pain denied outright is never told (conservative).
ROUND5_DENIED = ["Göğsümde ağrı yok", "Göğsümde sıkışma olmadı", "Göğüs ağrım yok, sadece öksürüyorum"]


def _specs(code: str) -> list[dict[str, Any]]:
    pack = REG.pack(code)
    return [
        {
            "item_id": i,
            "kind": it.kind,
            "red_flag": it.red_flag,
            "label_tr": it.label_tr,
            "derived_from": it.derived_from,
            "options": [{"code": o.code, "text_tr": o.text_tr} for o in it.options],
        }
        for i, it in pack.items.items()
    ]


@pytest.mark.parametrize("text", ROUND5_TOLD)
def test_a_chest_pain_told_in_the_past_then_denied_is_an_oyku_note_not_a_staff_line(text: str) -> None:
    """Round 5's persona and its variants: the story tells the chest pain (cue fill), the patient answers
    "Hayır" to "Göğsünüzde ağrı, baskı ya da sıkışma oluyor mu? Şu anda olmasa bile.". Owner decision 161:
    the chest pain is a gate, not a red flag, so no staff line and no change to severity; the doctor's öykü
    carries the note in decision 148's words."""
    from onvizit_protocols import previsit
    from onvizit_protocols.narrative_fill import cue_facts_from_narrative

    told = {f[0]: f[1] for f in cue_facts_from_narrative(text, _specs("kardiyoloji"))}
    assert told.get("chest_pain_present") == "yes", (text, told)
    log = start("kardiyoloji")
    log.events[-1]["facts"] = [{"fact_id": "t", "item_id": "chest_pain_present", "value": "yes", "spans": []}]
    log.answer("chest_pain_present", "no")
    state = ENGINE.replay(log.events)
    assert state.staff_triage["clinical_severity"] == "non_red"
    assert state.told_denied_marks == [] and state.staff_triage["told_then_denied"] == []
    pack = REG.pack("kardiyoloji")
    assert previsit.told_denied(pack, state.told_denied_marks) == []
    (entry,) = previsit.told_denied_gate(pack, state.told_denied_gate_marks)
    assert set(entry) == {"kind", "item_id", "at"}
    assert (entry["kind"], entry["item_id"]) == ("told_denied_gate", "chest_pain_present")
    story = previsit.with_told_denied_gates("Şikâyet ve seyir: Göğüs ağrısı yok.", pack, [entry])
    assert story == (
        "Şikâyet ve seyir: Göğüs ağrısı yok. Şikâyette anlatıldı: Göğüs ağrısı. Soruya yanıtı: hayır."
    )


@pytest.mark.parametrize(("department", "item_id"), GATE_CASES)
def test_a_told_gate_then_denied_is_an_oyku_note_with_severity_unchanged_in_every_department(
    department: str, item_id: str
) -> None:
    """Owner decision 161, every red-flag gate of every pack (chest pain, pregnancy, ...): told "yes" and
    answered "no" gives no staff-line mark and leaves the severity as the same answers without the story
    would; the öykü note names the gate in decision 148's words."""
    from onvizit_protocols import previsit

    plain = start(department)
    plain.answer(item_id, "no")
    before = ENGINE.replay(plain.events)
    log = start(department)
    log.events[-1]["facts"] = [{"fact_id": "told-1", "item_id": item_id, "value": "yes", "spans": []}]
    log.answer(item_id, "no")
    state = ENGINE.replay(log.events)
    assert state.told_denied_marks == [] and state.staff_triage["told_then_denied"] == []
    assert state.staff_triage["clinical_severity"] == before.staff_triage["clinical_severity"]
    assert state.staff_triage["rules_fired"] == before.staff_triage["rules_fired"]
    assert [m["item_id"] for m in state.told_denied_gate_marks] == [item_id], (department, item_id)
    pack = REG.pack(department)
    (entry,) = previsit.told_denied_gate(pack, state.told_denied_gate_marks)
    note = f"Şikâyette anlatıldı: {pack.items[item_id].label_tr}. Soruya yanıtı: hayır."
    story = previsit.with_told_denied_gates("Şikâyet ve seyir: x.\nÖzgeçmiş: y.", pack, [entry])
    assert story.splitlines() == [f"Şikâyet ve seyir: x. {note}", "Özgeçmiş: y."]
    assert previsit.with_told_denied_gates("", pack, [entry]) == f"Şikâyet ve seyir: {note}"


def test_a_told_gate_answered_yes_or_not_told_is_no_gate_mark() -> None:
    """A gate answered "yes", or denied without the story telling it, is no öykü note."""
    log = start("kardiyoloji")
    log.events[-1]["facts"] = [{"fact_id": "t", "item_id": "chest_pain_present", "value": "yes", "spans": []}]
    log.answer("chest_pain_present", "yes")
    assert ENGINE.replay(log.events).told_denied_gate_marks == []
    log = start("kardiyoloji")
    log.answer("chest_pain_present", "no")
    assert ENGINE.replay(log.events).told_denied_gate_marks == []


@pytest.mark.parametrize("text", ROUND5_DENIED)
def test_a_chest_pain_denied_outright_is_never_told(text: str) -> None:
    from onvizit_protocols.narrative_fill import cue_facts_from_narrative

    told = {f[0]: f[1] for f in cue_facts_from_narrative(text, _specs("kardiyoloji"))}
    assert told.get("chest_pain_present") != "yes", (text, told)
