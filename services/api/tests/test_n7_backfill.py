"""Site N7: when the model is back, the visits completed while it did not answer get its note and story,
as the row's next revision with their provenance (the runs, in the session's log), rate-limited, and only
while staff have not read the row: today's, its appointment not begun, never opened in the admin panel."""

from __future__ import annotations

import json

import pytest
from onvizit_devtools.identities import IdentityGenerator

from onvizit_api import audit
from tests.pod import PodInference, case

pytestmark = pytest.mark.integration


def _extras(row) -> dict:
    return json.loads(row["content_json"])["_onvizit"]


async def _two_visits_without_the_model(pod_factory):
    one = case(IdentityGenerator(seed=7311), "dahiliye", age=61, sex="M")
    two = case(IdentityGenerator(seed=7312), "dahiliye", age=44, sex="F")
    double = PodInference(texts="off")
    pod = pod_factory(one, two, inference=double)
    for person in (one, two):
        await pod.interview(person.person.tc)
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
