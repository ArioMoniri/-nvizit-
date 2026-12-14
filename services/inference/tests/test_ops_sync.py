"""Ops panel sync: configured lines registered from real config, TTS usage and GPU ledger sent to
services/api, panel GPU policy applied, provider keys re-read from OpenBao, ElevenLabs usage read."""

from __future__ import annotations

import json
import logging
from dataclasses import replace
from datetime import UTC, datetime
from pathlib import Path

import httpx
import pytest
import respx
from onvizit_inference.config import Settings
from onvizit_inference.egress import EgressPolicy, guarded_client
from onvizit_inference.gpu.controller import GpuController
from onvizit_inference.gpu.state import StateStore
from onvizit_inference.metrics import Metrics
from onvizit_inference.ops_sync import OpsSync
from onvizit_inference.provider_keys import SecretSource
from onvizit_inference.voice.account import ElevenLabsAccount
from onvizit_inference.voice.tts import ElevenLabsTts, Voice

from tests.conftest import API, AUTH, METRICS_AUTH

BAO = "http://openbao.test:8200"
EL = "https://api.elevenlabs.io"
ROTATED = "rotated-elevenlabs-key-0123456789"  # test value


def _source(tmp_path: Path, client: httpx.AsyncClient, ttl: float = 60.0, clock=None) -> SecretSource:
    token = tmp_path / "token"
    token.write_text("bao-token-1\n", encoding="ascii")
    return SecretSource(
        client,
        {"elevenlabs": "env-key", "llm": "", "lambda": "lambda-env"},
        addr=BAO,
        token_file=str(token),
        ttl_s=ttl,
        **({"monotonic": clock} if clock else {}),
    )


def _kv(router: respx.MockRouter, path: str, field: str, value: str | None) -> respx.Route:
    route = router.get(f"{BAO}/v1/secret/data/{path}")
    if value is None:
        return route.mock(return_value=httpx.Response(404, json={"errors": []}))
    return route.mock(return_value=httpx.Response(200, json={"data": {"data": {field: value}}}))


async def test_provider_keys_are_re_read_from_openbao_with_a_short_cache(tmp_path, caplog):
    now = [0.0]
    with respx.mock(assert_all_called=False) as router:
        el = _kv(router, "onvizit/elevenlabs", "api_key", ROTATED)
        _kv(router, "onvizit/llm", "api_key", None)
        _kv(router, "onvizit/lambda", "api_key", None)
        async with httpx.AsyncClient() as client:
            src = _source(tmp_path, client, ttl=60.0, clock=lambda: now[0])
            assert src.get("elevenlabs") == "env-key"
            with caplog.at_level(logging.DEBUG):
                assert await src.refresh() == {"elevenlabs"}
            assert src.get("elevenlabs") == ROTATED
            assert src.get("lambda") == "lambda-env"  # not provisioned in KV: the start-up env stays
            assert el.calls[0].request.headers["x-vault-token"] == "bao-token-1"
            assert await src.refresh() == set() and el.call_count == 1  # cached
            now[0] = 61.0
            (tmp_path / "token").write_text("bao-token-2", encoding="ascii")  # re-issued token
            await src.refresh()
            assert el.calls[-1].request.headers["x-vault-token"] == "bao-token-2"
    assert ROTATED not in caplog.text and "bao-token" not in caplog.text


async def test_rotated_key_is_used_without_restart(tmp_path):
    with respx.mock(assert_all_called=False) as router:
        _kv(router, "onvizit/elevenlabs", "api_key", ROTATED)
        _kv(router, "onvizit/llm", "api_key", None)
        _kv(router, "onvizit/lambda", "api_key", None)
        tts = router.post(url__regex=rf"{EL}/v1/text-to-speech/.+").mock(
            return_value=httpx.Response(200, content=b"ID3", headers={"content-type": "audio/mpeg"})
        )
        async with httpx.AsyncClient() as client:
            src = _source(tmp_path, client)
            engine = ElevenLabsTts(client, EL, src.getter("elevenlabs"))
            voice = Voice.from_settings(Settings())
            await engine.synthesize("merhaba", voice)
            assert tts.calls[-1].request.headers["xi-api-key"] == "env-key"
            await src.refresh()
            await engine.synthesize("merhaba", voice)
            assert tts.calls[-1].request.headers["xi-api-key"] == ROTATED


async def test_elevenlabs_subscription_is_summarised(tmp_path):
    body = {
        "tier": "creator",
        "status": "active",
        "character_count": 41250,
        "character_limit": 100000,
        "next_character_count_reset_unix": 1767225600,
        "voice_limit": 30,
        "currency": "usd",
    }
    with respx.mock() as router:
        route = router.get(f"{EL}/v1/user/subscription").mock(return_value=httpx.Response(200, json=body))
        async with httpx.AsyncClient() as client:
            account = ElevenLabsAccount(client, EL, lambda: "el-key")
            out = await account.subscription()
            assert out == {
                "tier": "creator",
                "status": "active",
                "character_count": 41250,
                "character_limit": 100000,
                "next_reset_at": "2026-01-01T00:00:00+00:00",
            }
            await account.subscription()
            assert route.call_count == 1  # cached briefly


def test_subscription_endpoint(make_client, router):
    router.get(f"{EL}/v1/user/subscription").mock(
        return_value=httpx.Response(
            200, json={"tier": "starter", "character_count": 10, "character_limit": 30000}
        )
    )
    client = make_client()
    r = client.get("/internal/voice/subscription", headers=METRICS_AUTH)
    assert r.status_code == 200 and r.json()["character_limit"] == 30000
    assert "el-key" not in r.text
    assert client.get("/internal/voice/subscription").status_code == 401
    no_key = make_client(elevenlabs_api_key="")
    r = no_key.get("/internal/voice/subscription", headers=METRICS_AUTH)
    assert r.status_code == 503 and r.json()["error"]["code"] == "elevenlabs_no_api_key"


def test_subscription_endpoint_upstream_refusal(make_client, router):
    router.get(f"{EL}/v1/user/subscription").mock(return_value=httpx.Response(401, json={"detail": "x"}))
    r = make_client().get("/internal/voice/subscription", headers=METRICS_AUTH)
    assert r.status_code == 502 and r.json()["error"]["code"] == "elevenlabs_http_401"


def _sync(tmp_path: Path, settings: Settings, client: httpx.AsyncClient) -> tuple[OpsSync, GpuController]:
    policy = EgressPolicy.from_settings(settings)
    gpu = GpuController(settings, None, StateStore(tmp_path / "gpu.json"), policy, Metrics(), client)
    src = SecretSource(client, {"elevenlabs": settings.elevenlabs_api_key, "llm": settings.llm_api_key})
    ops = OpsSync(settings, client, gpu, src, clock=lambda: datetime(2026, 12, 14, 9, 0, tzinfo=UTC))
    return ops, gpu


async def test_configured_lines_are_registered_hosts_only(settings, tmp_path):
    cfg = replace(settings, llm_base_url="https://user:secret@llm.example.org/v1")
    with respx.mock() as router:
        route = router.post(f"{API}/internal/models/lines").mock(return_value=httpx.Response(201, json={}))
        async with httpx.AsyncClient() as client:
            ops, _ = _sync(tmp_path, cfg, client)
            assert await ops.register_lines()
            assert await ops.register_lines()  # within the re-register interval: no second call
            assert route.call_count == 1
            sent = json.loads(route.calls[0].request.content)["lines"]
    by = {line["lane"]: line for line in sent}
    assert set(by) == {"ranker", "planner", "extraction", "summary", "tts", "stt"}
    assert (
        by["extraction"]["endpoint_host"] == "llm.example.org"
        and by["extraction"]["provider"] == "openai_compatible"
    )
    assert by["tts"] == {
        "lane": "tts",
        "provider": "elevenlabs",
        "endpoint_host": "api.elevenlabs.io",
        "model": cfg.tts_model_id,
        "timeout_ms": 10000,
        "enabled": True,
    }
    assert "secret" not in json.dumps(sent) and "user" not in json.dumps(sent)
    assert route.calls[0].request.headers["authorization"] == f"Bearer {cfg.internal_token}"


async def test_managed_gpu_lines_and_missing_keys(settings, tmp_path):
    cfg = replace(settings, lambda_api_key="lk", llm_base_url="", llm_model="", elevenlabs_api_key="")
    async with httpx.AsyncClient() as client:
        ops, _ = _sync(tmp_path, cfg, client)
        by = {line["lane"]: line for line in ops.lines()}
    assert by["ranker"]["endpoint_host"] == "managed:lambda" and by["ranker"]["model"]
    assert by["tts"]["enabled"] is False  # configured, but no ElevenLabs key: shown as off


async def test_tts_usage_is_buffered_and_sent(settings, tmp_path):
    with respx.mock() as router:
        route = router.post(f"{API}/internal/usage").mock(return_value=httpx.Response(503))
        async with httpx.AsyncClient() as client:
            ops, _ = _sync(tmp_path, settings, client)
            ops.record_tts("ok", 42, 900)
            ops.record_tts("http_429", 0, 120)
            assert await ops.flush_usage() == 0  # api down: kept for the next round
            route.mock(return_value=httpx.Response(201, json={"recorded": 2}))
            assert await ops.flush_usage() == 2
            assert await ops.flush_usage() == 0
            events = json.loads(route.calls[-1].request.content)["events"]
    assert [(e["outcome"], e["characters"]) for e in events] == [("ok", 42), ("http_429", 0)]
    assert set(events[0]) == {"line", "outcome", "characters", "latency_ms", "at"}  # counts only


def test_clip_synthesis_reports_usage(make_client, router):
    router.post(url__regex=rf"{EL}/v1/text-to-speech/.+").mock(
        return_value=httpx.Response(200, content=b"ID3", headers={"content-type": "audio/mpeg"})
    )
    client = make_client()

    assert client.post("/tts", json={"text_tr": "Merhaba"}, headers=AUTH).status_code == 200
    assert client.post("/tts", json={"text_tr": "Merhaba"}, headers=AUTH).status_code == 200  # cache hit
    usage = client.app.state.services.ops._usage
    assert [(u["outcome"], u["characters"]) for u in usage] == [("ok", len("Merhaba"))]


async def test_gpu_policy_and_commands_from_the_panel(settings, tmp_path):
    with respx.mock() as router:
        router.get(f"{API}/internal/gpu/policy").mock(
            return_value=httpx.Response(
                200,
                json={
                    "schedule": "mon-fri 08:00-17:30",
                    "idle_minutes": 30,
                    "daily_cost_cap_cents": 1500,
                    "command": {"id": "cmd-1", "kind": "stop", "created_at": "2026-12-14T09:00:00Z"},
                },
            )
        )
        applied = router.post(f"{API}/internal/gpu/commands/cmd-1/applied").mock(
            return_value=httpx.Response(200, json={"applied": True})
        )
        async with httpx.AsyncClient() as client:
            ops, gpu = _sync(tmp_path, settings, client)
            assert await ops.sync_policy()
            s = gpu.status()
            assert s["schedule"] == "mon-fri 08:00-17:30" and s["schedule_source"] == "panel"
            assert s["idle_minutes"] == 30 and s["daily_cost_cap_cents"] == 1500
            assert json.loads(applied.calls[0].request.content) == {"outcome": "cold"}
            await ops.sync_policy()  # same command again: not re-run, acknowledged again
            assert applied.call_count == 2 and json.loads(applied.calls[1].request.content) == {
                "outcome": "applied"
            }


async def test_gpu_usage_report_is_acknowledged_only_on_success(settings, tmp_path):
    with respx.mock() as router:
        route = router.post(f"{API}/internal/gpu/usage").mock(return_value=httpx.Response(500))
        async with httpx.AsyncClient() as client:
            ops, gpu = _sync(tmp_path, settings, client)
            gpu.state.pending_runtime_s, gpu.state.pending_cost_cents = 600.0, 21.5
            assert not await ops.flush_gpu_usage()
            first = json.loads(route.calls[0].request.content)
            route.mock(return_value=httpx.Response(201, json={"created": True}))
            assert await ops.flush_gpu_usage()
            assert json.loads(route.calls[1].request.content)["report_id"] == first["report_id"]
            assert gpu.usage_report() is None


@pytest.mark.parametrize("addr", ["", BAO])
def test_openbao_host_is_allowed_only_when_configured(settings, addr):
    policy = EgressPolicy.from_settings(replace(settings, openbao_addr=addr))
    assert policy.is_allowed("openbao.test") is bool(addr)
    guarded_client(policy)
