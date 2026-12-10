"""P13: progress never goes backwards, including planner additions and finish-early."""

from __future__ import annotations

from hypothesis.stateful import invariant

from properties.machine import SessionMachine
from properties.settings import MACHINE


class P13Machine(SessionMachine):
    @invariant()
    def fraction_is_monotone_and_bounded(self) -> None:
        fractions = [s.progress["fraction"] for s in [*self.history, self.state]]
        assert fractions == sorted(fractions)
        assert 0.0 <= self.state.progress["fraction"] <= 1.0
        if self.state.stop:
            assert self.state.progress["fraction"] == 1.0


TestP13Machine = P13Machine.TestCase
TestP13Machine.settings = MACHINE
