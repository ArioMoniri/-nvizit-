"""C-FLOW (kit 3f.2, owner goal "the flow follows one pattern in every department"; findings 14 and 16): the
static order goes by phase, not by tier. Red flags (and the "Önemli belirtiler" questions) first; then the
complaint (its red-flag openers first), its character (pain, details), the history, the medicines and the
allergies; the family and habits block and the closing question last. Ordering only.

Every shipped department is replayed with scripted patients under the new order and under the old one (tier
first, kept here as the reference) to show: the same required questions and red flags are asked, no red
flag is asked later, and the visit goes back to an earlier section far less often."""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

import pytest
from conftest import REPO_PACKS
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine, frontier
from onvizit_protocols.frontier import (
    HISTORY_BLOCK,
    SECTION_PHASE,
    WARNING_SECTION,
    order_phase,
    red_openers,
    red_rule_inputs,
    static_order,
)

_TIER = {"T0": 0, "T1": 1, "T2": 2}


@pytest.fixture(scope="module")
def shipped() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


def _old_static_order(pack: Any, ids: Iterable[str], related: frozenset[str] = frozenset()) -> list[str]:
    """Kit 3f.2 before C-FLOW (#488 included): tier first, red flags and warning signs first in a tier."""

    def key(i: str) -> tuple[int, int, int]:
        item = pack.items[i]
        first = item.red_flag or item.section == WARNING_SECTION
        return (_TIER[item.tier], 0 if first else 1, pack.order_index(i))

    return sorted(ids, key=key)


def _old_group(pack: Any, related: frozenset[str], item_id: str) -> int:
    item = pack.items[item_id]
    if item.red_flag or item.tier == "T0":
        return 0
    return 1 if item_id in related else 2


def _old_follow_up_order(pack: Any, ids: Iterable[str], related: frozenset[str]) -> list[str]:
    ordered = _old_static_order(pack, ids)
    return ordered if not related else sorted(ordered, key=lambda i: _old_group(pack, related, i))


def _story(dept: str, facts: list[tuple[str, Any]]) -> Log:
    log = Log()
    log.add("session_started", department_booked=dept, language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code=dept)
    log.add("narrative_submitted", text_ref="narr-1", source="typed", max_turns=4, time_cap_s=600)
    log.add(
        "facts_extracted",
        text_ref="narr-1",
        source="typed",
        facts=[
            {"fact_id": f"f{k}", "item_id": i, "value": v, "spans": [{"start": 0, "end": 4}]}
            for k, (i, v) in enumerate(facts, 1)
        ],
        yellow_review=[],
    )
    log.add("narrative_finished", reason="patient_done")
    return log


def _safe(pack: Any, item_id: str, yes: frozenset[str]) -> Any:
    item = pack.items[item_id]
    if item.kind == "yes_no":
        return "yes" if item_id in yes else "no"
    if item.kind in ("single_choice", "multi_choice"):
        code = item.options[0].code
        return [code] if item.kind == "multi_choice" else code
    if item.kind in ("number", "scale"):
        if item_id == "age_years":
            return 45 if item.max is None or item.max >= 45 else max(item.min or 0, min(item.max, 6))
        return item.min if item.min is not None else 1
    return "Ek bilgim yok."


def _walk(registry: PackRegistry, dept: str, facts: list[tuple[str, Any]], yes: frozenset[str]) -> list[str]:
    engine, pack = SessionEngine(registry), registry.pack(dept)
    log, asked = _story(dept, facts), []
    for _ in range(90):
        state = engine.replay(log.events)
        if state.red is not None or state.screen != "question":
            break
        item = engine.choose_next(state, None)
        if item is None:
            break
        asked.append(item)
        log.add("question_presented", item_id=item, chosen_by="static")
        log.add("answer_recorded", item_id=item, value=_safe(pack, item, yes), skipped=False)
    return asked


def _patients(pack: Any) -> dict[str, tuple[list[tuple[str, Any]], frozenset[str]]]:
    told: list[tuple[str, Any]] = []
    if "onset_days_count" in pack.items:
        told.append(("onset_days_count", 2))
    openers = frozenset(
        i
        for i, it in pack.items.items()
        if it.tier == "T0" and it.section == "complaint" and it.kind == "yes_no" and not it.red_flag
    )
    return {"quiet": ([], frozenset()), "told": (told, frozenset()), "opener": ([], openers)}


def _back_jumps(pack: Any, asked: list[str]) -> int:
    """How often a question goes back to an earlier phase than one already asked (the family and habits
    block, asked last by a signed row, counts with the history)."""
    top, n = 0, 0
    for i in asked:
        phase = order_phase(pack, i)
        if phase == 0:
            continue
        if i in HISTORY_BLOCK:
            phase = SECTION_PHASE["history"]
        if phase < top:
            n += 1
        top = max(top, phase)
    return n


DEPARTMENTS = [d.code for d in PackRegistry.load(REPO_PACKS).departments()]


@pytest.mark.parametrize("dept", DEPARTMENTS)
def test_the_static_order_goes_by_phase(shipped: PackRegistry, dept: str) -> None:
    pack = shipped.pack(dept)
    ids = [i for i in pack.item_order if not pack.is_derived(i)]
    order = static_order(pack, ids)
    phases = [order_phase(pack, i) for i in order]
    assert phases == sorted(phases), dept
    # Red flags and warning signs lead; the complaint phase starts with its own T0 questions, then the
    # items that open red flags.
    firsts = [i for i in order if order_phase(pack, i) == 0]
    assert order[: len(firsts)] == firsts
    complaint = [i for i in order if order_phase(pack, i) == SECTION_PHASE["complaint"]]
    core = [i for i in complaint if i not in red_openers(pack) and pack.items[i].tier == "T0"
            and pack.items[i].section == "complaint"]
    openers = [i for i in complaint if i in red_openers(pack)]
    assert complaint[: len(core) + len(openers)] == core + openers


@pytest.mark.parametrize("dept", DEPARTMENTS)
def test_red_openers_open_a_red_flag_or_a_red_rule_input(shipped: PackRegistry, dept: str) -> None:
    pack = shipped.pack(dept)
    reads = red_rule_inputs(pack)
    for i in red_openers(pack):
        assert i in pack.items and not pack.is_derived(i)
        opened = [
            t
            for t in pack.triggers
            if i in frontier.predicate_items(t.when)
            and any(
                (pack.items[j].red_flag or j in reads)
                for j in pack.items
                if j in t.activate_items or (pack.items[j].module is not None and pack.items[j].module in t.activate_modules)
            )
        ]
        assert opened, (dept, i)


@pytest.mark.parametrize("dept", DEPARTMENTS)
def test_same_required_questions_no_red_flag_later_fewer_back_jumps(
    shipped: PackRegistry, dept: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    pack = shipped.pack(dept)
    new = {name: _walk(shipped, dept, f, y) for name, (f, y) in _patients(pack).items()}
    with monkeypatch.context() as m:
        m.setattr(frontier, "static_order", _old_static_order)
        m.setattr(frontier, "follow_up_order", _old_follow_up_order)
        m.setattr(frontier, "follow_up_group", _old_group)
        old = {name: _walk(shipped, dept, f, y) for name, (f, y) in _patients(pack).items()}
    for name in new:
        a, b = old[name], new[name]
        assert len(b) == len(set(b)), (dept, name, "a question asked twice")
        if len(a) >= 90 or len(b) >= 90:
            continue  # the scripted answers loop (an out-of-range value): nothing to compare
        req_a = {i for i in a if pack.items[i].tier != "T2" or pack.items[i].red_flag}
        req_b = {i for i in b if pack.items[i].tier != "T2" or pack.items[i].red_flag}
        assert req_a == req_b, (dept, name, sorted(req_a ^ req_b))
        for i in b:
            if pack.items[i].red_flag:
                assert b.index(i) <= a.index(i), (dept, name, i, "red flag asked later")
        assert _back_jumps(pack, b) <= _back_jumps(pack, a), (dept, name)


def test_owner_case_kardiyoloji_complaint_before_history_and_medicines(shipped: PackRegistry) -> None:
    """The owner's live visit (61 M, exertional chest pressure for 2 days): after the red flags, every
    question of the complaint and its details comes before the history, the medicines and the allergies;
    the severity scale is asked with the complaint, not after the medicines."""
    pack = shipped.pack("kardiyoloji")
    yes = frozenset({"chest_pain_present"})
    asked = _walk(shipped, "kardiyoloji", [("onset_days_count", 2)], yes)
    phases = [order_phase(pack, i) for i in asked if i not in HISTORY_BLOCK and order_phase(pack, i)]
    first_history = next(n for n, p in enumerate(phases) if p >= SECTION_PHASE["history"])
    assert all(p >= SECTION_PHASE["history"] for p in phases[first_history:]), asked
    assert asked.index("severity") < asked.index("chest_pain_present") < asked.index("cp_rest_20min")
    assert asked.index("cp_trigger") < asked.index("age_years") < asked.index("allergies")
    assert asked.index("allergies") < asked.index("family_history")
    assert "onset_weeks_count" not in asked and "onset_months_count" not in asked
