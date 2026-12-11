"""P2: triage reads confirmed answers only; unconfirmed or rejected extractions never change it."""

from __future__ import annotations

from hypothesis.stateful import invariant, precondition

from onvizit_protocols.triage import evaluate
from properties.machine import ENGINE, SessionMachine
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

    @precondition(lambda self: self.pack is not None)
    @invariant()
    def collected_panel_marks_only_confirmed_answers_done(self) -> None:
        """The patient's panel is display only: "done" is exactly a confirmed answer; a told fact
        is at most "to_check". On RED there is no panel."""
        collected = ENGINE.collected(self.state)
        if self.state.red or self.state.triage["level"] == "RED":
            assert collected is None
            return
        assert collected is not None
        done = {i["item_id"] for s in collected["sections"] for i in s["items"] if i["status"] == "done"}
        assert done == set(self.oracle)


TestP02Machine = P02Machine.TestCase
TestP02Machine.settings = MACHINE
