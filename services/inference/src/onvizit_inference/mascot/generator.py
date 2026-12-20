"""The generator adapter: the one contract a video generator plugs in through.

A generator gets a silent speaking plate and one approved audio clip and returns a video of the mascot
saying that clip: same framing, same face, same plain background, same length as the audio. It never
gets text. Whatever sound it returns is thrown away (the only sound in the booth is the voice line).

``DryRunGenerator`` is the only implementation in this repository. It makes no network call and spends
nothing. A paid generator is used off-pod and is not part of the pod bundle; the on-prem generator the
owner supplies later implements the same protocol and is chosen in settings.
"""

from __future__ import annotations

import asyncio
import math
from collections.abc import Collection
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal, Protocol, runtime_checkable

from onvizit_inference.hashing import sha256_text
from onvizit_inference.mascot.manifest import STUB_PROFILE

Status = Literal["queued", "running", "done", "failed"]


@dataclass(frozen=True)
class MascotJob:
    video_key: str
    expression: str  # selects the plate
    state: str
    plate_path: Path  # silent video that starts and ends on the rest pose
    audio_path: Path  # the approved clip
    audio_sha256: str
    audio_ms: int  # length of the approved clip
    width: int = 720
    height: int = 960
    fps: int = 24


@dataclass(frozen=True)
class MascotResult:
    status: Status
    video: bytes | None = None
    duration_ms: int | None = None
    audio_track: bool = False  # the returned file still carries sound of the generator's own
    error_code: str | None = None
    #: The provider's own download, untouched (owner decision 110: kept as the master); None when the
    #: generator hands back only the finished file, which is then its own master.
    original: bytes | None = None


@runtime_checkable
class MascotVideoGenerator(Protocol):
    profile: str  # neutral label recorded in the index; never a vendor or model name
    spends: bool  # True when a submit costs credits
    needs_inputs: bool  # True when the plate and audio files must exist

    def quote(self, seconds: float) -> float:
        """Credits a job of this length will cost. No call is made."""
        ...

    async def submit(self, job: MascotJob) -> str:
        """Start a job; returns its id."""
        ...

    async def poll(self, job_id: str) -> MascotResult:
        """Status, and the raw video when done. An unknown id is ``failed``."""
        ...


async def await_result(
    generator: MascotVideoGenerator, job_id: str, *, max_polls: int = 120, sleep_s: float = 2.0
) -> MascotResult:
    for _ in range(max_polls):
        result = await generator.poll(job_id)
        if result.status in ("done", "failed"):
            return result
        await asyncio.sleep(sleep_s)
    return MascotResult("failed", error_code="timeout")


def estimate_credits(seconds: float, *, per_second: float, retake_factor: float = 1.0) -> int:
    """Whole credits for ``seconds`` of line video at a planning rate, retakes included, rounded up."""
    if per_second < 0 or seconds < 0:
        raise ValueError("seconds and per_second must not be negative")
    if retake_factor < 1:
        raise ValueError("retake_factor must be at least 1")
    return math.ceil(round(seconds * per_second * retake_factor, 6))


@dataclass
class DryRunGenerator:
    """Deterministic stand-in: returns a small marker file after ``polls_until_done`` polls. It can be
    told to fail some keys, to return a wrong length, or to leave a sound track in, so the build's
    handling of each case can be exercised without a generator."""

    polls_until_done: int = 1
    fail_keys: Collection[str] = ()
    duration_offset_ms: int = 0
    audio_track: bool = False
    tail_ms: int = 300
    profile: str = STUB_PROFILE
    spends: bool = False
    needs_inputs: bool = False
    spent_credits: int = 0
    submitted: int = 0
    _jobs: dict[str, tuple[MascotJob, int]] = field(default_factory=dict, repr=False)

    def quote(self, seconds: float) -> float:
        return 0

    async def submit(self, job: MascotJob) -> str:
        self.submitted += 1
        job_id = f"dry-{self.submitted}"
        self._jobs[job_id] = (job, 0)
        return job_id

    async def poll(self, job_id: str) -> MascotResult:
        if job_id not in self._jobs:
            return MascotResult("failed", error_code="unknown_job")
        job, polls = self._jobs[job_id]
        self._jobs[job_id] = (job, polls + 1)
        if polls + 1 < self.polls_until_done:
            return MascotResult("running")
        if job.video_key in self.fail_keys:
            return MascotResult("failed", error_code="generator_failed")
        marker = f"onvizit-mascot-dry-run:{job.video_key}:{job.audio_sha256}"
        return MascotResult(
            "done",
            video=(marker + ":" + sha256_text(marker)).encode(),
            duration_ms=job.audio_ms + self.tail_ms + self.duration_offset_ms,
            audio_track=self.audio_track,
        )
