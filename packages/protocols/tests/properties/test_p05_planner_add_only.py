"""P5: the planner may only add catalogue items; it never removes or reorders required items."""

from __future__ import annotations

from typing import Any

from properties.machine import SessionMachine
from properties.settings import MACHINE

from onvizit_protocols import EngineState


class P05Machine(SessionMachine):
    def on_plan(self, before: EngineState, proposal: Any, accepted: list[str]) -> None:
        after = self.state
        assert len(accepted) == len(set(accepted))
        assert set(accepted) <= set(self.p.items)
        assert not set(accepted) & (set(before.active_items) | set(before.answers) | set(before.skipped))
        assert set(before.active_items) <= set(after.active_items)
        assert set(after.planner_added) <= set(self.p.items)
        assert after.answers == before.answers
        required = [i for i in before.active_items if self.p.items[i].tier != "T2"]
        assert set(required) <= set(after.active_items)
        # Relative order of previously eligible items is unchanged.
        kept = [i for i in after.eligible if i in before.eligible]
        assert kept == [i for i in before.eligible if i in kept]


TestP05Machine = P05Machine.TestCase
TestP05Machine.settings = MACHINE
