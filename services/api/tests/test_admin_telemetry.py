"""RB-65: the admin panel's participation and drop-off telemetry, counted from the anonymised conversation
traces (the pre-visit) and the research readings (the read-aloud). ``platform_operator`` only; nothing in an
answer names a session, a visit or a person."""

from __future__ import annotations

import datetime as dt
import json
import uuid
from contextlib import aclosing
from typing import Any

import asyncpg
import pytest

from tests.test_admin_accounts import _add, _first_login, _operator
from tests.test_local_auth import _onprem_app, _session

pytestmark = pytest.mark.integration


async def _trace(
    dsn: str,
    day: dt.date,
    events: list[tuple[str, int, str | None, dict[str, Any]]],
    *,
    closed: bool = False,
    linked: bool = False,
    department: str = "dahiliye",
) -> uuid.UUID:
    tid = uuid.uuid4()
    conn = await asyncpg.connect(dsn)
    try:
        await conn.execute(
            "INSERT INTO conversation_trace"
            " (id, group_hash, opened_at, started_on, department, closed, end_reason)"
            " VALUES ($1, $2, $3, $4, $5, $6, $7)",
            tid,
            uuid.uuid4().hex + uuid.uuid4().hex if linked else None,
            dt.datetime.now(dt.UTC) if linked else None,
            day,
            department,
            closed,
            "done" if closed else None,
        )
        for seq, (kind, t_ms, item, data) in enumerate(events, start=1):
            await conn.execute(
                "INSERT INTO conversation_trace_event (trace_id, seq, kind, t_ms, item_id, data)"
                " VALUES ($1, $2, $3, $4, $5, $6::jsonb)",
                tid,
                seq,
                kind,
                t_ms,
                item,
                json.dumps(data),
            )
    finally:
        await conn.close()
    return tid


def _asked(item: str, t: int) -> list[tuple[str, int, str | None, dict[str, Any]]]:
    return [("question", t, item, {"text": "?"}), ("answer", t + 500, item, {"value": "no"})]


async def test_previsit_churn_drop_off_and_completion_time(app_factory, raw_dsn):
    app, clock = _onprem_app(app_factory)
    today = dt.date.today()
    start = [("screen", 0, None, {"screen": "consent"}), ("screen", 1000, None, {"screen": "question"})]
    # Two whole pre-visits (4 and 8 minutes), two that stopped at "fever" (one left, one timed out), one
    # timed out at "cough" in cardiology, one still running (never a drop-off).
    for minutes in (4, 8):
        await _trace(
            raw_dsn,
            today,
            [*start, *_asked("fever", 2000), ("screen", minutes * 60_000, None, {"screen": "story"})],
            closed=True,
        )
    left = await _trace(
        raw_dsn, today, [*start, *_asked("pain", 2000), ("question", 150_000, "fever", {})], closed=True
    )
    await _trace(raw_dsn, today - dt.timedelta(days=1), [*start, ("question", 200_000, "fever", {})])
    await _trace(raw_dsn, today, [*start, ("question", 30_000, "cough", {})], department="kardiyoloji")
    await _trace(raw_dsn, today, [*start, ("question", 10_000, "fever", {})], linked=True)
    await _trace(raw_dsn, today - dt.timedelta(days=60), [*start], closed=True)  # out of the default range
    c, h, _ = await _operator(app, clock)
    async with aclosing(c):
        r = await c.get("/admin/v1/telemetry/previsit")
        assert r.status_code == 200, r.text
        body = r.json()
        assert (
            body["sessions"],
            body["completed"],
            body["left"],
            body["timed_out"],
            body["in_progress"],
        ) == (
            6,
            2,
            1,
            2,
            1,
        )
        assert body["churn_rate"] == round(3 / 5, 4)
        assert body["departments"] == ["dahiliye", "kardiyoloji"]
        top = body["stopped"]["by_item"][0]
        assert top["item_id"] == "fever" and top["n"] == 2
        assert body["stopped"]["by_item"][1]["item_id"] == "cough"
        assert {h["bucket"]: h["n"] for h in body["stopped"]["minute_histogram"]}["2-5"] == 2
        assert body["completion"]["minute_p50"] == 6.0
        done = {h["bucket"]: h["n"] for h in body["completion"]["minute_histogram"]}
        assert done["2-5"] == 1 and done["5-10"] == 1
        recent = body["stopped"]["recent"]
        assert str(left) in {x["trace_id"] for x in recent}
        assert {"trace_id", "day", "department", "item_id", "minute", "asked", "answered", "outcome"} == set(
            recent[0]
        )
        r = await c.get("/admin/v1/telemetry/previsit?department=kardiyoloji")
        assert r.json()["sessions"] == 1 and r.json()["churn_rate"] == 1.0
        r = await c.get(f"/admin/v1/telemetry/previsit?from={today.isoformat()}&to={today.isoformat()}")
        assert r.json()["sessions"] == 5
        assert (await c.get("/admin/v1/telemetry/previsit?from=dün")).status_code == 422
        assert (await c.get("/admin/v1/telemetry/previsit?from=2026-12-20&to=2026-12-01")).status_code == 422
        one_time = (await _add(c, h, "kayit-tel", "records_viewer")).json()["one_time_password"]
    secret = await _first_login(app, clock, "kayit-tel", one_time)
    viewer, _ = await _session(app, clock, secret, "kayit-tel")
    async with aclosing(viewer):
        for path in ("/admin/v1/telemetry/previsit", "/admin/v1/telemetry/research"):
            assert (await viewer.get(path)).status_code == 403, path


async def _reading(dsn: str, day: dt.date, department: str, **cols: Any) -> uuid.UUID:
    rid = uuid.uuid4()
    conn = await asyncpg.connect(dsn)
    try:
        await conn.execute(
            "INSERT INTO research_records (research_id, withdrawal_code_sha256, code_hash_scheme,"
            " object_keys, created_at, language) VALUES ($1, $2, 'hmac', '[]'::jsonb, $3, 'tr')",
            rid,
            rid.hex + rid.hex,
            day,
        )
        await conn.execute(
            "INSERT INTO research_reading (research_id, read_on, department, language, sentences_total,"
            " words_total, sentences_read, words_read, duration_ms, completion, stopped_at_word)"
            " VALUES ($1, $2, $3, 'tr', $4, $5, $6, $7, $8, $9, $10)",
            rid,
            day,
            department,
            cols.get("sentences_total", 4),
            cols.get("words_total", 40),
            cols.get("sentences_read", 4),
            cols.get("words_read", 40),
            cols.get("duration_ms", 20_000),
            cols.get("completion", "complete"),
            cols.get("stopped_at_word"),
        )
    finally:
        await conn.close()
    return rid


async def test_research_participation_minutes_and_stop_words(app_factory, raw_dsn):
    app, clock = _onprem_app(app_factory)
    today = dt.date.today()
    await _reading(raw_dsn, today, "dahiliye")  # 40 words in 20 s
    await _reading(
        raw_dsn,
        today,
        "dahiliye",
        sentences_read=1,
        words_read=12,
        duration_ms=10_000,
        completion="incomplete",
        stopped_at_word=12,
    )
    await _reading(
        raw_dsn,
        today,
        "kardiyoloji",
        sentences_read=0,
        words_read=0,
        duration_ms=0,
        completion="incomplete",
        stopped_at_word=0,
    )
    c, _, _ = await _operator(app, clock)
    async with aclosing(c):
        r = await c.get("/admin/v1/telemetry/research")
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["participants"] == 3 and body["complete"] == 1 and body["stopped"] == 2
        assert body["joined"] == 3 and body["churn_rate"] == round(2 / 3, 4)
        assert body["recordings"] == 5 and body["words_read"] == 52 and body["minutes"] == 0.5
        assert body["words_per_minute"] == 104.0
        stops = {b["bucket"]: b["n"] for b in body["stop_words"]}
        assert stops["0-9"] == 1 and stops["10-19"] == 1 and sum(stops.values()) == 2
        share = {b["bucket"]: b["n"] for b in body["stop_share"]}
        assert share["0-10%"] == 1 and share["30-40%"] == 1
        assert body["days"] == [
            {"day": today.isoformat(), "participants": 3, "complete": 1, "minutes": 0.5, "words_read": 52}
        ]
        r = await c.get("/admin/v1/telemetry/research?department=dahiliye")
        assert r.json()["participants"] == 2 and r.json()["joined"] is None
        dumped = r.text
        assert "research_id" not in dumped
