"""Sim review round 16 (rules only): question order and progress.

* M7: exertional chest pain relieved by rest (P1, stable angina picture): where the pain goes
  (``cp_radiation``) and how long an episode lasts (``cp_duration``) are asked as soon as the slice reaches
  them, whatever their gain; once the stable angina / ACS mass is at the table's stop confidence, the
  non-cardiac discriminators (palpation, movement, reflux …) are no longer asked. Red flags, rule inputs
  and protected items are never capped.
* m12: the progress fraction counts only the optional questions the question budget leaves room for, so
  it neither stalls (P1: 0.448 for many questions) nor jumps (then 0.976 at once).
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

from conftest import REPO_PACKS
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine, ddx
from onvizit_protocols.decision_model import (
    capped_items,
    core_first,
    decide,
    load_tables,
    rule_items,
    settled,
    settled_capped,
)

CONTENT = Path(REPO_PACKS).parent
REG = PackRegistry.load(REPO_PACKS)
TABLES = load_tables(CONTENT / "decision")
DDX = ddx.load_model(ddx.default_weights_path(CONTENT))
P1_TEXT = (
    "merhaba. bogrumda sikisma var aylardir, merdiven cikarken geliyi, durunca geciyi\n"
    "tansiyonum var. sigara da iciyorum kirk senedir. nefesim da daraliyi yokusta"
)
NON_CARDIAC = ("cp_palpation", "cp_movement", "cp_reflux", "cp_pleuritic", "cp_positional")


def _state(
    answers: dict[str, Any], told: dict[str, Any] | None = None, *, eligible: list[str], **extra: Any
) -> SimpleNamespace:
    base: dict[str, Any] = {
        "answers": {k: {"value": v} for k, v in answers.items()},
        "pending_confirmations": [{"item_id": k, "value": v} for k, v in (told or {}).items()],
        "skipped": [],
        "screen": "question",
        "red": None,
        "questions_answered": len(answers),
        "eligible": eligible,
        "candidates": eligible,
        "final_check": False,
    }
    base.update(extra)
    return SimpleNamespace(**base)


TOLD = {"cp_trigger": "exertion", "cp_relief_rest": "yes"}
ANSWERED = {
    "chest_pain_present": "yes",
    "cp_rest_20min": "no",
    "cp_cold_sweat": "no",
    "syncope": "no",
    "age_years": 68,
    "sex": "erkek",
    "cp_character": ["pressure"],
    "heart_history": ["hypertension"],
}


# --- M7: the core descriptors of exertional chest pain ----------------------------------------------------


def test_m7_core_descriptors_need_exertion_and_rest_relief() -> None:
    pack = REG.pack("kardiyoloji")
    pool = ["cp_radiation", "cp_duration", "cp_palpation", "leg_swelling"]
    assert core_first(pack, _state(ANSWERED, TOLD, eligible=pool)) == ("cp_radiation", "cp_duration")
    # answered values count as well as told ones
    assert core_first(pack, _state({**ANSWERED, **TOLD}, eligible=pool)) == ("cp_radiation", "cp_duration")
    # only the eligible ones; nothing without rest relief or for a pain at rest
    assert core_first(pack, _state(ANSWERED, TOLD, eligible=["cp_duration"])) == ("cp_duration",)
    assert core_first(pack, _state(ANSWERED, {"cp_trigger": "exertion"}, eligible=pool)) == ()
    assert core_first(pack, _state(ANSWERED, {**TOLD, "cp_trigger": "rest"}, eligible=pool)) == ()


def test_m7_the_decision_model_asks_them_before_a_more_informative_item() -> None:
    pack, table = REG.pack("kardiyoloji"), TABLES["kardiyoloji"]
    pool = ["palpitations", "leg_swelling", "cp_duration", "cp_radiation"]
    without = _state(ANSWERED, {"cp_trigger": "exertion"}, eligible=pool)
    assert decide(table, pack, without, text=P1_TEXT).item_id not in ("cp_radiation", "cp_duration")
    state = _state(ANSWERED, TOLD, eligible=pool)
    assert decide(table, pack, state, text=P1_TEXT).item_id in ("cp_radiation", "cp_duration")
    # red flags still come first (P6)
    red = _state(ANSWERED, TOLD, eligible=["cp_crescendo", *pool])
    assert decide(table, pack, red, text=P1_TEXT).item_id == "cp_crescendo"


def test_m7_the_hidden_ddx_and_the_early_stops_wait_for_them() -> None:
    pack, table = REG.pack("kardiyoloji"), TABLES["kardiyoloji"]
    answers = {**ANSWERED, **TOLD, "cp_pleuritic": "no", "cp_palpation": "no"}
    pool = ["cp_radiation", "cp_duration", "cp_movement", "cp_reflux"]
    waiting = _state(answers, eligible=pool, deferred=[])
    assert ddx.choose(DDX, pack, waiting) is None
    assert not ddx.settled(DDX, pack, waiting)
    assert not settled(table, pack, waiting, text=P1_TEXT)
    done = _state({**answers, "cp_radiation": "none", "cp_duration": 5}, eligible=pool[2:], deferred=[])
    assert ddx.choose(DDX, pack, done) in pool[2:]


def test_m7_non_cardiac_discriminators_stop_once_the_cardiac_mass_is_settled() -> None:
    pack, table = REG.pack("kardiyoloji"), TABLES["kardiyoloji"]
    pool = [*NON_CARDIAC, "cp_nausea", "palpitations"]
    settled_state = _state(ANSWERED, TOLD, eligible=pool)
    capped = settled_capped(table, pack, settled_state, P1_TEXT)
    assert set(NON_CARDIAC) <= capped
    assert "cp_nausea" not in capped  # a cardiac (ACS) discriminator
    keep = rule_items(pack) | {i for p in pack.protections for i in p.items}
    assert not capped & keep and not any(pack.items[i].red_flag for i in capped)
    assert capped_items(table, pack, settled_state, P1_TEXT) >= capped
    assert decide(table, pack, settled_state, text=P1_TEXT).item_id not in NON_CARDIAC
    # an unsettled picture (no story, no answers but the complaint) caps nothing
    early = _state({"chest_pain_present": "yes"}, eligible=pool)
    assert settled_capped(table, pack, early, "") == frozenset()
    # a table without the cardiac hypotheses caps nothing
    derm = REG.pack("dermatoloji")
    assert settled_capped(TABLES["dermatoloji"], derm, _state({}, eligible=[]), "") == frozenset()


def test_m7_settled_counts_capped_discriminators_as_asked_out() -> None:
    pack, table = REG.pack("kardiyoloji"), TABLES["kardiyoloji"]
    answers = {**ANSWERED, "cp_radiation": "none", "cp_duration": 5}
    only = _state(answers, TOLD, eligible=list(NON_CARDIAC))
    assert settled(table, pack, only, text=P1_TEXT)


# --- m12: the progress fraction --------------------------------------------------------------------------


def _p1_log() -> Log:
    log = Log()
    log.add("session_started", department_booked="kardiyoloji", language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="kardiyoloji")
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=3, time_cap_s=180)
    facts = [
        {"fact_id": f"f{n}", "item_id": k, "value": v, "spans": []}
        for n, (k, v) in enumerate({**TOLD, "chest_pain_present": "yes", "onset": "months"}.items())
    ]
    log.add("facts_extracted", facts=facts, yellow_review=[])
    log.add("narrative_finished")
    return log


def _neutral(pack: Any, item_id: str) -> Any:
    item = pack.items[item_id]
    fixed = {"chest_pain_present": "yes", "age_years": 68, "sex": "erkek", **TOLD}
    if item_id in fixed:
        return fixed[item_id]
    codes = [o.code for o in item.options]
    if item.kind == "yes_no":
        return "no"
    if item.kind == "single_choice":
        return "unknown" if item.allow_unknown else codes[0]
    if item.kind == "multi_choice":
        return ["none"] if "none" in codes else codes[:1]
    if item.kind == "free_text":
        return "yok"
    return int(item.min or 0)


def test_m12_progress_neither_stalls_nor_jumps() -> None:
    """P1 (r16): the fraction stayed at 0.448 for many questions, then jumped to 0.976: the optional items
    askable now outnumbered what the question budget leaves room for."""
    engine = SessionEngine(REG)
    pack = REG.pack("kardiyoloji")
    log = _p1_log()
    fractions: list[float] = []
    totals: list[int] = []
    for _ in range(80):
        state = engine.replay(log.events)
        if state.screen == "confirm":
            break
        assert state.screen == "question"
        fractions.append(state.progress["fraction"])
        totals.append(state.progress["estimated_total"])
        item = engine.static_next(state)
        assert item is not None
        log.add("question_presented", item_id=item, chosen_by="static")
        log.add("answer_recorded", item_id=item, value=_neutral(pack, item), skipped=False)
    asked = len(fractions)
    assert asked >= 10
    steps = [b - a for a, b in zip(fractions, fractions[1:], strict=False)]
    assert min(steps) >= 0  # never goes back
    # no stall over five questions and no jump: each step is near one question's share
    assert max(steps) <= 3.0 / asked, (max(steps), fractions)
    assert all(fractions[n + 5] > fractions[n] for n in range(len(fractions) - 5)), fractions
    assert fractions[-1] >= 0.9
    # the shown total is the questions the budget leaves room for, not the whole optional bank
    assert max(totals) <= asked + 3, (totals, asked)
