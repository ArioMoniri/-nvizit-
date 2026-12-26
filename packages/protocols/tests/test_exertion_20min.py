"""Pack revision 47 (C-MED ruling (b) on C-SIM verify-5 finding 13; owner approved the wording 2026-12-26
via the orchestrator): exertional chest pain that went on 20 minutes or more although the patient rested.

The question (TEXT) is a T0 red flag: "Evet" is RED (s_red_cardiac), a direct "Bilmiyorum" the staff line
«Yanıtlanmadı: …». It opens only with a chest pain, when the pain comes on exertion (or both), its trigger
is "Bilmiyorum", or the told 20-minute duration check was answered "Hayır"; it comes in the next batch,
before the severity, the allergies, the medicines and the history block, and is asked once. Never filled
from the story or a reply.
"""

from __future__ import annotations

from typing import Any

import pytest
from conftest import REPO_PACKS
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols.engine import ASKED_ONLY_ITEMS
from onvizit_protocols.frontier import red_rule_inputs

ITEM = "cp_exertion_20min"
TEXT = (
    "Yürürken ya da merdiven çıkarken başlayan göğüs ağrınız, durup dinlendiğiniz halde 20 dakikadan "
    "uzun sürdü mü?"
)
PROXY = (
    "Hastanın yürürken ya da merdiven çıkarken başlayan göğüs ağrısı, durup dinlendiği halde 20 dakikadan "
    "uzun sürdü mü?"
)
PAIN = {"fact_id": "s0", "item_id": "chest_pain_present", "value": "yes", "spans": [{"start": 21, "end": 40}]}
TOLD = (
    "Anlattığınıza göre yürürken ya da merdiven çıkarken başlayan göğüs ağrınız, durup dinlendiğiniz halde "
    "20 dakikadan uzun sürdü. Doğru mu?"
)
TOLD_PROXY = (
    "Anlattığınıza göre hastanın yürürken ya da merdiven çıkarken başlayan göğüs ağrısı, durup dinlendiği "
    "halde 20 dakikadan uzun sürdü. Doğru mu?"
)
SKIP = object()  # the patient passes the question over
LABEL = "Eforla başlayıp dinlenmeyle 20 dakikada geçmeyen göğüs ağrısı"
#: Finding 10's precedence: never asked before it once it is open.
LATER = ("severity", "allergies", "current_medicines", "chronic_illness", "previous_surgery", "heart_history")


@pytest.fixture(scope="module")
def repo() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


@pytest.fixture(scope="module")
def engine(repo: PackRegistry) -> SessionEngine:
    return SessionEngine(repo)


def _log(informant: str | None = None, facts: list[dict[str, Any]] | None = None) -> Log:
    log = Log()
    log.add("session_started", department_booked="kardiyoloji", language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="kardiyoloji")
    mark = {} if informant is None else {"informant": informant}
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=1, time_cap_s=600, **mark)
    log.add("facts_extracted", text_ref="t1", source="typed", facts=facts or [])
    return log


def _value(engine: SessionEngine, q: dict[str, Any], given: dict[str, Any]) -> Any:
    if q["item_id"] in given:
        return given[q["item_id"]]
    if q.get("told"):
        return q["told"]["value"]
    if q["item_id"] == "onset":
        # Decision 218: an exertional pain begun in the last days is RED by itself; these visits test the
        # 20-minute question, so the pain is an old one.
        return "months"
    item = engine.registry.pack("kardiyoloji").items[q["item_id"]]
    if item.kind == "yes_no":
        return "no"
    if item.kind == "single_choice":
        return next(o.code for o in item.options if o.code not in ("exertion", "both"))
    if item.kind == "multi_choice":
        return [item.options[-1].code]
    if item.kind in ("number", "scale"):
        return item.min if item.min is not None else 1
    return "metin"


def _run(engine: SessionEngine, log: Log, given: dict[str, Any], limit: int = 60) -> tuple[Any, list[dict]]:
    """Answer every question (``given`` first, else a safe value) to the end; the questions in order."""
    state = engine.replay(log.events)
    asked: list[dict[str, Any]] = []
    for _ in range(limit):
        q = state.question
        if q is None:
            break
        asked.append(q)
        value = _value(engine, q, given)
        if value is SKIP:
            log.answer(q["item_id"], None, skipped=True)
        else:
            log.answer(q["item_id"], value)
        state = engine.replay(log.events)
    return state, asked


def _ids(asked: list[dict[str, Any]]) -> list[str]:
    return [q["item_id"] for q in asked]


def _next_batch_ok(engine: SessionEngine, ids: list[str], opener: str) -> None:
    """Asked once, after its opener, before every LATER item still unasked then, and only red flags, T0 items
    and RED-rule inputs between."""
    assert ids.count(ITEM) == 1, ids
    k = ids.index(ITEM)
    assert ids.index(opener) < k, ids
    for later in LATER:
        # Still unasked when it opened: comes after it.
        if later in ids and ids.index(later) > ids.index(opener):
            assert ids.index(later) > k, (later, ids)
    pack = engine.registry.pack("kardiyoloji")
    red = {i for i, it in pack.items.items() if it.red_flag or it.tier == "T0"} | set(red_rule_inputs(pack))
    between = ids[ids.index(opener) + 1 : k]
    assert set(between) <= red, between


def test_the_item_is_as_approved(repo: PackRegistry) -> None:
    item = repo.pack("kardiyoloji").items[ITEM]
    assert (item.text_tr, item.text_proxy_tr, item.label_tr) == (TEXT, PROXY, LABEL)
    assert item.red_flag and item.tier == "T0" and item.kind == "yes_no"
    # Revision 49 (decision 224): the signed told check, so it is no longer asked-only.
    assert (item.text_told_tr, item.text_told_proxy_tr) == (TOLD, TOLD_PROXY)
    assert ITEM not in ASKED_ONLY_ITEMS


def test_e1_exertion_and_evet_is_red(engine: SessionEngine) -> None:
    state, asked = _run(engine, _log(), {"chest_pain_present": "yes", "cp_trigger": "exertion", ITEM: "yes"})
    assert ITEM in _ids(asked)
    q = next(q for q in asked if q["item_id"] == ITEM)
    assert q["text_tr"] == TEXT
    assert state.triage["level"] == "RED" and "r_cp_exertion_20min" in state.triage["rules_fired"]


def test_e2_both_and_hayir_is_not_red(engine: SessionEngine) -> None:
    state, asked = _run(engine, _log(), {"chest_pain_present": "yes", "cp_trigger": "both", ITEM: "no"})
    ids = _ids(asked)
    _next_batch_ok(engine, ids, "cp_trigger")
    assert state.triage["level"] != "RED", state.triage
    assert "r_cp_exertion_20min" not in state.triage["rules_fired"]


def test_e3_a_told_25_minutes_hayir_to_the_rest_check_then_evet(engine: SessionEngine) -> None:
    told = [
        {
            "fact_id": "s0",
            "item_id": "chest_pain_present",
            "value": "yes",
            "spans": [{"start": 21, "end": 40}],
        },
        {
            "fact_id": "s1",
            "item_id": "cp_rest_20min",
            "value": "yes",
            "spans": [{"start": 0, "end": 20}],
            "told_part": "duration",
            "related": [{"item_id": "cp_told_20min", "value": "yes"}],
        },
    ]
    state, asked = _run(engine, _log(facts=told), {"cp_rest_20min": "no", ITEM: "yes"})
    ids = _ids(asked)
    assert state.answers["cp_rest_20min"]["value"] == "no"
    assert state.answers["cp_told_20min"]["value"] == "yes"
    _next_batch_ok(engine, ids, "cp_rest_20min")
    assert state.triage["level"] == "RED" and "r_cp_exertion_20min" in state.triage["rules_fired"]


def test_e3b_a_told_check_answered_evet_is_red_without_it(engine: SessionEngine) -> None:
    told = [
        {
            "fact_id": "s0",
            "item_id": "chest_pain_present",
            "value": "yes",
            "spans": [{"start": 21, "end": 40}],
        },
        {
            "fact_id": "s1",
            "item_id": "cp_rest_20min",
            "value": "yes",
            "spans": [{"start": 0, "end": 20}],
            "told_part": "duration",
            "related": [{"item_id": "cp_told_20min", "value": "yes"}],
        },
    ]
    state, _ = _run(engine, _log(facts=told), {"cp_rest_20min": "yes"})
    assert "r_cp_rest_20min" in state.triage["rules_fired"]


def test_e4_cp_trigger_bilmiyorum_opens_it(engine: SessionEngine) -> None:
    state, asked = _run(engine, _log(), {"chest_pain_present": "yes", "cp_trigger": "unknown"})
    _next_batch_ok(engine, _ids(asked), "cp_trigger")


@pytest.mark.parametrize("trigger", ["exertion", "unknown"])
def test_e5_no_chest_pain_never_asks_it(engine: SessionEngine, trigger: str) -> None:
    told = [{"fact_id": "s1", "item_id": "cp_trigger", "value": trigger, "spans": [{"start": 0, "end": 9}]}]
    state, asked = _run(engine, _log(facts=told), {"chest_pain_present": "no"})
    assert ITEM not in _ids(asked)
    assert ITEM not in state.answers


def test_e5b_rest_or_other_pain_never_asks_it(engine: SessionEngine) -> None:
    for trigger in ("rest", "other"):
        _, asked = _run(engine, _log(), {"chest_pain_present": "yes", "cp_trigger": trigger})
        assert ITEM not in _ids(asked), trigger


def test_e6_a_direct_bilmiyorum_is_the_staff_line_not_red(engine: SessionEngine) -> None:
    state, _ = _run(engine, _log(), {"chest_pain_present": "yes", "cp_trigger": "exertion", ITEM: "unknown"})
    fired = state.triage["rules_fired"]
    assert "r_cp_exertion_20min" not in fired and "y_red_flag_unknown" in fired
    assert state.triage["level"] != "RED"


def test_e7_the_relatives_form(engine: SessionEngine) -> None:
    _, asked = _run(engine, _log(informant="proxy"), {"chest_pain_present": "yes", "cp_trigger": "exertion"})
    q = next(q for q in asked if q["item_id"] == ITEM)
    assert q["text_tr"] == PROXY


def _told_visit(
    engine: SessionEngine, answer: str, informant: str | None = None
) -> tuple[Any, dict[str, Any]]:
    """Decision 224: the story told the chest pain, its exertional start and the 20 minutes despite rest."""
    facts = [
        PAIN,
        {"fact_id": "s1", "item_id": "cp_trigger", "value": "exertion", "spans": [{"start": 0, "end": 9}]},
        {"fact_id": "s2", "item_id": ITEM, "value": "yes", "spans": [{"start": 41, "end": 60}]},
    ]
    state, asked = _run(engine, _log(informant=informant, facts=facts), {ITEM: answer})
    return state, next(q for q in asked if q["item_id"] == ITEM)


def test_224_a_told_one_is_checked_with_the_signed_line_and_evet_is_red(engine: SessionEngine) -> None:
    state, q = _told_visit(engine, "yes")
    assert q.get("told") and q["told"]["value"] == "yes"
    assert q["confirm_tr"] == TOLD and q["text_tr"] == TEXT  # the signed question stays for «Hayır»
    assert state.answers[ITEM]["value"] == "yes"
    assert state.triage["level"] == "RED" and "r_cp_exertion_20min" in state.triage["rules_fired"]


def test_224_hayir_to_the_check_is_no_red_from_it(engine: SessionEngine) -> None:
    state, _ = _told_visit(engine, "no")
    assert state.answers[ITEM]["value"] == "no"
    assert "r_cp_exertion_20min" not in state.triage["rules_fired"]


def test_224_the_relatives_check(engine: SessionEngine) -> None:
    _, q = _told_visit(engine, "yes", informant="proxy")
    assert q["confirm_tr"] == TOLD_PROXY


def test_a_told_chest_pain_denied_never_keeps_it_nor_its_trigger(engine: SessionEngine) -> None:
    # Verifier F1/F2: the told chest pain on exertion, then "Hayır" to the chest pain at the end check.
    # Neither cp_trigger nor this flag is asked (C-MED: only with chest pain "yes"), so the questions that
    # open the other red flags keep their place: orthopnoea opens the breathing-at-rest flag, RED as before.
    told = [
        PAIN,
        {"fact_id": "s1", "item_id": "cp_trigger", "value": "exertion", "spans": [{"start": 10, "end": 19}]},
    ]
    log = _log(facts=told)
    given = {"chest_pain_present": "no", "orthopnea": "yes", "breathless_at_rest": "yes"}
    state = engine.replay(log.events)
    asked: list[str] = []
    for _ in range(80):
        if state.screen == "confirm":
            for f in state.pending_confirmations:
                decision = "reject" if f["item_id"] == "chest_pain_present" else "confirm"
                log.add("fact_decided", fact_id=f["fact_id"], decision=decision)
        elif state.screen == "question" and state.question:
            q = state.question
            asked.append(q["item_id"])
            log.answer(q["item_id"], _value(engine, q, given))
        else:
            break
        state = engine.replay(log.events)
    assert ITEM not in asked and "cp_trigger" not in asked, asked
    assert "breathless_at_rest" in asked and state.triage["level"] == "RED"


# ------------------------------------- C-MED ruling (b) for the owner: a skipped cp_trigger, 2026-12-26
# Neither question can be passed over on screen: cp_trigger has no skip, and cp_exertion_20min is a red flag
# (never skippable). So the exertional pain is always answered, «Bilmiyorum» included (e4, e6), and nothing
# is left unanswered short of the visit ending (decision 221: empty, completion status).


def _skip_refused(engine: SessionEngine, item_id: str, given: dict[str, Any]) -> None:
    log = _log()
    state = engine.replay(log.events)
    for _ in range(40):
        q = state.question
        assert q is not None, item_id
        if q["item_id"] == item_id:
            assert q["allow_skip"] is False
            log.answer(item_id, None, skipped=True)
            state = engine.replay(log.events)
            assert state.rejected_events[-1]["reason"] == "skip_not_allowed"
            assert item_id not in state.answers
            assert state.question is not None and state.question["item_id"] == item_id  # asked again
            return
        log.answer(q["item_id"], _value(engine, q, given))
        state = engine.replay(log.events)
    raise AssertionError(f"{item_id} never asked")


def test_s1_cp_trigger_cannot_be_skipped(engine: SessionEngine) -> None:
    _skip_refused(engine, "cp_trigger", {"chest_pain_present": "yes"})


def test_s2_the_20_minute_question_cannot_be_skipped(engine: SessionEngine) -> None:
    _skip_refused(engine, ITEM, {"chest_pain_present": "yes", "cp_trigger": "exertion"})


def test_s3_cp_trigger_bilmiyorum_then_bilmiyorum_is_the_staff_line(engine: SessionEngine) -> None:
    state, asked = _run(
        engine, _log(), {"chest_pain_present": "yes", "cp_trigger": "unknown", ITEM: "unknown"}
    )
    assert ITEM in _ids(asked)
    fired = state.triage["rules_fired"]
    assert "y_red_flag_unknown" in fired and "r_cp_exertion_20min" not in fired
    assert state.triage["level"] != "RED"


def test_s4_cp_trigger_bilmiyorum_then_evet_is_red(engine: SessionEngine) -> None:
    state, _ = _run(engine, _log(), {"chest_pain_present": "yes", "cp_trigger": "unknown", ITEM: "yes"})
    assert "r_cp_exertion_20min" in state.triage["rules_fired"]
    assert state.triage["level"] == "RED"
