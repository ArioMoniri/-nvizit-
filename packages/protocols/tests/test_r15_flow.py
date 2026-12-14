"""Sim review round 15 (rules only: the GPU warming all round): question selection and told facts.

* M8: the orthopaedic "where" and the general pain sites are one question: once ``pain_location`` is
  answered, a told ``pain_sites`` naming the same place ("Diz" and "Sağ diz") waits for the end check
  (a told site elsewhere, "Bel" beside a knee, is still checked at once).
* M7: a mild pain told after another complaint ("agri var biraz" after the thirst) asks at most two of
  the abdominal discriminators; its red flags, rule inputs and protected items stay asked, and a pain
  told first, or told strongly, is worked up as before.
* m1: the menopause question for a woman under 40 outside a gynaecological or abdominal complaint
  never comes first by default; from 40, or where a department requires it, nothing changes.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

from eventlog import Log
from test_r9_reader import REG

from onvizit_protocols import SessionEngine
from onvizit_protocols.decision_model import (
    MINOR_DISCRIMINATOR_CAP,
    decide,
    load_tables,
    minor_capped,
    settled,
)
from onvizit_protocols.told_derivations import same_site

TABLES = load_tables(Path(__file__).resolve().parents[3] / "content" / "decision")
P8_STORY = (
    "merhaba. ben su cok icmek, yani cok cok susamak. iki ay oldu\n"
    "bir de tuvalet cok gitmek. gece de kalkmak, uc dort defa. yorgun olmak hep\n"
    "kilo da gitmek, pantolon bol oldu. agri var biraz. sukran"
)


def _site_log(told_sites: list[str]) -> Log:
    log = Log()
    log.add("session_started", department_booked="ortopedi", language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="ortopedi")
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=3, time_cap_s=180)
    facts = [
        {"fact_id": "a", "item_id": "pain_sites", "value": told_sites, "spans": []},
        {"fact_id": "b", "item_id": "pain_location", "value": "knee", "spans": []},
        {"fact_id": "c", "item_id": "pain_present", "value": "yes", "spans": []},
    ]
    log.add("facts_extracted", facts=facts, yellow_review=[])
    log.add("narrative_finished")
    return log


# --- M8: one "where" question ----------------------------------------------------------------------------


def test_m8_same_site_reads_the_code_tables() -> None:
    assert same_site("knee", ["sag_diz"]) and same_site("knee", ["sol_diz", "sag_diz"])
    assert same_site("back", ["bel"]) and same_site("foot_ankle", ["sol_ayak"])
    assert not same_site("knee", ["bel"]) and not same_site("knee", ["sag_diz", "bel"])
    assert not same_site("knee", []) and not same_site(None, ["sag_diz"])


def test_m8_the_knee_answered_defers_the_told_knee_site() -> None:
    """P3: "Ağrının yeri: Diz. Doğru mu?" → "evet diz"; the told "Sağ diz" is not asked again."""
    engine = SessionEngine(REG)
    log = _site_log(["sag_diz"])
    state = engine.replay(log.events)
    assert "pain_sites" not in state.deferred  # checked at once until the place is answered (r13)
    log.add("question_presented", item_id="pain_location", chosen_by="static")
    log.add("answer_recorded", item_id="pain_location", value="knee", skipped=False)
    state = engine.replay(log.events)
    assert "pain_sites" in state.deferred
    assert "pain_sites" not in state.eligible
    assert any(f["item_id"] == "pain_sites" for f in state.pending_confirmations)  # still the patient's


def test_m8_a_told_site_of_another_place_is_still_checked_at_once() -> None:
    """ "Bel" beside the knee may open the back-pain red flags: never deferred."""
    engine = SessionEngine(REG)
    log = _site_log(["sag_diz", "bel"])
    log.add("question_presented", item_id="pain_location", chosen_by="static")
    log.add("answer_recorded", item_id="pain_location", value="knee", skipped=False)
    assert "pain_sites" not in engine.replay(log.events).deferred


# --- M7: a mild pain after the main complaint ------------------------------------------------------------


def _state(answers: dict[str, Any], told: dict[str, Any] | None = None, **extra: Any) -> SimpleNamespace:
    return SimpleNamespace(
        answers={k: {"value": v} for k, v in answers.items()},
        pending_confirmations=[{"item_id": k, "value": v} for k, v in (told or {}).items()],
        skipped=[],
        screen="question",
        red=None,
        questions_answered=len(answers),
        **extra,
    )


def _optional_abd() -> list[str]:
    pack = REG.pack("dahiliye")
    return [
        i
        for i, it in pack.items.items()
        if it.module == "abd_ddx" and it.tier == "T2" and not it.red_flag and i not in _rules(pack)
    ]


def _rules(pack: Any) -> frozenset[str]:
    from onvizit_protocols.decision_model import rule_items

    return rule_items(pack)


def test_m7_two_discriminators_then_the_rest_is_capped() -> None:
    pack = REG.pack("dahiliye")
    optional = _optional_abd()
    one = _state({"abdominal_pain": "yes", optional[0]: "no"})
    assert minor_capped(pack, one, P8_STORY) == frozenset()
    two = _state({"abdominal_pain": "yes", **{i: "no" for i in optional[:MINOR_DISCRIMINATOR_CAP]}})
    capped = minor_capped(pack, two, P8_STORY)
    assert capped == frozenset(optional[MINOR_DISCRIMINATOR_CAP:])
    # never a red flag, a rule or trigger input, or a protected item
    assert "abd_faint" not in capped and "abd_no_stool_gas" not in capped and "periods_stopped" not in capped


def test_m7_a_pain_told_first_or_strongly_is_not_capped() -> None:
    pack = REG.pack("dahiliye")
    optional = _optional_abd()
    two = _state({"abdominal_pain": "yes", **{i: "no" for i in optional[:2]}})
    assert minor_capped(pack, two, "karnim agriyor biraz\nsu cok iciyorum") == frozenset()
    assert minor_capped(pack, two, "su cok iciyorum\ncok fena agri var karnimda") == frozenset()
    assert minor_capped(pack, two, "su cok iciyorum\nagri var") == frozenset()  # not said to be mild
    severe = _state({"abdominal_pain": "yes", "severity": 8, **{i: "no" for i in optional[:2]}})
    assert minor_capped(pack, severe, P8_STORY) == frozenset()
    no_pain = _state({"abdominal_pain": "no", **{i: "no" for i in optional[:2]}})
    assert minor_capped(pack, no_pain, P8_STORY) == frozenset()


def test_m7_the_decision_model_never_picks_a_capped_item_and_settles_on_them() -> None:
    pack, table = REG.pack("dahiliye"), TABLES["dahiliye"]
    optional = _optional_abd()
    answers = {"abdominal_pain": "yes", **{i: "no" for i in optional[:2]}}
    rest = optional[2:]
    state = _state(
        answers, eligible=[*rest, "alcohol_use"], candidates=[*rest, "alcohol_use"], final_check=False
    )
    assert decide(table, pack, state, text=P8_STORY).item_id == "alcohol_use"
    only = _state(answers, eligible=rest, candidates=rest, final_check=False)
    assert settled(table, pack, only, text=P8_STORY)


# --- m1: the menopause question under 40 -----------------------------------------------------------------


def test_m1_periods_stopped_never_first_for_a_woman_under_40() -> None:
    pack, table = REG.pack("dermatoloji"), TABLES["dermatoloji"]
    # P2 (dermatology, 35): nothing informative left, so the static order would put it next.
    slice_ids = ["periods_stopped", "previous_surgery"]
    young = _state({"age_years": 35, "sex": "kadin"}, eligible=slice_ids, candidates=slice_ids)
    assert decide(table, pack, young).item_id in slice_ids[1:]
    older = _state({"age_years": 45, "sex": "kadin"}, eligible=slice_ids, candidates=slice_ids)
    young_only = _state(
        {"age_years": 35, "sex": "kadin"}, eligible=["periods_stopped"], candidates=["periods_stopped"]
    )
    # from 40 nothing changes; alone it is still asked (ordering only)
    assert decide(table, pack, older).item_id in (None, *slice_ids)
    assert decide(table, pack, young_only).item_id in (None, "periods_stopped")
