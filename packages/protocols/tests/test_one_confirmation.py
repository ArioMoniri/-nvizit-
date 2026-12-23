"""Owner decision 203 (2026-12-23): a fact the patient has confirmed once is not confirmed again in the same
visit. The engine keeps one ledger of confirmed facts (``EngineState.confirmed_facts``: item, value, path)
and never puts a confirmed fact to the patient again: an answer that confirms a told value at its check has
no end-check copy, and a told fact a confirmed or answered fact already states is confirmed through it
(``restated``), never a red flag or an item a RED or YELLOW rule reads."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import pytest

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols.engine import restated_by
from onvizit_protocols.told_derivations import triage_inputs

PACKS = Path(__file__).resolve().parents[3] / "content" / "packs"
REGISTRY = PackRegistry.load(PACKS)
ENGINE = SessionEngine(REGISTRY)
T0 = dt.datetime(2026, 12, 23, 9, 0, tzinfo=dt.UTC)


class Log:
    def __init__(self, department: str, facts: dict[str, Any]) -> None:
        self.events: list[dict[str, Any]] = []
        self.add("session_started", department_booked=department, language="tr")
        self.add("consent_given", scopes=["care"], terms_version="t")
        self.add("department_set", code=department)
        self.add("narrative_submitted", text_ref="n1", source="typed", max_turns=4, time_cap_s=180)
        self.add(
            "facts_extracted",
            facts=[
                {"fact_id": f"f{n}", "item_id": i, "value": v, "spans": []}
                for n, (i, v) in enumerate(facts.items())
            ],
            yellow_review=[],
            text_ref="n1",
        )
        self.add("narrative_finished", reason="patient_done")

    def add(self, type_: str, **fields: Any) -> None:
        at = T0 + dt.timedelta(seconds=5 * len(self.events))
        self.events.append({"type": type_, "seq": len(self.events) + 1, "at": at.isoformat(), **fields})

    def answer(self, item_id: str, value: Any, **extra: Any) -> Any:
        self.add("question_presented", item_id=item_id, chosen_by="test")
        self.add("answer_recorded", item_id=item_id, value=value, skipped=False, **extra)
        return ENGINE.replay(self.events)


def pending_items(state: Any) -> dict[str, Any]:
    return {f["item_id"]: f["value"] for f in state.pending_confirmations}


def ledger(state: Any) -> dict[str, dict[str, Any]]:
    return {f["item_id"]: f for f in state.confirmed_facts}


def test_a_told_value_confirmed_at_its_check_has_no_end_check_copy() -> None:
    """Pregnancy visit: the told week checked "Anlattığınıza göre: …: 8. Doğru mu?" and "Evet" (the words
    sent with the told value make the API ask for the end-check copy): not shown again at the end."""
    log = Log("kadin_dogum", {"pregnancy": "yes", "gestation_weeks": 8})
    state = log.answer("pregnancy", "yes")
    state = log.answer("gestation_weeks", 8, check=True)
    assert "gestation_weeks" not in pending_items(state)
    assert state.answers["gestation_weeks"]["value"] == 8
    assert ledger(state)["gestation_weeks"]["path"] == "told_check"
    assert ledger(state)["pregnancy"]["path"] == "told_check"


def test_a_hedged_reply_to_the_check_still_waits_in_the_end_check() -> None:
    log = Log("kadin_dogum", {"pregnancy": "yes", "gestation_weeks": 8})
    log.answer("pregnancy", "yes")
    state = log.answer("gestation_weeks", 8, check=True, uncertain=True)
    assert pending_items(state).get("gestation_weeks") == 8


def test_another_value_than_the_told_one_is_no_confirmation_of_it() -> None:
    log = Log("kadin_dogum", {"pregnancy": "yes", "gestation_weeks": 8})
    log.answer("pregnancy", "yes")
    state = log.answer("gestation_weeks", 12, check=True)
    assert pending_items(state).get("gestation_weeks") == 12  # the answer's own end-check copy
    assert "gestation_weeks" not in ledger(state)


def test_the_told_head_site_is_not_checked_again_after_the_headache_yes() -> None:
    """Headache visit: "Başınız ağrıyor mu?" confirmed; the told pain site "Baş" is that fact, recorded
    through it (the record cites the told words), never on the end-check card."""
    log = Log("noroloji", {"headache_present": "yes", "pain_sites": ["bas"]})
    state = log.answer("headache_present", "yes")
    assert "pain_sites" not in pending_items(state)
    assert state.answers["pain_sites"]["value"] == ["bas"]
    assert state.answers["pain_sites"]["source"] == "narrative"
    assert ledger(state)["pain_sites"] == {
        "item_id": "pain_sites",
        "value": ["bas"],
        "path": "restated",
        "seq": ledger(state)["pain_sites"]["seq"],
        "by": "headache_present",
    }


def test_a_site_the_gate_does_not_name_is_still_checked() -> None:
    log = Log("noroloji", {"headache_present": "yes", "pain_sites": ["bas", "sol_bacak"]})
    state = log.answer("headache_present", "yes")
    assert pending_items(state).get("pain_sites") == ["bas", "sol_bacak"]
    assert "pain_sites" not in state.answers


def test_a_denied_gate_restates_nothing() -> None:
    log = Log("noroloji", {"headache_present": "yes", "pain_sites": ["bas"]})
    state = log.answer("headache_present", "no")
    assert pending_items(state).get("pain_sites") == ["bas"]


def test_no_red_flag_and_no_triage_input_is_ever_restated() -> None:
    """The gates name only pain items; in every pack a restated item is no red flag and no input of a RED
    or YELLOW rule (kardiyoloji's "a pain now" and uroloji's pain sites stay on the end-check card)."""
    stated = {"headache_present": "yes", "chest_pain_present": "yes", "abdominal_pain": "yes"}
    for department in REGISTRY.departments():
        pack = REGISTRY.pack(department.code)
        for item_id, value in (("pain_present", "yes"), ("pain_sites", ["bas"]), ("pain_location", "back")):
            if (
                item_id not in pack.items
                or restated_by(item_id, value, stated | {"pain_sites": ["bel"]}) is None
            ):
                continue
            assert not pack.items[item_id].red_flag
    kardio = REGISTRY.pack("kardiyoloji")
    assert "pain_present" in triage_inputs(kardio)
    log = Log("kardiyoloji", {"chest_pain_present": "yes", "pain_present": "yes"})
    state = log.answer("chest_pain_present", "yes")
    assert pending_items(state).get("pain_present") == "yes"


@pytest.mark.parametrize(
    ("item_id", "value", "stated", "by"),
    [
        ("pain_sites", ["bas"], {"headache_present": "yes"}, "headache_present"),
        ("pain_sites", ["karin"], {"abdominal_pain": "yes"}, "abdominal_pain"),
        ("pain_sites", ["gogus"], {"chest_pain_present": "yes"}, "chest_pain_present"),
        ("pain_sites", ["bel"], {"pain_location": "back"}, "pain_location"),
        ("pain_location", "back", {"pain_sites": ["bel"]}, "pain_sites"),
        ("pain_present", "yes", {"abdominal_pain": "yes"}, "abdominal_pain"),
        ("pain_present", "yes", {"pain_sites": ["bel"]}, "pain_sites"),
        ("pain_present", "no", {"abdominal_pain": "yes"}, None),
        ("pain_present", "yes", {"pain_sites": ["none"]}, None),
        ("pain_sites", ["bel"], {"pain_location": "knee"}, None),
        ("pain_sites", ["sag_diz"], {"pain_location": "knee"}, None),  # the told side is not confirmed
        ("pain_location", "knee", {"pain_sites": ["sag_diz"]}, "pain_sites"),
        ("pain_sites", ["bas"], {"headache_present": "unknown"}, None),
        ("cp_character", ["pressure"], {"chest_pain_present": "yes"}, None),
    ],
)
def test_restated_by_names_only_the_same_fact(
    item_id: str, value: Any, stated: dict[str, Any], by: Any
) -> None:
    assert restated_by(item_id, value, stated) == by


def test_replay_is_stable_with_the_ledger() -> None:
    """P15: the ledger is a function of the log."""
    log = Log("noroloji", {"headache_present": "yes", "pain_sites": ["bas"]})
    log.answer("headache_present", "yes")
    first, second = ENGINE.replay(log.events), ENGINE.replay(list(log.events))
    assert first.confirmed_facts == second.confirmed_facts and first.answers == second.answers
