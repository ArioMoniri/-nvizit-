"""Site N7: when the model is back, the visits completed while it did not answer get its note and story,
as the row's next revision with their provenance (the runs, in the session's log), rate-limited, and only
while staff have not read the row: today's, its appointment not begun, never opened in the admin panel.
12-24 review C: only a closed visit, and a story the patient approved is kept with its approval."""

from __future__ import annotations

import json

import pytest
from onvizit_devtools.identities import IdentityGenerator

from onvizit_api import audit
from tests.pod import PodInference, case

pytestmark = pytest.mark.integration


def _extras(row) -> dict:
    return json.loads(row["content_json"])["_onvizit"]


async def _two_visits_without_the_model(pod_factory, *, approve_first: bool = False, close: int = 2):
    """Two visits finished while the model did not answer. ``approve_first``: the first patient approves
    the story read back to them. ``close``: how many of the two the patient ended (``/done``)."""
    one = case(IdentityGenerator(seed=7311), "dahiliye", age=61, sex="M")
    two = case(IdentityGenerator(seed=7312), "dahiliye", age=44, sex="F")
    double = PodInference(texts="off")
    pod = pod_factory(one, two, inference=double)
    for n, person in enumerate((one, two)):
        sid, _ = await pod.interview(person.person.tc)
        if approve_first and n == 0:
            story = (await pod.story(sid)).json()
            assert (await pod.decide(sid, story["story_sha256"])).status_code == 200
            await pod.settle()
        if n < close:
            assert (await pod.client.get(f"/api/v1/sessions/{sid}/done")).status_code == 200
    await pod.settle()
    # Both appointments later today, whatever the hour the test runs at.
    await pod.execute("UPDATE previsit_record SET appointment_time = NULL")
    return pod, double, one, two


async def test_the_model_s_texts_are_written_once_it_is_back_one_round_at_a_time(pod_factory) -> None:
    pod, double, one, two = await _two_visits_without_the_model(pod_factory)
    flow = pod.services.previsit
    assert (await flow.backfill_status())["pending"] == 2
    # Still down: the first visit is the probe, the round stops there and nothing changes.
    assert await flow.backfill_round() == {"written": 0, "outcome": "model_unavailable"}
    assert (await pod.row(one.person.tc))["revision"] == 1
    double.texts = "lane"  # the model is back
    assert await flow.backfill_round(per_round=1) == {"written": 1, "outcome": "ok"}
    status = await flow.backfill_status()
    assert (status["pending"], status["done"], status["last_outcome"]) == (1, 1, "ok")
    first = await pod.row(one.person.tc)
    assert first["revision"] == 2
    extras = _extras(first)
    assert "degraded" not in extras and extras["note"]["prompt"] == "note.v1"  # the model's note
    assert first["patient_story_approved_at"] is None  # the patient did not hear this story
    events = await pod.fetch(
        "SELECT payload::text AS p FROM events WHERE session_id = $1 AND type = $2 ORDER BY seq",
        first["session_id"],
        "previsit_written",
    )
    backfilled = json.loads(events[-1]["p"])["backfilled"]
    assert backfilled["from_revision"] == 1 and backfilled["note_run_id"] and backfilled["story_run_id"]
    assert await flow.backfill_round() == {"written": 1, "outcome": "ok"}
    assert (await pod.row(two.person.tc))["revision"] == 2
    assert (await flow.backfill_status())["pending"] == 0
    assert await flow.backfill_round() == {"written": 0, "outcome": "none"}


async def test_a_row_staff_opened_or_whose_appointment_began_is_left_as_it_is(pod_factory) -> None:
    pod, double, one, two = await _two_visits_without_the_model(pod_factory)
    opened = await pod.row(one.person.tc)
    async with pod.services.sessionmaker() as db, db.begin():
        await audit.write(
            db,
            audit.ADMIN,
            actor_sub="doktor",
            actor_realm="ops",
            action="previsit.opened",
            target_type="previsit",
            target_id=str(opened["id"]),
            details={"revision": 1},
        )
    await pod.execute("UPDATE previsit_record SET appointment_time = '00:00' WHERE tc = $1", two.person.tc)
    double.texts = "lane"
    flow = pod.services.previsit
    assert (await flow.backfill_status())["skipped"] == 2
    assert await flow.backfill_round() == {"written": 0, "outcome": "none"}
    assert (await pod.row(one.person.tc))["revision"] == 1 and (await pod.row(two.person.tc))["revision"] == 1


async def test_the_panel_reads_the_backfill_progress(pod_factory) -> None:
    pod, _, _, _ = await _two_visits_without_the_model(pod_factory)
    status = await pod.services.previsit.backfill_status()
    assert status == {"pending": 2, "skipped": 0, "done": 0, "last_round_at": None, "last_outcome": "none"}


async def test_a_visit_still_under_way_is_never_backfilled(pod_factory) -> None:
    """12-24 review C: the backfill wrote over a live session (the patient was still answering)."""
    pod, double, one, two = await _two_visits_without_the_model(pod_factory, close=1)
    double.texts = "lane"
    flow = pod.services.previsit
    status = await flow.backfill_status()
    # The open visit is no candidate at all: neither waiting nor skipped (skipped counts the closed visits
    # whose appointment began or that staff opened).
    assert (status["pending"], status["skipped"]) == (1, 0)
    assert await flow.backfill_round() == {"written": 1, "outcome": "ok"}
    assert (await pod.row(one.person.tc))["revision"] == 2
    open_row = await pod.row(two.person.tc)
    assert open_row["revision"] == 1 and "degraded" in _extras(open_row)
    # Asked directly, the open visit is skipped all the same.
    assert await flow.backfill_one(open_row["id"], open_row["session_id"]) == "skipped"


async def test_an_approved_story_is_kept_with_its_approval_and_only_the_note_is_the_model_s(
    pod_factory,
) -> None:
    """12-24 review C: the backfill dropped the patient's approval. The story they heard and approved stays,
    with the approval; the doctor's note becomes the model's."""
    pod, double, one, _ = await _two_visits_without_the_model(pod_factory, approve_first=True)
    before = await pod.row(one.person.tc)
    assert before["patient_story_approved_at"] is not None
    kinds = "SELECT type FROM events WHERE session_id = $1 ORDER BY seq"
    log_before = [e["type"] for e in await pod.fetch(kinds, before["session_id"])]
    double.texts = "lane"
    assert await pod.services.previsit.backfill_one(before["id"], before["session_id"]) == "written"
    after = await pod.row(one.person.tc)
    # Nothing is written as the patient's: the backfill adds the row's write and nothing else (no answer,
    # no confirmed fact, no story decision), and red is what the patient's answers gave.
    log_after = [e["type"] for e in await pod.fetch(kinds, before["session_id"])]
    assert log_after[: len(log_before)] == log_before and log_after[len(log_before) :] == ["previsit_written"]
    assert after["red"] == before["red"]
    assert after["revision"] == before["revision"] + 1
    assert after["patient_story"] == before["patient_story"]
    assert after["patient_story_approved_at"] == before["patient_story_approved_at"]
    extras = _extras(after)
    assert "degraded" not in extras and extras["note"]["prompt"] == "note.v1"  # the model's note
    events = await pod.fetch(
        "SELECT payload::text AS p FROM events WHERE session_id = $1 AND type = $2 ORDER BY seq",
        after["session_id"],
        "previsit_written",
    )
    backfilled = json.loads(events[-1]["p"])["backfilled"]
    assert backfilled["story_kept"] == "approved" and backfilled["story_run_id"] == ""
