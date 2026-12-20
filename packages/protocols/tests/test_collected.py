"""The patient's live "collected information" panel (``SessionEngine.collected``): what the booth has
written down so far, per summary section, with a status per item. Display only: it reads the same
state as the patient summary and never changes it, nor triage (P2); equal logs give equal panels (P15)."""

from __future__ import annotations

from typing import Any

import pytest
from conftest import REPO_PACKS
from eventlog import Log

from onvizit_protocols import EngineState, PackRegistry, SessionEngine
from onvizit_protocols.summary import COLLECTED_STATUSES

DEPT = "gastroenteroloji"
#: The panel-only fields of the engine state (display only; they may differ with the preview off).
PANEL_ONLY = {"panel_upcoming", "panel_before"}


@pytest.fixture(scope="module")
def engine() -> SessionEngine:
    return SessionEngine(PackRegistry.load(REPO_PACKS))


def _fact(fid: str, item: str, value: Any) -> dict[str, Any]:
    return {"fact_id": fid, "item_id": item, "value": value, "spans": [{"start": 0, "end": 4}]}


def _story(language: str = "tr", facts: list[dict[str, Any]] | None = None) -> Log:
    log = Log()
    log.add("session_started", department_booked=DEPT, language=language)
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code=DEPT)
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=4, time_cap_s=600)
    log.add(
        "facts_extracted",
        text_ref="t1",
        source="typed",
        facts=facts
        if facts is not None
        else [
            _fact("f1", "chief_complaint", "karnım ağrıyor"),
            _fact("f2", "current_medicines", "yes"),
        ],
    )
    log.add("narrative_finished", reason="patient_done")
    return log


def _items(collected: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {i["item_id"]: i for s in collected["sections"] for i in s["items"]}


def _answer_until_stop(engine: SessionEngine, log: Log, limit: int = 80) -> EngineState:
    state = engine.replay(log.events)
    for _ in range(limit):
        if state.screen != "question":
            break
        q = state.question
        assert q is not None
        kind = q["kind"]
        value: Any = {
            "yes_no": "no",
            "single_choice": q["options"][0]["code"] if q["options"] else None,
            "multi_choice": [q["options"][0]["code"]] if q["options"] else None,
            "number": q["min"] if q["min"] is not None else 1,
            "scale": q["min"] if q["min"] is not None else 1,
        }.get(kind, "Ek bilgim yok.")
        log.answer(q["item_id"], value)
        state = engine.replay(log.events)
    return state


def test_story_facts_are_to_check_and_the_question_is_asking(engine: SessionEngine) -> None:
    state = engine.replay(_story().events)
    assert state.screen == "question"
    collected = engine.collected(state)
    assert collected is not None
    items = _items(collected)
    assert items["chief_complaint"]["status"] == "to_check"
    assert items["chief_complaint"]["value_tr"] == "karnım ağrıyor"
    assert items["current_medicines"]["status"] == "to_check"
    assert items["current_medicines"]["value_tr"] == "Evet"
    asking = [i for i in items.values() if i["status"] == "asking"]
    assert [i["item_id"] for i in asking] == [state.question["item_id"]]  # type: ignore[index]
    assert asking[0]["value_tr"] is None
    assert any(i["status"] == "upcoming" for i in items.values())
    assert not any(i["status"] == "done" for i in items.values())
    assert {i["status"] for i in items.values()} <= set(COLLECTED_STATUSES)


def test_sections_follow_the_summary_sections_in_pack_order(engine: SessionEngine) -> None:
    state = _answer_until_stop(engine, _story())
    pack = engine.registry.pack(DEPT)
    order = [s.id for s in pack.sections]
    ids = [s["section_id"] for s in engine.collected(state)["sections"]]  # type: ignore[index]
    assert ids == sorted(ids, key=order.index)
    summary_titles = {s["section_id"]: s["title_tr"] for s in engine.patient_summary(state)["sections"]}
    for s in engine.collected(state)["sections"]:  # type: ignore[index]
        if s["section_id"] in summary_titles:
            assert s["title_tr"] == summary_titles[s["section_id"]]


def test_answer_is_done_with_the_summary_value_and_skip_is_skipped(engine: SessionEngine) -> None:
    log = _story()
    state = engine.replay(log.events)
    first = state.question["item_id"]  # type: ignore[index]
    log.answer(first, "no" if state.question["kind"] == "yes_no" else "Bir şey")  # type: ignore[index]
    state = engine.replay(log.events)
    items = _items(engine.collected(state))  # type: ignore[arg-type]
    assert items[first]["status"] == "done"
    summary = {i["item_id"]: i for s in engine.patient_summary(state)["sections"] for i in s["items"]}
    assert items[first]["value_tr"] == summary[first]["value_tr"]
    assert items[first]["label_tr"] == summary[first]["label_tr"]
    pack = engine.registry.pack(DEPT)
    skippable = next(
        i
        for i in state.askable
        if pack.items[i].allow_skip and not pack.items[i].red_flag and i != state.question["item_id"]  # type: ignore[index]
    )
    log.answer(skippable, None, skipped=True)
    items = _items(engine.collected(engine.replay(log.events)))  # type: ignore[arg-type]
    assert items[skippable]["status"] == "skipped"
    assert items[skippable]["value_tr"] is None


def test_progress_counts_done_over_relevant(engine: SessionEngine) -> None:
    log = _story()
    state = engine.replay(log.events)
    log.answer(state.question["item_id"], "no")  # type: ignore[index]
    collected = engine.collected(engine.replay(log.events))
    assert collected is not None
    total_done = total = 0
    for s in collected["sections"]:
        done = sum(i["status"] == "done" for i in s["items"])
        relevant = sum(i["status"] in {"done", "to_check", "asking", "upcoming"} for i in s["items"])
        assert s["progress"] == {"done": done, "total": relevant}
        total_done, total = total_done + done, total + relevant
    assert collected["progress"] == {"done": total_done, "total": total}
    assert collected["progress"]["done"] == 1


def test_at_the_end_check_and_summary_the_panel_agrees(engine: SessionEngine) -> None:
    log = _story()
    state = _answer_until_stop(engine, log)
    assert state.screen == "confirm"
    collected = engine.collected(state)
    items = _items(collected)  # type: ignore[arg-type]
    pending = {f["item_id"]: f for f in state.pending_confirmations}
    assert {i for i, v in items.items() if v["status"] == "to_check"} == set(pending)
    for item_id, fact in pending.items():
        assert items[item_id]["value_tr"] == fact["value_tr"]
    # Nothing is left to ask: no "upcoming" or "asking", and items the engine will not ask are left out.
    assert not any(v["status"] in {"upcoming", "asking"} for v in items.values())
    for f in pending.values():
        log.add("fact_decided", fact_id=f["fact_id"], decision="confirm")
    state = _answer_until_stop(engine, log)
    assert state.screen == "summary", state.screen
    items = _items(engine.collected(state))  # type: ignore[arg-type]
    summary = engine.patient_summary(state)
    answered = {
        i["item_id"]: (i["label_tr"], i["value_tr"])
        for s in summary["sections"]
        for i in s["items"]
        if i["status"] in {"answered", "unknown"}
    }
    done = {k: (v["label_tr"], v["value_tr"]) for k, v in items.items() if v["status"] == "done"}
    assert done == answered
    assert not any(v["status"] == "to_check" for v in items.values())


def test_multi_choice_values_are_chips(engine: SessionEngine) -> None:
    pack = engine.registry.pack(DEPT)
    multi = next(i for i in pack.item_order if pack.items[i].kind == "multi_choice")
    item = pack.items[multi]
    codes = [o.code for o in item.options[:2]]
    log = _story()
    log.answer(multi, codes)
    state = engine.replay(log.events)
    entry = _items(engine.collected(state))[multi]  # type: ignore[arg-type]
    assert entry["status"] == "done"
    assert entry["chips"] == [o.text_tr for o in item.options[:2]]


def test_language_uses_the_localized_summary_texts(engine: SessionEngine) -> None:
    log = _story(language="en")
    state = engine.replay(log.events)
    log.answer(state.question["item_id"], "no")  # type: ignore[index]
    state = engine.replay(log.events)
    collected = engine.collected(state)
    assert collected is not None and collected["language"] == "en"
    summary = engine.patient_summary(state)
    titles = {s["section_id"]: s["title_tr"] for s in summary["sections"]}
    labels = {i["item_id"]: i["label_tr"] for s in summary["sections"] for i in s["items"]}
    for s in collected["sections"]:
        if s["section_id"] in titles:
            assert s["title_tr"] == titles[s["section_id"]]
        for i in s["items"]:
            if i["item_id"] in labels:
                assert i["label_tr"] == labels[i["item_id"]]
    done = [i for i in _items(collected).values() if i["status"] == "done"]
    assert done and done[0]["value_tr"] == "No"


def test_red_hides_the_panel(engine: SessionEngine) -> None:
    log = _story(facts=[_fact("f1", "blood_vomit_stool", "yes")])
    log.answer("blood_vomit_stool", "yes")
    state = engine.replay(log.events)
    assert state.screen == "red"
    assert engine.collected(state) is None


def test_no_department_no_panel(engine: SessionEngine) -> None:
    log = Log()
    log.add("session_started", department_booked=DEPT, language="tr")
    assert engine.collected(engine.replay(log.events)) is None


def test_panel_is_display_only_and_deterministic(engine: SessionEngine) -> None:
    log = _story()
    state = engine.replay(log.events)
    log.answer(state.question["item_id"], "no")  # type: ignore[index]
    first = engine.replay(log.events)
    summary = engine.patient_summary(first)
    triage = dict(first.triage)
    assert engine.collected(first) == engine.collected(engine.replay(log.events))
    assert engine.patient_summary(first) == summary
    assert first.triage == triage


def _open_story(dept: str, facts: list[dict[str, Any]]) -> Log:
    """A story still open (no ``narrative_finished``) whose turn left ``facts`` pending."""
    log = Log()
    log.add("session_started", department_booked=dept, language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code=dept)
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=4, time_cap_s=600)
    log.add("facts_extracted", text_ref="t1", source="typed", facts=facts)
    return log


def _upcoming(collected: dict[str, Any] | None) -> set[str]:
    assert collected is not None
    return {k for k, v in _items(collected).items() if v["status"] == "upcoming"}


@pytest.mark.parametrize(
    ("dept", "facts", "opened"),
    [
        # Pack revision 22 (sign-off item SC2): in dahiliye the fever is now read by a RED rule
        # (``r_low_urine``), so a told fever is urgent and previews nothing
        # (``test_a_told_fever_in_dahiliye_previews_no_module``); the pain row below keeps the preview.
        # A headache story (with pain) brings the pain module's questions in.
        (
            "noroloji",
            [_fact("f1", "headache_present", "yes"), _fact("f2", "pain_present", "yes")],
            {"pain_sites", "pain_score"},
        ),
    ],
)
def test_open_story_previews_the_plan_its_facts_make(
    engine: SessionEngine, dept: str, facts: list[dict[str, Any]], opened: set[str]
) -> None:
    log = _open_story(dept, [_fact("f0", "chief_complaint", "synthetic complaint"), *facts])
    state = engine.replay(log.events)
    assert state.screen == "narrative"
    assert opened <= set(state.panel_upcoming or [])
    assert not opened & set(state.askable)  # the plan the booth asks from is unchanged
    assert opened <= _upcoming(engine.collected(state))
    told = {f["item_id"] for f in facts}
    assert not told & _upcoming(engine.collected(state))  # told: to check, not upcoming
    # Once the story closes, the real plan is the one the preview showed.
    log.add("narrative_finished", reason="patient_done")
    closed = engine.replay(log.events)
    assert set(closed.askable) == set(state.panel_upcoming or [])
    assert closed.panel_upcoming == closed.askable


def test_preview_is_display_only(engine: SessionEngine) -> None:
    """Triage, the question order, the summary and the staff view are the same with and without the
    preview; only the panel's upcoming list differs (P2, P15)."""

    class NoPreview(SessionEngine):
        def _panel_upcoming(self, acc: Any, pack: Any, frontier: Any) -> list[str]:
            return [] if frontier is None or acc.red is not None else list(frontier.askable)

    plain_engine = NoPreview(engine.registry)
    log = _open_story("dahiliye", [_fact("f1", "fever_present", "yes"), _fact("f2", "abdominal_pain", "yes")])
    for extra in ([], [("narrative_finished", {"reason": "patient_done"})]):
        for type_, fields in extra:
            log.add(type_, **fields)
        state, plain = engine.replay(log.events), plain_engine.replay(log.events)
        assert state.model_dump(exclude=PANEL_ONLY) == plain.model_dump(exclude=PANEL_ONLY)
        assert engine.patient_summary(state) == engine.patient_summary(plain)
        assert engine.staff_summary(state) == engine.staff_summary(plain)
        assert engine.replay(log.events) == state  # P15


def test_no_pending_facts_no_preview(engine: SessionEngine) -> None:
    state = engine.replay(_open_story("dahiliye", []).events)
    assert state.screen == "narrative"
    assert state.panel_upcoming == state.askable


def test_panel_follows_each_answer(engine: SessionEngine) -> None:
    """After each answer the panel is rebuilt: the answered item is done and leaves upcoming; a yes that
    opens a module brings its items in."""
    log = _open_story("dahiliye", [])
    log.add("narrative_finished", reason="patient_done")
    log.answer("fever_present", "yes")
    after_yes = engine.collected(engine.replay(log.events))
    assert _items(after_yes)["fever_present"]["status"] == "done"  # type: ignore[arg-type]
    assert {"fever_max", "fever_days"} <= _upcoming(after_yes)
    log.answer("fever_max", 38)
    after_max = engine.collected(engine.replay(log.events))
    assert "fever_max" not in _upcoming(after_max)
    assert _items(after_max)["fever_max"]["status"] == "done"  # type: ignore[arg-type]


def test_panel_without_panel_upcoming_falls_back_to_askable(engine: SessionEngine) -> None:
    state = engine.replay(_story().events)
    legacy = state.model_copy(update={"panel_upcoming": None})
    assert engine.collected(legacy) == engine.collected(state)


# ---- what a turn changed: not needed (struck through), added (tinted), corrected (old value struck)


def _closed(dept: str = "dahiliye") -> Log:
    log = _open_story(dept, [])
    log.add("narrative_finished", reason="patient_done")
    return log


def test_an_answer_that_opens_a_module_marks_its_rows_added_for_one_state(engine: SessionEngine) -> None:
    log = _closed()
    log.answer("fever_present", "yes")
    items = _items(engine.collected(engine.replay(log.events)))  # type: ignore[arg-type]
    for i in ("fever_max", "fever_days"):
        assert items[i]["status"] == "upcoming"
        assert items[i]["added"] is True and items[i]["added_by_label"] == "Ateş"
    assert "added" not in items["abdominal_pain"]  # planned before: not new
    # The next turn clears the mark (the rows stay planned).
    log.answer("abdominal_pain", "no")
    items = _items(engine.collected(engine.replay(log.events)))  # type: ignore[arg-type]
    assert items["fever_max"]["status"] == "upcoming" and "added" not in items["fever_max"]


def test_a_story_fact_marks_the_rows_it_opens_added(engine: SessionEngine) -> None:
    # Pack revision 22 (sign-off item SC2): a told fever in dahiliye is urgent (a RED-rule input now),
    # so the told pain of noroloji shows the marked rows.
    log = _open_story("noroloji", [])
    log.add("narrative_submitted", text_ref="t2", source="typed")
    log.add("facts_extracted", text_ref="t2", source="typed", facts=[_fact("f1", "pain_present", "yes")])
    items = _items(engine.collected(engine.replay(log.events)))  # type: ignore[arg-type]
    assert items["pain_present"]["status"] == "to_check"
    assert items["pain_sites"]["added"] is True and items["pain_sites"]["added_by_label"]


def test_a_told_fever_in_dahiliye_previews_no_module(engine: SessionEngine) -> None:
    """Pack revision 22 (sign-off item SC2): ``r_low_urine`` reads the fever, so a told fever is urgent: put
    to the patient as its own check, never a provisional fact that previews its module."""
    log = _open_story(
        "dahiliye",
        [_fact("f0", "chief_complaint", "synthetic complaint"), _fact("f1", "fever_present", "yes")],
    )
    state = engine.replay(log.events)
    assert not {"fever_max", "fever_days"} & set(state.panel_upcoming or [])


def test_a_correction_strikes_the_old_value_and_the_rows_it_made_unneeded(engine: SessionEngine) -> None:
    log = _closed()
    log.answer("fever_present", "yes")
    log.answer("fever_max", 38)
    state = engine.replay(log.events)
    assert "fever_days" in state.panel_upcoming  # type: ignore[operator]
    log.add("summary_edited", item_id="fever_present", value="no")
    state = engine.replay(log.events)
    items = _items(engine.collected(state))  # type: ignore[arg-type]
    assert items["fever_present"]["status"] == "done"
    assert items["fever_present"]["value_tr"] == "Hayır"
    assert items["fever_present"]["previous_value_tr"] == "Evet"
    assert items["fever_days"]["status"] == "not_needed"
    assert items["fever_days"]["reason"] == "out_of_scope" and "by_label" not in items["fever_days"]
    collected = engine.collected(state)
    assert collected is not None
    relevant = sum(i["status"] in {"done", "to_check", "asking", "upcoming"} for i in items.values())
    assert collected["progress"]["total"] == relevant  # not_needed is outside the count
    # One state only: the next turn drops the row and the old value.
    q = state.question["item_id"]  # type: ignore[index]
    log.answer(q, "no" if state.question["kind"] == "yes_no" else 1)  # type: ignore[index]
    items = _items(engine.collected(engine.replay(log.events)))  # type: ignore[arg-type]
    assert "fever_days" not in items
    assert "previous_value_tr" not in items["fever_present"]


def test_a_covered_row_names_the_answer_that_covers_it(engine: SessionEngine) -> None:
    log = _closed()
    log.answer("pain_present", "yes")
    state = engine.replay(log.events)
    assert "pain_score" in state.panel_upcoming  # type: ignore[operator]
    log.answer("severity", 3)
    log.add("item_covered", item_id="pain_score", by=["severity"], rule="test")
    state = engine.replay(log.events)
    assert "pain_score" in state.waived
    items = _items(engine.collected(state))  # type: ignore[arg-type]
    assert items["pain_score"]["status"] == "not_needed"
    assert items["pain_score"]["reason"] == "covered_by"
    pack = engine.registry.pack("dahiliye")
    assert items["pain_score"]["by_label"] == pack.items["severity"].label_tr


def test_a_red_flag_is_never_struck_through(engine: SessionEngine) -> None:
    """A red flag the previous panel planned and the turn took out of scope just leaves the list."""
    log = _closed()
    log.answer("abdominal_pain", "yes")
    assert "abd_sudden_severe" in engine.replay(log.events).panel_upcoming  # type: ignore[operator]
    log.add("summary_edited", item_id="abdominal_pain", value="no")
    items = _items(engine.collected(engine.replay(log.events)))  # type: ignore[arg-type]
    assert "abd_sudden_severe" not in items


def test_upcoming_rows_carry_their_place_in_the_asking_order(engine: SessionEngine) -> None:
    state = engine.replay(_closed().events)
    items = _items(engine.collected(state))  # type: ignore[arg-type]
    ranked = sorted((i for i in items.values() if i["status"] == "upcoming"), key=lambda i: i["rank"])
    order = [i for i in state.askable if items.get(i, {}).get("status") == "upcoming"]
    assert [i["item_id"] for i in ranked] == order
