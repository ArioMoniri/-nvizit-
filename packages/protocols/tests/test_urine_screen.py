"""Pack revision 43 (dahiliye 0.1.14; owner approval of C-MED's urine proposal, 2026-12-24, #271; SIGNOFF.md
row 43): one urine screen in front of the frequency, burning and night-urination questions.

* "Hayır" to the screen leaves ``polyuria``, ``urination_change`` and ``nocturia`` unasked (not needed,
  never a "no"); "Evet" / "Bilmiyorum" asks ``polyuria`` and ``urination_change`` as before.
* ``nocturia`` only after ``polyuria`` "yes", no longer with polydipsia alone.
* A told "yes" of one of the three skips the screen and is confirmed as before.
* The red flag ``low_urine`` is unchanged (asked before the screen, RED as before); polydipsia,
  ``t_hyperglycaemia`` and ``y_hyperglycaemia_pattern`` are unchanged."""

from __future__ import annotations

from typing import Any

import pytest
from eventlog import Log
from test_r9_reader import REG

from onvizit_protocols import SessionEngine
from onvizit_protocols.engine import URINE_SCREEN
from onvizit_protocols.frontier import red_rule_inputs

ENGINE = SessionEngine(REG)
PACK = REG.pack("dahiliye")
SCREEN = "urine_change_screen"
CLOSED = ("polyuria", "urination_change", "nocturia")
DKA_FLAGS = ("rapid_breathing", "drowsy_confused")
SIGNED_TR = (
    "Son zamanlarda idrarınızla ilgili bir değişiklik oldu mu? Örneğin her zamankinden çok daha sık idrara "
    "çıkma, gece idrara kalkma ya da yanma."
)
SIGNED_PROXY_TR = (
    "Son zamanlarda hastanın idrarıyla ilgili bir değişiklik oldu mu? Örneğin her zamankinden çok daha sık "
    "idrara çıkma, gece idrara kalkma ya da yanma."
)


def _log() -> Log:
    return Log().start("dahiliye")


def _told(item_id: str, value: Any = "yes") -> Log:
    log = Log()
    log.add("session_started", department_booked="dahiliye", language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="dahiliye")
    log.add("narrative_submitted", text_ref="narr-1", source="typed")
    fact = {"fact_id": "f1", "item_id": item_id, "value": value, "spans": [{"start": 0, "end": 4}]}
    log.add("facts_extracted", facts=[fact], yellow_review=[])
    return log


def _active(log: Log) -> set[str]:
    return set(ENGINE.replay(log.events).active_items)


def _next(log: Log) -> str | None:
    q = ENGINE.replay(log.events).question
    return q.get("item_id") if isinstance(q, dict) else q


def test_the_screen_is_signed_and_never_a_red_flag_or_a_triage_input() -> None:
    item = PACK.items[SCREEN]
    assert (item.kind, item.tier, item.section, item.red_flag) == ("yes_no", "T1", "complaint", False)
    assert (item.text_tr, item.text_proxy_tr) == (SIGNED_TR, SIGNED_PROXY_TR)
    assert item.label_tr == "İdrar değişikliği (sıklık, gece, yanma)"
    assert item.allow_unknown
    assert SCREEN not in red_rule_inputs(PACK)
    assert URINE_SCREEN == (SCREEN, CLOSED)
    assert "low_urine" not in URINE_SCREEN[1]


def test_low_urine_is_unchanged() -> None:
    item = PACK.items["low_urine"]
    assert item.red_flag and item.module == "fever" and item.tier == "T0"
    assert item.text_tr == "Son bir günde her zamankinden çok daha az idrar mı yapıyorsunuz?"


def test_screen_no_asks_none_of_the_three_and_low_urine_still_with_a_fever() -> None:
    active = _active(_log().answer("fever_present", "yes").answer(SCREEN, "no"))
    assert not active & set(CLOSED)
    assert "low_urine" in active


@pytest.mark.parametrize("value", ["yes", "unknown"])
def test_screen_yes_or_unknown_asks_frequency_and_burning(value: str) -> None:
    active = _active(_log().answer(SCREEN, value))
    assert {"polyuria", "urination_change"} <= active
    assert "nocturia" not in active


def test_screen_yes_and_polyuria_yes_open_the_module_its_red_flags_and_nocturia() -> None:
    log = _log().answer(SCREEN, "yes").answer("polyuria", "yes")
    state = ENGINE.replay(log.events)
    assert {"dka_vomiting", *DKA_FLAGS, "nocturia"} <= set(state.active_items)


def test_polydipsia_yes_and_screen_no_open_the_module_and_its_red_flags_without_nocturia() -> None:
    log = _log().answer("polydipsia", "yes").answer(SCREEN, "no")
    state = ENGINE.replay(log.events)
    active = set(state.active_items)
    assert {"dka_vomiting", *DKA_FLAGS} <= active
    assert not active & set(CLOSED)


def test_a_told_frequent_urination_skips_the_screen_and_is_confirmed() -> None:
    log = _told("polyuria")
    assert SCREEN not in _active(log)
    assert _next(log) == "polyuria"
    confirmed = _active(log.answer("polyuria", "yes"))
    assert SCREEN not in confirmed
    assert {"urination_change", "nocturia", *DKA_FLAGS} <= confirmed


@pytest.mark.parametrize("item_id", ["urination_change", "nocturia"])
def test_a_told_burning_or_night_urination_skips_the_screen(item_id: str) -> None:
    active = _active(_told(item_id))
    assert SCREEN not in active
    assert item_id in active


def test_a_told_frequent_urination_denied_brings_the_screen_back_without_nocturia() -> None:
    active = _active(_told("polyuria").answer("polyuria", "no"))
    assert SCREEN in active
    assert "nocturia" not in active


def test_the_answered_screen_stays_on_record() -> None:
    log = _log().answer(SCREEN, "yes").answer("polyuria", "yes")
    state = ENGINE.replay(log.events)
    assert SCREEN in state.active_items and state.answers[SCREEN]["value"] == "yes"


def test_low_urine_yes_with_a_fever_is_red_as_before() -> None:
    state = ENGINE.replay(_log().answer("fever_present", "yes").answer("low_urine", "yes").events)
    assert state.triage["level"] == "RED"
    assert "r_low_urine" in state.triage["rules_fired"]


def test_low_urine_comes_before_the_screen_and_the_follow_ups_follow_it() -> None:
    log = _log()
    script = {"fever_present": "yes", SCREEN: "yes", "polyuria": "yes"}
    asked: list[str] = []
    for _ in range(60):
        item_id = _next(log)
        if item_id is None:
            break
        item = PACK.items[item_id]
        if item_id in script:
            value: Any = script[item_id]
        elif item.kind == "yes_no":
            value = "no"
        elif item.kind == "multi_choice":
            value = [item.options[-1].code]
        elif item.options:
            value = item.options[-1].code
        elif item.kind in ("text", "free_text"):
            value = "halsizlik"
        else:
            value = item.min or 1
        asked.append(item_id)
        log.answer(item_id, value)
    assert asked.index("low_urine") < asked.index(SCREEN)
    assert asked[asked.index(SCREEN) + 1] == "polyuria"
    assert asked.index("rapid_breathing") > asked.index("polyuria")
