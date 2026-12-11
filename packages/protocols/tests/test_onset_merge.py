"""One onset question (SIGNOFF.md revision 6): ``onset`` is the only onset question asked; ``onset_unit``
and ``onset_amount`` are derived items, filled only from the values the same ``onset`` answer states."""

from __future__ import annotations

from typing import Any

import pytest
from conftest import REPO_PACKS, load_raw
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols.compiler import PackCompileError, compile_pack
from onvizit_protocols.dsl import PackSpec
from onvizit_protocols.frontier import apply_plan
from onvizit_protocols.i18n import source_sha256

DERIVED = ("onset_unit", "onset_amount")
SIX_DAYS = [{"item_id": "onset_unit", "value": "gun"}, {"item_id": "onset_amount", "value": 6}]


@pytest.fixture(scope="module")
def repo() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


@pytest.fixture(scope="module")
def engine(repo: PackRegistry) -> SessionEngine:
    return SessionEngine(repo)


def onset_log(dept: str = "genel", **answer: Any) -> Log:
    log = Log().start(dept)
    log.add("question_presented", item_id="onset", chosen_by="static")
    log.add(
        "answer_recorded", item_id="onset", value=answer.pop("value", "few_days"), skipped=False, **answer
    )
    return log


# --------------------------------------------------------------------------- the pack


def test_onset_is_one_free_duration_question(repo: PackRegistry) -> None:
    items = repo.pack("genel").items
    onset = items["onset"]
    assert onset.text_tr == "Şikâyetiniz ne zamandır var?"
    assert onset.help_tr == "Örneğin: dünden beri, 3 gündür, 2 haftadır."
    assert [o.code for o in onset.options] == ["today", "few_days", "weeks", "months"]  # chips stay
    for item_id in DERIVED:
        assert items[item_id].derived_from == "onset", item_id
        assert items[item_id].module is None, item_id
    assert "onset_detail" not in repo.pack("genel").modules
    # The child core has a single onset question already: no derived items there.
    assert not set(DERIVED) & set(repo.pack("pediatri").items)


def test_translations_follow_the_new_onset_text(repo: PackRegistry) -> None:
    for lang in ("en", "ar", "ru"):
        loc = repo.localized("genel", lang)
        assert (
            loc.clips["item:onset:text"].text != repo.localized("genel", "tr").clips["item:onset:text"].text
        )
        assert "item:onset:help" in loc.clips, lang


def test_translation_source_hashes_are_current() -> None:
    import yaml

    for lang in ("en", "ar", "ru"):
        doc = yaml.safe_load((REPO_PACKS / "i18n" / lang / "common.yaml").read_text(encoding="utf-8"))
        spec = PackSpec.model_validate(
            yaml.safe_load((REPO_PACKS / "common.yaml").read_text(encoding="utf-8"))
        )
        assert doc["source_sha256"] == source_sha256(spec), lang


@pytest.mark.parametrize("value", ["today", "few_days", "weeks", "months"])
def test_derived_items_are_never_asked(engine: SessionEngine, value: str) -> None:
    state = engine.replay(onset_log(value=value).events)
    for item_id in DERIVED:
        assert item_id not in state.active_items
        assert item_id not in state.eligible
    log = onset_log(value=value)
    for _ in range(80):
        state = engine.replay(log.events)
        if state.screen != "question":
            break
        q = state.question
        assert q is not None and q["item_id"] not in DERIVED
        log.answer(q["item_id"], _safe(q))
    assert state.screen != "question"


def _safe(q: dict[str, Any]) -> Any:
    if q["kind"] == "yes_no":
        return "no"
    if q["kind"] in {"single_choice", "multi_choice"}:
        code = q["options"][0]["code"]
        return [code] if q["kind"] == "multi_choice" else code
    if q["kind"] in {"number", "scale"}:
        return q["min"] if q["min"] is not None else 1
    return "yok"


def test_planner_cannot_add_a_derived_item(repo: PackRegistry) -> None:
    assert apply_plan(repo.pack("genel"), frozenset(), ["onset_amount", "pain_present"]) == ["pain_present"]


# --------------------------------------------------------------------------- the engine


def test_answer_records_the_related_values_of_its_own_words(engine: SessionEngine) -> None:
    log = onset_log(related=SIX_DAYS)
    state = engine.replay(log.events)
    assert engine.replay(log.events) == state  # P15
    assert state.answers["onset"]["value"] == "few_days"
    ref = state.answers["onset"]["evidence"]
    for item_id, value in (("onset_unit", "gun"), ("onset_amount", 6)):
        assert state.answers[item_id]["value"] == value
        assert state.answers[item_id]["evidence"] == ref  # the same answer event
        assert state.answers[item_id]["source"] == "answer"
    assert state.questions_answered == 1  # one question asked
    assert state.rejected_events == []
    summary = engine.patient_summary(state)
    values = {i["item_id"]: i["value_tr"] for s in summary["sections"] for i in s["items"]}
    assert values["onset_amount"] == "6 gün önce"
    assert values["onset_unit"] == "Gün"


def test_without_an_amount_nothing_is_derived(engine: SessionEngine) -> None:
    state = engine.replay(onset_log().events)
    assert not set(DERIVED) & set(state.answers)
    summary = engine.patient_summary(state)
    shown = {i["item_id"] for s in summary["sections"] for i in s["items"]}
    assert not set(DERIVED) & shown  # never "not asked" in the summary either


@pytest.mark.parametrize(
    "related",
    [
        [{"item_id": "pain_present", "value": "yes"}],  # not derived from onset
        [{"item_id": "onset_amount", "value": 500}],  # out of range
        [{"item_id": "onset_unit", "value": "decade"}],  # not an option
        [{"item_id": "nope", "value": 1}],
    ],
)
def test_only_valid_values_of_derived_items_are_recorded(engine: SessionEngine, related: list[Any]) -> None:
    state = engine.replay(onset_log(related=related).events)
    assert state.answers["onset"]["value"] == "few_days"
    assert set(state.answers) == {"onset"}
    assert [r["reason"] for r in state.rejected_events] == ["related_dropped"]


def test_related_values_ride_only_on_a_real_answer(engine: SessionEngine) -> None:
    for value in ("unknown", "not_understood"):
        state = engine.replay(onset_log(value=value, related=SIX_DAYS).events)
        assert not set(DERIVED) & set(state.answers), value
    other = Log().start("genel")
    other.add("question_presented", item_id="pain_present")
    other.add("answer_recorded", item_id="pain_present", value="no", skipped=False, related=SIX_DAYS)
    state = engine.replay(other.events)
    assert not set(DERIVED) & set(state.answers)


def test_a_new_onset_answer_replaces_the_derived_values(engine: SessionEngine) -> None:
    log = onset_log(related=SIX_DAYS)
    log.add("summary_edited", item_id="onset", value="months")
    state = engine.replay(log.events)
    assert state.answers["onset"]["value"] == "months"
    assert not set(DERIVED) & set(state.answers)


def test_narrative_and_reply_facts_never_fill_derived_items(engine: SessionEngine) -> None:
    log = Log()
    log.add("session_started", department_booked="genel", language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="genel")
    log.add("narrative_submitted", text_ref="narr-1", source="typed")
    facts = [
        {"fact_id": "f1", "item_id": "onset", "value": "few_days", "spans": []},
        {"fact_id": "f2", "item_id": "onset_amount", "value": 6, "spans": []},
    ]
    log.add("facts_extracted", facts=facts, yellow_review=[])
    state = engine.replay(log.events)
    assert [p["item_id"] for p in state.pending_confirmations] == ["onset"]
    assert [r["reason"] for r in state.rejected_events] == ["derived_item"]


def _story_onset(engine: SessionEngine, related: list[Any], decision: str = "confirm", **more: Any) -> Any:
    log = Log()
    log.add("session_started", department_booked="genel", language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="genel")
    log.add("narrative_submitted", text_ref="narr-1", source="typed", max_turns=3)
    fact = {"fact_id": "f1", "item_id": "onset", "value": "months", "spans": [{"start": 0, "end": 9}]}
    log.add("facts_extracted", facts=[{**fact, "related": related}], yellow_review=[], text_ref="t1")
    for extra in more.get("later", []):
        log.add("narrative_submitted", text_ref="narr-2", source="typed")
        log.add("facts_extracted", facts=[extra], yellow_review=[], text_ref="t2")
    log.add("narrative_finished")
    pending = engine.replay(log.events).pending_confirmations
    log.add("fact_decided", fact_id="f1", decision=decision)
    return pending, engine.replay(log.events), log


TWO_MONTHS = [{"item_id": "onset_unit", "value": "ay"}, {"item_id": "onset_amount", "value": 2}]


def test_a_confirmed_story_onset_records_the_amount_its_words_state(engine: SessionEngine) -> None:
    """Sim review r2 m5: "2 aydır" in the story keeps its precision, through the onset fact only."""
    pending, state, log = _story_onset(engine, TWO_MONTHS)
    assert [p["item_id"] for p in pending] == ["onset"]  # never a fact of its own
    assert pending[0]["value_tr"].endswith("(2 ay önce)")  # the patient sees what is recorded
    assert state.answers["onset"]["value"] == "months"
    for item_id, value in (("onset_unit", "ay"), ("onset_amount", 2)):
        assert state.answers[item_id]["value"] == value
        assert state.answers[item_id]["source"] == "narrative"
        assert state.answers[item_id]["evidence"] == state.answers["onset"]["evidence"]
    assert state.rejected_events == []
    assert engine.replay(log.events) == state  # P15


def test_a_rejected_or_conflicting_story_onset_records_no_amount(engine: SessionEngine) -> None:
    _, state, _ = _story_onset(engine, TWO_MONTHS, decision="reject")
    assert not set(DERIVED) & set(state.answers)
    later = {"fact_id": "f2", "item_id": "onset", "value": "weeks", "spans": []}
    pending, state, _ = _story_onset(engine, TWO_MONTHS, later=[later])
    assert pending[0]["conflict"] and "(" not in pending[0]["value_tr"]
    assert not set(DERIVED) & set(state.answers)


def test_a_story_fact_carries_only_valid_derived_values(engine: SessionEngine) -> None:
    bad = [{"item_id": "pain_present", "value": "yes"}, {"item_id": "onset_amount", "value": 500}]
    _, state, _ = _story_onset(engine, bad)
    assert set(state.answers) == {"onset"}
    assert [r["reason"] for r in state.rejected_events] == ["related_dropped"]


def test_old_logs_with_asked_unit_and_amount_still_replay(engine: SessionEngine) -> None:
    log = onset_log()
    log.answer("onset_unit", "hafta")
    log.answer("onset_amount", 2)
    first = engine.replay(log.events)
    assert first.answers["onset_unit"]["value"] == "hafta"
    assert first.answers["onset_amount"]["value"] == 2
    assert first.rejected_events == []
    assert engine.replay(log.events) == first  # P15


# --------------------------------------------------------------------------- the compiler


def _with_derived(**fields: Any) -> dict[str, Any]:
    common = load_raw("common_test")
    common["items"].append(
        {
            "id": "complaint_days",
            "kind": "number",
            "tier": "T1",
            "section": "complaint",
            "label_tr": "Gün",
            "text_tr": "Kaç gündür?",
            "min": 1,
            "max": 100,
            "derived_from": "severity",
            **fields,
        }
    )
    return common


def _build(common: dict[str, Any]) -> Any:
    spec = PackSpec.model_validate(load_raw("test_kardiyo"))
    return compile_pack(spec, {"common_test": PackSpec.model_validate(common)})


def test_compiler_accepts_a_plain_derived_item() -> None:
    assert _build(_with_derived()).items["complaint_days"].derived_from == "severity"


@pytest.mark.parametrize(
    ("fields", "message"),
    [
        ({"derived_from": "nope"}, "unknown item"),
        ({"derived_from": "complaint_days"}, "itself"),
        ({"module": "pregnancy"}, "module"),
        ({"red_flag": True}, "red flag"),
    ],
)
def test_compiler_rejects_bad_derived_items(fields: dict[str, Any], message: str) -> None:
    with pytest.raises(PackCompileError, match=message):
        _build(_with_derived(**fields))


def test_compiler_rejects_derived_items_in_precedence() -> None:
    common = _with_derived()
    common.setdefault("precedence", []).append({"before": "severity", "after": "complaint_days"})
    with pytest.raises(PackCompileError, match="precedence"):
        _build(common)


# --------------------------------------------------------------------------- sim review r2 m8


def _pain_story(engine: SessionEngine) -> Log:
    log = Log()
    log.add("session_started", department_booked="genel", language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="genel")
    log.add("narrative_submitted", text_ref="narr-1", source="typed")
    fact = {"fact_id": "p1", "item_id": "pain_present", "value": "yes", "spans": [{"start": 0, "end": 5}]}
    log.add("facts_extracted", facts=[fact], yellow_review=[])
    return log


def test_a_pending_pain_fact_plans_the_pain_questions_before_the_end_check(engine: SessionEngine) -> None:
    """The pain module's questions are asked with the others, not after the end check (progress 1.0);
    the pending fact itself still decides nothing (P2)."""
    log = _pain_story(engine)
    state = engine.replay(log.events)
    assert {"pain_score", "pain_sites"} <= set(state.active_items)
    assert "pain_present" not in state.answers and state.deferred.count("pain_present") == 1
    asked: list[str] = []
    for _ in range(80):
        if state.screen != "question":
            break
        item = engine.static_next(state)
        assert item is not None
        asked.append(item)
        spec = engine.registry.pack("genel").items[item]
        value: Any = {"yes_no": "no", "scale": 3, "number": 30, "free_text": "x"}.get(spec.kind)
        if spec.kind in ("single_choice", "multi_choice"):
            code = spec.options[0].code
            value = code if spec.kind == "single_choice" else [code]
        log.add("question_presented", item_id=item, chosen_by="static")
        log.add("answer_recorded", item_id=item, value=value, skipped=False)
        state = engine.replay(log.events)
    assert "pain_score" in asked and state.screen == "confirm"
    log.add("fact_decided", fact_id="p1", decision="confirm")
    state = engine.replay(log.events)
    assert state.screen != "question"  # nothing left to ask after the end check


def test_a_rejected_pain_fact_closes_the_provisional_module(engine: SessionEngine) -> None:
    log = _pain_story(engine)
    log.add("fact_decided", fact_id="p1", decision="reject")
    state = engine.replay(log.events)
    assert "pain_score" not in state.active_items
