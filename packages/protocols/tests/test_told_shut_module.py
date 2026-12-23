"""Issue #438 (POD-EVAL, kit 3c, kadin_dogum): the story said "Hamileyim, 26 haftalığım", the patient then
answered "no" to "Şu anda hamile olma ihtimaliniz var mı?", and "Kaç haftalık gebesiniz?" was still asked
next. A told item whose module the confirmed answers shut for good waits for the end check; a told red
flag is still asked first."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import pytest

from onvizit_protocols import PackRegistry, SessionEngine

REPO = Path(__file__).resolve().parents[3]
REGISTRY = PackRegistry.load(REPO / "content" / "packs")
ENGINE = SessionEngine(REGISTRY)
T0 = dt.datetime(2026, 12, 10, 9, 0, 0, tzinfo=dt.UTC)


class _Log:
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []

    def add(self, type_: str, **fields: Any) -> None:
        at = T0 + dt.timedelta(seconds=5 * len(self.events))
        self.events.append({"type": type_, "seq": len(self.events) + 1, "at": at.isoformat(), **fields})


def _story(facts: dict[str, Any]) -> _Log:
    log = _Log()
    log.add("session_started", department_booked="kadin_dogum", language="tr")
    log.add("consent_given", scopes=["care"], terms_version="eval")
    log.add("department_set", code="kadin_dogum")
    log.add("narrative_submitted", text_ref="n1", source="typed", max_turns=4, time_cap_s=180)
    log.add(
        "facts_extracted",
        facts=[
            {"fact_id": f"f{n}", "item_id": i, "value": v, "spans": []}
            for n, (i, v) in enumerate(facts.items())
        ],
        yellow_review=[],
        text_ref="n1",
    )
    log.add("narrative_finished", reason="patient_done")
    return log


def _next_after_no(facts: dict[str, Any]) -> tuple[Any, str | None]:
    log = _story(facts)
    state = ENGINE.replay(log.events)
    assert state.screen == "question" and ENGINE.static_next(state) == "pregnancy", state.eligible[:5]
    log.add("question_presented", item_id="pregnancy", chosen_by="static")
    log.add("answer_recorded", item_id="pregnancy", value="no")
    state = ENGINE.replay(log.events)
    return state, ENGINE.static_next(state)


def test_a_no_to_pregnancy_never_asks_the_told_week_next() -> None:
    state, nxt = _next_after_no(
        {"chief_complaint": "kasık ağrısı", "pregnancy": "yes", "gestation_weeks": 26}
    )
    assert nxt != "gestation_weeks"
    assert "gestation_weeks" not in state.eligible and "gestation_weeks" not in state.active_items
    # The told week is not lost: it waits for the end check with the rest of the story.
    assert "gestation_weeks" in {f["item_id"] for f in state.pending_confirmations}


def test_the_week_is_still_asked_when_she_is_pregnant() -> None:
    log = _story({"chief_complaint": "kasık ağrısı", "pregnancy": "yes", "gestation_weeks": 26})
    state = ENGINE.replay(log.events)
    log.add("question_presented", item_id="pregnancy", chosen_by="static")
    log.add("answer_recorded", item_id="pregnancy", value="yes")
    state = ENGINE.replay(log.events)
    # Still asked, after the pregnancy red flags (the pack's precedence holds it behind them).
    assert "gestation_weeks" in state.active_items and "gestation_weeks" not in state.answers


def test_the_told_then_denied_pregnancy_is_the_decision_161_note() -> None:
    """Owner decision 161: a red-flag gate told and then denied is a note in the doctor's öykü, not a re-ask
    (no new confirmation), never a staff line nor a change to severity."""
    from onvizit_protocols.engine import red_flag_gates

    pack = REGISTRY.pack("kadin_dogum")
    assert "pregnancy" in red_flag_gates(pack)
    state, nxt = _next_after_no(
        {"chief_complaint": "kasık ağrısı", "pregnancy": "yes", "gestation_weeks": 26}
    )
    assert [m["item_id"] for m in state.told_denied_gate_marks] == ["pregnancy"]
    assert not state.told_denied_marks  # not a red flag: no decision-148 staff line
    assert nxt != "pregnancy"  # never asked again


@pytest.mark.parametrize("sign", ["obs_severe_headache_vision", "obs_sudden_swelling"])
def test_a_told_preeclampsia_sign_with_the_told_week_is_still_asked_first(sign: str) -> None:
    """MED-VERIFY on #438: the pre-eclampsia RED rules read the sign and the week, not ``pregnancy``, so a
    "no" to pregnancy never pushes a told sign and the told week to the end check: both come first, and
    an "evet" to the sign is RED in the same turn (P10)."""
    facts = {"chief_complaint": "baş ağrısı", "pregnancy": "yes", "gestation_weeks": 26, sign: "yes"}
    state, nxt = _next_after_no(facts)
    assert nxt in (sign, "gestation_weeks"), state.eligible[:6]
    assert {sign, "gestation_weeks"} <= set(state.eligible[:4]), state.eligible[:6]
    log = _story(facts)
    log.add("question_presented", item_id="pregnancy", chosen_by="static")
    log.add("answer_recorded", item_id="pregnancy", value="no")
    for item, value in ((sign, "yes"), ("gestation_weeks", 26)):
        log.add("question_presented", item_id=item, chosen_by="static")
        log.add("answer_recorded", item_id=item, value=value)
        state = ENGINE.replay(log.events)
    assert state.red is not None or (state.staff_triage or {}).get("clinical_severity") == "red", state.triage
