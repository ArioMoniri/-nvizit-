"""P4: ranker latency over the deadline, errors or timeouts fall back to static order without blocking."""

from __future__ import annotations

import time
from typing import Any

from doubles.adversarial import BrokenRanker, SlowRanker
from eventlog import Log
from hypothesis import given, settings
from hypothesis import strategies as st
from properties.machine import DEPARTMENTS, ENGINE

from onvizit_protocols import rank_with_deadline

DEADLINE_MS = 40


@settings(max_examples=25, deadline=None)
@given(department=st.sampled_from(DEPARTMENTS), slow=st.booleans(), pick=st.integers(0, 50))
def test_p04_slow_or_failing_ranker_falls_back(department: str, slow: bool, pick: int) -> None:
    state = ENGINE.replay(Log().start(department).events)
    wanted = state.eligible[pick % len(state.eligible)]
    ranker: Any = SlowRanker(wanted, delay_s=0.5) if slow else BrokenRanker()
    t0 = time.monotonic()
    ranked = rank_with_deadline(ranker, deadline_ms=DEADLINE_MS)
    waited = time.monotonic() - t0
    assert ranked is None
    assert waited < DEADLINE_MS / 1000 + 0.3
    assert ENGINE.choose_next(state, ranked) == ENGINE.static_next(state)


@settings(max_examples=10, deadline=None)
@given(department=st.sampled_from(DEPARTMENTS), pick=st.integers(0, 50))
def test_p04_fast_ranker_is_used(department: str, pick: int) -> None:
    state = ENGINE.replay(Log().start(department).events)
    wanted = state.eligible[pick % len(state.eligible)]
    ranked = rank_with_deadline(SlowRanker(wanted, delay_s=0.0), deadline_ms=800)
    assert ENGINE.choose_next(state, ranked) == wanted
