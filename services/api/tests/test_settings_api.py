"""RB-11: runtime settings are read and changed from the admin panel with no redeploy, each change in the
audit log; inference pulls them; the booth reads its presentation subset.

Accounts are work aliases made up for the tests; no patient data is involved anywhere here.
"""

from __future__ import annotations

import asyncio
import json
import logging
from contextlib import aclosing
from typing import Any

import asyncpg
import httpx
import pytest
from alembic import command

from onvizit_api import settings_registry as reg
from onvizit_api import settings_store
from onvizit_api.db import alembic_config
from tests.conftest import INFERENCE_TOKEN, INTERNAL_TOKEN, WEB_TOKEN, client_for
from tests.test_local_auth import (
    NEW_PASSWORD,
    ORIGIN,
    _code,
    _enrol,
    _login,
    _onprem_app,
    _provision,
    _rows,
    _session,
)

pytestmark = pytest.mark.integration
INFERENCE = {"Authorization": f"Bearer {INFERENCE_TOKEN}"}
SECRET_ADDRESS = "http://kullanici:gizli-parola@127.0.0.1:8790/v1"
TABLES = {"runtime_settings", "runtime_settings_history"}


@pytest.fixture
def pod(app_factory):
    return _onprem_app(app_factory)


async def _operator(pod) -> tuple[httpx.AsyncClient, dict[str, str]]:
    app, clock = pod
    secret = await _enrol(app, clock)
    c, csrf = await _session(app, clock, secret)
    return c, {"Origin": ORIGIN, "X-CSRF": csrf}


async def _put(
    c: httpx.AsyncClient, h: dict[str, str], key: str, value: Any, version: int | None, **body: Any
):
    headers = dict(h) if version is None else {**h, "If-Match": str(version)}
    return await c.put(f"/admin/v1/settings/{key}", json={"value": value, **body}, headers=headers)


def _code_of(r: httpx.Response) -> tuple[int, str]:
    return r.status_code, r.json()["error"]["code"]


# --- read ---------------------------------------------------------------------------------------------


async def test_fresh_install_returns_every_key_at_its_default(pod):
    c, _ = await _operator(pod)
    async with aclosing(c):
        r = await c.get("/admin/v1/settings")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["version"] == 0
    assert body["values"] == reg.defaults()
    assert body["changed"] == []
    items = {i["key"]: i for i in body["items"]}
    assert set(items) == set(reg.REGISTRY)
    assert items["model.max_parallel"] == {
        "key": "model.max_parallel",
        "type": "integer",
        "bounds": "1–256",
        "default": 64,
        "page": "Settings › Model",
        "takes_effect": "live",
        "applied_by": "inference",
        "editable": True,
        "last_probe": None,
    }
    # Applied by a restart through the supervisor, which this API cannot do yet: shown, not editable.
    assert items["access.booth_port"]["editable"] is False
    assert items["database.host"]["editable"] is False
    assert r.headers["cache-control"] == "no-store"


async def test_settings_need_a_signed_in_admin(pod):
    app, _ = pod
    async with client_for(app) as c:
        assert (await c.get("/admin/v1/settings")).status_code == 401
        r = await c.put(
            "/admin/v1/settings/model.max_parallel", json={"value": 8}, headers={"Origin": ORIGIN}
        )
        assert r.status_code == 401


async def test_an_auditor_reads_but_does_not_change(pod, raw_dsn):
    app, clock = pod
    one_time = await _provision(app, "denetci-a", ("auditor",))
    async with client_for(app) as c:
        r = await _login(c, "denetci-a", one_time)
        h = {"Origin": ORIGIN, "X-CSRF": r.json()["csrf_token"]}
        secret = (await c.post("/admin/v1/auth/first-login/begin", headers=h)).json()["totp_secret"]
        r = await c.post(
            "/admin/v1/auth/first-login/complete",
            json={"new_password": NEW_PASSWORD, "code": _code(secret, clock)},
            headers=h,
        )
        h["X-CSRF"] = r.json()["csrf_token"]
        assert (await c.get("/admin/v1/settings")).status_code == 200
        assert _code_of(await _put(c, h, "model.max_parallel", 8, 0)) == (403, "forbidden")
    assert await _rows(raw_dsn, "SELECT 1 FROM runtime_settings") == []


# --- change -------------------------------------------------------------------------------------------


async def test_a_change_is_stored_versioned_audited_and_served_with_no_restart(pod, raw_dsn):
    app, _ = pod
    c, h = await _operator(pod)
    async with aclosing(c):
        r = await _put(c, h, "model.max_parallel", 128, 0)
        assert r.status_code == 200, r.text
        assert r.json() == {"key": "model.max_parallel", "value": 128, "version": 1}
        r = await _put(c, h, "colleague.mode", "off", 1)
        assert r.json() == {"key": "colleague.mode", "value": "off", "version": 2}
        body = (await c.get("/admin/v1/settings")).json()
        assert body["version"] == 2
        assert body["values"]["model.max_parallel"] == 128
        assert body["values"]["colleague.mode"] == "off"
        assert body["values"]["model.background_reserve"] == 16  # untouched keys keep their default
        who = (await c.get("/admin/v1/auth/session")).json()["sub"]
        # What inference pulls: the same values, without signing in to the panel.
        pulled = await c.get("/internal/settings", headers=INFERENCE)
        assert pulled.status_code == 200
        assert pulled.json()["version"] == 2
        assert pulled.json()["values"]["model.max_parallel"] == 128
        assert pulled.json()["changed"] == ["colleague.mode", "model.max_parallel"]

    history = await _rows(raw_dsn, "SELECT * FROM runtime_settings_history ORDER BY version")
    assert [(r["version"], r["key"], r["old_value"], r["new_value"], r["forced"]) for r in history] == [
        (1, "model.max_parallel", "64", "128", False),
        # Owner request 2026-12-23 ("video and voice for Viva and Vida"): colleague.mode defaults to video.
        (2, "colleague.mode", '"video"', '"off"', False),
    ]
    assert {r["changed_by"] for r in history} == {who}
    audit = await _rows(raw_dsn, "SELECT * FROM audit_log WHERE action = 'settings.update' ORDER BY id")
    assert [(a["stream"], a["target_type"], a["target_id"], a["actor_sub"]) for a in audit] == [
        ("admin_audit.v1", "runtime_setting", "model.max_parallel", who),
        ("admin_audit.v1", "runtime_setting", "colleague.mode", who),
    ]
    details = json.loads(audit[0]["details"])
    assert (details["old"], details["new"], details["version"], details["forced"]) == (64, 128, 1, False)
    assert details["takes_effect"] == "live" and details["applied_by"] == "inference"


async def test_version_conflict_and_missing_version(pod, raw_dsn):
    c, h = await _operator(pod)
    async with aclosing(c):
        assert (await _put(c, h, "tts.voice", "ses-1", 0)).status_code == 200
        # A second panel still holds version 0.
        assert _code_of(await _put(c, h, "tts.voice", "ses-2", 0)) == (409, "version_conflict")
        assert _code_of(await _put(c, h, "tts.voice", "ses-2", None)) == (428, "version_required")
        r = await c.put(
            "/admin/v1/settings/tts.voice", json={"value": "ses-2"}, headers={**h, "If-Match": "abc"}
        )
        assert _code_of(r) == (428, "version_required")
        assert (await c.get("/admin/v1/settings")).json()["values"]["tts.voice"] == "ses-1"
    assert len(await _rows(raw_dsn, "SELECT 1 FROM runtime_settings_history")) == 1


async def test_two_panels_saving_at_once_get_one_winner(pod):
    c, h = await _operator(pod)
    async with aclosing(c):
        results = await asyncio.gather(*[_put(c, h, "tts.voice", f"ses-{i}", 0) for i in range(4)])
        assert sorted(r.status_code for r in results) == [200, 409, 409, 409]


async def test_unknown_key_and_out_of_bounds_leave_the_old_value(pod, raw_dsn):
    c, h = await _operator(pod)
    async with aclosing(c):
        assert _code_of(await _put(c, h, "model.temperature", 1, 0)) == (404, "unknown_key")
        assert _code_of(await _put(c, h, "model.max_parallel", 257, 0)) == (422, "out_of_bounds")
        assert _code_of(await _put(c, h, "model.max_parallel", "64", 0)) == (422, "out_of_bounds")
        assert _code_of(await _put(c, h, "voice.rate_default", 1.7, 0)) == (422, "out_of_bounds")
        assert _code_of(await _put(c, h, "model.base_url", "https://api.example.com/v1", 0)) == (
            422,
            "out_of_bounds",
        )
        # A rule that spans keys is checked against what is stored now, not against the defaults.
        assert (await _put(c, h, "voice.rate_max", 2.0, 0)).status_code == 200
        assert (await _put(c, h, "voice.rate_default", 1.7, 1)).status_code == 200
        assert _code_of(await _put(c, h, "voice.rate_max", 1.6, 2)) == (422, "out_of_bounds")
        body = (await c.get("/admin/v1/settings")).json()
        assert (body["version"], body["values"]["model.max_parallel"]) == (2, 64)
        assert r"out_of_bounds" in (await _put(c, h, "model.max_parallel", 0, 2)).text
    assert len(await _rows(raw_dsn, "SELECT 1 FROM runtime_settings_history")) == 2


async def test_a_voice_of_the_other_sex_is_refused_with_the_reason_and_nothing_stored(pod, raw_dsn):
    """Owner decision 164: Vida is male, so Viva's female voice is refused for him; the panel says why."""
    c, h = await _operator(pod)
    async with aclosing(c):
        r = await _put(c, h, "voices.vida.cloud_voice_id", "NNn9dv8zq2kUo7d3JSGG", 0)
        assert _code_of(r) == (422, "out_of_bounds")
        message = r.json()["error"]["message_tr"]
        assert message.startswith("Vida erkek bir karakter") and message.endswith("Önceki değer korundu.")
        assert (await _put(c, h, "voices.vida.cloud_voice_id", "unlistedMaleVoice", 0)).status_code == 200
        body = (await c.get("/admin/v1/settings")).json()
        assert body["values"]["voices.vida.cloud_voice_id"] == "unlistedMaleVoice"
    assert len(await _rows(raw_dsn, "SELECT 1 FROM runtime_settings_history")) == 1


async def test_keys_applied_by_a_restart_are_not_changed_from_the_table(pod, raw_dsn):
    c, h = await _operator(pod)
    async with aclosing(c):
        for key, value in (
            ("access.booth_port", 9443),
            ("database.host", "10.0.0.5"),
            ("access.scheme", "http"),
        ):
            assert _code_of(await _put(c, h, key, value, 0)) == (409, "restart_apply_unavailable")
        # The scheme shown is the one the bootstrap file gave this process.
        assert (await c.get("/admin/v1/settings")).json()["values"]["access.scheme"] == "https"
    assert await _rows(raw_dsn, "SELECT 1 FROM runtime_settings") == []


async def test_saving_the_same_value_changes_nothing(pod, raw_dsn):
    c, h = await _operator(pod)
    async with aclosing(c):
        r = await _put(c, h, "pen_sound.volume", reg.defaults()["pen_sound.volume"], 0)
        assert r.status_code == 200 and r.json()["version"] == 0
        # Changing a key twice keeps one row for it and two in the history.
        assert (await _put(c, h, "pen_sound.volume", 0.3, 0)).json()["version"] == 1
        assert (await _put(c, h, "pen_sound.volume", 0.1, 1)).json()["version"] == 2
        assert (await _put(c, h, "pen_sound.volume", 0.1, 2)).json()["version"] == 2
    rows = await _rows(raw_dsn, "SELECT key, value, version FROM runtime_settings")
    assert [(r["key"], r["value"], r["version"]) for r in rows] == [("pen_sound.volume", "0.1", 2)]
    assert len(await _rows(raw_dsn, "SELECT 1 FROM runtime_settings_history")) == 2


async def test_an_address_is_audited_and_logged_by_host_only(pod, raw_dsn, caplog):
    c, h = await _operator(pod)
    with caplog.at_level(logging.DEBUG):
        async with aclosing(c):
            # Credentials in an address are refused outright: a key belongs in a secret, not in a URL.
            assert _code_of(await _put(c, h, "model.base_url", SECRET_ADDRESS, 0)) == (422, "out_of_bounds")
            r = await _put(c, h, "stt.url", "http://10.1.2.3:9000/v1/transcribe?mode=x", 0)
            assert r.status_code == 200, r.text
    rows = await _rows(raw_dsn, "SELECT details::text AS d FROM audit_log WHERE action = 'settings.update'")
    assert len(rows) == 1
    assert '"new": "10.1.2.3:9000"' in rows[0]["d"]
    assert "transcribe" not in rows[0]["d"]
    logged = " ".join(rec.getMessage() + str(rec.__dict__) for rec in caplog.records)
    assert "gizli-parola" not in logged and "transcribe" not in logged


async def test_the_history_is_write_once(pod, raw_dsn):
    c, h = await _operator(pod)
    async with aclosing(c):
        assert (await _put(c, h, "icd.seats", 5, 0)).status_code == 200
    conn = await asyncpg.connect(raw_dsn)
    try:
        for sql in (
            "UPDATE runtime_settings_history SET new_value = '9'",
            "DELETE FROM runtime_settings_history",
            "TRUNCATE runtime_settings_history",
        ):
            with pytest.raises(asyncpg.PostgresError):
                await conn.execute(sql)
    finally:
        await conn.close()


async def test_a_stored_value_that_no_longer_fits_falls_back_to_the_default(pod, raw_dsn):
    """Bounds can tighten between releases; a row written under the old bounds must not break a read."""
    app, _ = pod
    conn = await asyncpg.connect(raw_dsn)
    try:
        await conn.execute(
            "INSERT INTO runtime_settings (key, value, version, updated_at, updated_by)"
            " VALUES ('model.max_parallel', '9999', 1, now(), 'test'), ('gone.key', '1', 2, now(), 'test')"
        )
    finally:
        await conn.close()
    svc = app.state.services
    async with svc.sessionmaker() as db:
        snap = await settings_store.snapshot(db)
    assert snap.values["model.max_parallel"] == 64
    assert "gone.key" not in snap.values
    assert snap.changed == ()
    assert snap.version == 2


# --- the other readers --------------------------------------------------------------------------------


async def test_internal_settings_need_an_internal_token(pod):
    app, _ = pod
    async with client_for(app) as c:
        assert (await c.get("/internal/settings")).status_code == 401
        assert (
            await c.get("/internal/settings", headers={"Authorization": f"Bearer {WEB_TOKEN}"})
        ).status_code == 403
        for token in (INFERENCE_TOKEN, INTERNAL_TOKEN):
            r = await c.get("/internal/settings", headers={"Authorization": f"Bearer {token}"})
            assert r.status_code == 200
            assert r.json() == {"version": 0, "values": reg.defaults(), "changed": []}


async def test_the_booth_reads_its_presentation_and_nothing_else(pod):
    c, h = await _operator(pod)
    async with aclosing(c):
        assert (await _put(c, h, "colleague.name", "Deniz", 0)).status_code == 200
        assert (await _put(c, h, "pen_sound.enabled", False, 1)).status_code == 200
        assert (await _put(c, h, "voice.rate_default", 1.0, 2)).status_code == 200
    app, _ = pod
    async with client_for(app) as booth:  # no admin session
        r = await booth.get("/api/v1/booth/presentation")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["version"] == 3
    # colleague.mode keeps its default, video (owner request 2026-12-23).
    assert body["colleague"]["name"] == "Deniz" and body["colleague"]["mode"] == "video"
    assert len(body["host"]["intro_lines"]) == 3 and "Deniz" in body["host"]["intro_lines"][2]
    assert body["pen_sound"]["enabled"] is False
    assert body["voice"]["rate_default"] == 1.0
    assert body["ui"] == {"mode": "stage"}
    assert body["celebrations"] == {"level": "subtle"}
    # Research capture is offered only when switched on in the panel (off by default).
    assert body["research"] == {"enabled": False}
    # Owner decisions 103, 104: the off-screen character's caption name.
    assert body["vela"] == {"name": "Vela"}
    # RB-57: the "report a problem" control, on by default (its texts are signed, owner decision 121).
    assert body["reports"] == {"enabled": True}
    # RB-51/68: the tap animations (on by default for v1.0.0) and the patient's starting sizes.
    sizes = {"text_size_default": "normal", "icon_size_default": "normal"}
    assert body["stage"] == {"icon_animations": True} | sizes
    # The profile picks the booth's legal texts (issue #271 items 4 and 5): the pod says it is on-prem.
    assert body["deployment"] == "onprem"
    # The hearing hint and lines: signed (owner decision 162), on by default.
    assert body["hearing"] == {"prompts": True}
    assert set(body) == {
        "hearing",
        "stage",
        "reports",
        "version",
        "deployment",
        "host",
        # Viva's and the colleague's lines in en/ar/ru (decision 144): text only, no address.
        "languages",
        "colleague",
        "voice",
        "vela",
        "mascot",
        "pen_sound",
        "ui",
        "celebrations",
        "research",
        "booth",
        "readback",
        "options",
    }
    assert set(body["languages"]) == {"en", "ar", "ru"}
    assert "127.0.0.1" not in r.text  # no endpoint address reaches the booth


async def test_cloud_profile_has_no_settings_panel_and_no_booth_presentation(app_factory):
    app = app_factory()
    async with client_for(app) as c:
        assert (await c.get("/admin/v1/settings")).status_code == 404
        assert (await c.get("/api/v1/booth/presentation")).status_code == 404


# --- migration ----------------------------------------------------------------------------------------


def test_0011_round_trip_leaves_the_other_tables_alone(db_url, raw_dsn):
    def tables() -> set[str]:
        rows = asyncio.run(_rows(raw_dsn, "SELECT tablename FROM pg_tables WHERE schemaname='public'"))
        return {r["tablename"] for r in rows}

    cfg = alembic_config(db_url)
    command.downgrade(cfg, "0011_runtime_settings")  # this test is about this revision alone
    before = tables()
    assert TABLES <= before
    command.downgrade(cfg, "0010")
    assert tables() == before - TABLES
    command.upgrade(cfg, "0011_runtime_settings")
    command.upgrade(cfg, "head")
    assert TABLES <= tables()


async def test_settings_read_carries_machine_readable_limits_for_the_panel(pod):
    c, _ = await _operator(pod)
    async with aclosing(c):
        body = (await c.get("/admin/v1/settings")).json()
    limits = body["limits"]
    assert set(limits) == set(reg.REGISTRY)
    assert limits["model.max_parallel"] == {"type": "integer", "minimum": 1, "maximum": 256}
    assert limits["colleague.mode"] == {"enum": ["video", "voice_only", "off"]}
    assert limits["voice.rate_default"] == {"type": "number", "minimum": 0.5, "maximum": 2.0}
    assert all("default" not in v for v in limits.values())


async def test_a_model_name_off_a_set_allow_list_is_refused_with_a_clear_message(pod, raw_dsn):
    """Site P0 2026-12-23: no built-in name; the allow list is optional, and once set it is kept."""
    c, h = await _operator(pod)
    async with aclosing(c):
        values = (await c.get("/admin/v1/settings")).json()["values"]
        assert values["model.name"] == "" and values["model.allowed_names"] == []
        assert (await _put(c, h, "model.name", "test-model-a", 0)).status_code == 200  # no list: any name
        assert (await _put(c, h, "model.allowed_names", ["test-model-b"], 1)).status_code == 200
        refused = await _put(c, h, "model.name", "test-model-c", 2)
        assert _code_of(refused) == (422, "model_not_allowed")
        assert "model.allowed_names" in refused.json()["error"]["message_tr"]
        assert (await _put(c, h, "model.name", "test-model-b", 2)).status_code == 200
        assert (await c.get("/admin/v1/settings")).json()["values"]["model.name"] == "test-model-b"


async def test_the_extra_body_is_stored_whole_and_audited_with_its_secrets_hidden(pod, raw_dsn, caplog):
    c, h = await _operator(pod)
    body = {"chat_template_kwargs": {"enable_thinking": False}, "api_key": "gizli-anahtar"}
    with caplog.at_level(logging.DEBUG):
        async with aclosing(c):
            assert _code_of(await _put(c, h, "model.extra_body", {"model": "x"}, 0)) == (422, "out_of_bounds")
            assert (await _put(c, h, "model.extra_body", body, 0)).status_code == 200
            served = (await c.get("/internal/settings", headers=INFERENCE)).json()["values"]
            assert served["model.extra_body"] == body  # the speech service gets it whole
    rows = await _rows(raw_dsn, "SELECT details::text AS d FROM audit_log WHERE action = 'settings.update'")
    assert len(rows) == 1 and "gizli-anahtar" not in rows[0]["d"] and '"api_key": "***"' in rows[0]["d"]
    logged = " ".join(rec.getMessage() + str(rec.__dict__) for rec in caplog.records)
    assert "gizli-anahtar" not in logged
