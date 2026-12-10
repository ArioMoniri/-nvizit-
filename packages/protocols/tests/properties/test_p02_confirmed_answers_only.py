"""P2: triage reads confirmed answers only; unconfirmed or rejected extractions never change it."""

from __future__ import annotations

from hypothesis.stateful import invariant, precondition

from onvizit_protocols.triage import evaluate
from properties.machine import SessionMachine
from properties.settings import MACHINE


class P02Machine(SessionMachine):
    @precondition(lambda self: self.pack is not None)
    @invariant()
    def engine_answers_equal_oracle(self) -> None:
        assert {k: v["value"] for k, v in self.state.answers.items()} == self.oracle

    @precondition(lambda self: self.pack is not None and not self.state.red)
    @invariant()
    def triage_equals_triage_over_confirmed(self) -> None:
        expected = evaluate(self.p, self.oracle)
        assert self.state.triage["level"] == expected.level
        assert self.state.triage["rules_fired"] == list(expected.rules_fired)


TestP02Machine = P02Machine.TestCase
TestP02Machine.settings = MACHINE
