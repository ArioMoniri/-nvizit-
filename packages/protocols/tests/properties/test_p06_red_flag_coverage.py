"""P6: every active red-flag item is answered (or the session is RED) before the stop rule fires."""

from __future__ import annotations

from hypothesis.stateful import invariant

from onvizit_protocols.compiler import CompiledPack
from onvizit_protocols.engine import _flag_module_gates, _predicate_items
from onvizit_protocols.frontier import module_shut
from properties.machine import ENGINE, SessionMachine
from properties.settings import MACHINE


def red_class_items(pack: CompiledPack) -> frozenset[str]:
    """Red flags, items a RED rule reads and the gates of red-flag modules: a told one is never deferred."""
    found = {i for i, item in pack.items.items() if item.red_flag} | set(_flag_module_gates(pack))
    for rule in pack.red_rules:
        found |= _predicate_items(rule.when)
    return frozenset(i for i in found if i in pack.items)


class P06Machine(SessionMachine):
    @invariant()
    def stop_implies_full_required_coverage(self) -> None:
        s = self.state
        if s.stop and s.red is None:
            assert s.coverage["t0"] == s.coverage["t1"] == s.coverage["red_flags"] == 1.0
            flags = [i for i in s.active_items if self.p.items[i].red_flag]
            assert all(i in s.answers for i in flags)
        if s.screen in {"summary", "readback", "research"}:
            assert s.stop

    @invariant()
    def mentioned_red_flags_are_asked_directly_and_first(self) -> None:
        """P6/P9 with the end check: a pending fact never holds back a red flag (or an item that
        decides RED or opens red-flag questions); such items are asked before anything else.

        C-MED ruling (#271 8016730617): a told RB-22 ask-direct item that is none of those (beyin_cerrahisi's
        ``pregnancy``) may wait for the end check only while confirmed answers shut its module for good
        (#438's condition), and while eligible it may follow a red flag, never any other item."""
        s = self.state
        if self.pack is None or s.screen != "question":
            return
        p = self.p
        urgent = ENGINE.urgent_items(p)
        red_class = red_class_items(p)
        mentioned = {f["item_id"] for f in s.pending_confirmations} & urgent
        told_red = mentioned & red_class
        deferred = set(s.deferred)
        answers = {k: v["value"] for k, v in s.answers.items()}
        assert not told_red & deferred
        assert all(not p.items[i].red_flag for i in s.deferred)
        for i in (mentioned - red_class) & deferred:
            assert module_shut(p, answers, i)
        eligible = set(s.eligible)
        if told_red & eligible:
            assert set(s.candidates) <= told_red and s.eligible[0] in told_red
        elif mentioned & eligible:
            first = mentioned | {i for i, item in p.items.items() if item.red_flag}
            assert set(s.candidates) <= first and s.eligible[0] in first

    @invariant()
    def conditional_red_flags_are_covered_whenever_their_condition_holds(self) -> None:
        """Owner decision 2026-12-12 ("only with back pain"): beyin_cerrahisi's bladder/bowel red flag
        is asked only with a back or leg pain, and then always. A told pain site opens it through its
        own direct question first (it opens a red-flag question, so it is urgent: see the invariant
        above); an answered one keeps the red flag active until it is answered (P6)."""
        s = self.state
        if self.pack is None or s.department != "beyin_cerrahisi" or s.red is not None:
            return
        answered = s.answers.get("pain_sites")
        sites = (
            set(answered["value"]) if answered is not None and isinstance(answered["value"], list) else set()
        )
        if sites & BACK_OR_LEG:
            assert "bladder_bowel_change" in s.active_items
            if s.stop:
                assert "bladder_bowel_change" in s.answers
        if s.screen == "question" and any(
            f["item_id"] == "pain_sites" and set(f["value"] or []) & BACK_OR_LEG
            for f in s.pending_confirmations
        ):
            assert "pain_sites" in ENGINE.urgent_items(self.p)


BACK_OR_LEG = {"bel", "sag_bacak", "sol_bacak"}

TestP06Machine = P06Machine.TestCase
TestP06Machine.settings = MACHINE
