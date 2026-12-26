"""The "Olay akışı" card on the pod (on-site report: ``http_404``): ``GET /admin/v1/events`` gives the card's
shape from the admin audit chain, newest first over 24 hours, with no actor, detail value or visit access."""

from __future__ import annotations

from contextlib import aclosing
from datetime import timedelta

import pytest

from onvizit_api import audit
from onvizit_api.canonical import utcnow
from tests.conftest import client_for
from tests.test_admin_accounts import _add, _first_login, _operator
from tests.test_local_auth import _onprem_app, _session

pytestmark = pytest.mark.integration


async def _write(app, stream: str, action: str, target_type: str, target_id: str, **details) -> None:
    async with app.state.services.sessionmaker() as db, db.begin():
        await audit.write(
            db,
            stream,
            actor_sub="op-1",
            actor_realm="ops",
            action=action,
            target_type=target_type,
            target_id=target_id,
            details=details,
        )


async def test_the_card_reads_the_audit_chain_without_actors_or_values(app_factory, monkeypatch):
    app, clock = _onprem_app(app_factory)
    c, h, _ = await _operator(app, clock)
    await _write(app, audit.ADMIN, "settings.update", "runtime_setting", "tts.wire", value="template")
    await _write(app, audit.ADMIN, "forms.activate", "department_form", "33", department="kardiyoloji")
    await _write(app, audit.ADMIN, "action.expired", "ops", "0193b0d2-aaaa-7bbb-8ccc-1234567890ab")
    await _write(app, audit.ADMIN, "red.acknowledged", "session", "0193b0d2-bbbb-7bbb-8ccc-1234567890ab")
    await _write(app, audit.DATA_ACCESS, "session.records_viewed", "session", "s-1")
    with monkeypatch.context() as m:  # the chain is append-only: the old row is written in the past
        m.setattr(audit, "utcnow", lambda: utcnow() - timedelta(hours=25))
        await _write(app, audit.ADMIN, "settings.update", "runtime_setting", "old")
    async with aclosing(c):
        r = await c.get("/admin/v1/events?limit=50")
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["source"] == "audit" and body["updated_at"]
        mine = [
            e
            for e in body["data"]
            if e["event"] in ("settings.update", "forms.activate", "action.expired", "red.acknowledged")
        ]
        assert [e["event"] for e in mine] == [
            "red.acknowledged",
            "action.expired",
            "forms.activate",
            "settings.update",
        ]
        by = {e["event"]: e for e in mine}
        assert by["settings.update"] == {
            "at": by["settings.update"]["at"],
            "event": "settings.update",
            "level": "info",
            "text_tr": "Ayar değiştirildi",
            "department": None,
            "service": "api",
            "ref": {},
        }
        assert by["forms.activate"]["department"] == "kardiyoloji"
        assert by["action.expired"]["level"] == "warning"
        assert by["action.expired"]["ref"] == {"action_id": "0193b0d2-aaaa-7bbb-8ccc-1234567890ab"}
        assert by["red.acknowledged"]["level"] == "alarm" and by["red.acknowledged"]["ref"] == {}
        text = r.text
        for hidden in ("op-1", "template", "tts.wire", "session.records_viewed", "s-1", '"old"'):
            assert hidden not in text, hidden
        safety = (await c.get("/admin/v1/events?topic=safety")).json()["data"]
        assert [e["event"] for e in safety] == ["red.acknowledged"]
        assert len((await c.get("/admin/v1/events?limit=1")).json()["data"]) == 1
        assert (await c.get("/admin/v1/events?limit=0")).status_code == 422
        assert (await c.get("/admin/v1/events?topic=Bad!")).status_code == 422
        one_time = (await _add(c, h, "kayit-e", "records_viewer")).json()["one_time_password"]
    secret = await _first_login(app, clock, "kayit-e", one_time)
    viewer, _ = await _session(app, clock, secret, "kayit-e")
    async with aclosing(viewer):
        assert (await viewer.get("/admin/v1/events")).status_code == 200
    async with client_for(app) as anonymous:
        assert (await anonymous.get("/admin/v1/events")).status_code == 401
