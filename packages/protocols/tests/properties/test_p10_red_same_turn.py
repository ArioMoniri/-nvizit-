"""P10: a RED trigger moves the session to the RED screen on the same turn, with the verbatim script."""

from __future__ import annotations

from typing import Any

from eventlog import Log
from hypothesis import example, given
from hypothesis import strategies as st
from hypothesis.stateful import invariant, precondition

from onvizit_protocols.red_core import (
    RED_CORE_AFTER_FOLLOW_UP_SLOTS,
    RED_CORE_DEPARTMENT_SLOTS,
    RED_CORE_FOLLOW_UP_SLOTS,
    RED_CORE_RULE_SLOTS,
    predicate_items,
    red_core_plan,
)
from onvizit_protocols.triage import evaluate
from properties.machine import ENGINE, REGISTRY, SessionMachine
from properties.settings import MACHINE


def _department_slot_items(pack) -> set[str]:
    code = str(getattr(pack, "department_code", "") or "")
    # red_core_plan lets a red flag through in the department's own slots: its slots, its rule slots and
    # its follow-ups (gastroenteroloji ``abd_faint``; ortopedi ``head_injury_loc`` and its siblings).
    own = list(RED_CORE_DEPARTMENT_SLOTS.get(code, ()))
    own += [slot for rule in RED_CORE_RULE_SLOTS.get(code, {}).values() for slot in rule]
    own += [*RED_CORE_FOLLOW_UP_SLOTS.get(code, ()), *RED_CORE_AFTER_FOLLOW_UP_SLOTS.get(code, ())]
    return {i for slot in own for i in slot}


def _core_plan_items(pack) -> set[str]:
    """Every item the department's RED core may ask, whichever rule decided the RED and whether a blood
    thinner was told or the follow-ups are on (the union of ``red_core_plan``'s variants)."""
    code = str(getattr(pack, "department_code", "") or "")
    rules = [None, *RED_CORE_RULE_SLOTS.get(code, {})]
    return {
        i
        for thinner in (False, True)
        for follow in (False, True)
        for rule in rules
        for slot in red_core_plan(pack, blood_thinner_told=thinner, follow_ups=follow, red_rule=rule)
        for i in slot
    }


def _reachable(pack, item_id: str) -> bool:
    """A red flag the department can ask: outside a module, in a module a trigger opens, or asked by a
    trigger's ``activate_items``. Pack revision 30 (decision 131): common's ``coughing_blood`` sits in
    ``cough_red_flags``, which no trigger opens, so only gogus_hastaliklari (always asked) and dahiliye (after
    a told cough, ``t_cough_breathing``) ask it."""
    module = pack.items[item_id].module
    return (
        not module
        or any(module in t.activate_modules for t in pack.triggers)
        or any(item_id in (t.activate_items or ()) for t in pack.triggers)
    )


RED_ITEMS = [
    (d.code, i)
    for d in REGISTRY.departments()
    for i, it in REGISTRY.pack(d.code).items.items()
    if it.red_flag and _reachable(REGISTRY.pack(d.code), i)
]


def test_p10_only_signed_red_flags_are_out_of_reach() -> None:
    """The reachability filter must not hide a red flag by accident: the only red flag a department can't
    ask is common's ``coughing_blood`` (revision 30, decision 131), and gogus_hastaliklari and dahiliye must
    both reach it."""
    unreachable = {
        (d.code, i)
        for d in REGISTRY.departments()
        for i, it in REGISTRY.pack(d.code).items.items()
        if it.red_flag and not _reachable(REGISTRY.pack(d.code), i)
    }
    assert {i for _, i in unreachable} <= {"coughing_blood"}, sorted(unreachable)
    reached = {d for d, i in RED_ITEMS if i == "coughing_blood"}
    assert {"gogus_hastaliklari", "dahiliye"} <= reached, sorted(reached)


class P10Machine(SessionMachine):
    @precondition(lambda self: self.pack is not None)
    @invariant()
    def red_rules_force_red_screen(self) -> None:
        s = self.state
        result = evaluate(self.p, self.oracle)
        if result.level == "RED":
            assert s.red is not None
        if s.red is not None:
            # The RED core (owner instruction 2026-12-12) sits between the decision and the RED screen:
            # RED, its script and the staff alert are decided on the same turn; the core only asks
            # non-red-flag core items, never undoes RED, and needs the API's ``red_core_started``.
            assert s.screen in {"red", "red_core", "done"}
            assert s.red["text_tr"] == self.p.red_scripts[s.red["script_id"]]
            assert s.triage["level"] == "RED" and s.eligible == [] and s.candidates == []
            if s.screen == "red_core":
                assert s.red_core is not None and s.red_core["closed_reason"] is None
                assert s.question is not None and s.question["item_id"] == s.red_core["item_id"]
                item_id = s.question["item_id"]
                # C-MED 8024644483 (P3, test-only): the core asks the department's plan (``red_core_plan``:
                # the shared slots plus the signed department, rule and follow-up slots, e.g. kardiyoloji's
                # ``cp_radiation``), not the shared ``RED_CORE_SLOTS`` alone. The plan already keeps red
                # flags out except a department slot's.
                plan = _core_plan_items(self.p)
                assert item_id in plan, (s.department, item_id)
                assert not self.p.items[item_id].red_flag or item_id in _department_slot_items(self.p)
                assert item_id not in s.answers and item_id not in s.skipped
                assert len(s.red_core["asked"]) < s.red_core["max_questions"]
            else:
                assert s.question is None
            if s.red_core is not None:
                assert s.red_core["red_at"] is not None and s.red_core["red_at"] <= s.red_core["started_at"]


TestP10Machine = P10Machine.TestCase
TestP10Machine.settings = MACHINE


def _satisfying(cond: Any) -> Any:
    """An answer that makes the single condition ``cond`` hold."""
    if cond.contains:
        return [cond.contains]
    if cond.eq:
        return cond.eq
    if cond.in_:
        return cond.in_[0]
    if cond.gte is not None:
        return cond.gte.value
    if cond.gt is not None:
        return cond.gt.value + 1
    return "yes"


@given(target=st.sampled_from(RED_ITEMS), filler=st.integers(0, 4))
@example(target=("romatoloji", "gca_visual"), filler=0)  # the red flag behind an `all` trigger (revision 33)
def test_p10_every_red_flag_yes_is_red_immediately(target: tuple[str, str], filler: int) -> None:
    department, item_id = target
    pack = REGISTRY.pack(department)
    log = Log().start(department)

    # Activate the item's module if needed by answering its trigger (and, for an opener inside a module
    # of its own, that module's trigger first: revision 11 opens beyin_cerrahisi's bladder/bowel red flag
    # from a back pain site, which needs the pain question).
    def open_module(item: str, depth: int = 0) -> None:
        module = pack.items[item].module
        if not module or depth > 2:
            return
        # A trigger that opens its module first, else one that asks the item itself (pack revision 30:
        # common's `coughing_blood` in dahiliye, asked by `t_cough_breathing` only).
        opening = sorted(pack.triggers, key=lambda t: module not in t.activate_modules)
        for trig in opening:
            if module not in trig.activate_modules and item not in (trig.activate_items or ()):
                continue
            # A trigger is a single condition, an `any` of them (one satisfied branch opens the module) or,
            # since pack revision 33 (decision 160: romatoloji's `gca_visual` in ddx_headache's
            # `ha_ddx_over_50`, opened by a headache at 50 or over), an `all` of them: every one is answered.
            if trig.when.item:
                conds = [trig.when]
            elif trig.when.all_:
                conds = list(trig.when.all_)
            else:
                conds = list(trig.when.any_ or [])[:1]
            if conds and all(c.item for c in conds):
                for cond in conds:
                    open_module(cond.item, depth + 1)
                    log.answer(cond.item, _satisfying(cond))
                return

    open_module(item_id)
    state = ENGINE.replay(log.events)
    for _ in range(filler):
        nxt = ENGINE.static_next(state)
        if nxt is None or pack.items[nxt].red_flag:
            break
        log.answer(nxt, "unknown")
        state = ENGINE.replay(log.events)
    assert item_id in state.eligible or item_id in state.active_items
    log.answer(item_id, "yes")
    state = ENGINE.replay(log.events)
    assert state.screen == "red"
    assert state.red_core is None or state.red_core["red_seq"] == log.events[-1]["seq"]
    # Pack revision 22 (sign-off item SC2): the rule that decided the RED reads the item; for dahiliye's
    # ``low_urine`` it is ``r_low_urine`` (with the fever its module opens with), not a single-item rule.
    rule = next(r for r in pack.red_rules if r.id == state.triage["rules_fired"][0])
    assert item_id in predicate_items(rule.when)
    assert state.red is not None
    assert state.red["text_tr"] == pack.red_scripts[rule.script_id]
