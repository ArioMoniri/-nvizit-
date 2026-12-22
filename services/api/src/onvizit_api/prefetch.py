"""Answer-conditioned prefetch of model lane calls (``ONVIZIT_PREFETCH=on``, the default).

At the hospital's ~6 s a model call, the steps that wait on the model are few but long: the planner when
the story ends, and the doctor's note and the patient's story when the questions end (a draft and a judge
each). Most of them follow from a closed answer the booth can foresee: "that's all" at the end of the
story, "no" or "yes" to the last question, "confirm all" at the end check. While the patient reads the
current screen, the booth plays the likely answers through the engine on a copy of the log (nothing is
written) and starts the lane calls those futures would make, in the background, at the model server's
background priority (``X-Onvizit-Priority: background``: a patient's own call is never queued behind one).

When the patient answers, the request makes its lane calls as always; a call whose input is byte for byte
the input of a prefetched one (path and body, :func:`key_of`) takes that run's answer instead of asking
again, waiting only for what is left of it. Everything else the request does is unchanged: the red-flag
rules, the engine, triage and every check run on the actual answer, and a prefetched answer is only ever
the answer to exactly the call the request makes. A future in which a red flag or the triage changes is
never prefetched. At the end of the request every prefetched call it did not take is cancelled.

Nothing here is stored or logged: the runs live in memory for one step, bounded in number.
"""

from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import logging
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from onvizit_api import step_timing
from onvizit_api.metrics import PREFETCH

logger = logging.getLogger("onvizit.api.prefetch")

#: A prefetched call the patient's next step did not take within this long is dropped.
MAX_AGE_S = 600.0


def key_of(path: str, body: dict[str, Any]) -> str:
    """The identity of one lane call: its path and its whole body (the run id is added after)."""
    raw = json.dumps({"path": path, "body": body}, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(raw.encode()).hexdigest()


@dataclass
class Entry:
    key: str
    lane: str
    seq: int
    task: asyncio.Task[Any]
    started: float = field(default_factory=time.monotonic)
    taken: bool = False


class LanePrefetch:
    """The prefetched lane calls per session; never awaited by the request that started them."""

    def __init__(self, max_inflight: int = 4) -> None:
        #: Calls in flight at once, all sessions together (each is a model slot's worth of work).
        self.max_inflight = max_inflight
        self._entries: dict[uuid.UUID, dict[str, Entry]] = {}
        #: Calls made for the screen before the patient's last step and not taken by it: kept while the new
        #: screen's futures are played (one of them may make exactly that call again), then cancelled.
        self._stale: dict[uuid.UUID, dict[str, Entry]] = {}
        #: Per session, the event seq the patient's last step reached: older futures are not started.
        self._floor: dict[uuid.UUID, int] = {}
        self._spawners: set[asyncio.Task[Any]] = set()
        #: Sessions whose calls are kept from :meth:`prune` (their note and story are being written and
        #: will take what was made ahead).
        self._pinned: set[uuid.UUID] = set()

    def in_flight(self) -> int:
        held = (*self._entries.values(), *self._stale.values())
        return sum(1 for v in held for e in v.values() if not e.task.done())

    def pending(self, session_id: uuid.UUID) -> list[Entry]:
        return list(self._entries.get(session_id, {}).values())

    def spawn(self, coro: Awaitable[Any]) -> None:
        """Run ``coro`` (the play-through of the likely answers) outside the request and its timing."""
        task: asyncio.Task[Any] = asyncio.get_running_loop().create_task(
            _quiet(coro),
            context=step_timing.detached(),
        )
        self._spawners.add(task)
        task.add_done_callback(self._spawners.discard)

    def start(
        self, session_id: uuid.UUID, seq: int, key: str, lane: str, run: Callable[[], Awaitable[Any]]
    ) -> bool:
        """Start ``run`` (one lane call) for a future of the session at event ``seq``. False when it is
        not started: a newer step was taken already, the same call runs already, or too many run."""
        if seq < self._floor.get(session_id, -1):
            return False
        entries = self._entries.setdefault(session_id, {})
        if key in entries:
            return False
        kept = self._stale.get(session_id, {}).pop(key, None)
        if kept is not None and not kept.task.cancelled():
            entries[key] = kept  # the same call for the new screen's future: it goes on
            return True
        self._expire()
        if self.in_flight() >= self.max_inflight:
            PREFETCH.labels(lane=lane, outcome="dropped").inc()
            if not entries:
                del self._entries[session_id]
            return False
        task = asyncio.get_running_loop().create_task(_run(run), context=step_timing.detached())
        entries[key] = Entry(key, lane, seq, task)
        PREFETCH.labels(lane=lane, outcome="started").inc()
        return True

    def take(self, session_id: uuid.UUID, key: str) -> Entry | None:
        """The prefetched run of exactly this call, if there is one; it is then the request's."""
        entry = self._entries.get(session_id, {}).get(key)
        if entry is None or entry.taken or entry.task.cancelled():
            return None
        entry.taken = True
        return entry

    def settle(self, session_id: uuid.UUID, seq: int) -> None:
        """The patient's step at event ``seq`` is done: no future older than ``seq`` is started any more,
        and every prefetched call the step did not take waits for :meth:`prune` (a call the new screen's
        futures make again goes on; the others were for a different answer and are cancelled)."""
        self._floor[session_id] = max(seq, self._floor.get(session_id, -1))
        if len(self._floor) > 4096:
            self._floor = {k: v for k, v in self._floor.items() if k in self._entries or k in self._stale}
        stale = self._stale.setdefault(session_id, {})
        for key, entry in (self._entries.pop(session_id, None) or {}).items():
            if not entry.taken:
                stale[key] = entry
        if not stale:
            del self._stale[session_id]

    def prune(self, session_id: uuid.UUID, seq: int) -> None:
        """The futures of the screen at event ``seq`` are played: the calls made for another answer and not
        made again are cancelled. Not when a newer step has been taken since (its own pass prunes)."""
        if self._floor.get(session_id, -1) > seq or session_id in self._pinned:
            return
        for entry in (self._stale.pop(session_id, None) or {}).values():
            if entry.task.done():
                PREFETCH.labels(lane=entry.lane, outcome="unused").inc()
            else:
                entry.task.cancel()
                PREFETCH.labels(lane=entry.lane, outcome="cancelled").inc()

    def pin(self, session_id: uuid.UUID) -> None:
        self._pinned.add(session_id)

    def unpin(self, session_id: uuid.UUID) -> None:
        """Calls of the session not taken by now are pruned as usual."""
        self._pinned.discard(session_id)
        self.prune(session_id, self._floor.get(session_id, -1))

    def _expire(self) -> None:
        now = time.monotonic()
        for session_id in [s for s, v in self._entries.items() if v]:
            old = [k for k, e in self._entries[session_id].items() if now - e.started > MAX_AGE_S]
            for k in old:
                entry = self._entries[session_id].pop(k)
                entry.task.cancel()
                PREFETCH.labels(lane=entry.lane, outcome="expired").inc()
            if not self._entries[session_id]:
                del self._entries[session_id]

    async def drain(self) -> None:
        """Wait for the play-throughs and the calls in flight (tests, shutdown)."""
        while self._spawners:
            await asyncio.gather(*list(self._spawners), return_exceptions=True)
        tasks = [e.task for v in (*self._entries.values(), *self._stale.values()) for e in v.values()]
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)

    async def close(self) -> None:
        held = (*self._entries.values(), *self._stale.values())
        tasks = list(self._spawners) + [e.task for v in held for e in v.values()]
        for task in tasks:
            task.cancel()
        for task in tasks:
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task
        self._entries.clear()
        self._stale.clear()
        self._spawners.clear()


async def _run(run: Callable[[], Awaitable[Any]]) -> Any:
    return await run()


async def _quiet(coro: Awaitable[Any]) -> None:
    try:
        await coro
    except asyncio.CancelledError:
        raise
    except Exception as exc:  # background work: never surfaces, never logs content
        PREFETCH.labels(lane="none", outcome="failed").inc()
        logger.info("prefetch_failed error=%s", type(exc).__name__)
