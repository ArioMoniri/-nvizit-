"""Generator adapter contract, the dry-run implementation and QC (RB-34). Nothing here spends."""

from __future__ import annotations

from pathlib import Path

import pytest
from onvizit_inference.mascot import qc
from onvizit_inference.mascot.generator import (
    DryRunGenerator,
    MascotJob,
    MascotVideoGenerator,
    await_result,
    estimate_credits,
)

KEY = "a" * 64


def job(key: str = KEY, duration_ms: int = 3000) -> MascotJob:
    return MascotJob(
        video_key=key,
        expression="warm",
        state="speaking",
        plate_path=Path("mascot/m1/plate.speaking.warm.mp4"),
        audio_path=Path("clips") / f"{key}.mp3",
        audio_sha256="c" * 64,
        audio_ms=duration_ms,
    )


GENERATORS = [lambda: DryRunGenerator(), lambda: DryRunGenerator(polls_until_done=3)]


@pytest.mark.parametrize("make", GENERATORS)
async def test_contract_submit_then_poll_to_done(make):
    generator: MascotVideoGenerator = make()
    assert isinstance(generator, MascotVideoGenerator)
    assert generator.profile and isinstance(generator.spends, bool)
    job_id = await generator.submit(job())
    result = await await_result(generator, job_id, max_polls=10, sleep_s=0)
    assert result.status == "done" and result.video and result.error_code is None
    assert qc.check(result, job()) == []
    assert (await generator.poll("no-such-job")).status == "failed"


async def test_dry_run_generator_is_deterministic_and_spends_nothing():
    a, b = DryRunGenerator(), DryRunGenerator()
    ra = await await_result(a, await a.submit(job()), max_polls=3, sleep_s=0)
    rb = await await_result(b, await b.submit(job()), max_polls=3, sleep_s=0)
    assert ra.video == rb.video
    assert a.spends is False and a.spent_credits == 0 and a.submitted == 1
    assert a.quote(10.0) == 0


async def test_failure_timeout_and_wrong_output_are_reported():
    failing = DryRunGenerator(fail_keys={KEY})
    result = await await_result(failing, await failing.submit(job()), max_polls=3, sleep_s=0)
    assert result.status == "failed" and result.error_code == "generator_failed" and result.video is None

    slow = DryRunGenerator(polls_until_done=50)
    result = await await_result(slow, await slow.submit(job()), max_polls=3, sleep_s=0)
    assert result.status == "failed" and result.error_code == "timeout"

    short = DryRunGenerator(duration_offset_ms=-900)
    result = await await_result(short, await short.submit(job()), max_polls=3, sleep_s=0)
    assert qc.check(result, job()) == ["wrong_duration"]

    noisy = DryRunGenerator(audio_track=True)
    result = await await_result(noisy, await noisy.submit(job()), max_polls=3, sleep_s=0)
    assert qc.check(result, job()) == ["generator_audio_present"]


async def test_qc_thresholds():
    g = DryRunGenerator()
    result = await await_result(g, await g.submit(job()), max_polls=3, sleep_s=0)
    limits = qc.Thresholds()
    assert qc.check(result, job(), pose_similarity=0.99, background_drift=0.0) == []
    assert qc.check(result, job(), pose_similarity=limits.min_pose_similarity - 0.01) == ["end_pose_mismatch"]
    assert qc.check(result, job(), background_drift=limits.max_background_drift + 0.01) == [
        "background_drift"
    ]
    assert qc.check(result, job(), qc.Thresholds(max_bytes=1)) == ["too_large"]
    failed = await DryRunGenerator().poll("unknown")
    assert qc.check(failed, job()) == ["no_video"]
    assert qc.expected_ms(job(), limits) == 3000 + limits.tail_ms


def test_estimate_credits_rounds_up_and_includes_retakes():
    assert estimate_credits(0, per_second=3.6) == 0
    assert estimate_credits(10, per_second=3.6, retake_factor=1.0) == 36
    assert estimate_credits(10, per_second=3.6, retake_factor=1.1) == 40
    assert estimate_credits(0.1, per_second=3.6, retake_factor=1.0) == 1
    with pytest.raises(ValueError):
        estimate_credits(1, per_second=-1)
    with pytest.raises(ValueError):
        estimate_credits(1, per_second=1, retake_factor=0.5)
