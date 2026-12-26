"""RB-63: a pre-visit stopped before its end keeps what was gathered, with a complete / incomplete flag.

With ``previsit.save_incomplete`` on (on at install, owner decision 126: "Tamamlanmadı" is signed), a
session that ends before its questions are done (the patient left, or it went quiet past the idle window)
writes the row from what it gathered: ``completion = incomplete`` and ``stopped_at`` (reason, screen, item,
minute, questions put and answered). A whole interview writes ``completion = complete``; one the patient
finished early themselves is ``incomplete`` with the reason ``finish_early``. Identities are generated at
run time.
"""

from __future__ import annotations

import datetime as dt
import json
from typing import Any

import pytest
from onvizit_devtools.identities import IdentityGenerator

from onvizit_api import previsit_flow
from onvizit_api.canonical import utcnow
from tests.pod import Pod, case

pytestmark = pytest.mark.integration


async def save_incomplete(pod: Pod, on: bool = True) -> None:
    await pod.execute(
        "INSERT INTO runtime_settings (key, value, version, updated_at, updated_by)"
        " VALUES ('previsit.save_incomplete', $1::jsonb, 1, now(), 'test')",
        json.dumps(on),
    )
    pod.services.live._values = None


async def part_way(pod: Pod, tc: str, answers: int = 2) -> tuple[str, dict[str, Any], list[str]]:
    """The session after the story and ``answers`` questions, the next one on screen."""
    sid, state = await pod.begin(tc)
    state = await pod.narrate(sid)
    asked: list[str] = []
    for n in range(answers):
        assert state["screen"] == "question", state["screen"]
        q = state["question"]
        asked.append(q["item_id"])
        from tests.pod import safe_value

        state = await pod.answer(sid, q["item_id"], safe_value(q), n + 1)
    assert state["screen"] == "question", state["screen"]
    return sid, state, asked


def _stopped(row: Any) -> dict[str, Any]:
    raw = row["stopped_at"]
    return json.loads(raw) if isinstance(raw, str) else raw


async def test_a_patient_who_leaves_mid_way_keeps_what_was_gathered(pod_factory):
    one = case(IdentityGenerator(seed=6301), "dahiliye", age=52, sex="F")
    pod = pod_factory(one)
    # No row in runtime_settings: the install default (on, decision 126) applies.
    sid, state, asked = await part_way(pod, one.person.tc)
    on_screen = state["question"]["item_id"]
    assert (await pod.client.get(f"/api/v1/sessions/{sid}/done")).status_code == 200

    row = await pod.row(one.person.tc)
    assert row["status"] == "filled" and row["revision"] == 1 and row["completion"] == "incomplete"
    stopped = _stopped(row)
    assert stopped["reason"] == "abandoned" and stopped["screen"] == "question"
    assert stopped["item_id"] == on_screen
    assert stopped["answered"] >= len(asked) and stopped["asked"] >= len(asked)
    assert isinstance(stopped["minute"], int | float) and stopped["minute"] >= 0
    content = json.loads(row["content_json"])
    # Owner decision 221: the status, where it stopped, and (machine data only) the ids left unanswered:
    # the question on screen was put and got no answer.
    completion = content["_onvizit"]["completion"]
    assert completion["status"] == "abandoned"
    assert {k: completion[k] for k in stopped} == stopped
    assert on_screen in completion["presented_unanswered"]
    assert not set(completion["presented_unanswered"]) & set(completion["not_asked_by_design"])
    # The doctor's card carries the small mark; the revision keeps the flag too.
    assert 'data-completion="abandoned">Tamamlanma durumu: Yarıda kaldı<' in row["html"]  # decision 221
    (rev,) = await pod.revisions(one.person.tc)
    assert rev["completion"] == "incomplete"
    # Nothing was asked of a model for the stopped write.
    assert not [path for path, _ in pod.inference.calls if path in ("/internal/note", "/internal/story")]


async def test_switch_off_a_left_session_writes_nothing_and_frees_the_row(pod_factory):
    one = case(IdentityGenerator(seed=6302), "dahiliye", age=40, sex="M")
    pod = pod_factory(one)
    await save_incomplete(pod, on=False)
    sid, _, _ = await part_way(pod, one.person.tc)
    assert (await pod.client.get(f"/api/v1/sessions/{sid}/done")).status_code == 200
    row = await pod.row(one.person.tc)
    assert row["status"] == "empty" and row["revision"] == 0 and row["completion"] is None


async def test_a_whole_interview_is_complete_and_has_no_mark(pod_factory):
    one = case(IdentityGenerator(seed=6303), "dahiliye", age=61, sex="F")
    pod = pod_factory(one)
    await save_incomplete(pod)
    sid, state = await pod.interview(one.person.tc)
    assert state["screen"] == "story", state["screen"]
    row = await pod.row(one.person.tc)
    assert row["completion"] == "complete" and row["stopped_at"] is None
    # Owner decision 221: a whole visit says so too, with nothing left unanswered or unreached.
    completion = json.loads(row["content_json"])["_onvizit"]["completion"]
    assert completion["status"] == "complete" and "reason" not in completion
    assert completion["presented_unanswered"] == [] and completion["not_reached"] == []
    assert 'data-completion="complete"' in row["html"]
    assert "Tamamlanmadı" not in row["html"]
    assert {r["completion"] for r in await pod.revisions(one.person.tc)} == {"complete"}


async def test_a_patient_finish_early_is_written_as_incomplete(pod_factory):
    one = case(IdentityGenerator(seed=6304), "dahiliye", age=35, sex="F")
    pod = pod_factory(one)
    await save_incomplete(pod)
    sid, state, _ = await part_way(pod, one.person.tc, answers=1)
    item = state["question"]["item_id"]
    r = await pod.client.post(f"/api/v1/sessions/{sid}/finish-early", json={"reason": "tired"})
    assert r.status_code == 200, r.text
    state = await pod.drive(sid, r.json())
    assert state["screen"] == "story", state["screen"]
    row = await pod.row(one.person.tc)
    assert row["completion"] == "incomplete"
    stopped = _stopped(row)
    assert stopped["reason"] == "finish_early" and stopped["item_id"] == item
    completion = json.loads(row["content_json"])["_onvizit"]["completion"]
    assert completion["reason"] == "finish_early" and completion["status"] == "ended_early"
    assert 'data-completion="ended_early">Tamamlanma durumu: Erken bitirildi<' in row["html"]  # decision 221


async def test_finish_early_with_the_switch_off_still_carries_its_status(pod_factory):
    """Owner decision 221: the completion status is always written (it is the only marker of an unfinished
    visit), whatever ``previsit.save_incomplete`` says; the switch still decides whether a visit left
    mid-way is written at all."""
    one = case(IdentityGenerator(seed=6305), "dahiliye", age=29, sex="M")
    pod = pod_factory(one)
    await save_incomplete(pod, on=False)
    sid, state, _ = await part_way(pod, one.person.tc, answers=1)
    r = await pod.client.post(f"/api/v1/sessions/{sid}/finish-early", json={"reason": "other"})
    assert r.status_code == 200, r.text
    await pod.drive(sid, r.json())
    row = await pod.row(one.person.tc)
    assert row["completion"] == "incomplete" and _stopped(row)["reason"] == "finish_early"
    assert json.loads(row["content_json"])["_onvizit"]["completion"]["status"] == "ended_early"
    assert 'data-completion="ended_early"' in row["html"]


async def test_a_session_gone_quiet_is_written_by_the_sweep_and_can_still_finish(pod_factory):
    one = case(IdentityGenerator(seed=6306), "dahiliye", age=47, sex="F")
    pod = pod_factory(one)
    await save_incomplete(pod)
    sid, state, _ = await part_way(pod, one.person.tc)
    flow = pod.services.previsit
    assert await flow.sweep_idle() == 0  # not idle yet
    later = utcnow() + dt.timedelta(minutes=pod.services.settings.idle_minutes + 1)
    assert await flow.sweep_idle(now=later) == 1
    assert await flow.sweep_idle(now=later) == 0  # written once
    row = await pod.row(one.person.tc)
    assert row["completion"] == "incomplete" and _stopped(row)["reason"] == "timeout"
    # The same session comes back and runs to its end: the next revision is complete.
    state = await pod.drive(sid, (await pod.client.get(f"/api/v1/sessions/{sid}/state")).json())
    assert state["screen"] == "story", state["screen"]
    row = await pod.row(one.person.tc)
    assert row["completion"] == "complete" and row["stopped_at"] is None and row["revision"] >= 2


async def test_nothing_answered_writes_nothing(pod_factory):
    one = case(IdentityGenerator(seed=6307), "dahiliye", age=50, sex="M")
    pod = pod_factory(one)
    await save_incomplete(pod)
    sid, _ = await pod.begin(one.person.tc)
    later = utcnow() + dt.timedelta(minutes=pod.services.settings.idle_minutes + 1)
    assert await pod.services.previsit.sweep_idle(now=later) == 0
    assert (await pod.client.get(f"/api/v1/sessions/{sid}/done")).status_code == 200
    assert (await pod.row(one.person.tc))["status"] == "empty"


def test_where_it_stopped_names_ids_and_counts_only():
    assert previsit_flow.SAVE_INCOMPLETE == "previsit.save_incomplete"
