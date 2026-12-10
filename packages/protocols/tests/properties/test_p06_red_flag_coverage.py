"""P6: every active red-flag item is answered (or the session is RED) before the stop rule fires."""

from __future__ import annotations

from hypothesis.stateful import invariant

from properties.machine import SessionMachine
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


TestP06Machine = P06Machine.TestCase
TestP06Machine.settings = MACHINE
