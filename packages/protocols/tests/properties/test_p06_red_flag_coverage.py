"""P6: every active red-flag item is answered (or the session is RED) before the stop rule fires."""

from __future__ import annotations

from hypothesis.stateful import invariant

from properties.machine import ENGINE, SessionMachine
from properties.settings import MACHINE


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
        decides RED or opens red-flag questions); such items are asked before anything else."""
        s = self.state
        if self.pack is None or s.screen != "question":
            return
        urgent = ENGINE.urgent_items(self.p)
        mentioned = {f["item_id"] for f in s.pending_confirmations} & urgent
        assert not mentioned & set(s.deferred)
        assert all(not self.p.items[i].red_flag for i in s.deferred)
        if mentioned & set(s.eligible):
            assert set(s.candidates) <= mentioned and s.eligible[0] in mentioned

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
