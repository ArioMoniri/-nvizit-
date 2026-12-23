"""The retention rounds' last runs (onvizit_obs.jobruns), as `onvizitctl health` reads them."""

from __future__ import annotations

import json
from pathlib import Path

from onvizit_obs.jobruns import JobRuns


def test_a_round_records_its_end_and_a_failure_keeps_the_last_good_run(tmp_path: Path) -> None:
    jobs = JobRuns(tmp_path / "jobs")
    jobs.record("traces", interval_s=3600, counts={"sealed": 1, "deleted": 2})
    first = jobs.read("traces")
    assert first is not None
    assert (first["scheduled"], first["interval_s"], first["last_outcome"]) == (True, 3600, "ok")
    assert first["last_ok_at"] == first["last_run_at"] and first["last_counts"] == {"sealed": 1, "deleted": 2}
    jobs.record("traces", interval_s=3600, error=OSError("/secret/path is full"))
    after = jobs.read("traces")
    assert after is not None
    assert (after["last_outcome"], after["last_error"]) == ("failed", "OSError")
    assert after["last_ok_at"] == first["last_ok_at"]
    text = (tmp_path / "jobs" / "traces.json").read_text()
    assert "/secret/path" not in text  # the error's class name only, never its message
    assert (tmp_path / "jobs" / "traces.json").stat().st_mode & 0o007 == 0
    jobs.record("traces", interval_s=3600)
    assert "last_error" not in (jobs.read("traces") or {})


def test_a_job_that_does_not_run_here_says_so(tmp_path: Path) -> None:
    jobs = JobRuns(tmp_path)
    jobs.not_scheduled("research", "previsit_off")
    doc = json.loads((tmp_path / "research.json").read_text())
    assert (doc["scheduled"], doc["reason"]) == (False, "previsit_off")


def test_without_a_folder_nothing_is_written_and_bad_names_are_refused(tmp_path: Path) -> None:
    off = JobRuns("")
    assert not off.enabled
    off.record("traces", interval_s=60)
    assert off.read("traces") is None
    jobs = JobRuns(tmp_path)
    jobs.record("../escape", interval_s=60)
    assert list(tmp_path.iterdir()) == [] and not (tmp_path.parent / "escape.json").exists()
    # A folder that cannot be written never stops the job.
    blocked = tmp_path / "file"
    blocked.write_text("x")
    JobRuns(blocked / "jobs").record("traces", interval_s=60)
