"""RB-38 in the speech and model service: addresses set in the admin panel apply with no restart, the
panel's keys are read live, the endpoint probes and telemetry answer closed values, and the panel's active
prompt versions replace the shipped files."""

from __future__ import annotations

import httpx
from onvizit_inference import prompts
from onvizit_inference.connections import PromptSync
from onvizit_inference.provider_keys import SecretSource

from tests.conftest import API, AUTH

TTS = "http://127.0.0.1:8792/tts"
NEW_TTS = "http://10.0.0.7:9000/tts"


def test_addresses_from_the_panel_apply_and_are_admitted(make_client, router):
    client = make_client(deployment="onprem", tts_adapter="http", tts_url=TTS, stt_adapter="http", stt_url="")
    svc = client.app.state.services
    values = {
        "tts.url": NEW_TTS,
        "stt.url": "http://10.0.0.8:9001/stt",
        "media.video.cloud_model": "vendor/ls",
    }
    svc.runtime.apply(values)
    assert svc.live.adapter._url == NEW_TTS and svc.media.voice["on_prem"].adapter._url == NEW_TTS
    assert svc.relay.adapter.configured
    assert svc.media.video["cloud"].generator.model == "vendor/ls"
    assert {"10.0.0.7", "10.0.0.8"} <= svc.media.video["cloud"].generator._policy.hosts


def test_model_endpoint_from_the_panel(make_client):
    client = make_client(deployment="onprem")
    svc = client.app.state.services
    svc.runtime.apply(
        {"model.base_url": "http://10.0.0.9:8000", "model.name": "m-2", "model.api_style": "responses"}
    )
    lane = svc.registry._fallback["planner"]
    assert (lane.endpoint, lane.model, lane.provider) == (
        "http://10.0.0.9:8000/v1",
        "m-2",
        "openai_responses",
    )


def test_probe_and_telemetry_routes(make_client, router):
    router.post(TTS).mock(return_value=httpx.Response(401))
    client = make_client(deployment="onprem", tts_adapter="http", tts_url=TTS)
    assert client.post("/internal/endpoint-probe/tts").status_code == 401
    tts = client.post("/internal/endpoint-probe/tts", headers=AUTH).json()
    assert (tts["ok"], tts["code"]) == (False, "http_4xx")
    hf = client.post("/internal/endpoint-probe/higgsfield", headers=AUTH).json()
    assert (hf["ok"], hf["code"]) == (False, "not_configured")
    assert client.post("/internal/endpoint-probe/nothing", headers=AUTH).status_code == 404
    rows = {r["endpoint"]: r for r in client.get("/internal/telemetry", headers=AUTH).json()["endpoints"]}
    assert rows["tts"]["state"] == "down" and rows["tts"]["recent"][0]["status"] == "401"
    assert rows["tts"]["recent"][0]["route"] == "POST /tts"
    assert rows["higgsfield"]["state"] == "unknown"


def test_prompt_files_are_listed_with_their_kind(client):
    items = {p["id"]: p for p in client.get("/internal/prompts", headers=AUTH).json()["prompts"]}
    assert items["note"]["kind"] == "lane" and items["video_speaking"]["kind"] == "video"
    assert items["extraction"]["version"] == max(prompts.available("extraction"))


async def test_active_prompt_versions_replace_the_files(settings, router):
    router.get(f"{API}/internal/prompts/active").mock(
        return_value=httpx.Response(
            200, json={"prompts": {"note": {"version": 7, "text": "Yeni not istemi."}}}
        )
    )
    async with httpx.AsyncClient() as http:
        assert await PromptSync(settings, http).pull()
    try:
        assert (
            prompts.load_prompt("note").version == 7
            and prompts.load_prompt("note").text == "Yeni not istemi."
        )
        assert prompts.load_prompt("summary").version == max(prompts.available("summary"))
    finally:
        prompts.set_active({})
    assert prompts.load_prompt("note").version == max(prompts.available("note"))


async def test_keys_come_from_the_panel_and_fall_back_to_the_start_value(router):
    route = router.get(f"{API}/internal/secrets")
    async with httpx.AsyncClient() as http:
        source = SecretSource(http, {"tts": "start-key"}, panel_url=API, panel_token="t", ttl_s=0)  # noqa: S106
        route.mock(
            return_value=httpx.Response(200, json={"values": {"tts.api_key": "panel-key", "other": "x"}})
        )
        assert await source.refresh() == {"tts"}
        assert source.get("tts") == "panel-key"
        route.mock(return_value=httpx.Response(200, json={"values": {}}))
        assert await source.refresh(force=True) == {"tts"}
        assert source.get("tts") == "start-key"
        route.mock(return_value=httpx.Response(503))
        assert await source.refresh(force=True) == set()
    assert route.calls[0].request.headers["authorization"] == "Bearer t"


def test_runtime_settings_pass_over_a_bad_address():
    from onvizit_inference.runtime_settings import parse

    good, bad = parse({"tts.url": "ftp://x", "stt.url": "", "media.video.cloud_model": "a" * 200})
    assert good == {"stt.url": ""} and set(bad) == {"tts.url", "media.video.cloud_model"}
