"""RB-57: the booth's line timings and line reports, and the admin panel's latency view and report list.

A report names the line and the session's trace only; its note is de-identified, so a canary name, TC
number, phone number or date in it never reaches storage (every column of every table is scanned)."""

from __future__ import annotations

import dataclasses
import datetime as dt
import json
import uuid
from contextlib import aclosing
from typing import Any

import asyncpg
import pytest
from onvizit_devtools.identities import IdentityGenerator

from onvizit_api import traces
from tests.phi_canary import CanaryScan, make_canary
from tests.pod import case
from tests.test_admin_accounts import _add, _first_login, _operator
from tests.test_local_auth import _onprem_app, _rows, _session
from tests.test_traces import BIRTH, PHONE, _plant

pytestmark = pytest.mark.integration


async def test_timings_go_to_the_trace_and_a_report_keeps_no_identity(pod_factory, raw_dsn):
    canary = make_canary()
    made = case(IdentityGenerator(seed=canary.seed), "dahiliye", age=52, sex="M")
    one = dataclasses.replace(
        made,
        person=dataclasses.replace(
            made.person, tc=canary.tc, first_name=canary.first_name, last_name=canary.last_name
        ),
    )
    pod = pod_factory(one)
    sid, state = await pod.begin(canary.tc)
    state = await pod.narrate(sid)
    item = state["question"]["item_id"]
    samples = [
        {"route": "clip", "ms": 180, "item_id": item, "clip_id": "a" * 64, "speaker": "viva", "cached": True},
        {"route": "live_tts", "ms": 950, "item_id": item, "speaker": "vela", "cached": False},
        {"route": "stt", "ms": 420, "item_id": item},
    ]
    r = await pod.client.post(f"/api/v1/sessions/{sid}/timings", json={"samples": samples})
    assert r.status_code == 202 and r.json() == {"accepted": 3}, r.text
    for bad in (
        {"samples": []},
        {"samples": [{"route": "clip", "ms": 999_999}]},
        {"samples": [{"route": "x", "ms": 1}]},
    ):
        assert (await pod.client.post(f"/api/v1/sessions/{sid}/timings", json=bad)).status_code == 422
    note = f"{canary.first_name} {canary.last_name} {canary.tc} {PHONE} {BIRTH} ses bozuk geldi"
    line = {
        "category": "pronunciation",
        "item_id": item,
        "wording_id": "7b8d42d9d4ab357e",
        "clip_id": "a" * 64,
    }
    r = await pod.client.post(
        f"/api/v1/sessions/{sid}/line-reports", json={**line, "live": False, "speaker": "viva", "note": note}
    )
    assert r.status_code == 201 and r.json() == {"reported": True}, r.text
    bad = {"category": "kötü", "item_id": item}
    assert (await pod.client.post(f"/api/v1/sessions/{sid}/line-reports", json=bad)).status_code == 422

    (trace,) = await pod.fetch("SELECT id FROM conversation_trace")
    timings = await pod.fetch("SELECT * FROM conversation_trace_event WHERE kind = 'timing' ORDER BY seq")
    assert [json.loads(e["data"])["route"] for e in timings] == ["clip", "live_tts", "stt"]
    assert json.loads(timings[0]["data"]) == {"route": "clip", "ms": 180, "cached": True, "clip_id": "a" * 64}
    (report,) = await pod.fetch("SELECT * FROM line_report")
    assert report["trace_id"] == trace["id"] and report["category"] == "pronunciation"
    assert report["speaker"] == "viva" and report["language"] == "tr" and report["department"] == "dahiliye"
    assert "ses bozuk geldi" in report["note"]
    for secret in (PHONE, BIRTH, sid, canary.tc, canary.last_name):
        assert secret not in report["note"]
    scan = CanaryScan(canary)
    conn = await asyncpg.connect(raw_dsn)
    try:
        await scan.database(conn)
    finally:
        await conn.close()
    assert not any(t == "line_report" for t, _, _ in scan.allowed_hits)
    scan.assert_clean()


async def test_a_report_without_a_trace_still_counts(pod_factory):
    made = case(IdentityGenerator(seed=5077), "dahiliye", age=40, sex="F")
    pod = pod_factory(made)
    await pod.execute(
        "INSERT INTO runtime_settings (key, value, version, updated_at, updated_by)"
        " VALUES ('traces.enabled', 'false'::jsonb, 1, now(), 'test')"
    )
    pod.services.live._values = None
    sid, _ = await pod.begin(made.person.tc)
    r = await pod.client.post(
        f"/api/v1/sessions/{sid}/line-reports", json={"category": "media", "live": True}
    )
    assert r.status_code == 201
    r = await pod.client.post(
        f"/api/v1/sessions/{sid}/timings", json={"samples": [{"route": "stt", "ms": 5}]}
    )
    assert r.status_code == 202
    (report,) = await pod.fetch("SELECT trace_id, live, note FROM line_report")
    assert report["trace_id"] is None and report["live"] is True and report["note"] is None


async def _report(dsn: str, day: dt.date, **cols: Any) -> uuid.UUID:
    rid = uuid.uuid4()
    conn = await asyncpg.connect(dsn)
    try:
        await conn.execute(
            "INSERT INTO line_report (id, trace_id, reported_on, category, department, item_id, clip_id,"
            " live, speaker, language) VALUES ($1, $2, $3, $4, 'dahiliye', $5, $6, $7, $8, $9)",
            rid,
            cols.get("trace_id"),
            day,
            cols.get("category", "pronunciation"),
            cols.get("item_id", "chest_pain_present"),
            cols.get("clip_id"),
            cols.get("live", False),
            cols.get("speaker", "viva"),
            cols.get("language", "tr"),
        )
    finally:
        await conn.close()
    return rid


async def _timing(dsn: str, trace: uuid.UUID, seq: int, kind: str, data: dict[str, Any]) -> None:
    conn = await asyncpg.connect(dsn)
    try:
        await conn.execute(
            "INSERT INTO conversation_trace_event (trace_id, seq, kind, t_ms, item_id, data)"
            " VALUES ($1, $2, $3, 0, 'chest_pain_present', $4::jsonb)",
            trace,
            seq,
            kind,
            json.dumps(data),
        )
    finally:
        await conn.close()


async def test_the_operator_sees_latency_and_handles_reports(app_factory, raw_dsn):
    app, clock = _onprem_app(app_factory)
    today = dt.date.today()
    trace = await _plant(raw_dsn, today)
    for n, ms in enumerate((100, 200, 300, 400, 5000), start=10):
        await _timing(raw_dsn, trace, n, "timing", {"route": "clip", "ms": ms, "cached": True})
    await _timing(raw_dsn, trace, 20, "model_call", {"lane": "extraction", "latency_ms": 800, "ok": True})
    first = await _report(raw_dsn, today, trace_id=trace, clip_id="b" * 64)
    await _report(
        raw_dsn, today - dt.timedelta(days=1), category="media", live=True, speaker="vela", language="ar"
    )
    old = await _report(raw_dsn, today - dt.timedelta(days=91))
    c, h, _ = await _operator(app, clock)
    async with aclosing(c):
        r = await c.get("/admin/v1/traces/latency")
        assert r.status_code == 200, r.text
        body = r.json()
        rows = {d["route"]: d for d in body["days"] if d["day"] == today.isoformat()}
        assert rows["clip"]["n"] == 5 and rows["clip"]["p50"] == 300 and rows["clip"]["max"] == 5000
        assert rows["clip"]["p95"] >= 4000 and rows["model:extraction"]["p50"] == 800
        assert body["slowest"][0]["ms"] == 5000 and body["slowest"][0]["trace_id"] == str(trace)
        assert (await c.get("/admin/v1/traces/latency?from=2026-12-21&to=2026-12-01")).status_code == 422
        r = await c.get("/admin/v1/line-reports")
        assert r.json()["total"] == 3 and r.json()["counts"] == {"pronunciation": 2, "media": 1}
        for query, want in (
            ("category=media", 1),
            ("speaker=vela", 1),
            ("clip=live", 1),
            (f"clip={'b' * 64}", 1),
            ("language=ar", 1),
            (f"from={today.isoformat()}", 1),
            ("handled=true", 0),
        ):
            assert (await c.get(f"/admin/v1/line-reports?{query}")).json()["total"] == want, query
        assert (await c.get("/admin/v1/line-reports?category=x")).status_code == 422
        r = await c.post(f"/admin/v1/line-reports/{first}/handled", json={"handled": True}, headers=h)
        assert r.status_code == 200 and r.json()["handled_at"] and r.json()["handled_by"]
        assert (await c.get("/admin/v1/line-reports?handled=true")).json()["total"] == 1
        r = await c.post(f"/admin/v1/line-reports/{first}/handled", json={"handled": False}, headers=h)
        assert r.json()["handled_at"] is None
        assert (
            await c.post(f"/admin/v1/line-reports/{uuid.uuid4()}/handled", json={"handled": True}, headers=h)
        ).status_code == 404
        one_time = (await _add(c, h, "kayit-l", "records_viewer")).json()["one_time_password"]
    actions = [r["action"] for r in await _rows(raw_dsn, "SELECT action FROM audit_log ORDER BY id")]
    assert {"line_report.handled", "line_report.reopened"} <= set(actions)
    secret = await _first_login(app, clock, "kayit-l", one_time)
    viewer, _ = await _session(app, clock, secret, "kayit-l")
    async with aclosing(viewer):
        assert (await viewer.get("/admin/v1/line-reports")).status_code == 403
        assert (await viewer.get("/admin/v1/traces/latency")).status_code == 403
    # Retention removes reports past the traces' period with them.
    now = dt.datetime.combine(today, dt.time(12), tzinfo=dt.UTC)
    await traces.retention_round(app.state.services, now=now)
    ids = {r["id"] for r in await _rows(raw_dsn, "SELECT id FROM line_report")}
    assert old not in ids and first in ids
