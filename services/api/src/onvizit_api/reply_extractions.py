"""Reply extractions that run after the answer is stored (sim review r31 F1).

At the hospital's ~6 s a model call, an answer that waited for the extraction of its own words took 6 s or
more every time. The booth now waits only where the model's reading can change the next question:

* ``skip``: the reader used every word of the reply (a button press, "hayır", "evet", "bilmiyorum", a
  number, an option's own words): no model call at all;
* ``now``: the reply names a red flag of the department: read before the next question, as before (safety
  first);
* ``later``: any other free text: the rules' facts are stored with the answer, the model's reading runs here
  and its facts are added to the session as pending told facts when it answers (checked at the end, P2).

A job has two parts: the model call (``model``: no database, no session state) and its application, which
takes the session's log lock in a transaction of its own and appends the facts to a fresh log. A request
that ends the questions applies a job still pending itself, in its own transaction (``take``), before the
end check can begin: the facts are never lost to a late answer. Exactly one of the two applies a job: the
flag is read and set under the session's log lock.

Nothing here holds patient words beyond the job's lifetime, and nothing is logged but closed codes.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from onvizit_api.metrics import NARRATIVE_EXTRACTION, REPLY_EXTRACTION

logger = logging.getLogger("onvizit.api.reply_extractions")

MODES = ("skip", "now", "later")


@dataclass
class ReplyJob:
    """One reply's model reading, waiting to be applied."""

    session_id: uuid.UUID
    #: The ``answer_recorded`` event the reply belongs to: no facts if it was rolled back.
    seq: int
    answered: str
    text: str
    ref: str
    mode: str
    specs: list[dict[str, Any]]
    model: asyncio.Task[Any]
    applied: bool = False
    applier: asyncio.Task[None] | None = field(default=None, repr=False)


class ReplyExtractions:
    """The pending jobs per session; bounded, never awaited by the request that started them."""

    #: Counts what was dropped or failed.
    metric = REPLY_EXTRACTION

    def __init__(self, max_jobs: int = 256) -> None:
        self.max_jobs = max_jobs
        self._jobs: dict[uuid.UUID, list[ReplyJob]] = {}

    def pending(self, session_id: uuid.UUID) -> list[ReplyJob]:
        return [j for j in self._jobs.get(session_id, []) if not j.applied]

    def count(self) -> int:
        return sum(len(v) for v in self._jobs.values())

    def start(self, job: ReplyJob, apply: Callable[[ReplyJob], Awaitable[None]]) -> bool:
        """Keep ``job`` and apply it once its model call answers. False (nothing kept, the model call
        cancelled) when too many are pending: the rules' facts stand alone, as when the model is down."""
        if self.count() >= self.max_jobs:
            job.model.cancel()
            self.metric.labels(mode="dropped").inc()
            return False
        self._jobs.setdefault(job.session_id, []).append(job)
        job.applier = asyncio.create_task(self._apply(job, apply))
        return True

    async def _apply(self, job: ReplyJob, apply: Callable[[ReplyJob], Awaitable[None]]) -> None:
        try:
            with contextlib.suppress(Exception):
                await asyncio.shield(job.model)
            if not job.applied:
                await apply(job)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # background work: never surfaces, never logs content
            self.metric.labels(mode="failed").inc()
            logger.warning(
                "reply_extraction_failed session_id=%s error=%s", job.session_id, type(exc).__name__
            )
        finally:
            self._forget(job)

    def _forget(self, job: ReplyJob) -> None:
        jobs = self._jobs.get(job.session_id)
        if jobs is not None and job in jobs:
            jobs.remove(job)
            if not jobs:
                del self._jobs[job.session_id]

    async def drain(self) -> None:
        """Wait for every job to be applied (tests, shutdown)."""
        while self._jobs:
            tasks = [j.applier for jobs in self._jobs.values() for j in jobs if j.applier is not None]
            if not tasks:
                return
            await asyncio.gather(*tasks, return_exceptions=True)

    async def close(self) -> None:
        jobs = [j for v in self._jobs.values() for j in v]
        for job in jobs:
            job.model.cancel()
            if job.applier is not None:
                job.applier.cancel()
        for job in jobs:
            for task in (job.model, job.applier):
                if task is not None:
                    with contextlib.suppress(asyncio.CancelledError, Exception):
                        await task
        self._jobs.clear()


class StreamedTurns(ReplyExtractions):
    """Story turns stored with the rules' reading and read by the model while the booth goes on: with
    ``model.story_reading`` = ``background`` those whose words name no red flag, and in the default ``wait``
    a turn whose reading did not come by the extraction deadline (owner decision 159). A job here is a
    :class:`ReplyJob` with no answered item (``answered`` is empty, ``mode`` is the turn's source, ``seq`` the
    turn's rules reading); it is applied as the R6-M1 late read of that turn, by whichever comes first: the
    model's answer, or the request that ends the questions."""

    metric = NARRATIVE_EXTRACTION
