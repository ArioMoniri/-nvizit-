"""Research reading data (migration 0033, research_readalong.py): stored only under an active ``research``
consent of the visit, with its own withdrawal code, keyed by the research id alone, without the patient's
words; gone with a withdrawal and with the record's retention; read on the admin panel's Araştırma page as
per-line aggregates and a CSV export. Identities are generated at run time."""

from __future__ import annotations

import csv
import datetime as dt
import io
import json
import uuid
from contextlib import aclosing
from typing import Any

import asyncpg
import pytest
from onvizit_devtools.identities import IdentityGenerator

from onvizit_api import research
from onvizit_api.models import ReadalongEvent
from tests.phi_canary import CanaryScan, make_canary
from tests.pod import TEXT_HASH, case
from tests.test_admin_accounts import _operator
from tests.test_local_auth import _onprem_app
from tests.test_research_story import _record, join, research_on, to_research

pytestmark = pytest.mark.integration

QUESTION_SHA = "a" * 64


def reading(**over: Any) -> dict[str, Any]:
    body: dict[str, Any] = {
        "screen": "question",
        "wording_id": "item:q_onset",
        "text_sha256": QUESTION_SHA,
        "alignment_source": "provider",
        "text_chars": 48,
        "sentences": 1,
        "duration_ms": 3200,
        "started_ms": 1000,
        "ended_ms": 4300,
        "played_ms": 3200,
        "completed": True,
        "pauses": 1,
        "pause_ms": 300,
        "replays": 1,
        "from_here": [0],
        "scrolled_ahead": False,
        "rate": 1.0,
        "events": [
            ["play", 0, None],
            ["pause", 900, 0],
            ["resume", 1200, 0],
            ["from_here", 2000, 0],
            ["end", 3300, None],
        ],
    }
    return body | over


def post(pod, sid: str, code: str, readings: list[dict[str, Any]]):
    return pod.client.post(
        f"/api/v1/sessions/{sid}/research/readalong", json={"withdrawal_code": code, "readings": readings}
    )


async def test_readings_are_kept_only_under_the_visits_research_consent(pod_factory):
    one = case(IdentityGenerator(seed=7301), "dahiliye", age=51, sex="M")
    pod = pod_factory(one)
    await research_on(pod)
    sid, _ = await to_research(pod, one.person.tc)
    # before the research answer: no consent, nothing stored
    r = await post(pod, sid, "ABCD2345", [reading()])
    assert r.status_code == 403 and r.json()["error"]["code"] == "research_consent_required", r.text
    code = await join(pod, sid)
    story = reading(screen="story", wording_id="story", text_sha256="b" * 64, alignment_source="estimated")
    r = await post(pod, sid, code, [reading(), story])
    assert r.status_code == 202 and r.json() == {"stored": 2}, r.text
    (rec,) = await pod.fetch("SELECT research_id FROM research_records")
    rows = await pod.fetch("SELECT * FROM readalong_events ORDER BY seq")
    assert [x["research_id"] for x in rows] == [rec["research_id"]] * 2
    first, second = rows
    # the consent that allowed it is on every row
    assert first["consent_text_sha256"] == TEXT_HASH and first["consent_terms_version"] == "r1"
    assert first["text_sha256"] == QUESTION_SHA and json.loads(first["from_here"]) == [0]
    assert json.loads(first["events"])[1] == ["pause", 900, 0]
    # the patient's own story: counts only, never a hash of their words
    assert second["screen"] == "story" and second["text_sha256"] is None
    assert "session_id" not in first.keys()
    # a withdrawal takes them with the record
    r = await pod.client.post("/api/v1/research/withdraw", json={"withdrawal_code": code})
    assert r.status_code == 200, r.text
    assert await pod.fetch("SELECT 1 FROM readalong_events") == []
    assert (await post(pod, sid, code, [reading()])).status_code == 403


async def test_a_declined_visit_and_another_visits_code_store_nothing(pod_factory):
    one = case(IdentityGenerator(seed=7302), "dahiliye", age=33, sex="F")
    two = case(IdentityGenerator(seed=7303), "dahiliye", age=62, sex="M")
    pod = pod_factory(one, two)
    await research_on(pod)
    sid_a, _ = await to_research(pod, one.person.tc)
    code_a = await join(pod, sid_a)
    assert (await post(pod, sid_a, code_a, [reading()])).status_code == 202
    sid_b, _ = await to_research(pod, two.person.tc)
    r = await pod.client.post(f"/api/v1/sessions/{sid_b}/research", json={"consent": False})
    assert r.status_code == 200, r.text
    # visit B declined: its readings are refused, and A's code does not open A's record from B
    assert (await post(pod, sid_b, code_a, [reading()])).status_code == 403
    assert len(await pod.fetch("SELECT 1 FROM readalong_events")) == 1


async def test_no_patient_data_reaches_the_table(pod_factory, raw_dsn):
    canary = make_canary()
    one = case(IdentityGenerator(seed=7304), "dahiliye", age=40, sex="F")
    pod = pod_factory(one)
    await research_on(pod)
    sid, _ = await to_research(pod, one.person.tc)
    code = await join(pod, sid)
    for bad in (
        reading(note=canary.phrase),  # no free text field exists
        reading(wording_id=f"item:{canary.tc}"),  # a number is never part of an id
        reading(wording_id=f"item:{canary.last_name}"),  # ids are lower case
        reading(wording_id=f"item:{canary.phrase}"),
        reading(screen="free text"),
        reading(text_sha256=canary.name_token),
        reading(events=[["typed", 0, canary.phrase]]),
    ):
        r = await post(pod, sid, code, [bad])
        assert r.status_code == 422, r.text
    assert (await post(pod, sid, code, [reading()])).status_code == 202
    conn = await asyncpg.connect(raw_dsn)
    try:
        rows = await conn.fetch("SELECT * FROM readalong_events")
        scan = CanaryScan(canary)
        for row in rows:
            scan.text("database", "readalong_events", json.dumps(dict(row), default=str, ensure_ascii=False))
    finally:
        await conn.close()
    assert len(rows) == 1
    scan.assert_clean()


async def test_the_records_retention_deletes_its_readings(pod_factory):
    one = case(IdentityGenerator(seed=7305), "dahiliye", age=58, sex="M")
    pod = pod_factory(one)
    await research_on(pod)
    sid, _ = await to_research(pod, one.person.tc)
    code = await join(pod, sid)
    assert (await post(pod, sid, code, [reading()])).status_code == 202
    async with pod.services.sessionmaker() as db, db.begin():
        later = dt.date.today() + dt.timedelta(days=31)
        assert await research.purge_expired_records(db, pod.services.storage, 30, today=later) == 1
    assert await pod.fetch("SELECT 1 FROM readalong_events") == []


async def test_the_research_page_shows_each_lines_reading_and_exports_csv(app_factory, raw_dsn):
    from tests.test_local_auth import _rows

    app, clock = _onprem_app(app_factory)
    day = dt.date.today()
    a, b = await _record(app, day), await _record(app, day)
    rows = [
        (a, reading(started_ms=0, ended_ms=4000, replays=2, from_here=[0, 1])),
        (b, reading(started_ms=0, ended_ms=6000, replays=0, from_here=[], scrolled_ahead=True)),
        (b, reading(completed=False, ended_ms=1500, played_ms=500, alignment_source="estimated")),
        (
            a,
            reading(
                screen="consent",
                wording_id="consent:research",
                text_sha256="c" * 64,
                alignment_source="forced",
            ),
        ),
    ]
    async with app.state.services.sessionmaker() as db, db.begin():
        for rid, body in rows:
            db.add(
                ReadalongEvent(
                    research_id=rid,
                    recorded_on=day,
                    language="tr",
                    consent_terms_version="r1",
                    consent_text_sha256=TEXT_HASH,
                    **{k: v for k, v in body.items()},
                )
            )
    c, _, _ = await _operator(app, clock)
    async with aclosing(c):
        r = await c.get("/admin/v1/research/readalong")
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["readings"] == 4 and body["participants"] == 2 and body["drop_off"] == 0.25
        question = next(x for x in body["lines"] if x["wording_id"] == "item:q_onset")
        assert question["readings"] == 3 and question["participants"] == 2
        # the average time of a full reading (the stopped one is a drop-off, not a reading time)
        assert question["avg_read_ms"] == 5000
        assert question["replays_per_reading"] == 1.0 and question["drop_off"] == 0.333
        assert question["from_here_per_reading"] == 1.0 and question["scrolled_ahead"] == 0.333
        assert question["sources"] == {"provider": 2, "forced": 0, "estimated": 1, "none": 0}
        r = await c.get("/admin/v1/research/readalong.csv")
        assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
        assert r.headers["cache-control"] == "no-store"
        table = list(csv.DictReader(io.StringIO(r.text)))
        assert len(table) == 4 and {t["research_id"] for t in table} == {str(a), str(b)}
        assert table[0]["consent_text_sha256"] == TEXT_HASH and json.loads(table[0]["events"])[0] == [
            "play",
            0,
            None,
        ]
        # "readalong" is not a research id on the record page
        assert (await c.get(f"/admin/v1/research/{uuid.uuid4()}")).status_code == 404
    actions = [x["action"] for x in await _rows(raw_dsn, "SELECT action FROM audit_log ORDER BY id")]
    assert {"research.readalong_viewed", "research.readalong_exported"} <= set(actions)
