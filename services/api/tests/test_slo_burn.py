"""Issue 15: the lanes' service-level burn on the pod, from the MEDLOG table (no Prometheus on-prem):
``onvizit-admin slo`` (``onvizitctl slo``) and the admin panel's ``/admin/v1/telemetry/slo``."""

from __future__ import annotations

import asyncio
import json
import uuid
from contextlib import aclosing
from datetime import UTC, datetime, timedelta

import pytest

from onvizit_api import medlog, slo_burn
from onvizit_api.cli import admin_main
from onvizit_api.db import make_engine, make_sessionmaker
from onvizit_api.medlog import MedlogEntry
from onvizit_api.models import Event
from tests.test_local_auth import _onprem_app
from tests.test_settings_api import _operator


def _by_name(doc):
    return {s["name"]: s for s in doc["slos"]}


def test_burn_pages_at_the_policy_rates_and_needs_enough_calls():
    lanes = {
        # 1 h: 3 of 20 sessions asked in the fallback order only (15 % / 3 % budget = burn 5); 6 h: 3 of 100.
        slo_burn.QUESTION_ORDER: {"calls_short": 20, "failed_short": 3, "calls_long": 100, "failed_long": 3},
        "ranker": {
            "calls_short": 20,
            "failed_short": 3,
            "answered_short": 17,
            "slow_short": 0,
            "calls_long": 100,
            "failed_long": 3,
            "answered_long": 97,
            "slow_long": 1,
        },  # fmt: skip
        # Every STT call of the last hour failed: burn 50 ≥ 14.4.
        "stt": {"calls_short": 12, "failed_short": 12, "calls_long": 12, "failed_long": 12},
        # Four calls: too few to judge.
        "extraction": {"calls_short": 4, "failed_short": 4, "calls_long": 4, "failed_long": 4},
    }
    doc = slo_burn.evaluate(lanes, min_calls=10)
    s = _by_name(doc)
    assert s["ranker-fallback"]["status"] == "pass"
    assert [w["burn"] for w in s["ranker-fallback"]["windows"]] == [5.0, 1.0]
    assert s["stt-availability"]["status"] == "fail"
    assert s["stt-availability"]["windows"][0] == {
        "window": "1h", "calls": 12, "bad": 12, "burn": 50.0, "page_at": 14.4, "status": "burning"
    }  # fmt: skip
    assert s["model-availability"]["status"] == "no_data"
    assert s["ranker-latency"]["windows"][1]["calls"] == 97
    assert doc["status"] == "fail"
    text = slo_burn.table(doc)
    assert "FAIL     stt-availability" in text and text.rstrip().endswith("no_data)")


def test_an_empty_pod_has_no_data_and_a_quiet_one_passes():
    assert slo_burn.evaluate({})["status"] == "no_data"
    quiet = {"stt": {"calls_short": 50, "failed_short": 0, "calls_long": 50, "failed_long": 0}}
    assert slo_burn.evaluate(quiet)["status"] == "pass"


async def _write(db_url: str, rows: list[tuple[str, str, bool | None, int | None, timedelta]]) -> None:
    """(lane, model_id, schema_valid or None for a call that got no answer, latency, age) per call."""
    engine = make_engine(db_url, "null")
    try:
        async with make_sessionmaker(engine)() as db, db.begin():
            now = datetime.now(UTC)
            for lane, model, valid, latency, age in rows:
                run = uuid.uuid4()
                base = {
                    "run_id": run,
                    "lane": lane,
                    "model_id": model,
                    "model_version": "v",
                    "input_ref": "i",
                }
                at = now - age
                await medlog.write(db, MedlogEntry(stage="requested", **base), at=at)
                if valid is not None:
                    done = {"output_ref": "o", "latency_ms": latency}
                    await medlog.write(db, MedlogEntry(stage="responded", **base, **done), at=at)
                    entry = MedlogEntry(stage="validated", schema_valid=valid, **base, **done)
                    await medlog.write(db, entry, at=at)
    finally:
        await engine.dispose()


@pytest.mark.integration
async def test_counts_come_from_medlog_and_the_panel_shows_them(app_factory, db_url, capsys):
    minute, hours = timedelta(minutes=1), timedelta(hours=3)
    rows = [("stt", "stt-model", None, None, minute)] * 10  # an STT outage: no answer at all
    rows += [("ranker", "m", True, 300, minute)] * 8 + [("ranker", "m", True, 1200, minute)] * 2
    rows += [("ranker", "m", False, 100, hours)] * 5  # older than 1 h, inside 6 h
    rows += [("ranker", "none", None, None, minute)] * 20  # lane not configured: no call was made
    rows += [("ranker", "m", True, 100, timedelta(hours=7))] * 5  # outside both windows
    await _write(db_url, rows)

    app, clock = _onprem_app(app_factory)
    c, _ = await _operator((app, clock))
    async with aclosing(c):
        r = await c.get("/admin/v1/telemetry/slo")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    s = _by_name(r.json())
    assert s["stt-availability"]["windows"][0] | {"burn": 0} == {
        "window": "1h", "calls": 10, "bad": 10, "burn": 0, "page_at": 14.4, "status": "burning"
    }  # fmt: skip
    fallback = s["ranker-fallback"]["windows"]
    assert (fallback[0]["calls"], fallback[0]["bad"]) == (0, 0)  # sessions, not ranker calls: none here
    latency = s["ranker-latency"]["windows"][0]
    assert (latency["calls"], latency["bad"]) == (10, 2)
    assert r.json()["status"] == "fail"

    url = app.state.services.settings.database_url
    assert await asyncio.to_thread(admin_main, ["slo", "--json", "--database-url", url]) == 1
    doc = json.loads(capsys.readouterr().out)
    assert doc["schema"] == slo_burn.SCHEMA and _by_name(doc)["stt-availability"]["status"] == "fail"
    assert await asyncio.to_thread(admin_main, ["slo", "--database-url", url, "--min-calls", "1000"]) == 0
    assert "slo: NO_DATA" in capsys.readouterr().out


async def _picks(db_url: str, sessions: list[tuple[list[str], timedelta]]) -> None:
    """One session per entry: the ``chosen_by`` of its question picks, all ``age`` ago."""
    engine = make_engine(db_url, "null")
    try:
        async with make_sessionmaker(engine)() as db, db.begin():
            now = datetime.now(UTC)
            for picks, age in sessions:
                sid = uuid.uuid4()
                for seq, pick in enumerate(picks, 1):
                    db.add(
                        Event(
                            session_id=sid,
                            seq=seq,
                            type="question_presented",
                            payload={"item_id": f"q{seq}", "chosen_by": pick},
                            at=now - age,
                            prev_hash="0" * 64,
                            hash=f"{seq:064x}",
                        )
                    )
    finally:
        await engine.dispose()


@pytest.mark.integration
async def test_sessions_asked_in_the_fallback_order_are_misses_of_the_question_order(app_factory, db_url):
    """P0 (site review): the model was down ~9 h and every kiosk session was asked in the fallback order,
    with no ranker call at all (the ranker is off on the pod), yet the panel said "Yeterli çağrı yok". The
    objective counts sessions: one asked only in the fallback order is a miss; one whose order came from the
    decision model or the hidden differential is not; red-flag and place questions are left out."""
    minute = timedelta(minutes=1)
    fallback = [(["red_core", "static", "static"], minute)] * 12
    guided = [(["site_pending", "decision_model", "static"], minute)] * 2 + [(["ddx"], minute)]
    fixed_only = [(["red_core", "localisation"], minute)] * 4  # no ordered pick: not counted
    await _picks(db_url, fallback + guided + fixed_only + [(["static"], timedelta(hours=3))] * 3)
    app, clock = _onprem_app(app_factory)
    c, _ = await _operator((app, clock))
    async with aclosing(c):
        doc = (await c.get("/admin/v1/telemetry/slo")).json()
    order = _by_name(doc)["ranker-fallback"]
    assert [(w["calls"], w["bad"]) for w in order["windows"]] == [(15, 12), (18, 15)]
    assert order["status"] == "fail" and order["windows"][0]["status"] == "burning"
