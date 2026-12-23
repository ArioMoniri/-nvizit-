"""Issue 396: "Test ve kabul" (the acceptance and drill runs ``onvizitctl`` stores, the test devices) and the
booth's hearing prompts counted for İzleme. Runs, labels and kiosks are made up for the tests."""

from __future__ import annotations

import io
import json
import sys
from contextlib import aclosing
from datetime import UTC, datetime, timedelta

import pytest
from onvizit_devtools.identities import IdentityGenerator

from onvizit_api import acceptance_runs, hearing_events, local_auth, metric_rollup
from onvizit_api.cli import admin_main
from tests.pod import case
from tests.test_admin_accounts import _operator
from tests.test_local_auth import _onprem_app, _rows

pytestmark = pytest.mark.integration


def _doc(**over):
    return {
        "schema": acceptance_runs.SCHEMA,
        "kind": "acceptance",
        "kit": "0.1.0+r33",
        "phase": "commissioning",
        "started_at": "2026-12-23T08:00:00Z",
        "finished_at": "2026-12-23T08:04:30Z",
        "rows": [
            {"name": "process.api", "ok": True, "code": "ok"},
            {"name": "interview kabul-1", "ok": False, "code": "lookup_failed"},
        ],
        **over,
    }


def test_a_run_keeps_names_codes_and_times_only():
    run = acceptance_runs.clean(_doc())
    assert run["passed"] is False and run["kind"] == "acceptance" and run["kit"] == "0.1.0+r33"
    assert run["rows"][1] == {"name": "interview kabul-1", "ok": False, "code": "lookup_failed"}
    for bad in (
        _doc(schema="x"),
        _doc(kind="deploy"),
        _doc(kit="kit with spaces"),
        _doc(rows=[]),
        _doc(rows=[{"name": "interview 10000000146", "ok": True, "code": "ok"}]),  # a T.C. never lands here
        _doc(rows=[{"name": "process.api", "ok": True, "code": "Hasta Ayşe gelmedi"}]),
        _doc(rows=[{"name": "process.api", "ok": "yes", "code": "ok"}]),
    ):
        with pytest.raises(ValueError):
            acceptance_runs.clean(bad)


def test_the_admin_tool_stores_a_run_and_refuses_one_with_a_number(db_url, raw_dsn, capsys, monkeypatch):
    """`onvizitctl acceptance` and `drill` hand their run to `onvizit-admin acceptance record` on stdin."""

    def run(doc) -> int:
        monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(doc)))
        return admin_main(["acceptance", "record", "--database-url", db_url])

    assert run(_doc()) == 0
    assert "stored acceptance run" in capsys.readouterr().out
    assert run(_doc(rows=[{"name": "interview 10000000146", "ok": True, "code": "ok"}])) == 2
    assert "refused" in capsys.readouterr().err


async def test_runs_and_test_devices_on_the_panel(app_factory, raw_dsn):
    app, clock = _onprem_app(app_factory)
    async with app.state.services.sessionmaker() as db, db.begin():
        await acceptance_runs.record(db, _doc(finished_at="2026-12-23T08:04:30Z"))
        await acceptance_runs.record(
            db,
            _doc(
                kind="drill",
                finished_at="2026-12-23T09:00:00Z",
                rows=[{"name": "drill model", "ok": True, "code": "ok"}],
            ),
        )
    async with app.state.services.sessionmaker() as db, db.begin():
        sim, _ = await local_auth.add_device(db, "sim-kiosk")
        await local_auth.add_device(db, "poliklinik-1")
    c, h, _ = await _operator(app, clock)
    async with aclosing(c):
        doc = (await c.get("/admin/v1/testing")).json()
        assert [r["kind"] for r in doc["runs"]] == ["drill", "acceptance"]  # the newest first
        first = next(r for r in doc["runs"] if r["kind"] == "acceptance")
        assert first["passed"] is False and first["failed"] == 1 and first["kit"] == "0.1.0+r33"
        assert {d["label"] for d in doc["devices"]} == {"sim-kiosk", "poliklinik-1"}
        assert all("token" not in json.dumps(d) for d in doc["devices"])
        r = await c.put(f"/admin/v1/testing/devices/{sim.id}", json={"test": True}, headers=h)
        assert r.status_code == 200 and r.json()["test"] is True
        assert (await c.get("/admin/v1/testing")).json()["devices"][0][
            "label"
        ] == "sim-kiosk"  # test devices first
        assert (
            await c.put("/admin/v1/testing/devices/nope", json={"test": True}, headers=h)
        ).status_code == 404
    rows = await _rows(
        raw_dsn, "SELECT action, details::text AS d FROM audit_log WHERE action LIKE 'booth_device.test%'"
    )
    assert [r["action"] for r in rows] == ["booth_device.test_marked"] and "sim-kiosk" in rows[0]["d"]


async def test_hearing_prompts_are_counted_per_kind_and_kiosk_for_izleme(pod_factory):
    made = case(IdentityGenerator(seed=3961), "dahiliye", age=50, sex="F")
    pod = pod_factory(made)
    sid, _ = await pod.begin(made.person.tc)
    for kind in ("far", "far", "noisy"):
        r = await pod.client.post(f"/api/v1/sessions/{sid}/hearing", json={"kind": kind})
        assert r.status_code == 202 and r.json() == {"counted": True}, r.text
    assert (
        await pod.client.post(f"/api/v1/sessions/{sid}/hearing", json={"kind": "loud"})
    ).status_code == 422
    found = await pod.fetch(
        "SELECT series, sum(n)::int AS n FROM metric_rollup WHERE metric = 'hearing' GROUP BY series"
    )
    counts = {r["series"]: r["n"] for r in found}
    assert counts["far"] == 2 and counts["noisy"] == 1
    per_kiosk = {s: n for s, n in counts.items() if "|" in s}
    assert sum(per_kiosk.values()) == 3 and len({s.split("|")[1] for s in per_kiosk}) == 1
    # No address: the kiosk is a short tag.
    assert all("." not in s.split("|")[1] for s in per_kiosk)
    now = datetime.now(UTC)
    async with pod.services.sessionmaker() as db:
        doc = await metric_rollup.series(
            db,
            "hearing",
            now - timedelta(hours=2),
            now + timedelta(minutes=1),
            3600,
            ["far", "close", "noisy", "unclear"],
        )
    assert {s["series"]: s["summary"] for s in doc["series"]}["far"] == 2


def test_the_kiosk_tag_never_keeps_an_address():
    assert hearing_events.kiosk_tag("device:0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0d") == "0193d2c4"
    assert hearing_events.kiosk_tag("tunnel:kiosk-one-0123456789") == "kiosk-one-0123456789"
    tag = hearing_events.kiosk_tag("addr:192.0.2.10")
    assert len(tag) == 8 and "192" not in tag
