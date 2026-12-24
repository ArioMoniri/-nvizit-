"""Background rank plans (``ONVIZIT_RANK_PLANNER=on``): the hidden differential off the deadline path.

After a step that leaves the session on a question or the batched check (an answer, the end of the
narrative, reply facts, confirmations), services/api fires ``POST /internal/rank/plan`` with a generous
deadline and caches the result in memory, keyed to the session's event version (seq and hash of the
last event at the time). At question time a plan applies when it was made at the current version, or
at the previous step (after the question just answered was presented) while every item it scored is
still eligible; the pick is then deterministic (``onvizit_protocols.rank_plan.plan_pick``), with no
model call on the 800 ms path. Otherwise the live ranker (v1) runs as before, then static order.

Issue #424 (flow coherence): the plan a block of questions began with is pinned to that block
(:meth:`RankPlanner.pin`); inside the block only that plan orders the questions, so a newer plan never
re-plans mid-block and a plan that missed a step never swaps the order back and forth.

The cache is per process and bounded; a restart or another worker simply has no plan. Plans hold
hypotheses: they never leave this process (not logged, measured, stored or returned); the
``question_presented`` event that used a plan keeps only its source and version (``ranker_reasoning``).
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import uuid
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Sequence
from dataclasses import dataclass, field
from typing import Any

from onvizit_protocols.rank_plan import plan_still_applies

from onvizit_api.metrics import RANK_PLAN

logger = logging.getLogger("onvizit.rank_plan")


@dataclass(frozen=True)
class Plan:
    seq: int  # event version the plan was made at
    hash: str  # hash of that event: the same seq in another history never matches
    run_id: str
    hypotheses: list[str]
    scores: list[dict[str, Any]] = field(default_factory=list)

    def reasoning(self) -> dict[str, Any]:
        """What the ``question_presented`` event keeps as ``ranker_reasoning``: the plan's source and
        version only. Its hypotheses and scores never leave this process (owner decision 2026-12-12:
        the differential is never shown, stored, returned or logged)."""
        return {"source": "plan", "plan_seq": self.seq}


def plan_applies(plan: Plan, events: Sequence[Any], eligible: Sequence[str]) -> bool:
    """The plan was made in this history, at the current version, or after the last presented
    question with every item it scored still eligible."""
    if not events or plan.seq > events[-1].seq:
        return False
    at = next((e for e in events if e.seq == plan.seq), None)
    if at is None or at.hash != plan.hash:
        return False
    if plan.seq == events[-1].seq:
        return True
    last_presented = max((e.seq for e in events if e.type == "question_presented"), default=0)
    return plan.seq >= last_presented and plan_still_applies(plan.scores, eligible)


class RankPlanner:
    """Fire-and-forget plan runs with a timeout; the newest plan per session, bounded LRU."""

    def __init__(self, max_sessions: int = 1024) -> None:
        self.max_sessions = max_sessions
        self._plans: OrderedDict[uuid.UUID, Plan] = OrderedDict()
        self._tasks: dict[uuid.UUID, asyncio.Task[None]] = {}
        self._pins: OrderedDict[uuid.UUID, tuple[Any, Plan]] = OrderedDict()

    def get(self, session_id: uuid.UUID) -> Plan | None:
        plan = self._plans.get(session_id)
        if plan is not None:
            self._plans.move_to_end(session_id)
        return plan

    def pin(self, session_id: uuid.UUID, block: Any, plan: Plan) -> None:
        """``plan`` orders ``block`` (a hashable block key) to its end; one pin per session."""
        self._pins[session_id] = (block, plan)
        self._pins.move_to_end(session_id)
        while len(self._pins) > self.max_sessions:
            self._pins.popitem(last=False)

    def pinned(self, session_id: uuid.UUID, block: Any) -> Plan | None:
        """The plan pinned to ``block`` in this session, or None (another block, or none)."""
        pin = self._pins.get(session_id)
        return pin[1] if pin is not None and pin[0] == block else None

    def busy(self, session_id: uuid.UUID) -> bool:
        task = self._tasks.get(session_id)
        return task is not None and not task.done()

    def _put(self, session_id: uuid.UUID, plan: Plan) -> None:
        current = self._plans.get(session_id)
        if current is not None and current.seq > plan.seq:
            return
        self._plans[session_id] = plan
        self._plans.move_to_end(session_id)
        while len(self._plans) > self.max_sessions:
            self._plans.popitem(last=False)

    def start(
        self, session_id: uuid.UUID, run: Callable[[], Awaitable[Plan | None]], timeout_s: float
    ) -> None:
        """Run ``run`` in the background; a run still going for this session is superseded."""
        old = self._tasks.pop(session_id, None)
        if old is not None and not old.done():
            old.cancel()
            RANK_PLAN.labels(outcome="superseded").inc()
        RANK_PLAN.labels(outcome="started").inc()
        task = asyncio.create_task(self._run(session_id, run, timeout_s))
        self._tasks[session_id] = task
        task.add_done_callback(lambda t: self._done(session_id, t))

    def _done(self, session_id: uuid.UUID, task: asyncio.Task[None]) -> None:
        if self._tasks.get(session_id) is task:
            del self._tasks[session_id]

    async def _run(
        self, session_id: uuid.UUID, run: Callable[[], Awaitable[Plan | None]], timeout_s: float
    ) -> None:
        try:
            plan = await asyncio.wait_for(run(), timeout=timeout_s)
        except TimeoutError:
            RANK_PLAN.labels(outcome="timeout").inc()
            return
        except Exception as exc:  # background work: never surfaces, never logs content
            RANK_PLAN.labels(outcome="failed").inc()
            logger.info("rank_plan_failed session_id=%s error=%s", session_id, type(exc).__name__)
            return
        if plan is None:
            RANK_PLAN.labels(outcome="failed").inc()
            return
        RANK_PLAN.labels(outcome="ready").inc()
        self._put(session_id, plan)

    def forget(self, session_id: uuid.UUID) -> None:
        self._plans.pop(session_id, None)
        self._pins.pop(session_id, None)
        task = self._tasks.pop(session_id, None)
        if task is not None and not task.done():
            task.cancel()

    async def drain(self) -> None:
        """Wait for the runs in flight (tests, shutdown)."""
        while self._tasks:
            await asyncio.gather(*list(self._tasks.values()), return_exceptions=True)

    async def close(self) -> None:
        tasks = list(self._tasks.values())
        for task in tasks:
            task.cancel()
        for task in tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await task
        self._tasks.clear()
