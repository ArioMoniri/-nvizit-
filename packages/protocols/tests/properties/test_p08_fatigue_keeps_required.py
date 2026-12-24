"""P8: budget and fatigue ("Yoruldum, bitir") never drop T0 or T1 items, nor an optional item a
``protected`` row makes required on the confirmed answers (pack revision 12), nor an item a signed RED
rule reads.

Medical Directorate ruling (decision 205): "required" also holds every item a signed RED rule of the
compiled pack reads, the same set P10 never cuts (``red_rule_inputs``), so the reliever count and the
night waking stay asked after "Yoruldum" or the time cap (r_reliever_failing_severe can make the visit
RED from them). Nothing outside that set is asked after an early finish."""

from __future__ import annotations

from hypothesis.stateful import invariant

from onvizit_protocols import EngineState
from onvizit_protocols.frontier import protected_items, red_rule_inputs
from properties.machine import SessionMachine
from properties.settings import MACHINE


class P08Machine(SessionMachine):
    def _required(self, state: EngineState) -> frozenset[str]:
        """The optional items ``state`` keeps: a protected row holds on the confirmed answers, or a
        signed RED rule of the pack reads them (decision 205, P10)."""
        protected = protected_items(self.p, {k: v["value"] for k, v in state.answers.items()})
        return protected | red_rule_inputs(self.p)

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


# The two falsifying examples random search found on 3b (gogus_hastaliklari): the RED inputs of
# r_reliever_failing_severe stay asked after an early finish or the time cap, nothing else optional does.
_RELIEVER_INPUTS = {"reliever_per_week", "night_waking_per_week"}


def _fact(fact_id: str, item_id: str, value: object) -> dict[str, object]:
    return {
        "fact_id": fact_id,
        "item_id": item_id,
        "value": value,
        "spans": [{"start": 0, "end": 0}],
        "level": "RED",
    }


def _optional_left(m: P08Machine) -> set[str]:
    kept = m._required(m.state)
    return {i for i in m.state.eligible if m.p.items[i].tier == "T2" and i not in kept}


def test_p08_finish_early_keeps_red_rule_inputs() -> None:
    m = P08Machine()
    m.start(department="gogus_hastaliklari", research=False, max_turns=None, time_cap_s=None)
    m.emit("plan_merged", added=[])
    m.emit("plan_merged", added=[])
    m.emit("facts_extracted", facts=[_fact("f6-0", "reliever_per_week", 0)], yellow_review=[])
    assert m.state.screen in {"question", "confirm"}
    m.finish_early()  # the rule runs on_finish_early's two assertions
    assert m.state.finish_early
    assert "reliever_per_week" in m.state.eligible
    assert red_rule_inputs(m.p) >= _RELIEVER_INPUTS
    assert not _optional_left(m)


def test_p08_time_cap_keeps_red_rule_inputs() -> None:
    m = P08Machine()
    m.start(department="gogus_hastaliklari", research=False, max_turns=None, time_cap_s=None)
    m.narrative_turn(source="typed")
    m.emit("facts_extracted", facts=[], yellow_review=[])
    m.wait(seconds=288)
    m.wait(seconds=288)
    m.emit("facts_extracted", facts=[_fact("f8-0", "wheeze", "yes")], yellow_review=[])
    assert m.state.time_left_s == 0
    assert _RELIEVER_INPUTS <= set(m.state.eligible)
    assert not _optional_left(m)
    m.required_never_dropped_by_budget()
