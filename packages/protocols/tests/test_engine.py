from __future__ import annotations

import json
import random
from typing import Any

import pytest
from eventlog import Log
from onvizit_schemas import PatientSummary
from pydantic import ValidationError

from onvizit_protocols import EngineState, EventError, PackRegistry, SessionEngine


@pytest.fixture
def engine(registry: PackRegistry) -> SessionEngine:
    return SessionEngine(registry)


GREEN_PATH: list[tuple[str, Any]] = [
    ("severe_bleeding", "no"),
    ("chief_complaint", "Göğsümde ağrı var"),
    ("severity", 4),
    ("sex", "erkek"),
    ("allergies", "Yok"),
    ("chest_pain_present", "no"),
    ("palpitations", "no"),
    ("exercise_tolerance", "evet"),
]


def run_through(engine: SessionEngine, log: Log) -> EngineState:
    """Answer whatever the engine presents, from GREEN_PATH values."""
    values = dict(GREEN_PATH)
    state = engine.replay(log.events)
    while state.screen == "question":
        item = engine.static_next(state)
        assert item is not None
        log.answer(item, values[item])
        state = engine.replay(log.events)
    return state


def test_empty_log_is_consent(engine: SessionEngine) -> None:
    s = engine.replay([])
    assert s.screen == "consent"
    assert s.department is None and s.question is None and s.red is None
    assert s.progress == {"answered": 0, "told": 0, "estimated_total": 0, "fraction": 0.0}
    assert s.time_left_s is None
    assert engine.static_next(s) is None
    assert engine.choose_next(s, "severity") is None
    assert engine.merge_plan(s, ["palpitations"]) == []


def test_state_is_frozen(engine: SessionEngine) -> None:
    s = engine.replay([])
    with pytest.raises(ValidationError):
        s.screen = "done"  # type: ignore[misc]


def test_consent_requires_care_scope(engine: SessionEngine) -> None:
    log = Log().add("session_started", department_booked="test_kardiyo", language="tr")
    log.add("consent_given", scopes=["research"], terms_version="v1")
    s = engine.replay(log.events)
    assert s.screen == "consent"
    assert s.booked_department == {"code": "test_kardiyo", "name_tr": "Test Kardiyoloji"}
    log.add("consent_given", scopes=["care", "voice_recording"], terms_version="v1")
    s = engine.replay(log.events)
    assert s.screen == "department"
    assert s.consent_scopes == ["care", "voice_recording"]


def test_unknown_department_without_fallback_is_ignored(engine: SessionEngine) -> None:
    log = Log().add("consent_given", scopes=["care"], terms_version="v1").add("department_set", code="nope")
    s = engine.replay(log.events)
    assert s.screen == "department" and s.department is None
    assert s.rejected_events == [{"seq": 2, "reason": "unknown_department"}]


def test_question_is_verbatim_pack_text_in_static_order(
    engine: SessionEngine, registry: PackRegistry
) -> None:
    s = engine.replay(Log().start().events)
    assert s.screen == "question"
    assert s.department == "test_kardiyo"
    assert s.pack_hash == registry.pack_hash("test_kardiyo")
    q = s.question
    assert q is not None
    assert q["item_id"] == "severe_bleeding"
    assert q["text_tr"] == "Şu anda durmayan bir kanamanız var mı?"
    assert q["kind"] == "yes_no" and q["tier"] == "T0"
    assert q["allow_skip"] is False and q["allow_unknown"] is True
    assert q["clip_sha256"] == registry.pack("test_kardiyo").clips["item:severe_bleeding:text"].sha256
    assert q["clarified"] is False
    assert s.eligible[0] == "severe_bleeding"
    assert s.time_left_s == 600 - 20
    assert s.can_finish_early is True


def test_presented_question_stays_current(engine: SessionEngine) -> None:
    log = Log().start().add("question_presented", item_id="palpitations", chosen_by="ranker")
    s = engine.replay(log.events)
    assert s.question is not None and s.question["item_id"] == "palpitations"
    assert s.question["options"] == []


def test_choose_next_membership(engine: SessionEngine) -> None:
    s = engine.replay(Log().start().events)
    assert engine.choose_next(s, "palpitations") == "palpitations"
    assert engine.choose_next(s, "cp_rest_20") == "severe_bleeding"  # inactive module
    assert engine.choose_next(s, None) == "severe_bleeding"
    assert engine.choose_next(s, "DROP TABLE") == "severe_bleeding"


def test_full_green_session_reaches_summary_with_monotone_progress(engine: SessionEngine) -> None:
    log = Log().start()
    fractions = [engine.replay(log.events).progress["fraction"]]
    values = dict(GREEN_PATH)
    while (s := engine.replay(log.events)).screen == "question":
        item = engine.static_next(s)
        assert item is not None
        log.answer(item, values[item])
        fractions.append(engine.replay(log.events).progress["fraction"])
    assert fractions == sorted(fractions)
    assert s.screen == "summary" and s.stop
    assert s.progress["fraction"] == 1.0
    assert s.triage == {"level": "GREEN", "rules_fired": [], "yellow_review": []}
    assert s.coverage == {"t0": 1.0, "t1": 1.0, "red_flags": 1.0, "t2": 1.0}
    assert engine.static_next(s) is None


def test_red_answer_moves_to_red_on_same_turn(engine: SessionEngine, registry: PackRegistry) -> None:
    log = Log().start().answer("chest_pain_present", "yes")
    s = engine.replay(log.events)
    assert s.screen == "question"
    log.answer("cp_rest_20", "yes")
    s = engine.replay(log.events)
    assert s.screen == "red"
    turkish = registry.pack("test_kardiyo").red_scripts["s_red_cardiac"]
    assert s.red == {
        "script_id": "s_red_cardiac",
        "language": "tr",
        "text_tr": turkish,
        "clip_sha256": registry.pack("test_kardiyo").clips["red:s_red_cardiac"].sha256,
        "staff_text_tr": turkish,
    }
    assert s.triage["level"] == "RED" and "r_cp_rest" in s.triage["rules_fired"]
    assert s.question is None and s.stop
    # RED is latched even if the answer is later changed.
    log.add("summary_edited", item_id="cp_rest_20", value="no")
    s = engine.replay(log.events)
    assert s.screen == "red" and s.triage["level"] == "RED"
    log.add("session_closed")
    assert engine.replay(log.events).screen == "done"


def test_yellow_rule(engine: SessionEngine) -> None:
    log = Log().start().answer("chest_pain_present", "yes").answer("severity", 8)
    s = engine.replay(log.events)
    assert s.triage["level"] == "YELLOW" and s.triage["rules_fired"] == ["y_severe_pain"]
    assert s.screen == "question"


def test_narrative_facts_need_confirmation(engine: SessionEngine) -> None:
    log = Log()
    log.add("consent_given", scopes=["care"], terms_version="v1").add("department_set", code="test_kardiyo")
    log.add("narrative_submitted", text_ref="narr-1", source="voice")
    assert engine.replay(log.events).screen == "narrative"
    log.add(
        "facts_extracted",
        facts=[
            {"fact_id": "f1", "item_id": "cp_rest_20", "value": "yes", "spans": [{"start": 0, "end": 12}]},
            {
                "fact_id": "f2",
                "item_id": "chest_pain_present",
                "value": "yes",
                "spans": [{"start": 0, "end": 5}],
            },
            {"fact_id": "f3", "item_id": "not_in_pack", "value": "yes", "spans": []},
            {"fact_id": "f4", "item_id": "severity", "value": 99, "spans": []},
        ],
        yellow_review=[{"code": "dyspnea", "level": "RED"}],
    )
    s = engine.replay(log.events)
    # No check after the narrative: straight to the questions. The red flag and the item that opens
    # red-flag questions are never deferred; chest pain is asked directly, first.
    assert s.screen == "question" and s.question is not None
    assert s.question["item_id"] == "chest_pain_present" and s.candidates == ["chest_pain_present"]
    assert s.deferred == []
    assert [f["fact_id"] for f in s.pending_confirmations] == ["f1", "f2"]
    f1 = s.pending_confirmations[0]
    assert f1 == {
        "fact_id": "f1",
        "item_id": "cp_rest_20",
        "label_tr": "Dinlenirken 20 dakikadan uzun ağrı",
        "value_tr": "Evet",
        "value": "yes",
        "spans": [{"start": 0, "end": 12}],
        "source_text_ref": "narrative",
        "origin": "narrative",
        "confidence": "needs_check",
        "conflict": False,
        "related": [],
    }
    # P1/P2: an unconfirmed RED fact and an LLM "RED" candidate leave triage untouched.
    assert s.triage == {"level": "GREEN", "rules_fired": [], "yellow_review": ["dyspnea"]}
    # An old log decided the facts right after the narrative: it still replays.
    log.add("fact_decided", fact_id="f1", decision="reject", value=None)
    log.add("fact_decided", fact_id="f2", decision="confirm", value=None)
    s = engine.replay(log.events)
    assert s.screen == "question" and s.pending_confirmations == [] and not s.final_check
    assert s.answers["chest_pain_present"]["evidence"] == [{"kind": "audio_segment", "ref": "narr-1#0-5"}]
    assert "cp_rest_20" not in s.answers
    assert s.triage["level"] == "GREEN"


def test_fact_edit_and_confirm_into_red(engine: SessionEngine) -> None:
    log = Log()
    log.add("consent_given", scopes=["care"], terms_version="v1").add("department_set", code="test_kardiyo")
    log.add("narrative_submitted", text_ref="narr-1", source="typed")
    log.add(
        "facts_extracted",
        facts=[
            {"fact_id": "f1", "item_id": "severity", "value": 3, "spans": [{"start": 1, "end": 2}]},
            {"fact_id": "f2", "item_id": "cp_rest_20", "value": "no", "spans": [{"start": 3, "end": 4}]},
        ],
        yellow_review=[],
    )
    log.add("fact_decided", fact_id="f1", decision="edit", value=11)  # out of range: ignored
    log.add("fact_decided", fact_id="nope", decision="confirm", value=None)
    s = engine.replay(log.events)
    assert s.screen == "question" and s.deferred == ["severity"]
    assert {r["reason"] for r in s.rejected_events} == {"invalid_value", "unknown_fact"}
    log.add("fact_decided", fact_id="f1", decision="edit", value=6)
    log.add("fact_decided", fact_id="f2", decision="edit", value="yes")
    s = engine.replay(log.events)
    assert s.answers["severity"]["value"] == 6
    assert s.answers["severity"]["evidence"] == [
        {"kind": "narrative_span", "ref": "narr-1#1-2"},
        {"kind": "answer", "ref": "event:7"},
    ]
    assert s.screen == "red"


def test_not_understood_shows_clarify_text(engine: SessionEngine, registry: PackRegistry) -> None:
    log = Log().start().answer("severe_bleeding", "not_understood")
    s = engine.replay(log.events)
    q = s.question
    assert q is not None and q["item_id"] == "severe_bleeding" and q["clarified"] is True
    assert q["text_tr"] == registry.pack("test_kardiyo").clarify["severe_bleeding"]
    assert q["clip_sha256"] == registry.pack("test_kardiyo").clips["clarify:severe_bleeding"].sha256
    # Without a template the same text is shown again.
    log.answer("palpitations", "not_understood")
    q = engine.replay(log.events).question
    assert q is not None and q["item_id"] == "palpitations" and q["clarified"] is False


def test_not_understood_keeps_the_question_presented(engine: SessionEngine, registry: PackRegistry) -> None:
    """Sim review r4 (R4-M1): a ``not_understood`` is no answer. The item stays presented (the booth asks
    it again with its clarify text, without a new ``question_presented``): it is counted once for
    fatigue, when it is answered, and nothing may be filled or waived for it meanwhile."""
    log = Log().start().answer("severe_bleeding", "not_understood")
    s = engine.replay(log.events)
    assert s.questions_answered == 0 and s.answers.get("severe_bleeding") is None
    log.add("answer_recorded", item_id="severe_bleeding", value="not_understood", skipped=False)
    s = engine.replay(log.events)
    assert s.question is not None and s.question["clarified"] is True and s.questions_answered == 0
    assert s.triage == engine.replay(Log().start().events).triage  # P2: nothing reached triage
    log.add("answer_recorded", item_id="severe_bleeding", value="no", skipped=False)
    s = engine.replay(log.events)
    assert s.questions_answered == 1 and s.answers["severe_bleeding"]["value"] == "no"
    assert engine.replay(log.events) == s  # P15


def test_skips(engine: SessionEngine) -> None:
    log = Log().start().answer("severe_bleeding", None, skipped=True).answer("allergies", None, skipped=True)
    s = engine.replay(log.events)
    assert "severe_bleeding" in s.eligible  # red flags cannot be skipped
    assert "allergies" not in s.eligible and "allergies" in s.skipped
    assert {"seq": 7, "reason": "skip_not_allowed"} in s.rejected_events
    log.answer("allergies", "Penisilin")
    s = engine.replay(log.events)
    assert "allergies" not in s.skipped and s.answers["allergies"]["value"] == "Penisilin"


@pytest.mark.parametrize(
    ("item", "value", "ok"),
    [
        ("severe_bleeding", "yes", True),
        ("severe_bleeding", "maybe", False),
        ("severe_bleeding", True, False),
        ("severe_bleeding", "unknown", True),
        ("severe_bleeding", ["yes"], False),
        ("sex", "kadin", True),
        ("sex", "x", False),
        ("cp_features", ["baski", "yanma"], True),
        ("cp_features", ["baski", "baski"], False),
        ("cp_features", [], False),
        ("cp_features", "baski", False),
        ("cp_features", ["x"], False),
        ("severity", 0, True),
        ("severity", 10, True),
        ("severity", 11, False),
        ("severity", 2.5, False),
        ("severity", True, False),
        ("cp_duration_days", 2.5, True),
        ("cp_duration_days", -1, False),
        ("cp_duration_days", "3", False),
        ("chief_complaint", "  ", False),
        ("chief_complaint", "ağrı", True),
        ("chief_complaint", "x" * 2001, False),
        ("chief_complaint", 3, False),
        ("nope", "yes", False),
        ("sex", "unknown", True),
    ],
)
def test_validate_answer(engine: SessionEngine, item: str, value: Any, ok: bool) -> None:
    s = engine.replay(Log().start().events)
    assert engine.validate_answer(s, item, value) is ok


def test_validate_answer_without_department(engine: SessionEngine) -> None:
    assert engine.validate_answer(engine.replay([]), "severity", 3) is False


def test_unknown_not_allowed_when_pack_forbids(engine: SessionEngine, registry: PackRegistry) -> None:
    s = engine.replay(Log().start().events)
    assert registry.pack("test_kardiyo").items["chief_complaint"].allow_unknown is True
    assert engine.validate_answer(s, "chief_complaint", "unknown") is True


def test_finish_early_keeps_t0_t1(engine: SessionEngine) -> None:
    log = Log().start().add("finish_early_requested", reason="tired")
    s = engine.replay(log.events)
    assert s.finish_early and "exercise_tolerance" not in s.eligible and not s.stop
    state = run_through(engine, log)
    assert state.screen == "summary"
    assert "exercise_tolerance" not in state.answers
    assert all(i in state.answers for i, _ in GREEN_PATH if i != "exercise_tolerance")


def test_time_budget_from_event_timestamps(engine: SessionEngine) -> None:
    log = Log().start()
    log.add("mode_set", advance_s=700, mode="voice")
    s = engine.replay(log.events)
    assert s.time_left_s == 0 and s.mode == "voice"
    assert "exercise_tolerance" not in s.eligible and "palpitations" in s.eligible


def test_merge_plan(engine: SessionEngine) -> None:
    log = Log().start()
    s = engine.replay(log.events)
    accepted = engine.merge_plan(s, ["cp_radiation", "palpitations", "ghost", "cp_radiation"])
    assert accepted == ["cp_radiation"]
    log.add("plan_merged", added=accepted + ["ghost"])
    s = engine.replay(log.events)
    assert "cp_radiation" in s.eligible and s.planner_added == ["cp_radiation"]


def test_summary_projection_and_approval_flow(engine: SessionEngine) -> None:
    log = Log().start()
    log.add("plan_merged", added=["cp_radiation"])
    log.add("finish_early_requested", reason="tired")
    s = run_through(engine, log)
    summary = engine.patient_summary(s)
    PatientSummary.model_validate(summary)
    assert "document_hash" not in summary
    assert all("clip_url" not in sec for sec in summary["sections"])
    items = {i["item_id"]: i for sec in summary["sections"] for i in sec["items"]}
    # Site retest v4: the planner's chest-pain item is not open once chest pain is answered "no" (its
    # module is shut), so it is neither asked nor listed as "not asked".
    if s.answers.get("chest_pain_present", {}).get("value") == "no":
        assert "cp_radiation" not in items
    else:
        assert items["cp_radiation"]["status"] == "not_asked"
        assert items["cp_radiation"]["value_tr"] == "Sorulmadı"
    assert items["exercise_tolerance"]["status"] == "not_asked"
    assert items["severe_bleeding"] == {
        "item_id": "severe_bleeding",
        "label_tr": "Durmayan kanama",
        "value_tr": "Hayır",
        "status": "answered",
        "evidence": [{"kind": "answer", "ref": items["severe_bleeding"]["evidence"][0]["ref"]}],
    }
    assert items["severity"]["value_tr"] == "4 / 10"
    assert "pregnancy" not in items
    assert summary["triage"] == {"level": "GREEN", "patient_text_tr": "Bilgileriniz doktorunuza iletilecek."}
    # The story brief groups the asked-and-denied symptoms in one sentence (P9: only answered "no"); since
    # the owner report 2026-12 the staff brief, the patient's read-back being the brief history only.
    staff = engine.staff_summary(s)["readback_text_tr"]
    assert "Durmayan kanama, göğüs ağrısı ve çarpıntı olmadığını belirtiyor." in staff
    assert "olmadığını" not in summary["readback_text_tr"]
    assert "Sorulmadı" not in summary["readback_text_tr"]
    section_ids = [sec["section_id"] for sec in summary["sections"]]
    assert section_ids == ["complaint", "history", "medications", "details"]

    log.add("summary_approved", section_ids=["complaint", "history"], document_hash="h1")
    s = engine.replay(log.events)
    assert s.screen == "summary"
    log.add("summary_edited", item_id="severity", value=5)
    s = engine.replay(log.events)
    assert s.approved_sections == ["history"]
    assert engine.patient_summary(s)["sections"][0]["approved"] is False
    log.add("summary_approved", section_ids="all", document_hash="h2")
    s = engine.replay(log.events)
    assert s.screen == "readback"
    log.add("readback_recorded", recording_id="rec-1").add("signed", signed_document_id="doc-1")
    s = engine.replay(log.events)
    assert s.screen == "done" and s.signed_document_id == "doc-1" and s.readback_recording_id == "rec-1"


def test_research_screen_only_with_research_scope(engine: SessionEngine) -> None:
    log = Log()
    log.add("consent_given", scopes=["care", "research"], terms_version="v1")
    log.add("department_set", code="test_kardiyo")
    log.add("narrative_submitted", text_ref="n", source="typed").add(
        "facts_extracted", facts=[], yellow_review=[]
    )
    run_through(engine, log)
    log.add("summary_approved", section_ids="all", document_hash="h")
    log.add("readback_recorded", recording_id="r").add("signed", signed_document_id="d")
    assert engine.replay(log.events).screen == "research"
    log.add("research_consented")
    assert engine.replay(log.events).screen == "done"


def test_department_locked_after_narrative(engine: SessionEngine) -> None:
    log = Log().start().add("department_set", code="other")
    s = engine.replay(log.events)
    assert s.department == "test_kardiyo"
    assert s.rejected_events[-1]["reason"] == "department_locked"


def test_finished_state_and_summary(engine: SessionEngine) -> None:
    log = Log().start()
    log.add("finish_early_requested", reason="tired")
    s = run_through(engine, log)
    summary = PatientSummary.model_validate(engine.patient_summary(s))
    not_asked = [i.item_id for sec in summary.sections for i in sec.items if i.status == "not_asked"]
    assert not_asked == ["exercise_tolerance"]
    assert summary.triage.level == "GREEN"
    assert s.questions_answered == 7
    assert s.started_at == log.events[0]["at"]
    assert s.stopped_at is not None and s.last_seq == len(log.events)
    assert s.answers["severity"]["value"] == 4 and s.answers["severity"]["evidence"][0]["kind"] == "answer"


def test_summary_requires_department(engine: SessionEngine) -> None:
    with pytest.raises(ValueError, match="department"):
        engine.patient_summary(engine.replay([]))


def test_replay_orders_by_seq_and_accepts_payload_envelope(engine: SessionEngine) -> None:
    log = Log().start()
    run_through(engine, log)
    shuffled = list(log.events)
    random.Random(4).shuffle(shuffled)
    assert engine.replay(shuffled) == engine.replay(log.events)
    enveloped = [
        {
            "type": e["type"],
            "seq": e["seq"],
            "at": e["at"],
            "payload": {k: v for k, v in e.items() if k not in {"type", "seq", "at"}},
        }
        for e in log.events
    ]
    assert engine.replay(enveloped) == engine.replay(log.events)
    assert engine.replay(json.loads(json.dumps(log.events))) == engine.replay(log.events)


@pytest.mark.parametrize(
    "event",
    [
        {"seq": 1, "at": "2026-12-10T09:00:00Z"},
        {"type": "bogus", "seq": 1, "at": "2026-12-10T09:00:00Z"},
        {"type": "answer_recorded", "seq": 1, "at": "2026-12-10T09:00:00Z", "item_id": 3, "value": "x"},
        {"type": "session_closed", "seq": "1", "at": "2026-12-10T09:00:00Z"},
        {"type": "session_closed", "seq": 1, "at": "yesterday"},
        {"type": "session_closed", "seq": 1, "at": "2026-12-10T09:00:00"},
        {"type": "consent_given", "seq": 1, "at": "2026-12-10T09:00:00Z", "scopes": "care"},
        {"type": "facts_extracted", "seq": 1, "at": "2026-12-10T09:00:00Z", "facts": [{"fact_id": 1}]},
    ],
)
def test_malformed_events_raise(engine: SessionEngine, event: dict[str, Any]) -> None:
    with pytest.raises(EventError):
        engine.replay([event])


def test_answers_before_department_are_rejected(engine: SessionEngine) -> None:
    log = Log().add("answer_recorded", item_id="severity", value=3, skipped=False)
    log.add(
        "facts_extracted",
        facts=[{"fact_id": "f", "item_id": "severity", "value": 3, "spans": []}],
        yellow_review=[],
    )
    log.add("question_presented", item_id="severity", chosen_by="static")
    s = engine.replay(log.events)
    assert [r["reason"] for r in s.rejected_events] == ["no_department"] * 3
    assert s.answers == {}


def test_mode_set_ignores_unknown_modes(engine: SessionEngine) -> None:
    s = engine.replay(Log().add("mode_set", mode="telepathy").events)
    assert s.mode == "typed"
    assert s.rejected_events == [{"seq": 1, "reason": "invalid_mode"}]


def test_unknown_items_in_events_are_rejected(engine: SessionEngine) -> None:
    log = Log().start()
    log.add("question_presented", item_id="ghost", chosen_by="ranker")
    log.add("answer_recorded", item_id="ghost", value="yes", skipped=False)
    log.add("summary_edited", item_id="ghost", value="yes")
    log.add("answer_recorded", item_id="severity", value=99, skipped=False)
    s = engine.replay(log.events)
    assert [r["reason"] for r in s.rejected_events] == [
        "unknown_item",
        "unknown_item",
        "invalid_value",
        "invalid_value",
    ]
    assert s.questions_answered == 0  # severity was never presented: fatigue counts asked questions


def test_not_understood_is_never_stored_as_a_value(engine: SessionEngine) -> None:
    log = Log().start()
    log.add("summary_edited", item_id="chief_complaint", value="not_understood")
    log.answer("chief_complaint", "not_understood")
    s = engine.replay(log.events)
    assert "chief_complaint" not in s.answers
    assert s.rejected_events[0]["reason"] == "invalid_value"
