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


TestP06Machine = P06Machine.TestCase
TestP06Machine.settings = MACHINE
