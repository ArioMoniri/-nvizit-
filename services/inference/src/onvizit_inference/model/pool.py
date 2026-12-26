"""The model pool: how many calls one model endpoint gets at once, and who goes first.

One :class:`ModelPool` per endpoint. It holds:

* a limit on calls in flight (1..256) that can be changed while calls wait;
* two priority classes sharing that limit. ``interactive`` calls answer a patient who is waiting;
  ``background`` calls write reports. Background work may hold at most ``limit - reserve`` slots, and
  a free slot goes to an interactive waiter first, so report writing never starves a patient;
* a bound on the wait for a slot per class: a longer wait ends with ``LlmError("queue_timeout")``;
* a :class:`Breaker`: after N consecutive transport, 5xx or timeout failures every call ends at once
  with ``LlmError("breaker_open")`` for a while, then one trial call decides.

Nothing here sees a prompt or an answer: the pool deals in priorities, counts and error codes.
"""

from __future__ import annotations

import asyncio
import contextvars
import time
from collections import deque
from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from onvizit_inference.llm import LlmError
from onvizit_inference.model.base import MAX_PARALLEL_LIMIT

Priority = Literal["interactive", "background"]
PRIORITIES: tuple[Priority, ...] = ("interactive", "background")
# Jobs nobody is waiting on at the booth; every other job is interactive.
BACKGROUND_JOBS = frozenset(
    {"summary", "rank_plan", "note", "story", "judge", "icd", "icd_verify", "context_questions"}
)

MAX_RESERVE = 64
MAX_QUEUE_TIMEOUT_MS = 60_000
MAX_BREAKER_FAILURES = 50
MAX_BREAKER_OPEN_S = 300
BREAKER_STATES = ("closed", "half", "open")  # from best to worst


#: Booth latency: the class the caller asked for this request (``X-Onvizit-Priority: background``: a lane
#: call the api makes ahead of the patient's answer). Every model call of that request is background work.
REQUESTED: contextvars.ContextVar[Priority | None] = contextvars.ContextVar("onvizit_priority", default=None)


def priority_of(job: str) -> Priority:
    if job in BACKGROUND_JOBS or REQUESTED.get() == "background":
        return "background"
    return "interactive"


def _bounded(value: float, low: int, high: int) -> int:
    return max(low, min(int(value), high))


class Breaker:
    """Consecutive-failure circuit breaker. ``failures=0`` switches it off."""

    def __init__(
        self, failures: int = 5, open_s: float = 15.0, *, clock: Callable[[], float] = time.monotonic
    ) -> None:
        self._clock = clock
        self.failures = 0
        self.open_s = 0
        self.configure(failures, open_s)
        self._consecutive = 0
        self._opened_at: float | None = None
        self._trial_out = False

    def configure(self, failures: int, open_s: float) -> None:
        self.failures = _bounded(failures, 0, MAX_BREAKER_FAILURES)
        self.open_s = _bounded(open_s, 1, MAX_BREAKER_OPEN_S)
        if self.failures == 0:
            self._consecutive, self._opened_at, self._trial_out = 0, None, False

    @property
    def state(self) -> str:
        if self._opened_at is None:
            return "closed"
        return "half" if self._clock() - self._opened_at >= self.open_s else "open"

    def blocked(self) -> bool:
        """True while a call would be refused: open, or half-open with the trial call still out."""
        state = self.state
        return state == "open" or (state == "half" and self._trial_out)

    def enter(self) -> bool:
        """Take the right to call. Returns whether this call is the half-open trial.

        Raises ``LlmError("breaker_open")`` when the call is refused.
        """
        if self.blocked():
            raise LlmError("breaker_open")
        if self.state == "half":
            self._trial_out = True
            return True
        return False

    def record(self, ok: bool | None, *, trial: bool = False) -> None:
        """The verdict of a call: True = the endpoint answered, False = transport, 5xx or timeout
        failure, None = no verdict (the call was cancelled)."""
        if trial:
            self._trial_out = False
            if ok is True:
                self._consecutive, self._opened_at = 0, None
            elif ok is False:
                self._opened_at = self._clock()  # open again for a full period
            return
        if self._opened_at is not None or self.failures == 0 or ok is None:
            return  # while open or half-open only the trial call decides
        if ok:
            self._consecutive = 0
            return
        self._consecutive += 1
        if self._consecutive >= self.failures:
            self._opened_at = self._clock()


@dataclass(frozen=True)
class Slot:
    """A held place in the pool; give it back with :meth:`ModelPool.release`."""

    priority: Priority
    trial: bool = False


class ModelPool:
    def __init__(
        self,
        *,
        max_parallel: int = 64,
        reserve: int = 16,
        queue_timeout_ms: dict[str, int] | None = None,
        breaker: Breaker | None = None,
    ) -> None:
        self._limit = self.clamp(max_parallel)
        self._reserve = _bounded(reserve, 0, MAX_RESERVE)
        # 0 = wait without a bound.
        self.queue_timeout_ms: dict[str, int] = dict.fromkeys(PRIORITIES, 0)
        self.set_queue_timeouts(**{f"{k}_ms": v for k, v in (queue_timeout_ms or {}).items()})
        self.breaker = breaker or Breaker(failures=0)
        self._held: dict[str, int] = dict.fromkeys(PRIORITIES, 0)
        self._waiters: dict[str, deque[asyncio.Future[None]]] = {p: deque() for p in PRIORITIES}

    # ---- limits, all changeable while calls wait
    @staticmethod
    def clamp(limit: int) -> int:
        return _bounded(limit, 1, MAX_PARALLEL_LIMIT)

    @property
    def max_parallel(self) -> int:
        return self._limit

    @property
    def reserve(self) -> int:
        return self._reserve

    def set_limit(self, limit: int) -> None:
        self._limit = self.clamp(limit)
        self._wake()

    def set_reserve(self, reserve: int) -> None:
        self._reserve = _bounded(reserve, 0, MAX_RESERVE)
        self._wake()

    def set_queue_timeouts(
        self, *, interactive_ms: int | None = None, background_ms: int | None = None
    ) -> None:
        for priority, value in (("interactive", interactive_ms), ("background", background_ms)):
            if value is not None:
                self.queue_timeout_ms[priority] = _bounded(value, 0, MAX_QUEUE_TIMEOUT_MS)

    # ---- what is going on now
    @property
    def in_flight(self) -> int:
        return self._held["interactive"] + self._held["background"]

    @property
    def queued(self) -> dict[str, int]:
        return {p: len(self._waiters[p]) for p in PRIORITIES}

    @property
    def idle(self) -> bool:
        return self.in_flight == 0 and not any(self._waiters.values())

    def snapshot(self) -> dict[str, object]:
        return {
            "in_flight": self.in_flight,
            "queue": self.queued,
            "breaker": self.breaker.state,
            "max_parallel": self._limit,
        }

    # ---- slots
    def _room(self, priority: str) -> bool:
        if self.in_flight >= self._limit:
            return False
        if priority == "interactive":
            return True
        # The reserve is kept below the limit, so background work always has at least one slot.
        return self._held["background"] < self._limit - min(self._reserve, self._limit - 1)

    def _wake(self) -> None:
        for priority in PRIORITIES:  # interactive waiters first
            waiters = self._waiters[priority]
            while waiters:
                if waiters[0].done():
                    # Its caller gave up (cancelled or timed out) in this same loop step and has not
                    # run yet to leave the queue: it gets no slot.
                    waiters.popleft()
                elif self._room(priority):
                    self._held[priority] += 1
                    waiters.popleft().set_result(None)
                else:
                    break

    async def acquire(self, priority: Priority) -> Slot:
        """Wait for a slot. ``LlmError("breaker_open")`` or ``LlmError("queue_timeout")`` otherwise."""
        if self.breaker.blocked():
            raise LlmError("breaker_open")
        waiters = self._waiters[priority]
        if self._room(priority) and not waiters:
            self._held[priority] += 1
        else:
            waiter: asyncio.Future[None] = asyncio.get_running_loop().create_future()
            waiters.append(waiter)
            limit_ms = self.queue_timeout_ms[priority]
            try:
                async with asyncio.timeout(limit_ms / 1000.0 if limit_ms > 0 else None):
                    await waiter
            except (TimeoutError, asyncio.CancelledError) as exc:
                if waiter.done() and not waiter.cancelled():
                    self._give_back(priority)  # the slot was granted just as the caller gave up
                else:
                    waiter.cancel()
                    if waiter in waiters:  # a release in the same loop step may have dropped it
                        waiters.remove(waiter)
                if isinstance(exc, TimeoutError):
                    raise LlmError("queue_timeout") from None
                raise
        try:
            # The breaker may have opened while this call waited; a half-open breaker lets one through.
            return Slot(priority, trial=self.breaker.enter())
        except LlmError:
            self._give_back(priority)
            raise

    def _give_back(self, priority: str) -> None:
        self._held[priority] -= 1
        self._wake()

    def release(self, slot: Slot, *, ok: bool | None) -> None:
        """Give the slot back with the call's verdict for the breaker (see :meth:`Breaker.record`)."""
        self.breaker.record(ok, trial=slot.trial)
        self._give_back(slot.priority)
