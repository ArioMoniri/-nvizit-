"""Decision 218, verifier D1 of f0890c403: a told exertional trigger and a told recent onset never fire the
new exertional chest pain rules once the patient says «Hayır» to the chest pain (told or asked), and the
chest-pain module's trigger is not asked after that «Hayır»; the chest-pain gate reads answers as before."""

from __future__ import annotations

from typing import Any

import pytest
import test_exertion_20min as T
from conftest import REPO_PACKS

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols.answer_support import item_terms

TRIGGER = {"fact_id": "s1", "item_id": "cp_trigger", "value": "exertion", "spans": [{"start": 10, "end": 19}]}
ONSET = {"fact_id": "s2", "item_id": "onset", "value": "few_days", "spans": [{"start": 50, "end": 59}]}


@pytest.fixture(scope="module")
def engine() -> SessionEngine:
    return SessionEngine(PackRegistry.load(REPO_PACKS))


def _go(engine: SessionEngine, told: list[dict[str, Any]], given: dict[str, Any]) -> tuple[Any, list[str]]:
    log = T._log(facts=told)
    state = engine.replay(log.events)
    asked: list[str] = []
    for _ in range(80):
        if state.screen == "confirm":
            for f in state.pending_confirmations:
                denied = f["item_id"] == "chest_pain_present" and given.get("chest_pain_present") == "no"
                log.add("fact_decided", fact_id=f["fact_id"], decision="reject" if denied else "confirm")
        elif state.screen == "question" and state.question:
            q = state.question
            asked.append(q["item_id"])
            log.answer(q["item_id"], T._value(engine, q, given))
        else:
            break
        state = engine.replay(log.events)
    return state, asked


def test_d1_a_told_chest_pain_denied_keeps_no_exertion_red(engine: SessionEngine) -> None:
    state, asked = _go(engine, [T.PAIN, TRIGGER, ONSET], {"chest_pain_present": "no"})
    assert "cp_trigger" not in asked, asked
    assert "r_cp_exertion_new" not in state.triage["rules_fired"], state.triage


def test_d1_chest_pain_is_asked_and_its_no_keeps_no_exertion_red(engine: SessionEngine) -> None:
    state, asked = _go(engine, [TRIGGER, ONSET], {"chest_pain_present": "no"})
    assert "chest_pain_present" in asked, asked
    assert "r_cp_exertion_new" not in state.triage["rules_fired"], (asked, state.triage)


def test_d1_a_yes_to_the_chest_pain_still_fires_it(engine: SessionEngine) -> None:
    state, _ = _go(engine, [TRIGGER, ONSET], {"chest_pain_present": "yes"})
    assert "r_cp_exertion_new" in state.triage["rules_fired"], state.triage


def test_d1_the_chest_pain_gate_reads_answers_as_before_218(engine: SessionEngine) -> None:
    terms = item_terms(engine.registry.pack("kardiyoloji"), "chest_pain_present")
    assert not terms.red_rule and not terms.red_flag
    # The two exertion rules still make their other inputs RED-rule inputs for the reader.
    assert item_terms(engine.registry.pack("kardiyoloji"), "cp_exertion_lt2wk").red_rule
