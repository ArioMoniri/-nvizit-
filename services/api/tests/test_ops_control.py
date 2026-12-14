"""Ops panel control: model lines from inference config, usage stats from Postgres, GPU ledger and
policy, write-only provider keys in OpenBao and four-eyes stats resets."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import asyncpg
import pytest

from onvizit_api import ops_control
from onvizit_api.vault import ProviderKeyStore
from tests.conftest import INFERENCE, INTERNAL, ops_headers

pytestmark = pytest.mark.integration

# A low-entropy stand-in built at runtime: never a real key, and not shaped like one.
KEY = "-".join(["fake", "provider", "value", "aaaa"])
LINES = [
    {
        "lane": "extraction",
        "provider": "lambda_managed",
        "endpoint_host": "managed:lambda",
        "model": "served-llm",
        "timeout_ms": 20000,
        "enabled": True,
    },
    {
        "lane": "tts",
        "provider": "elevenlabs",
        "endpoint_host": "api.elevenlabs.io",
        "model": "eleven_v4",
        "timeout_ms": 10000,
        "enabled": True,
    },
    {
        "lane": "stt",
        "provider": "elevenlabs",
        "endpoint_host": "api.elevenlabs.io",
        "model": "scribe_v2_realtime",
        "timeout_ms": 30000,
        "enabled": True,
    },
]


class FakeInvalidPathError(Exception):
    """hvac raises ``InvalidPath`` for a missing KV path; only the class name is used."""


FakeInvalidPathError.__name__ = "InvalidPath"


class FakeKv:
    """In-memory OpenBao KV v2 (hvac ``secrets.kv.v2`` surface used by ProviderKeyStore)."""

    def __init__(self) -> None:
        self.data: dict[str, dict[str, Any]] = {}
        self.meta: dict[str, dict[str, Any]] = {}
        self.fail = False

    def create_or_update_secret(self, path: str, secret: dict[str, Any], mount_point: str) -> None:
        if self.fail:
            raise ConnectionError("down")
        self.data[path] = dict(secret)
        m = self.meta.setdefault(path, {"current_version": 0, "custom_metadata": None})
        m["current_version"] += 1
        m["updated_time"] = "2026-12-14T10:00:00Z"

    def read_secret_version(self, path: str, mount_point: str, raise_on_deleted_version: bool) -> Any:
        if path not in self.data:
            raise FakeInvalidPathError
        return {"data": {"data": self.data[path]}}

    def update_metadata(self, path: str, custom_metadata: dict[str, str], mount_point: str) -> None:
        self.meta[path]["custom_metadata"] = custom_metadata

    def delete_metadata_and_all_versions(self, path: str, mount_point: str) -> None:
        self.data.pop(path, None)
        self.meta.pop(path, None)

    def read_secret_metadata(self, path: str, mount_point: str) -> Any:
        if path not in self.meta:
            raise FakeInvalidPathError
        return {"data": self.meta[path]}


class FakeHvac:
    def __init__(self) -> None:
        self.kv = FakeKv()

        class _V2:
            v2 = self.kv

        class _Secrets:
            kv = _V2

        self.secrets = _Secrets


async def _approve(client, issuer, action_id: str) -> Any:
    bob = ops_headers(issuer, "bob", ["platform_operator"], cred="key-bob")
    return await client.post(f"/internal/ops/actions/{action_id}/approve", headers=bob)


def _alice(issuer) -> dict[str, str]:
    return ops_headers(issuer, "alice", ["platform_operator"], cred="key-alice")


async def _medlog(client, lane: str, outcome: str, latency: int) -> None:
    r = await client.post(
        "/internal/medlog",
        json={
            "run_id": str(uuid.uuid4()),
            "lane": lane,
            "outcome": outcome,
            "model_id": "served-llm",
            "model_version": "v1",
            "input_ref": "sha256:" + "a" * 64,
            "output_ref": "sha256:" + "b" * 64,
            "schema_valid": outcome == "ok",
            "latency_ms": latency,
        },
        headers=INFERENCE,
    )
    assert r.status_code == 201, r.text


async def _sql(dsn: str, sql: str, *args: Any) -> Any:
    conn = await asyncpg.connect(dsn)
    try:
        return await conn.fetch(sql, *args)
    finally:
        await conn.close()


async def test_inference_registers_its_configured_lines(client):
    assert (
        await client.post("/internal/models/lines", json={"lines": LINES}, headers=INTERNAL)
    ).status_code == 403
    r = await client.post("/internal/models/lines", json={"lines": LINES}, headers=INFERENCE)
    assert r.status_code == 201 and r.json() == {"registered": 3}
    # A URL (scheme, credentials, path) is refused: hosts only.
    bad = {**LINES[1], "endpoint_host": "https://user:pw@api.elevenlabs.io/v1"}
    assert (
        await client.post("/internal/models/lines", json={"lines": [bad]}, headers=INFERENCE)
    ).status_code == 422
    body = (await client.get("/internal/ops/model-lines", headers=INTERNAL)).json()
    assert body["source"] == "event_store"
    lines = {line["lane"]: line for line in body["data"]["lines"]}
    assert set(lines) == {"extraction", "tts", "stt"}
    assert lines["tts"]["provider"] == "elevenlabs" and lines["tts"]["endpoint_host"] == "api.elevenlabs.io"
    assert lines["tts"]["timeout_ms"] == 10000 and lines["tts"]["source"] == "config"
    assert lines["tts"]["status"] == "idle" and lines["tts"]["last_used_at"] is None
    assert lines["tts"]["usage"]["24h"] == {"calls": 0, "errors": 0, "p95_ms": None}
    # The inference registry read (operator overrides) does not echo the registered config back.
    assert (await client.get("/internal/models", headers=INFERENCE)).json() == []
    # Re-registration (restart) updates in place.
    changed = [{**LINES[1], "timeout_ms": 12000}]
    await client.post("/internal/models/lines", json={"lines": changed}, headers=INFERENCE)
    lines = {
        x["lane"]: x
        for x in (await client.get("/internal/ops/model-lines", headers=INTERNAL)).json()["data"]["lines"]
    }
    assert lines["tts"]["timeout_ms"] == 12000 and len(lines) == 3


async def test_model_usage_windows_from_medlog_and_usage_events(client, raw_dsn):
    await client.post("/internal/models/lines", json={"lines": LINES}, headers=INFERENCE)
    for latency in (100, 200, 300):
        await _medlog(client, "extraction", "ok", latency)
    await _medlog(client, "extraction", "timeout", 5000)
    old = datetime.now(UTC) - timedelta(days=2)
    await _sql(
        raw_dsn,
        "INSERT INTO medlog (run_id, stage, lane, model_id, model_version, input_ref, schema_valid,"
        " latency_ms, created_at, prev_hash, hash) VALUES ($1, 'validated', 'extraction', 'm', 'v', 'i',"
        " true, 50, $2, $3, $4)",
        uuid.uuid4(),
        old,
        "0" * 64,
        "1" * 64,
    )
    now = datetime.now(UTC).isoformat()
    r = await client.post(
        "/internal/usage",
        json={
            "events": [
                {"line": "tts", "outcome": "ok", "latency_ms": 900, "characters": 42, "at": now},
                {"line": "tts", "outcome": "http_429", "latency_ms": 100, "characters": 0, "at": now},
            ]
        },
        headers=INFERENCE,
    )
    assert r.status_code == 201
    lines = {
        x["lane"]: x
        for x in (await client.get("/internal/ops/model-lines", headers=INTERNAL)).json()["data"]["lines"]
    }
    ext = lines["extraction"]
    assert ext["usage"]["1h"]["calls"] == 4 and ext["usage"]["1h"]["errors"] == 1
    assert ext["usage"]["7d"]["calls"] == 5
    assert ext["usage"]["1h"]["p95_ms"] == pytest.approx(4295.0)
    assert ext["status"] == "errors" and ext["last_used_at"] is not None
    tts = lines["tts"]
    assert tts["usage"]["24h"] == {"calls": 2, "errors": 1, "p95_ms": pytest.approx(860.0)}
    voice = (await client.get("/internal/ops/voice/usage", headers=INTERNAL)).json()["data"]
    assert voice["total_characters"] == 42 and voice["total_clips"] == 1
    assert voice["by_day"][-1]["errors"] == 1 and voice["reset"] is None
    # Usage from outside the accepted window is refused.
    stale = (datetime.now(UTC) - timedelta(days=9)).isoformat()
    ev = {"line": "tts", "outcome": "ok", "characters": 1, "at": stale}
    assert (await client.post("/internal/usage", json={"events": [ev]}, headers=INFERENCE)).status_code == 422


async def test_stats_reset_is_four_eyes_and_keeps_raw_rows(client, issuer, raw_dsn):
    await client.post("/internal/models/lines", json={"lines": LINES}, headers=INFERENCE)
    await _medlog(client, "extraction", "ok", 120)
    body = {"kind": "stats.reset", "target": "models", "payload": {}}
    assert (
        await client.post(
            "/internal/ops/actions", json={**body, "target": "everything"}, headers=_alice(issuer)
        )
    ).status_code == 422
    r = await client.post("/internal/ops/actions", json=body, headers=_alice(issuer))
    assert r.status_code == 202
    pending = (await client.get("/internal/ops/actions/pending", headers=INTERNAL)).json()
    assert pending[0]["summary_tr"] == "İstatistikleri sıfırla: Modeller"
    same = await client.post(f"/internal/ops/actions/{r.json()['action_id']}/approve", headers=_alice(issuer))
    assert same.status_code == 403
    assert (await _approve(client, issuer, r.json()["action_id"])).status_code == 200
    data = (await client.get("/internal/ops/model-lines", headers=INTERNAL)).json()["data"]
    ext = {x["lane"]: x for x in data["lines"]}["extraction"]
    assert ext["usage"]["7d"]["calls"] == 0 and ext["last_used_at"] is None
    assert data["reset"]["requested_by"] == "alice" and data["reset"]["approved_by"] == "bob"
    resets = (await client.get("/internal/ops/stats/resets", headers=INTERNAL)).json()["data"]
    assert resets["models"]["reset_at"] and resets["gpu"] is None
    # Raw MEDLOG rows and the audit chain stay.
    assert (await _sql(raw_dsn, "SELECT count(*) AS n FROM medlog"))[0]["n"] == 3
    actions = [r["action"] for r in await _sql(raw_dsn, "SELECT action FROM audit_log ORDER BY id")]
    assert actions[-3:] == ["action.requested", "action.approved", "action.executed"]
    await _medlog(client, "extraction", "ok", 80)
    ext = {
        x["lane"]: x
        for x in (await client.get("/internal/ops/model-lines", headers=INTERNAL)).json()["data"]["lines"]
    }
    assert ext["extraction"]["usage"]["1h"]["calls"] == 1


async def test_gpu_usage_ledger_is_idempotent_and_persistent(client, issuer):
    rid = str(uuid.uuid4())
    today = datetime.now(ops_control.TZ).date().isoformat()
    report = {
        "report_id": rid,
        "day": today,
        "runtime_s": 1800.0,
        "cost_cents": 64.5,
        "instance_type": "gpu_1x_a10",
    }
    assert (await client.post("/internal/gpu/usage", json=report, headers=INTERNAL)).status_code == 403
    first = await client.post("/internal/gpu/usage", json=report, headers=INFERENCE)
    again = await client.post("/internal/gpu/usage", json=report, headers=INFERENCE)
    assert first.json() == {"created": True} and again.json() == {"created": False}
    other = {**report, "report_id": str(uuid.uuid4()), "runtime_s": 1800.0, "cost_cents": 64.5}
    await client.post("/internal/gpu/usage", json=other, headers=INFERENCE)
    data = (await client.get("/internal/ops/gpu/usage", headers=INTERNAL)).json()["data"]
    assert data["today"] == {"hours": 1.0, "cost_usd": 1.29}
    assert data["last_7d"]["hours"] == 1.0 and data["usd_per_hour"] == 1.29
    assert data["policy"]["schedule"] == [] and data["reset"] is None
    r = await client.post(
        "/internal/ops/actions",
        json={"kind": "stats.reset", "target": "gpu", "payload": {}},
        headers=_alice(issuer),
    )
    await _approve(client, issuer, r.json()["action_id"])
    data = (await client.get("/internal/ops/gpu/usage", headers=INTERNAL)).json()["data"]
    assert data["today"] == {"hours": 0.0, "cost_usd": 0.0} and data["reset"]["approved_by"] == "bob"
    # The observed price survives a reset (it is not a counter).
    assert data["usd_per_hour"] == 1.29


async def test_gpu_policy_four_eyes_with_cost_estimate(client, issuer, raw_dsn):
    today = datetime.now(ops_control.TZ).date().isoformat()
    report = {"report_id": str(uuid.uuid4()), "day": today, "runtime_s": 3600.0, "cost_cents": 129.0}
    await client.post("/internal/gpu/usage", json=report, headers=INFERENCE)
    default = (await client.get("/internal/gpu/policy", headers=INFERENCE)).json()
    assert default == {"schedule": None, "idle_minutes": None, "daily_cost_cap_cents": None, "command": None}
    payload = {
        "schedule": [{"days": ["mon", "tue", "wed", "thu", "fri"], "start": "08:00", "end": "17:30"}],
        "idle_minutes": 30,
        "daily_cost_cap_usd": 10,
    }
    bad = {**payload, "schedule": [{"days": ["mon"], "start": "17:00", "end": "08:00"}]}
    action = {"kind": "gpu.policy", "target": "llm_gpu", "payload": bad}
    assert (
        await client.post("/internal/ops/actions", json=action, headers=_alice(issuer))
    ).status_code == 422
    action["payload"] = payload
    r = await client.post("/internal/ops/actions", json=action, headers=_alice(issuer))
    assert r.status_code == 202
    est = r.json()["payload"]["estimate"]
    assert est == {
        "hours_per_week": 47.5,
        "usd_per_hour": 1.29,
        "usd_per_week": 61.27,
        "usd_per_day_max": 10.0,
    }
    pending = (await client.get("/internal/ops/actions/pending", headers=INTERNAL)).json()
    assert pending[0]["summary_tr"] == (
        "GPU takvimi: Pzt,Sal,Çar,Per,Cum 08:00–17:30 · boşta 30 dk · günlük üst sınır $10.00"
        " · tahmini $61.27/hafta (47.5 sa)"
    )
    # Not applied before approval.
    assert (await client.get("/internal/gpu/policy", headers=INFERENCE)).json()["schedule"] is None
    assert (await _approve(client, issuer, r.json()["action_id"])).status_code == 200
    policy = (await client.get("/internal/gpu/policy", headers=INFERENCE)).json()
    assert policy["schedule"] == "mon,tue,wed,thu,fri 08:00-17:30"
    assert policy["idle_minutes"] == 30 and policy["daily_cost_cap_cents"] == 1000
    view = (await client.get("/internal/ops/gpu/usage", headers=INTERNAL)).json()["data"]["policy"]
    assert view["updated_by"] == "alice" and view["daily_cost_cap_usd"] == 10.0
    # Back to the default: an empty schedule and no overrides.
    r = await client.post(
        "/internal/ops/actions",
        json={"kind": "gpu.policy", "target": "llm_gpu", "payload": {"schedule": []}},
        headers=_alice(issuer),
    )
    await _approve(client, issuer, r.json()["action_id"])
    assert (await client.get("/internal/gpu/policy", headers=INFERENCE)).json()["schedule"] is None


async def test_gpu_start_stop_single_admin_audited_and_capped(client, issuer, raw_dsn):
    """Owner decision 2026-12-14: one ops admin may start or stop the GPU alone (no second approver);
    each request is audited with who, when and the estimated cost, and start honours the daily cap."""
    assert (await client.post("/internal/ops/gpu/start", headers=INTERNAL)).status_code in (401, 403)
    auditor = ops_headers(issuer, "carol", ["auditor"], cred="key-carol")
    assert (await client.post("/internal/ops/gpu/start", headers=auditor)).status_code == 403
    assert (await client.post("/internal/ops/gpu/reboot", headers=_alice(issuer))).status_code == 422
    today = datetime.now(ops_control.TZ).date().isoformat()
    report = {"report_id": str(uuid.uuid4()), "day": today, "runtime_s": 3600.0, "cost_cents": 129.0}
    await client.post("/internal/gpu/usage", json=report, headers=INFERENCE)
    r = await client.post("/internal/ops/gpu/start", headers=_alice(issuer))
    assert r.status_code == 202
    body = r.json()
    assert body["kind"] == "start" and body["estimate"] == {
        "usd_per_hour": 1.29,
        "today_cost_usd": 1.29,
        "daily_cost_cap_usd": None,
    }
    # Applied without any approval: the controller sees it at once.
    cmd = (await client.get("/internal/gpu/policy", headers=INFERENCE)).json()["command"]
    assert (cmd["id"], cmd["kind"]) == (body["command_id"], "start")
    assert (await client.post("/internal/ops/gpu/stop", headers=_alice(issuer))).status_code == 202
    cmd = (await client.get("/internal/gpu/policy", headers=INFERENCE)).json()["command"]
    assert cmd["kind"] == "stop"  # the later command supersedes the earlier one
    pending = (await client.get("/internal/ops/actions/pending", headers=INTERNAL)).json()
    assert pending == []
    audits = await _sql(
        raw_dsn,
        "SELECT action, actor_sub, details FROM audit_log WHERE action LIKE 'gpu.%' ORDER BY id",
    )
    assert [(a["action"], a["actor_sub"]) for a in audits] == [("gpu.start", "alice"), ("gpu.stop", "alice")]
    raw = audits[0]["details"]
    details = json.loads(raw) if isinstance(raw, str) else raw
    assert details["estimate"]["usd_per_hour"] == 1.29 and details["command_id"] == body["command_id"]
    r = await client.post(
        f"/internal/gpu/commands/{cmd['id']}/applied", json={"outcome": "draining"}, headers=INFERENCE
    )
    assert r.status_code == 200
    assert (await client.get("/internal/gpu/policy", headers=INFERENCE)).json()["command"] is None
    missing = await client.post(
        f"/internal/gpu/commands/{uuid.uuid4()}/applied", json={"outcome": "x"}, headers=INFERENCE
    )
    assert missing.status_code == 404
    rows = await _sql(raw_dsn, "SELECT kind, outcome FROM gpu_command ORDER BY created_at")
    assert [(r["kind"], r["outcome"]) for r in rows] == [("start", "superseded"), ("stop", "draining")]
    # A stale command (controller down for long) is never applied later.
    await _sql(raw_dsn, "UPDATE gpu_command SET applied_at = NULL, created_at = now() - interval '1 hour'")
    assert (await client.get("/internal/gpu/policy", headers=INFERENCE)).json()["command"] is None
    # Once today's spend reaches the (four-eyes) daily cap, start is refused; stop still works.
    r = await client.post(
        "/internal/ops/actions",
        json={"kind": "gpu.policy", "target": "llm_gpu", "payload": {"daily_cost_cap_usd": 1}},
        headers=_alice(issuer),
    )
    await _approve(client, issuer, r.json()["action_id"])
    refused = await client.post("/internal/ops/gpu/start", headers=_alice(issuer))
    assert refused.status_code == 409 and refused.json()["error"]["code"] == "daily_cost_cap_reached"
    assert (await client.post("/internal/ops/gpu/stop", headers=_alice(issuer))).status_code == 202
    # The old four-eyes kinds are gone.
    old = {"kind": "gpu.start", "target": "llm_gpu", "payload": {}}
    assert (await client.post("/internal/ops/actions", json=old, headers=_alice(issuer))).status_code == 422


async def test_provider_key_is_write_only_four_eyes_and_never_in_postgres(app_factory, issuer, raw_dsn):
    from tests.conftest import client_for

    hvac = FakeHvac()
    app = app_factory()
    app.state.services.provider_keys = ProviderKeyStore(hvac)
    async with client_for(app) as client:
        status = (await client.get("/internal/ops/secrets", headers=INTERNAL)).json()["data"]["providers"]
        assert {p["provider"]: p["set"] for p in status} == {
            "elevenlabs": False,
            "llm": False,
            "lambda": False,
            "glitchtip": False,
        }
        short = await client.post(
            "/internal/ops/secrets/elevenlabs", json={"value": "abc"}, headers=_alice(issuer)
        )
        assert short.status_code == 422 and KEY not in short.text
        viewer = ops_headers(issuer, "carol", ["auditor"], cred="key-carol")
        assert (
            await client.post("/internal/ops/secrets/elevenlabs", json={"value": KEY}, headers=viewer)
        ).status_code == 403
        r = await client.post("/internal/ops/secrets/elevenlabs", json={"value": KEY}, headers=_alice(issuer))
        assert r.status_code == 202 and KEY not in r.text
        action_id = r.json()["action_id"]
        fp = r.json()["payload"]["fingerprint"]
        assert len(fp) == 8 and fp not in KEY
        assert hvac.kv.data[f"onvizit/pending/{action_id}"] == {"value": KEY}
        assert "onvizit/elevenlabs" not in hvac.kv.data  # nothing live before approval
        pending = (await client.get("/internal/ops/actions/pending", headers=INTERNAL)).json()
        assert pending[0]["summary_tr"] == f"API anahtarı: elevenlabs (parmak izi {fp})"
        assert (await _approve(client, issuer, action_id)).status_code == 200
        assert hvac.kv.data["onvizit/elevenlabs"] == {"api_key": KEY}
        assert f"onvizit/pending/{action_id}" not in hvac.kv.data
        status = {
            p["provider"]: p
            for p in (await client.get("/internal/ops/secrets", headers=INTERNAL)).json()["data"]["providers"]
        }
        el = status["elevenlabs"]
        assert el["set"] is True and el["fingerprint"] == fp and el["version"] == 1
        assert el["set_by"]["requested_by"] == "alice" and el["set_by"]["approved_by"] == "bob"
        assert KEY not in json.dumps(status)
        # The key is nowhere in Postgres (actions, audit, anything textual).
        dump = await _sql(
            raw_dsn,
            "SELECT string_agg(t::text, '') AS s FROM ("
            " SELECT row_to_json(p)::text AS t FROM pending_actions p"
            " UNION ALL SELECT row_to_json(a)::text FROM audit_log a) x",
        )
        assert KEY not in (dump[0]["s"] or "") and fp in dump[0]["s"]
        # OpenBao down at request time: nothing is left pending.
        hvac.kv.fail = True
        r = await client.post("/internal/ops/secrets/lambda", json={"value": KEY}, headers=_alice(issuer))
        assert r.status_code == 502 and KEY not in r.text
        rows = await _sql(raw_dsn, "SELECT count(*) AS n FROM pending_actions WHERE target = 'lambda'")
        assert rows[0]["n"] == 0


async def test_provider_keys_unavailable_without_openbao(client, issuer):
    r = await client.post("/internal/ops/secrets/elevenlabs", json={"value": KEY}, headers=_alice(issuer))
    assert r.status_code == 503 and r.json()["error"]["code"] == "secret_store_unavailable"
    rows = (await client.get("/internal/ops/secrets", headers=INTERNAL)).json()["data"]["providers"]
    assert {p["error"] for p in rows} == {"secret_store_unavailable"} and {p["set"] for p in rows} == {None}


async def test_funnel_counts_from_reset_baseline(client, issuer, staff_headers):
    from tests.flows import start

    await start(client, staff_headers)
    before = (await client.get("/internal/ops/funnel", headers=INTERNAL)).json()["data"]
    assert sum(r["sessions"] for r in before["reached"]) > 0 and before["reset"] is None
    r = await client.post(
        "/internal/ops/actions",
        json={"kind": "stats.reset", "target": "funnel", "payload": {}},
        headers=_alice(issuer),
    )
    await _approve(client, issuer, r.json()["action_id"])
    after = (await client.get("/internal/ops/funnel", headers=INTERNAL)).json()["data"]
    assert sum(r["sessions"] for r in after["reached"]) == 0 and after["reset"]["approved_by"] == "bob"


def test_schedule_helpers():
    sched = [
        {"days": ["fri", "mon"], "start": "08:00", "end": "12:00"},
        {"days": ["mon"], "start": "11:00", "end": "13:00"},
    ]
    assert ops_control.schedule_spec(sched) == "mon,fri 08:00-12:00; mon 11:00-13:00"
    assert ops_control.weekly_hours(sched) == 9.0  # mon 08-13 (overlap once) + fri 08-12
    assert ops_control.host_only("https://user:pw@host.example:8443/v1?x=1") == "host.example:8443"
