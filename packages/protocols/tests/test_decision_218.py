"""Decision 218 (owner signed the wording and the rule 2026-12-26; C-MED gate): new exertional chest pain is
RED in kardiyoloji. Exertional and begun today, yesterday or a few days ago: RED. Begun weeks ago: two T0
follow-ups (under two weeks? still in the last days?); both yes, or «Bilmiyorum» to either, is RED; longer
is not."""

from __future__ import annotations

from typing import Any

import pytest
from conftest import REPO_PACKS
from test_exertion_20min import _ids, _log, _run

from onvizit_protocols import PackRegistry, SessionEngine

LT2 = "cp_exertion_lt2wk"
ONGOING = "cp_exertion_ongoing"
NEW, RECENT = "r_cp_exertion_new", "r_cp_exertion_recent"


@pytest.fixture(scope="module")
def engine() -> SessionEngine:
    return SessionEngine(PackRegistry.load(REPO_PACKS))


def _visit(engine: SessionEngine, **given: Any) -> tuple[Any, list[str]]:
    state, asked = _run(engine, _log(), {"chest_pain_present": "yes", **given}, limit=80)
    return state, _ids(asked)


def test_the_items_are_as_signed(engine: SessionEngine) -> None:
    pack = engine.registry.pack("kardiyoloji")
    a, b = pack.items[LT2], pack.items[ONGOING]
    assert (a.text_tr, a.text_proxy_tr, a.label_tr) == (
        "Bu ağrı başlayalı iki haftadan az mı oldu?",
        "Hastanın bu ağrısı başlayalı iki haftadan az mı oldu?",
        "Efor ağrısı iki haftadan kısa süredir",
    )
    assert (b.text_tr, b.text_proxy_tr, b.label_tr) == (
        "Bu ağrı son günlerde de oluyor mu?",
        "Hastanın bu ağrısı son günlerde de oluyor mu?",
        "Efor ağrısı son günlerde de oluyor",
    )
    assert a.tier == b.tier == "T0" and not a.allow_skip and not b.allow_skip


@pytest.mark.parametrize("onset", ["today", "yesterday", "few_days"])
@pytest.mark.parametrize("trigger", ["exertion", "both"])
def test_exertional_and_new_is_red(engine: SessionEngine, onset: str, trigger: str) -> None:
    state, asked = _visit(engine, cp_trigger=trigger, onset=onset)
    assert NEW in state.triage["rules_fired"] and state.triage["level"] == "RED"
    assert LT2 not in asked and ONGOING not in asked


def test_weeks_under_two_weeks_and_ongoing_is_red(engine: SessionEngine) -> None:
    state, asked = _visit(engine, cp_trigger="exertion", onset="weeks", **{LT2: "yes", ONGOING: "yes"})
    assert asked.index(LT2) < asked.index(ONGOING)
    assert RECENT in state.triage["rules_fired"] and state.triage["level"] == "RED"


@pytest.mark.parametrize(("lt2", "ongoing"), [("unknown", "no"), ("no", "unknown"), ("yes", "unknown")])
def test_weeks_and_bilmiyorum_to_either_is_red(engine: SessionEngine, lt2: str, ongoing: str) -> None:
    state, _ = _visit(engine, cp_trigger="exertion", onset="weeks", **{LT2: lt2, ONGOING: ongoing})
    assert RECENT in state.triage["rules_fired"] and state.triage["level"] == "RED"


@pytest.mark.parametrize(("lt2", "ongoing"), [("no", "yes"), ("no", "no"), ("yes", "no")])
def test_weeks_and_longer_or_stopped_is_not_red_by_218(engine: SessionEngine, lt2: str, ongoing: str) -> None:
    state, asked = _visit(engine, cp_trigger="exertion", onset="weeks", **{LT2: lt2, ONGOING: ongoing})
    assert LT2 in asked and ONGOING in asked
    fired = state.triage["rules_fired"]
    assert NEW not in fired and RECENT not in fired


def test_months_asks_neither_and_is_not_red_by_218(engine: SessionEngine) -> None:
    state, asked = _visit(engine, cp_trigger="exertion", onset="months")
    assert LT2 not in asked and ONGOING not in asked
    assert not {NEW, RECENT} & set(state.triage["rules_fired"])


@pytest.mark.parametrize("trigger", ["rest", "other"])
def test_rest_only_today_is_not_red_by_218(engine: SessionEngine, trigger: str) -> None:
    state, asked = _visit(engine, cp_trigger=trigger, onset="today")
    assert not {NEW, RECENT} & set(state.triage["rules_fired"])
    assert LT2 not in asked and ONGOING not in asked


def test_the_follow_ups_come_before_the_history(engine: SessionEngine) -> None:
    _, asked = _visit(engine, cp_trigger="exertion", onset="weeks")
    k = asked.index(ONGOING)
    opened = max(asked.index("onset"), asked.index("cp_trigger"))
    for later in ("allergies", "current_medicines", "heart_history", "smoking"):
        if later in asked and asked.index(later) > opened:
            assert asked.index(later) > k, (later, asked)


@pytest.mark.parametrize("twenty", ["yes", "no"])
def test_it_fits_with_the_20_minute_question(engine: SessionEngine, twenty: str) -> None:
    """Exertional, begun weeks ago: the 20-minute red flag and the 218 follow-ups live side by side; a ≥20
    minute pain is RED by its own rule, and the follow-ups decide the rest."""
    state, asked = _visit(
        engine, cp_trigger="exertion", onset="weeks", cp_exertion_20min=twenty, **{LT2: "yes", ONGOING: "yes"}
    )
    assert "cp_exertion_20min" in asked
    fired = state.triage["rules_fired"]
    assert state.triage["level"] == "RED"
    assert ("r_cp_exertion_20min" in fired) is (twenty == "yes")
    if twenty == "no":
        assert {LT2, ONGOING} <= set(asked) and RECENT in fired


def _told(item_id: str, value: Any, k: int) -> dict[str, Any]:
    return {"fact_id": f"s{k}", "item_id": item_id, "value": value, "spans": [{"start": k, "end": k + 1}]}


def test_the_demo_59f_shape_is_red(engine: SessionEngine) -> None:
    """Demo 12-24 59f (synthetic, same shape; no demo data here): a story of chest pressure on the stairs for
    two days that goes with rest was "complete" non-red. The told facts are checked and it is RED now."""
    told = [
        _told("chest_pain_present", "yes", 1),
        _told("cp_trigger", "exertion", 2),
        _told("onset", "few_days", 3),
        _told("cp_relief_rest", "yes", 4),
    ]
    state, asked = _run(engine, _log(facts=told), {}, limit=80)
    assert {"cp_trigger", "onset"} <= {q["item_id"] for q in asked} | set(state.answers)
    assert (
        state.answers["cp_trigger"]["value"] == "exertion" and state.answers["onset"]["value"] == "few_days"
    )
    assert NEW in state.triage["rules_fired"] and state.triage["level"] == "RED"
