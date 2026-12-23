"""``onvizitctl latency-sim``: the step log, its split by cause and the report."""

from __future__ import annotations

from typing import Any

from onvizit_ctl import acceptance, latency

QUESTION = {"item_id": "fever", "kind": "yes_no", "text_tr": "Ateşiniz var mı?", "clip_url": None}


def test_server_timing_is_read_and_split_by_cause() -> None:
    timing = acceptance.parse_server_timing(
        'total;dur=6300.0, db;dur=40.5;desc="n=12", lane-extraction;dur=6000, prefetch-story;dur=100, '
        "x;dur=bad"
    )
    assert timing == {"total": 6300.0, "db": 40.5, "lane-extraction": 6000.0, "prefetch-story": 100.0}
    causes = latency.causes_of(6.4, timing)
    assert causes["extraction"] == 6.0 and causes["judge"] == 0.1 and causes["db"] == 0.0405
    assert causes["other"] == round(6.4 - 6.0 - 0.1 - 0.0405, 4) and set(causes) == set(latency.CAUSES)


class FakeBooth(acceptance.Booth):
    def __init__(self) -> None:
        super().__init__("https://booth.invalid")
        self.calls: list[tuple[str, str]] = []

    def call(self, method: str, path: str, body: Any = None) -> tuple[int, Any]:
        self.calls.append((method, path))
        self.record(0.5 if path.endswith("/tts") else 0.0, "tts;dur=450" if path.endswith("/tts") else None)
        return 200, {"clip_url": "/x"}


def test_a_step_logs_both_waits_and_reads_the_end_check_longer() -> None:
    booth = FakeBooth()
    steps: list[latency.Step] = []
    slept: list[float] = []
    rec = latency.Recorder(booth, "dahiliye", 1, 2.0, steps, sleep=slept.append)
    rec("start", {"session_id": "S", "state": {"screen": "consent"}})
    booth.record(1.25, "total;dur=1200, lane-planner;dur=1000, db;dur=50")
    rec("narrative_done", {"screen": "question", "question": QUESTION})
    booth.record(0.2, "total;dur=150")
    rec("question", {"screen": "confirm", "question": None})
    first, second = steps
    assert (first.answered, first.next_s, first.causes["planner"], first.causes["db"]) == (
        "narrative_done",
        1.25,
        1.0,
        0.05,
    )
    assert first.audio_s is not None and first.audio_s >= first.next_s, (
        "the line spoken live after the answer"
    )
    assert first.causes["tts"] == 0.45
    assert ("POST", "/sessions/S/tts") in booth.calls
    assert second.audio_s is None, "a screen without a question has no audio"
    assert slept == [2.0, 2.0, 8.0], "the end check is read four times as long"


def test_the_story_wait_belongs_to_the_step_that_ended_the_questions() -> None:
    booth = FakeBooth()
    steps: list[latency.Step] = []
    rec = latency.Recorder(booth, "dahiliye", 1, 0.0, steps, sleep=lambda _s: None)
    rec("start", {"session_id": "S"})
    booth.record(0.3, "total;dur=300")
    rec("confirm", {"screen": "story"})
    booth.record(2.0, "total;dur=2000, lane-story;dur=1900")
    rec("story", {"sentences": []})
    assert len(steps) == 1 and steps[0].next_s == 2.3 and steps[0].causes["judge"] == 1.9


def test_lanes_asked_side_by_side_are_scaled_to_the_step() -> None:
    causes = latency.causes_of(12.5, {"lane-note": 12000, "lane-story": 12000, "db": 500})
    assert causes["judge"] == 12.0 and causes["db"] == 0.5 and causes["other"] == 0.0
