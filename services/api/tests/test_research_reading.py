"""RB-63 and RB-64 on the pod: a research read-aloud stopped mid-way keeps the takes so far with a
completion flag and the story word it stopped at, and each take keeps its word times (STT word times when
the booth sent them, else a proportional alignment), linked by the research id alone. A withdrawal still
deletes everything (owner decision 96). Identities are generated at run time."""

from __future__ import annotations

import json
from typing import Any

import pytest
from onvizit_devtools.identities import IdentityGenerator

from onvizit_api import research_timing
from tests.pod import case
from tests.test_research_story import chunk, join, research_on, to_research, wav

pytestmark = pytest.mark.integration


def _gen(seed: int) -> IdentityGenerator:
    return IdentityGenerator(seed=seed)


def _json(value: Any) -> Any:
    return json.loads(value) if isinstance(value, str) else value


async def test_a_reading_stopped_mid_way_keeps_its_takes_flag_and_stop_word(pod_factory):
    one = case(_gen(6401), "dahiliye", age=44, sex="F")
    pod = pod_factory(one)
    await research_on(pod)
    sid, story = await to_research(pod, one.person.tc)
    sentences = story["sentences"]
    assert len(sentences) >= 2
    # The read-back names each sentence's words: the booth highlights them by word_index.
    assert all(s["words"] == research_timing.words(s["text"]) for s in sentences)
    code = await join(pod, sid)
    first = sentences[0]
    heard = [
        {"w": w, "start_ms": 100 + 200 * i, "end_ms": 250 + 200 * i} for i, w in enumerate(first["words"])
    ]
    r = await pod.client.post(
        f"/api/v1/sessions/{sid}/research/story-chunks",
        data={
            "story_sha256": story["story_sha256"],
            "n": str(first["n"]),
            "withdrawal_code": code,
            "stt_words": json.dumps(heard),
        },
        files={"audio": ("001.wav", wav(seconds=2.0), "audio/wav")},
    )
    assert r.status_code == 202, r.text
    # The second sentence: the patient stopped after its first word, no STT words.
    second = sentences[1]
    r = await pod.client.post(
        f"/api/v1/sessions/{sid}/research/story-chunks",
        data={
            "story_sha256": story["story_sha256"],
            "n": str(second["n"]),
            "withdrawal_code": code,
            "words_read": "1",
        },
        files={"audio": ("002.wav", wav(seconds=0.5), "audio/wav")},
    )
    assert r.status_code == 202, r.text

    (rec,) = await pod.fetch("SELECT research_id FROM research_records")
    timings = await pod.fetch("SELECT * FROM research_word_timing ORDER BY n")
    assert [t["n"] for t in timings] == [first["n"], second["n"]]
    assert all(t["research_id"] == rec["research_id"] for t in timings)
    one_take, two_take = timings
    assert one_take["source"] == "stt" and one_take["words_read"] == len(first["words"])
    assert _json(one_take["words"])[0] == {"word_index": 0, "start_ms": 100, "end_ms": 250}
    assert two_take["source"] == "proportional" and two_take["words_read"] == 1
    assert 480 <= two_take["duration_ms"] <= 500
    assert _json(two_take["words"])[-1]["end_ms"] == two_take["duration_ms"]

    (reading,) = await pod.fetch("SELECT * FROM research_reading")
    total = sum(len(s["words"]) for s in sentences)
    assert reading["research_id"] == rec["research_id"] and reading["department"] == "dahiliye"
    assert reading["sentences_total"] == len(sentences) and reading["words_total"] == total
    assert reading["sentences_read"] == 2 and reading["words_read"] == len(first["words"]) + 1
    assert reading["completion"] == "incomplete"
    assert reading["stopped_at_word"] == len(first["words"]) + 1
    assert reading["duration_ms"] == one_take["duration_ms"] + two_take["duration_ms"]
    # Nothing in the two tables names the visit or the person.
    dumped = json.dumps([dict(r) for r in [*timings, reading]], default=str)
    for secret in (sid, one.person.tc, one.appointments[0].appointment_id, code, first["text"]):
        assert secret not in dumped

    # A withdrawal deletes everything, the times and the reading with the record.
    pod.client.cookies.clear()
    r = await pod.client.post("/api/v1/research/withdraw", json={"withdrawal_code": code})
    assert r.status_code == 200
    assert await pod.fetch("SELECT 1 FROM research_word_timing") == []
    assert await pod.fetch("SELECT 1 FROM research_reading") == []


async def test_a_reading_to_the_end_is_complete(pod_factory):
    one = case(_gen(6402), "dahiliye", age=58, sex="M")
    pod = pod_factory(one)
    await research_on(pod)
    sid, story = await to_research(pod, one.person.tc)
    code = await join(pod, sid)
    for s in story["sentences"]:
        r = await chunk(pod, sid, code, story["story_sha256"], s["n"])
        assert r.status_code == 202, r.text
    (reading,) = await pod.fetch("SELECT * FROM research_reading")
    assert reading["completion"] == "complete" and reading["stopped_at_word"] is None
    assert reading["sentences_read"] == reading["sentences_total"] == len(story["sentences"])


async def test_live_word_times_for_the_highlight_store_nothing(pod_factory):
    one = case(_gen(6403), "dahiliye", age=36, sex="F")
    pod = pod_factory(one)
    await research_on(pod)
    sid, story = await to_research(pod, one.person.tc)
    s = story["sentences"][0]
    body = {"story_sha256": story["story_sha256"], "n": s["n"], "duration_ms": 1200}
    r = await pod.client.post(f"/api/v1/sessions/{sid}/research/story-align", json=body)
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["n"] == s["n"] and out["source"] == "proportional" and out["words_read"] == len(s["words"])
    assert set(out["words"][0]) == {"word_index", "start_ms", "end_ms"}
    heard = [{"w": s["words"][0], "start_ms": 40, "end_ms": 300}]
    r = await pod.client.post(
        f"/api/v1/sessions/{sid}/research/story-align", json={**body, "stt_words": heard}
    )
    assert r.json()["source"] == "stt" and r.json()["words"] == [
        {"word_index": 0, "start_ms": 40, "end_ms": 300}
    ]
    r = await pod.client.post(
        f"/api/v1/sessions/{sid}/research/story-align", json={**body, "story_sha256": "0" * 64}
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "story_changed"
    r = await pod.client.post(f"/api/v1/sessions/{sid}/research/story-align", json={**body, "n": 99})
    assert r.status_code == 422
    assert await pod.fetch("SELECT 1 FROM research_word_timing") == []
    # Bad STT words on a take are refused before anything is kept.
    code = await join(pod, sid)
    r = await pod.client.post(
        f"/api/v1/sessions/{sid}/research/story-chunks",
        data={
            "story_sha256": story["story_sha256"],
            "n": str(s["n"]),
            "withdrawal_code": code,
            "stt_words": "{",
        },
        files={"audio": ("001.wav", wav(), "audio/wav")},
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_words"


async def test_live_word_times_need_the_research_line_ticked(pod_factory):
    one = case(_gen(6404), "dahiliye", age=41, sex="M")
    pod = pod_factory(one)
    await research_on(pod)
    sid, state = await pod.interview(one.person.tc)
    assert state["screen"] == "story"
    story = (await pod.story(sid)).json()
    body = {"story_sha256": story["story_sha256"], "n": 1, "duration_ms": 1000}
    r = await pod.client.post(f"/api/v1/sessions/{sid}/research/story-align", json=body)
    assert r.status_code == 403 and r.json()["error"]["code"] == "consent_required"
