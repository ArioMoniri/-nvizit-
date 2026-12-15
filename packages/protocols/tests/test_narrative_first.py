"""Narrative-first interview: multi-turn narrative, replies that fill other items, follow-up order."""

from __future__ import annotations

from typing import Any

import pytest
from conftest import REPO_PACKS
from eventlog import Log

from onvizit_protocols import EngineState, PackRegistry, SessionEngine
from onvizit_protocols.answer_support import fold
from onvizit_protocols.frontier import FrontierInput, compute_frontier
from onvizit_protocols.narrative_fill import (
    COMPLAINT_ITEM,
    CUE_ITEMS,
    FREE_TEXT_MAX,
    ONSET_ITEM,
    complaint_from_narrative,
    concerns_from_narrative,
    covered_by_items,
    cue_facts_from_narrative,
    is_medicine_item,
    merge_medicine_text,
    onset_facts_from_narrative,
    onset_from_narrative,
)


def fi(**kw: Any) -> FrontierInput:
    base: dict[str, Any] = {
        "answers": {},
        "skipped": frozenset(),
        "planner_added": (),
        "elapsed_s": 0.0,
        "questions_answered": 0,
        "finish_early": False,
    }
    base.update(kw)
    return FrontierInput(**base)


@pytest.fixture
def pack(registry: PackRegistry) -> Any:
    return registry.pack("test_kardiyo")


@pytest.fixture
def engine(registry: PackRegistry) -> SessionEngine:
    return SessionEngine(registry)


REQUIRED_DONE: dict[str, Any] = {
    "chest_pain_present": "yes",
    "chief_complaint": "x",
    "severity": 5,
    "sex": "erkek",
    "allergies": "yok",
    "severe_bleeding": "no",
    "cp_rest_20": "no",
}


def _required(pack: Any, i: str) -> bool:
    return bool(pack.items[i].tier == "T0" or pack.items[i].red_flag)


# ---------------------------------------------------------------- frontier


def test_without_narrative_relations_order_and_candidates_are_unchanged(pack: Any) -> None:
    plain = compute_frontier(pack, fi())
    assert plain.candidates == plain.eligible
    assert compute_frontier(pack, fi(related=frozenset())).eligible == plain.eligible


def test_red_flags_and_t0_first_then_related_gaps(pack: Any) -> None:
    answers = {"chest_pain_present": "yes", "chief_complaint": "x", "severity": 5}
    related = frozenset({"palpitations", "exercise_tolerance"})
    f = compute_frontier(pack, fi(answers=answers, related=related))
    head = [i for i in f.eligible if _required(pack, i)]
    assert list(f.eligible[: len(head)]) == head
    assert f.eligible[len(head)] in related
    # The ranker chooses inside the first non-empty slice only.
    assert f.candidates == tuple(head)


def test_candidates_are_the_related_slice_once_required_items_are_done(pack: Any) -> None:
    related = frozenset({"cp_duration_days", "exercise_tolerance"})
    f = compute_frontier(pack, fi(answers=REQUIRED_DONE, related=related))
    assert f.candidates and set(f.candidates) <= related
    assert f.eligible[: len(f.candidates)] == f.candidates
    assert set(f.eligible) > set(f.candidates)


def test_deferred_items_are_not_asked_and_not_covered(pack: Any) -> None:
    f = compute_frontier(pack, fi(deferred=frozenset({"chief_complaint", "palpitations"})))
    assert "chief_complaint" not in f.askable and "palpitations" not in f.askable
    assert "chief_complaint" not in f.covered
    assert f.coverage["t0"] == 0.0


def test_red_flags_are_never_deferred(pack: Any) -> None:
    """P6/P9: a red flag mentioned in passing is still asked directly."""
    f = compute_frontier(pack, fi(deferred=frozenset({"severe_bleeding"})))
    assert "severe_bleeding" in f.eligible
    assert f.candidates[0] == "severe_bleeding"


# ---------------------------------------------------------------- multi-turn narrative


def _opened(max_turns: int = 3, time_cap_s: int = 180) -> Log:
    log = Log()
    log.add("session_started", department_booked="test_kardiyo", language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="test_kardiyo")
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=max_turns, time_cap_s=time_cap_s)
    return log


def _fact(fid: str, item: str, value: Any) -> dict[str, Any]:
    return {"fact_id": fid, "item_id": item, "value": value, "spans": [{"start": 0, "end": 4}]}


def test_legacy_single_turn_narrative_is_unchanged(engine: SessionEngine) -> None:
    state = engine.replay(Log().start().events)
    assert state.screen == "question"
    assert state.narrative["open"] is False
    assert state.narrative["turns"] == 1 and state.narrative["max_turns"] == 1


def test_narrative_accepts_several_turns_and_reports_covered_items(engine: SessionEngine) -> None:
    log = _opened()
    log.add("facts_extracted", facts=[_fact("f1", "chief_complaint", "Göğsüm ağrıyor")])
    state = engine.replay(log.events)
    assert state.screen == "narrative"
    assert state.narrative["open"] is True and state.narrative["turns"] == 1
    assert [c["item_id"] for c in state.narrative["covered"]] == ["chief_complaint"]
    assert state.narrative["covered"][0]["label_tr"]
    log.add("narrative_submitted", text_ref="t2", source="voice")
    log.add("facts_extracted", facts=[_fact("f2", "palpitations", "yes")])
    state = engine.replay(log.events)
    assert state.screen == "narrative" and state.narrative["turns"] == 2
    assert {c["item_id"] for c in state.narrative["covered"]} == {"chief_complaint", "palpitations"}
    # P2: nothing counts toward triage until the single batched check.
    assert state.answers == {} and state.triage["level"] == "GREEN"


def test_narrative_ends_when_the_patient_is_done(engine: SessionEngine) -> None:
    log = _opened()
    log.add("facts_extracted", facts=[_fact("f1", "palpitations", "yes")])
    log.add("narrative_finished", reason="patient_done")
    state = engine.replay(log.events)
    # Straight to the questions: the fact waits for the single check at the end, its item is not asked.
    assert state.screen == "question" and state.deferred == ["palpitations"]
    assert "palpitations" not in state.eligible and state.answers == {}
    assert state.narrative["open"] is False and state.narrative["closed_reason"] == "patient_done"
    assert [f["fact_id"] for f in state.pending_confirmations] == ["f1"]
    assert state.pending_confirmations[0]["confidence"] == "needs_check"


def test_narrative_ends_after_the_signed_turn_limit(engine: SessionEngine) -> None:
    log = _opened(max_turns=2)
    log.add("facts_extracted", facts=[])
    log.add("narrative_submitted", text_ref="t2", source="typed")
    log.add("facts_extracted", facts=[])
    state = engine.replay(log.events)
    assert state.screen == "question"
    assert state.narrative["closed_reason"] == "max_turns"
    log.add("narrative_submitted", text_ref="t3", source="typed")
    assert {"seq": len(log.events), "reason": "narrative_closed"} in engine.replay(log.events).rejected_events


def test_narrative_ends_after_the_signed_time_limit(engine: SessionEngine) -> None:
    log = _opened(max_turns=5, time_cap_s=60)
    log.add("facts_extracted", facts=[], advance_s=30)
    assert engine.replay(log.events).screen == "narrative"
    assert engine.replay(log.events).narrative["time_left_s"] == 30
    log.add("narrative_submitted", text_ref="t2", source="typed", advance_s=40)
    log.add("facts_extracted", facts=[], advance_s=1)
    state = engine.replay(log.events)
    assert state.narrative["closed_reason"] == "time_cap"
    assert state.screen == "question"


def test_done_before_extraction_waits_for_the_turn(engine: SessionEngine) -> None:
    log = _opened()
    log.add("narrative_finished", reason="patient_done")
    assert engine.replay(log.events).screen == "narrative"
    log.add("facts_extracted", facts=[])
    assert engine.replay(log.events).screen == "question"


def test_each_turn_cites_its_own_text(engine: SessionEngine) -> None:
    log = _opened()
    log.add("facts_extracted", facts=[])
    log.add("narrative_submitted", text_ref="t2", source="voice")
    log.add("facts_extracted", facts=[_fact("f2", "palpitations", "yes")])
    log.add("narrative_finished")
    log.add("fact_decided", fact_id="f2", decision="confirm")
    answer = engine.replay(log.events).answers["palpitations"]
    assert answer["source"] == "narrative"
    assert answer["evidence"] == [{"kind": "audio_segment", "ref": "t2#0-4"}]


# ---------------------------------------------------------------- replies that fill other items


def _in_questions(engine: SessionEngine) -> tuple[Log, EngineState]:
    log = Log().start()
    log.answer("severe_bleeding", "no")
    log.add("question_presented", item_id="chief_complaint", chosen_by="static")
    return log, engine.replay(log.events)


def test_reply_facts_are_not_asked_again_and_confirmed_in_one_batch(engine: SessionEngine) -> None:
    log, state = _in_questions(engine)
    log.add("answer_recorded", item_id="chief_complaint", value="ref:answer", skipped=False)
    log.add(
        "facts_extracted",
        origin="reply",
        text_ref="r1",
        source="typed",
        facts=[_fact("r1", "palpitations", "yes"), _fact("r2", "allergies", "Penisilin")],
    )
    state = engine.replay(log.events)
    assert state.screen == "question"
    assert set(state.deferred) == {"palpitations", "allergies"}
    assert "palpitations" not in state.eligible and "allergies" not in state.eligible
    assert "palpitations" not in state.answers  # P2
    # Answer everything else; the reply facts are then checked in one batch.
    while state.screen == "question":
        item = engine.static_next(state)
        assert item is not None
        log.answer(item, {"severity": 3, "sex": "erkek", "chest_pain_present": "no"}.get(item, "evet"))
        state = engine.replay(log.events)
    assert state.screen == "confirm" and not state.stop
    assert {f["fact_id"] for f in state.pending_confirmations} == {"r1", "r2"}
    log.add("fact_decided", fact_id="r1", decision="confirm")
    log.add("fact_decided", fact_id="r2", decision="reject")
    state = engine.replay(log.events)
    assert state.answers["palpitations"]["source"] == "narrative"
    # A rejected fact puts its item back in the questions.
    assert state.screen == "question" and engine.static_next(state) == "allergies"


def test_reply_facts_never_cover_red_flags_presented_or_answered_items(engine: SessionEngine) -> None:
    log, _ = _in_questions(engine)
    log.add(
        "facts_extracted",
        origin="reply",
        facts=[_fact("a", "severe_bleeding", "yes")],
    )
    log.add("facts_extracted", origin="reply", facts=[_fact("b", "chief_complaint", "x")])
    state = engine.replay(log.events)
    reasons = [r["reason"] for r in state.rejected_events]
    assert reasons == ["red_flag_needs_question", "item_presented"]
    assert state.deferred == []


def test_reply_facts_before_the_question_phase_are_rejected(engine: SessionEngine) -> None:
    log = _opened()
    log.add("facts_extracted", origin="reply", facts=[_fact("a", "palpitations", "yes")])
    assert engine.replay(log.events).rejected_events[-1]["reason"] == "not_in_questions"


def test_answering_an_item_supersedes_its_pending_fact(engine: SessionEngine) -> None:
    log, _ = _in_questions(engine)
    log.add("answer_recorded", item_id="chief_complaint", value="x", skipped=False)
    log.add("facts_extracted", origin="reply", facts=[_fact("a", "palpitations", "yes")])
    log.add("summary_edited", item_id="palpitations", value="no", via="correction")
    state = engine.replay(log.events)
    assert state.pending_confirmations == [] and state.deferred == []
    assert state.answers["palpitations"]["value"] == "no"


def test_red_from_confirmed_reply_fact_fires_on_the_same_turn(engine: SessionEngine) -> None:
    """P10 through the batched check: the RED fires on the confirming event."""
    log, _ = _in_questions(engine)
    log.add("answer_recorded", item_id="chief_complaint", value="x", skipped=False)
    log.add("facts_extracted", origin="reply", facts=[_fact("a", "chest_pain_present", "yes")])
    log.add("fact_decided", fact_id="a", decision="confirm")
    state = engine.replay(log.events)
    assert "cp_rest_20" in state.eligible  # the module opened from a confirmed answer only
    log.answer("cp_rest_20", "yes")
    assert engine.replay(log.events).screen == "red"


# ---------------------------------------------------------------- fatigue and lead-in context


def test_only_presented_questions_count_toward_fatigue(engine: SessionEngine) -> None:
    log, _ = _in_questions(engine)
    log.add("answer_recorded", item_id="chief_complaint", value="x", skipped=False)
    log.add("answer_recorded", item_id="palpitations", value="no", skipped=False)  # never asked
    log.add("facts_extracted", origin="reply", facts=[_fact("a", "allergies", "yok")])
    log.add("fact_decided", fact_id="a", decision="confirm")
    state = engine.replay(log.events)
    assert state.questions_answered == 2  # severe_bleeding and chief_complaint


def test_question_context_names_a_related_narrative_fact_by_its_signed_label(
    engine: SessionEngine, pack: Any
) -> None:
    log = _opened(max_turns=1)
    log.add("facts_extracted", facts=[_fact("f1", "chest_pain_present", "yes")])
    log.add("fact_decided", fact_id="f1", decision="confirm")
    state = engine.replay(log.events)
    assert state.screen == "question"
    question = state.question
    assert question is not None
    item = pack.items[question["item_id"]]
    context = question["context"]
    # Owner report 2026-12 (wrong topic lead-in): only the chest pain module follows it up; the
    # bleeding screen beside it in the complaint section is no follow-up of a told chest pain.
    if item.module == "chest_pain":
        assert context == {"about_item": "chest_pain_present", "about_label": "Göğüs ağrısı"}
    else:
        assert context is None


def test_follow_ups_prefer_the_module_the_patient_described(engine: SessionEngine) -> None:
    log = _opened(max_turns=1)
    log.add("facts_extracted", facts=[_fact("f1", "chest_pain_present", "yes")])
    log.add("fact_decided", fact_id="f1", decision="confirm")
    for item, value in REQUIRED_DONE.items():
        if item != "chest_pain_present":
            log.answer(item, value)
    state = engine.replay(log.events)
    assert state.screen == "question"
    assert state.candidates and all(
        engine.registry.pack("test_kardiyo").items[i].module == "chest_pain"
        or engine.registry.pack("test_kardiyo").items[i].section == "complaint"
        for i in state.candidates
    )
    assert state.question is not None
    assert state.question["context"]["about_item"] == "chest_pain_present"


def test_choose_next_accepts_the_ranker_only_inside_the_candidate_slice(engine: SessionEngine) -> None:
    log = _opened(max_turns=1)
    log.add("facts_extracted", facts=[_fact("f1", "chest_pain_present", "yes")])
    log.add("fact_decided", fact_id="f1", decision="confirm")
    state = engine.replay(log.events)
    outside = next(i for i in state.eligible if i not in state.candidates)
    assert engine.choose_next(state, outside) == state.candidates[0]
    assert engine.choose_next(state, state.candidates[-1]) == state.candidates[-1]


def test_precedence_tells_the_ranker_each_candidates_group(engine: SessionEngine) -> None:
    log = _opened(max_turns=1)
    log.add("facts_extracted", facts=[_fact("f1", "chest_pain_present", "yes")])
    log.add("fact_decided", fact_id="f1", decision="confirm")
    state = engine.replay(log.events)
    assert set(state.precedence) == set(state.eligible)
    assert all(state.precedence[i] == 0 for i in state.candidates)
    assert state.precedence["palpitations"] == 1  # same section as the described chest pain
    groups = [state.precedence[i] for i in state.eligible]
    assert groups == sorted(groups)


# ---------------------------------------------------------------- no complaint question after a narrative


def test_complaint_from_narrative_keeps_the_patients_words() -> None:
    assert complaint_from_narrative("  basim catliyo \n") == ("basim catliyo", 2, 15)
    assert complaint_from_narrative("") is None and complaint_from_narrative(" \n\t ") is None
    words, start, end = complaint_from_narrative("a" * 2500) or ("", 0, 0)
    assert len(words) == FREE_TEXT_MAX and (start, end) == (0, FREE_TEXT_MAX)
    assert COMPLAINT_ITEM == "chief_complaint"


def _value(engine: SessionEngine, item_id: str) -> Any:
    item = engine.registry.pack("test_kardiyo").items[item_id]
    if item.kind == "yes_no":
        return "no"
    if item.kind in ("single_choice", "multi_choice"):
        code = item.options[0].code
        return code if item.kind == "single_choice" else [code]
    if item.kind in ("number", "scale"):
        return item.min if item.min is not None else 1
    return "evet"


def _answer_all(engine: SessionEngine, log: Log) -> EngineState:
    state = engine.replay(log.events)
    for _ in range(60):
        if state.screen != "question":
            return state
        item = engine.static_next(state)
        assert item is not None
        log.answer(item, _value(engine, item))
        state = engine.replay(log.events)
    raise AssertionError("the questions never ended")


def _fallback_log() -> Log:
    """The live bug: extraction found nothing, so the API filled the complaint from the turn."""
    log = _opened()
    fallback = {**_fact("c1", "chief_complaint", "ref:words"), "spans": [{"start": 0, "end": 13}]}
    log.add("facts_extracted", text_ref="t1", source="typed", facts=[fallback])
    log.add("narrative_finished")
    return log


def test_narrative_complaint_is_not_asked_and_checked_at_the_end(engine: SessionEngine) -> None:
    log = _fallback_log()
    state = engine.replay(log.events)
    assert state.screen == "question" and state.question is not None
    assert state.question["item_id"] != "chief_complaint" and state.deferred == ["chief_complaint"]
    assert state.answers == {}  # P2: pending until the batched check
    state = _answer_all(engine, log)
    assert state.screen == "confirm" and not state.stop and not state.final_check
    assert [f["item_id"] for f in state.pending_confirmations] == ["chief_complaint"]
    assert state.pending_confirmations[0]["confidence"] == "needs_check"
    log.add("fact_decided", fact_id="c1", decision="confirm")
    state = engine.replay(log.events)
    assert state.final_check and state.stop and state.screen == "summary"
    assert [p["item_id"] for p in state.presented].count("chief_complaint") == 0
    answer = state.answers["chief_complaint"]
    assert answer["source"] == "narrative"
    assert answer["evidence"] == [{"kind": "narrative_span", "ref": "t1#0-13"}]


def test_rejected_fact_is_asked_once_more_and_the_flow_ends(engine: SessionEngine) -> None:
    log = _fallback_log()
    _answer_all(engine, log)
    log.add("fact_decided", fact_id="c1", decision="reject")
    state = engine.replay(log.events)
    assert state.final_check and state.screen == "question"
    assert state.question is not None and state.question["item_id"] == "chief_complaint"
    # No new check after the end check: a reply in the extra pass fills nothing.
    log.add("facts_extracted", origin="reply", facts=[_fact("late", "palpitations", "yes")])
    state = engine.replay(log.events)
    assert state.rejected_events[-1]["reason"] == "final_check_started"
    assert state.pending_confirmations == []
    state = _answer_all(engine, log)
    assert state.screen == "summary" and state.stop
    assert state.answers["chief_complaint"]["source"] == "answer"


def test_end_check_once_begun_is_finished_before_any_question(engine: SessionEngine) -> None:
    log = _opened()
    log.add("facts_extracted", facts=[_fact("a", "palpitations", "yes"), _fact("b", "allergies", "x")])
    log.add("narrative_finished")
    _answer_all(engine, log)
    log.add("fact_decided", fact_id="b", decision="reject")
    state = engine.replay(log.events)
    assert state.screen == "confirm" and [f["fact_id"] for f in state.pending_confirmations] == ["a"]
    log.add("fact_decided", fact_id="a", decision="confirm")
    state = engine.replay(log.events)
    assert state.screen == "question" and state.question is not None
    assert state.question["item_id"] == "allergies"


def test_narrative_red_flag_is_asked_first_and_red_on_that_turn(engine: SessionEngine) -> None:
    log = _opened()
    log.add(
        "facts_extracted", facts=[_fact("p", "palpitations", "yes"), _fact("r", "severe_bleeding", "yes")]
    )
    log.add("narrative_finished")
    state = engine.replay(log.events)
    # P2: the pending "yes" is not triage; P6/P9: the red flag is asked directly, before anything.
    assert state.screen == "question" and state.triage["level"] == "GREEN" and state.red is None
    assert state.question is not None and state.question["item_id"] == "severe_bleeding"
    assert state.candidates == ["severe_bleeding"] and "severe_bleeding" not in state.deferred
    log.answer("severe_bleeding", "yes")
    state = engine.replay(log.events)
    assert state.screen == "red"  # P10: the same turn


def test_items_that_decide_red_or_open_red_flags_are_never_deferred(engine: SessionEngine) -> None:
    urgent = engine.urgent_items(engine.registry.pack("test_kardiyo"))
    # red flags, and chest pain: its trigger opens the chest-pain module with a red flag
    assert urgent == {"severe_bleeding", "cp_rest_20", "chest_pain_present"}
    log = _opened()
    log.add("facts_extracted", facts=[_fact("c", "chest_pain_present", "yes")])
    log.add("narrative_finished")
    state = engine.replay(log.events)
    assert state.question is not None and state.question["item_id"] == "chest_pain_present"
    log.answer("chest_pain_present", "yes")
    state = engine.replay(log.events)
    # The answer supersedes the pending fact: nothing about chest pain waits for the end check.
    assert state.pending_confirmations == [] and "cp_rest_20" in state.eligible


def test_old_log_with_a_check_right_after_the_narrative_replays(engine: SessionEngine) -> None:
    log = _fallback_log()
    log.add("fact_decided", fact_id="c1", decision="confirm")
    state = engine.replay(log.events)
    assert state.screen == "question" and not state.final_check
    assert state.answers["chief_complaint"]["source"] == "narrative"
    assert engine.replay(log.events) == state  # P15


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("göğsümde yokuş çıkarken sıkışma oluyor, birkaç aydır, dinlenince geçiyor", "months"),
        ("basim 3 gundur agriyor", "few_days"),
        ("Dün akşam başladı, midem bulanıyor", "yesterday"),  # pack revision 17 (sign-off item 10)
        ("bu sabah başladı", "today"),
        ("iki haftadır öksürüyorum", "weeks"),
        # Sim review r8 F9: the old illness is history, so the complaint's own start is the onset
        # (before r8 the two starts were never guessed).
        ("2 yıldır şeker hastasıyım. Bu ağrı bugün başladı", "today"),
    ],
)
def test_onset_from_narrative_reads_one_unambiguous_start(text: str, code: str) -> None:
    filled = onset_from_narrative(text)
    assert filled is not None
    value, start, end = filled
    assert value == code
    assert 0 <= start < end <= len(text)
    assert text[start:end].strip() == text[start:end]


@pytest.mark.parametrize(
    "text",
    ["", "   ", "göğsüm ağrıyor", "her gün ağrıyor", "1-2 hafta ya da bir ay", "6-8 gündür ağrı var"],
)
def test_onset_from_narrative_stays_silent_when_unsure(text: str) -> None:
    assert onset_from_narrative(text) is None


def test_onset_item_is_the_common_single_choice(registry: PackRegistry) -> None:
    for dept in registry.departments():
        item = registry.pack(dept.code).items.get(ONSET_ITEM)
        if item is not None:
            assert item.kind == "single_choice"
            assert {o.code for o in item.options} >= {"today", "few_days", "weeks", "months"}


def test_onset_facts_add_unit_and_amount_only_for_a_whole_number() -> None:
    text = "Göğsüm iki gündür ağrıyor."
    assert [(i, v) for i, v, _, _ in onset_facts_from_narrative(text)] == [
        ("onset", "few_days"),
        ("onset_unit", "gun"),
        ("onset_amount", 2),
        ("onset_days_count", 2),  # sim review r12 M1: the bucket's number item, not asked again
    ]
    assert [i for i, *_ in onset_facts_from_narrative("3 aydır öksürüyorum")] == [
        "onset",
        "onset_unit",
        "onset_amount",
        "onset_months_count",
    ]
    assert [i for i, *_ in onset_facts_from_narrative("birkaç aydır ağrıyor")] == ["onset"]
    assert [i for i, *_ in onset_facts_from_narrative("dün başladı")] == ["onset"]
    assert onset_facts_from_narrative("ağrı var") == []


def test_onset_detail_items_are_the_common_unit_and_amount(registry: PackRegistry) -> None:
    for dept in registry.departments():
        items = registry.pack(dept.code).items
        if "onset_unit" in items:
            assert {o.code for o in items["onset_unit"].options} >= {"gun", "hafta", "ay", "yil"}
            assert items["onset_amount"].kind == "number" and items["onset_amount"].max >= 100


# ---------------------------------------------------------------- sim review r2: cue fill and complaint

_REPO = PackRegistry.load(REPO_PACKS)


def _specs(dept: str) -> list[dict[str, Any]]:
    pack = _REPO.pack(dept)
    return [
        {
            "item_id": i,
            "kind": it.kind,
            "red_flag": it.red_flag,
            "derived_from": it.derived_from,
            "options": [{"code": o.code} for o in it.options],
        }
        for i, it in pack.items.items()
    ]


@pytest.mark.parametrize(
    ("dept", "text", "expected"),
    [
        ("kardiyoloji", "merdiven cikarken bogrum sikisiyi. birkac aydur", ("chest_pain_present", "yes")),
        ("kardiyoloji", "40 yildur sigara icerum", ("smoking", "current")),
        ("kardiyoloji", "sigarayi 5 yil once biraktim", ("smoking", "former")),
        ("dahiliye", "cok tuvalete gitmek, gece kalkmak", ("polyuria", "yes")),  # revision 9, B6
        ("ortopedi", "belim agriyo. sag ayak uyusuyo", ("leg_numbness", "yes")),  # revision 9, A8
        ("ortopedi", "belim agriyo", ("pain_sites", ["bel"])),
        ("noroloji", "sag ayak uyusuyo", ("numbness_tingling", "yes")),
    ],
)
def test_cue_fill_names_gating_items_from_the_story(dept: str, text: str, expected: tuple[str, Any]) -> None:
    got = {item: value for item, value, _, _ in cue_facts_from_narrative(text, _specs(dept))}
    assert got[expected[0]] == expected[1]


@pytest.mark.parametrize(
    ("text", "sites"),
    [
        ("sag ayagim agriyor", ["sag_ayak"]),
        ("sol ayağım ağrıyo", ["sol_ayak"]),
        ("sag ayak agrisi", ["sag_ayak"]),
        ("belim ve sag ayagim agriyor", ["bel", "sag_ayak"]),
        ("sag bacagim agriyor", ["sag_bacak"]),
        ("ayagim agriyor", None),
    ],
)
def test_cue_fill_never_records_a_foot_as_a_leg(text: str, sites: list[str] | None) -> None:
    """A foot is never "Sağ bacak". Since revision 8 (round-4 C4) ``pain_sites`` has the signed options
    "Sağ ayak" and "Sol ayak": a foot said with its side is that option; a foot with no side is no site.
    The words stay in the complaint either way (P2)."""
    codes = {o.code for o in _REPO.pack("ortopedi").items["pain_sites"].options}
    assert {"sag_ayak", "sol_ayak"} <= codes
    got = {item: value for item, value, _, _ in cue_facts_from_narrative(text, _specs("ortopedi"))}
    assert got.get("pain_sites") == sites
    if "aya" in fold(text):
        words, *_ = complaint_from_narrative(text) or ("",)
        assert "aya" in fold(words)  # the foot stays in the patient's complaint, never dropped


@pytest.mark.parametrize(
    ("dept", "text"),
    [
        ("kardiyoloji", "gogsumde agri yok"),
        ("kardiyoloji", "sigara icmiyorum"),
        ("kardiyoloji", "babam sigara iciyor"),
        ("kardiyoloji", "esim de cok sigara iciyo"),
        # sim review r4 R4-C1: a relative named bare or inflected, the family, a negated history
        ("kardiyoloji", "annemde de göğüs ağrısı var"),
        ("kardiyoloji", "babası sigara içiyor"),
        ("kardiyoloji", "ailemde herkes sigara içer"),
        ("kardiyoloji", "kardeşimin göğsü sıkışıyor"),
        ("kardiyoloji", "anne tarafında herkes sigara içiyor"),
        ("ortopedi", "dedemin bacağı uyuşuyor"),
        ("kardiyoloji", "sigara içtiğim söylenmedi"),
        ("dahiliye", "cisi de normal"),
        ("dahiliye", "tuvalete gittim"),
        ("pediatri", "3 gundur atesi var"),
    ],
)
def test_cue_fill_never_fills_a_denied_or_someone_elses_item(dept: str, text: str) -> None:
    assert cue_facts_from_narrative(text, _specs(dept)) == []


def test_cue_fill_reads_an_own_plain_denial_as_a_told_no() -> None:
    """Sim review r12 M1: "bacağımda uyuşma olmadı" is the patient's own denial of an item that is no
    red flag: a told "no", checked at the end like a told "yes"."""
    assert [f[:2] for f in cue_facts_from_narrative("bacagimda uyusma olmadi", _specs("ortopedi"))] == [
        ("leg_numbness", "no")
    ]


def test_cue_fill_never_fills_red_flags_derived_items_or_items_outside_the_pack() -> None:
    specs = _specs("kardiyoloji")
    red = [{**s, "red_flag": True} if s["item_id"] == "chest_pain_present" else s for s in specs]
    # The red flag is never filled; since sim round 10 (M1) "sıkışıyor" is a pain word, so the site the
    # clause names is told (pending, checked at the end).
    assert [f[:2] for f in cue_facts_from_narrative("bogrum sikisiyi", red)] == [("pain_sites", ["gogus"])]
    # urination_change is not a kardiyoloji item
    assert cue_facts_from_narrative("cok tuvalete gitmek", specs) == []
    assert set(CUE_ITEMS) >= {"chest_pain_present", "smoking", "leg_weakness", "urination_change"}
    text = "merdiven cikarken bogrum sikisiyi"
    found = {i: (s, e) for i, _, s, e in cue_facts_from_narrative(text, specs)}
    assert set(found) == {"chest_pain_present", "cp_trigger", "pain_sites"}  # r8 F1: the exertion is told too
    start, end = found["chest_pain_present"]
    assert text[start:end] == text  # the clause is the evidence


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("merhaba. ben Suriye. Turkce az biliyor. ben 2 ay çok su içmek yani", "ben 2 ay çok su içmek yani"),
        ("torunum getirdi, karnim agriyo sagolsun.", "karnim agriyo"),
        ("Merhaba doktor bey, basim catliyo.", "basim catliyo."),
        ("merhaba basim catliyo", "basim catliyo"),
        ("doktor ilac verdi ama gecmedi", "doktor ilac verdi ama gecmedi"),
    ],
)
def test_complaint_leaves_out_greetings_and_identity(text: str, expected: str) -> None:
    words, start, end = complaint_from_narrative(text) or ("", 0, 0)
    assert words == expected and text[start:end] == expected


# Sim review r3 m4: greetings with a particle, closings, and a stated fear at either end.
@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("merhaba ya basim agriyo", "basim agriyo"),
        ("merhaba ya. basim agriyo", "basim agriyo"),
        ("selam hocam, karnim agriyo", "karnim agriyo"),
        ("basim donuyo, ben korkmak yani. şukran", "basim donuyo"),
        ("gogsum sikisiyo teşekkürler", "gogsum sikisiyo"),
        ("gogsum sikisiyo sağ olun", "gogsum sikisiyo"),
        ("basim agriyo 3 gundur. bu tümör mü?", "basim agriyo 3 gundur."),
        ("sag kolum agriyo", "sag kolum agriyo"),  # "sağ" alone is a side, not a thanks
        ("ya işte başım ağrıyor", "ya işte başım ağrıyor"),  # a particle without a greeting stays
    ],
)
def test_complaint_leaves_out_particles_closings_and_fears(text: str, expected: str) -> None:
    words, start, end = complaint_from_narrative(text) or ("", 0, 0)
    assert words == expected and text[start:end] == expected


def test_a_fear_goes_to_the_staff_concerns_only() -> None:
    assert concerns_from_narrative("basim agriyo 3 gundur. bu tümör mü?") == ["bu tümör mü?"]
    assert concerns_from_narrative("ben korkmak yani. şukran") == ["ben korkmak yani"]
    assert concerns_from_narrative("korkuyorum, kanser mi bu") == ["korkuyorum", "kanser mi bu"]
    assert concerns_from_narrative("tümör ameliyatı oldum") == []  # history, not a question or fear
    assert complaint_from_narrative("korkuyorum") is None


def test_a_turn_covered_by_another_item_adds_nothing() -> None:
    hypertension = ("hypertension", ["Yüksek tansiyon"])
    assert covered_by_items("tansiyonum var", [hypertension])
    assert not covered_by_items("tansiyonum var, göğsüm de sıkışıyor", [hypertension])
    assert not covered_by_items("tansiyonum var", [])


def test_medicines_of_every_clause_are_kept() -> None:
    text = "her gün aspirin bi de ağrı kesici içiyorum, şeker hastasıyım metformin kullanıyom"
    value, added = merge_medicine_text("aspirin, ağrı kesici", text, [(0, 42)])
    assert value == "aspirin, ağrı kesici, şeker hastasıyım metformin kullanıyorum"
    assert [text[a:b] for a, b in added] == ["şeker hastasıyım metformin kullanıyom"]
    # Someone else's medicine and a denial are never added.
    assert merge_medicine_text("aspirin", "aspirin içiyorum. babam insülin kullanıyor", [(0, 16)]) == (
        "aspirin",
        [],
    )
    assert merge_medicine_text("aspirin", "aspirin içiyorum, başka ilaç kullanmıyorum", [(0, 16)])[1] == []
    assert is_medicine_item("medicine_list") and is_medicine_item("x", ["Kullandığı ilaçlar"])
    assert not is_medicine_item("chief_complaint", ["Ana şikâyet"])


@pytest.mark.parametrize("text", ["merhaba", "evet", "bu kadar", "sağolsun", "ben Ayşe"])
def test_a_turn_with_no_story_gives_no_complaint(text: str) -> None:
    assert complaint_from_narrative(text) is None


def test_cue_stems_are_a_stricter_subset_of_the_one_item_vocabulary() -> None:
    from onvizit_protocols.item_vocab import CUE_STEMS, ITEM_SYNONYMS

    for item_id, entries in CUE_STEMS.items():
        own = {stems[0] for stems in ITEM_SYNONYMS[item_id]}
        assert all(any(s in own for s in entry) for entry in entries), item_id


def test_a_told_check_is_not_a_question_against_the_budget(engine: SessionEngine) -> None:
    """Pack revision 12 (sim review r11b M1/C3): an item put to the patient as a check of what the story
    already told counts as a check, not a new question, so it does not use up the question budget or the
    fatigue cap; the answer is recorded as usual and decides triage once given (P2, P10)."""
    log = _opened()
    log.add("facts_extracted", facts=[_fact("c", "chest_pain_present", "yes")])
    log.add("narrative_finished")
    state = engine.replay(log.events)
    assert state.question is not None and state.question["item_id"] == "chest_pain_present"
    log.answer("chest_pain_present", "yes")
    state = engine.replay(log.events)
    assert state.answers["chest_pain_present"]["value"] == "yes"
    assert state.questions_answered == 0
    log.answer("cp_rest_20", "no")
    assert engine.replay(log.events).questions_answered == 1
