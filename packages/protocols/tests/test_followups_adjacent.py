"""Owner report 2026-12-24 (C-ORDER): a follow-up comes right after its parent.

«Ailenizde hastalık var mı?» → «Evet», then about ten questions later only «Hangi hastalık?»: the patient had
forgotten what they answered. A question a parent answer opens (``frontier.follow_up_parents``: the family
detail, the surgery and allergy lists, the medicine list, the smoking amounts, the children's details) is
asked next, as one block. Only a red flag (or a pinned or RED-deciding question) due right now goes first; a
follow-up that still comes later carries its parent as context (``question.context.resumed``).

Every department's pack runs through the real engine as the booth picks (the signed DDx scorer, else static
order) with answers that open every follow-up they can.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols import ddx as ddx_scorer
from onvizit_protocols.frontier import FrontierInput, compute_frontier, follow_up_parents

REPO = Path(__file__).resolve().parents[3]
REGISTRY = PackRegistry.load(REPO / "content" / "packs")
ENGINE = SessionEngine(REGISTRY)
DDX = ddx_scorer.load_model(ddx_scorer.default_weights_path(REPO / "content"))
T0 = dt.datetime(2026, 12, 10, 9, 0, 0, tzinfo=dt.UTC)
DEPARTMENTS = sorted(d.code for d in REGISTRY.departments())


class _Log:
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []

    def add(self, type_: str, **fields: Any) -> None:
        at = T0 + dt.timedelta(seconds=5 * len(self.events))
        self.events.append({"type": type_, "seq": len(self.events) + 1, "at": at.isoformat(), **fields})


def _opening_value(pack: Any, parent: str) -> Any:
    """A value of ``parent`` that holds one of the triggers opening its follow-ups (None: none found)."""

    def walk(p: Any) -> Any:
        if p is None:
            return None
        if getattr(p, "item", None) == parent:
            if p.eq is not None:
                return p.eq
            if p.in_:
                return p.in_[0]
            if p.contains is not None:
                return [p.contains]
            if p.answered:
                return ...
            return None
        for sub in (p.all_ or []) + (p.any_ or []):
            found = walk(sub)
            if found is not None:
                return found
        return None

    for t in pack.triggers:
        found = walk(t.when)
        if found is not None:
            return found
    return None


def _default(pack: Any, item_id: str) -> Any:
    item = pack.items[item_id]
    codes = [o.code for o in item.options]
    if item.kind == "yes_no":
        return "no"
    if item.kind == "single_choice":
        return "unknown" if item.allow_unknown else codes[0]
    if item.kind == "multi_choice":
        return ["none"] if "none" in codes else codes[:1]
    if item.kind == "free_text":
        return "yok"
    low = item.min if item.min is not None else 0
    high = item.max if item.max is not None else low + 10
    return int((low + high) // 2)


def _value(pack: Any, item_id: str, red_yes: set[str]) -> Any:
    """Open every follow-up that can be opened; a red flag "no" unless it is in ``red_yes``."""
    item = pack.items[item_id]
    if item.red_flag:
        return "yes" if item_id in red_yes else _default(pack, item_id)
    parents = {p for ps in follow_up_parents(pack).values() for p in ps}
    if item_id in parents:
        value = _opening_value(pack, item_id)
        if value is not None and value is not ...:
            return value
    return _default(pack, item_id)


def run(
    department: str,
    *,
    story: dict[str, Any] | None = None,
    red_yes: set[str] | None = None,
    answers: dict[str, Any] | None = None,
) -> list[dict[str, Any]]:
    """The booth's pick over a whole visit: what was asked, in order, with the context it carried."""
    pack = REGISTRY.pack(department)
    log = _Log()
    log.add("session_started", department_booked=department, language="tr")
    log.add("consent_given", scopes=["care"], terms_version="eval")
    log.add("department_set", code=department)
    log.add("narrative_submitted", text_ref="n1", source="typed", max_turns=4, time_cap_s=180)
    facts = story or {"chief_complaint": "kontrol için geldim"}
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
    age = 6 if department == "pediatri" else 45
    fixed = {**facts, "age_years": age, "sex": "erkek", **(answers or {})}
    asked: list[dict[str, Any]] = []
    for _ in range(200):
        state = ENGINE.replay(log.events)
        if state.screen == "confirm":
            for f in state.pending_confirmations:
                log.add("fact_decided", fact_id=f["fact_id"], decision="confirm")
            continue
        if state.screen != "question":
            break
        item = ENGINE.choose_next(state, ddx_scorer.choose(DDX, pack, state))
        assert item is not None
        log.add("question_presented", item_id=item, chosen_by="static")
        shown = ENGINE.replay(log.events).question or {}
        value = fixed[item] if item in fixed else _value(pack, item, red_yes or set())
        log.add("answer_recorded", item_id=item, value=value)
        asked.append(
            {"item": item, "context": shown.get("context") if shown.get("item_id") == item else None}
        )
    else:
        pytest.fail("no stop")
    return asked


def _family(parents: dict[str, frozenset[str]], root: str) -> set[str]:
    fam = {root}
    while more := {i for i, ps in parents.items() if ps & fam} - fam:
        fam |= more
    return fam


def _gaps(department: str, asked: list[dict[str, Any]]) -> list[tuple[str, str, list[str], bool]]:
    """Each follow-up's questions between its parent's answer and it, outside the parent's own block, and
    whether the question just before it was outside that block (the block resumes with it)."""
    pack = REGISTRY.pack(department)
    parents = follow_up_parents(pack)
    order = [a["item"] for a in asked]
    out = []
    for n, item in enumerate(order):
        mine = parents.get(item)
        if not mine:
            continue
        before = [m for m in range(n) if order[m] in mine]
        if not before:
            continue
        p = order[before[-1]]
        fam = _family(parents, p)
        between = [i for i in order[before[-1] + 1 : n] if i not in fam]
        out.append((p, item, between, order[n - 1] not in fam))
    return out


RUNS = {d: run(d) for d in DEPARTMENTS}


@pytest.mark.parametrize("department", DEPARTMENTS)
def test_a_follow_up_comes_right_after_its_parent(department: str) -> None:
    """Distance 0: nothing but the parent's own block between a parent and its follow-up, unless a red flag
    was due (then the follow-up carries the parent as context)."""
    pack = REGISTRY.pack(department)
    asked = RUNS[department]
    contexts = {a["item"]: a["context"] for a in asked}
    for parent, item, between, resumes in _gaps(department, asked):
        others = [i for i in between if not pack.items[i].red_flag]
        assert not others, f"{department}: {item} asked {len(between)} after {parent}: {between}"
        ctx = contexts[item] or {}
        if resumes:
            assert ctx.get("resumed") and ctx.get("about_item") == parent, (department, item, ctx)
        else:
            assert not ctx.get("resumed"), (department, item, ctx)


def test_some_follow_ups_are_exercised() -> None:
    pairs = {(p, i) for d in DEPARTMENTS for p, i, _, _ in _gaps(d, RUNS[d])}
    assert len(pairs) >= 8, pairs
    assert ("family_history", "family_history_detail") in pairs


def test_owner_case_family_history_then_which_disease() -> None:
    """The owner's case: «Ailenizde hastalık var mı?» → a disease, then «Hangi hastalık?» at once, with no
    reminder needed."""
    for department in ("dahiliye", "endokrinoloji", "gastroenteroloji", "hematoloji"):
        asked = run(department, answers={"family_history": ["cancer"]})
        order = [a["item"] for a in asked]
        assert "family_history_detail" in order, department
        n = order.index("family_history")
        assert order[n + 1] == "family_history_detail", (department, order[n : n + 4])
        assert not (asked[n + 1]["context"] or {}).get("resumed")


def test_a_red_flag_due_goes_first_then_the_block() -> None:
    """Owner decision 111: a red flag due right now (and a pinned told flag) still goes first; the open
    follow-ups come right after it, before every other question (ordering only: the same eligible set)."""
    pack = REGISTRY.pack("dahiliye")
    base = FrontierInput(
        answers={"previous_surgery": "yes"},
        skipped=frozenset(),
        planner_added=(),
        elapsed_s=0.0,
        questions_answered=1,
        finish_early=False,
    )
    flag = next(
        i for i in reversed(pack.item_order) if pack.items[i].red_flag and pack.items[i].module is None
    )
    for inp in (base, replace(base, pinned=frozenset({flag}))):
        f = compute_frontier(pack, inp)
        assert "surgery_list" in f.eligible
        n = f.eligible.index("surgery_list")
        head = f.eligible[:n]
        assert all(pack.items[i].red_flag or i in inp.pinned for i in head), head
        assert set(f.eligible) == set(compute_frontier(pack, replace(inp, answers={**inp.answers})).eligible)
        if inp.pinned:
            assert f.eligible[0] == flag
        if not head:
            assert f.candidates == ("surgery_list",)
        else:
            assert "surgery_list" not in f.candidates


def test_a_follow_up_after_an_interruption_carries_its_parent() -> None:
    """Pediatri: a red flag the fever answer did not open comes between «Ateşi var mı?» and the fever's
    follow-ups; the first follow-up after it carries the fever question as context, the next ones not."""
    asked = RUNS["pediatri"]
    resumed = [a for a in asked if (a["context"] or {}).get("resumed")]
    assert resumed, [a["item"] for a in asked]
    for a in resumed:
        assert a["item"] in follow_up_parents(REGISTRY.pack("pediatri"))
