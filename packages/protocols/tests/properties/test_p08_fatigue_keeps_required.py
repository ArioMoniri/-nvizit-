"""P8: budget and fatigue ("Yoruldum, bitir") never drop T0 or T1 items, nor an optional item a
``protected`` row makes required on the confirmed answers (pack revision 12)."""

from __future__ import annotations

from hypothesis.stateful import invariant

from onvizit_protocols import EngineState
from onvizit_protocols.frontier import protected_items
from properties.machine import SessionMachine
from properties.settings import MACHINE


class P08Machine(SessionMachine):
    def _required(self, state: EngineState) -> frozenset[str]:
        """The optional items a protected row holds on ``state``'s confirmed answers."""
        return protected_items(self.p, {k: v["value"] for k, v in state.answers.items()})

    def on_finish_early(self, before: EngineState) -> None:
        after = self.state
        kept = self._required(after)
        required_before = {i for i in before.eligible if self.p.items[i].tier != "T2" or i in kept}
        assert required_before <= set(after.eligible)
        assert not any(self.p.items[i].tier == "T2" and i not in kept for i in after.eligible)

    @invariant()
    def required_never_dropped_by_budget(self) -> None:
        s = self.state
        kept = self._required(s)
        if s.stop and s.red is None:
            for i in s.active_items:
                if self.p.items[i].tier in {"T0", "T1"} or i in kept:
                    assert i in s.answers or i in s.skipped
        if s.time_left_s == 0 or s.finish_early:
            assert all(self.p.items[i].tier != "T2" or i in kept for i in s.eligible)


TestP08Machine = P08Machine.TestCase
TestP08Machine.settings = MACHINE
