"""P3: the ranker's choice is always in the eligible set; anything else falls back to static order."""

from __future__ import annotations

from typing import Any

from hypothesis.stateful import invariant

from properties.machine import ENGINE, SessionMachine
from properties.settings import MACHINE


class P03Machine(SessionMachine):
    def on_ranked(self, ranked: Any, chosen: str) -> None:
        assert chosen in self.state.eligible
        if not (isinstance(ranked, str) and ranked in self.state.eligible):
            assert chosen == ENGINE.static_next(self.state) == self.state.eligible[0]

    @invariant()
    def candidates_are_an_eligible_prefix(self) -> None:
        """The ranker's slice (red flags and T0, then narrative-related gaps, then the rest) is
        always the head of the eligible order, so every pick stays eligible."""
        s = self.state
        assert s.eligible[: len(s.candidates)] == s.candidates
        assert bool(s.candidates) == bool(s.eligible)

    @invariant()
    def question_is_eligible(self) -> None:
        q = self.state.question
        if q is None:
            return
        if self.state.screen == "red_core":
            # RED core: the ranker is not consulted; the question is the next open core slot
            # (the eligible list is empty once RED is latched).
            assert self.state.red_core is not None
            assert q["item_id"] == self.state.red_core["item_id"]
            return
        assert q["item_id"] in self.state.eligible


TestP03Machine = P03Machine.TestCase
TestP03Machine.settings = MACHINE
