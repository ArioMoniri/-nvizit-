"""P7: the stop rule is deterministic and coverage-based, whatever order the ranker chose."""

from __future__ import annotations

import random
from typing import Any

from eventlog import Log
from hypothesis import given, settings
from hypothesis import strategies as st
from hypothesis.stateful import invariant, precondition

from onvizit_protocols.frontier import FrontierInput, compute_frontier
from properties.machine import DEPARTMENTS, ENGINE, REGISTRY, SessionMachine
from properties.settings import MACHINE


class P07Machine(SessionMachine):
    @precondition(lambda self: self.pack is not None)
    @invariant()
    def stop_is_a_function_of_the_log(self) -> None:
        again = ENGINE.replay(list(reversed(self.events)))
        assert again.stop == self.state.stop
        elapsed = (self.clock - self._first_at()).total_seconds()
        frontier = compute_frontier(
            self.p,
            FrontierInput(
                answers={k: v["value"] for k, v in self.state.answers.items()},
                skipped=frozenset(self.state.skipped),
                planner_added=tuple(self.state.planner_added),
                elapsed_s=elapsed,
                questions_answered=self.state.questions_answered,
                finish_early=self.state.finish_early,
                deferred=frozenset(self.state.deferred),
            ),
        )
        # Coverage-based: the frontier is empty, the narrative has ended and no fact waits for the
        # patient's check (items a reply mentioned are deferred, not covered).
        settled = not self.state.narrative["open"] and not self.state.pending_confirmations
        assert self.state.stop == ((frontier.stop and settled) or self.state.red is not None)

    def _first_at(self) -> Any:
        import datetime as dt

        return dt.datetime.fromisoformat(self.events[0]["at"])


TestP07Machine = P07Machine.TestCase
TestP07Machine.settings = MACHINE


@settings(max_examples=30, deadline=None)
@given(department=st.sampled_from(DEPARTMENTS), seed_a=st.integers(), seed_b=st.integers())
def test_p07_any_ranker_order_reaches_the_same_stop(department: str, seed_a: int, seed_b: int) -> None:
    pack = REGISTRY.pack(department)

    # One fixed "no" / lowest-option answer per item, so no RED and the same answers either way.
    def value(item_id: str) -> Any:
        item = pack.items[item_id]
        return {
            "yes_no": "no",
            "single_choice": item.options[0].code if item.options else None,
            # "none" where offered: a named condition would imply a "yes" for its own yes/no item
            # (R2-M7) against that item's fixed "no" when the ranker asked it first.
            "multi_choice": [next((o.code for o in item.options if o.code == "none"), item.options[0].code)]
            if item.options
            else None,
            "scale": int(item.min or 0),
            "number": item.min if item.min is not None else 1,
            "free_text": "yok",
        }[item.kind]

    finals = []
    for seed in (seed_a, seed_b):
        rng = random.Random(seed)
        log = Log(step_s=1).start(department)
        state = ENGINE.replay(log.events)
        for _ in range(200):
            if state.screen == "confirm":
                # Facts an answer implied (R2-M7) wait for the end check: the patient confirms them.
                for f in state.pending_confirmations:
                    log.add("fact_decided", fact_id=f["fact_id"], decision="confirm")
                state = ENGINE.replay(log.events)
                continue
            if state.screen != "question":
                break
            item = ENGINE.choose_next(state, rng.choice(state.eligible))
            assert item is not None
            log.answer(item, value(item))
            state = ENGINE.replay(log.events)
        finals.append(state)
    a, b = finals
    assert a.stop and b.stop
    assert a.screen == b.screen == "summary"
    assert a.coverage["t0"] == b.coverage["t0"] == 1.0
    assert a.coverage["red_flags"] == b.coverage["red_flags"] == 1.0
    assert a.triage == b.triage
