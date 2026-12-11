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
