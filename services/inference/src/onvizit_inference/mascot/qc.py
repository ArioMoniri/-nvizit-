"""Automatic checks on a rendered line before it may enter the index.

A clip that fails is listed for a human and never added. The pose and background measurements are
optional inputs: they need decoded frames, which the post-processing step supplies when it runs.
"""

from __future__ import annotations

from dataclasses import dataclass

from onvizit_inference.mascot.generator import MascotJob, MascotResult


@dataclass(frozen=True)
class Thresholds:
    tail_ms: int = 300  # she holds the rest pose this long after the last word
    duration_tolerance_ms: int = 80
    min_pose_similarity: float = 0.95  # first and last frame against the rest pose (SSIM)
    max_background_drift: float = 0.02  # mean change of the plain background across the clip
    max_bytes: int = 1_500_000


def expected_ms(job: MascotJob, limits: Thresholds) -> int:
    return job.audio_ms + limits.tail_ms


def check(
    result: MascotResult,
    job: MascotJob,
    limits: Thresholds | None = None,
    *,
    pose_similarity: float | None = None,
    background_drift: float | None = None,
) -> list[str]:
    """Reasons to reject; empty means the clip passed."""
    limits = limits or Thresholds()
    if result.status != "done" or not result.video or result.duration_ms is None:
        return ["no_video"]
    reasons = []
    if abs(result.duration_ms - expected_ms(job, limits)) > limits.duration_tolerance_ms:
        reasons.append("wrong_duration")
    if result.audio_track:
        # No mascot file carries generated sound; a file that still has a track was not stripped.
        reasons.append("generator_audio_present")
    if pose_similarity is not None and pose_similarity < limits.min_pose_similarity:
        reasons.append("end_pose_mismatch")
    if background_drift is not None and background_drift > limits.max_background_drift:
        reasons.append("background_drift")
    if len(result.video) > limits.max_bytes:
        reasons.append("too_large")
    return reasons
