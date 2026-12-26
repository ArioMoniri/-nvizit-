"""RB-38 in the speech and model service: addresses set in the admin panel apply with no restart, the
panel's keys are read live, the endpoint probes and telemetry answer closed values, and the panel's active
prompt versions replace the shipped files."""

from __future__ import annotations

import httpx
from onvizit_inference import connections, prompts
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
        "media.video.cloud_video_input": "input_video",
        "media.video.cloud_audio_input": "input_audio",
        "media.video.cloud_sync_mode": "loop",
    }
    svc.runtime.apply(values)
    assert svc.live.adapter._url == NEW_TTS and svc.media.voice["on_prem"].adapter._url == NEW_TTS
    assert svc.relay.adapter.configured
    cloud = svc.media.video["cloud"].generator
    assert cloud.model == "vendor/ls"
    assert cloud._inputs("v", "a") == {"input_video": "v", "input_audio": "a", "sync_mode": "loop"}
    assert {"10.0.0.7", "10.0.0.8"} <= svc.media.video["cloud"].generator._policy.hosts


async def test_services_on_one_loopback_host_keep_their_own_telemetry(make_client, router):
    """Issue 15 chaos drill: model, STT and the api all on 127.0.0.1 (the hospital server): the model's
    calls are filed under ``model`` and the api's under ``api``, never under the STT set last."""
    client = make_client(
        deployment="onprem", stt_adapter="http", stt_url="", api_base_url="http://127.0.0.1:9502"
    )
    svc = client.app.state.services
    svc.runtime.apply({"model.base_url": "http://127.0.0.1:9500", "stt.url": "http://127.0.0.1:9501/stt"})
    router.post("http://127.0.0.1:9500/v1/responses").mock(side_effect=httpx.ConnectError("refused"))
    router.get("http://127.0.0.1:9502/internal/settings").mock(return_value=httpx.Response(200, json={}))
    http = svc.medlog._client
    try:
        await http.post("http://127.0.0.1:9500/v1/responses")
    except httpx.ConnectError:
        pass
    await http.get("http://127.0.0.1:9502/internal/settings")
    rows = {r["endpoint"]: r for r in client.get("/internal/telemetry", headers=AUTH).json()["endpoints"]}
    assert (rows["model"]["state"], rows["model"]["last_error_code"]) == ("down", "unreachable")
    assert rows["api"]["calls_1h"] == 1 and rows["stt"]["calls_1h"] == 0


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
    assert (tts["ok"], tts["code"]) == (False, "unauthorized")
    assert tts["detail"]["response"] == {"status": 401, "content_type": ""}
    hf = client.post("/internal/endpoint-probe/higgsfield", headers=AUTH).json()
    assert (hf["ok"], hf["code"]) == (False, "not_configured")
    assert client.post("/internal/endpoint-probe/nothing", headers=AUTH).status_code == 404
    doc = client.get("/internal/telemetry", headers=AUTH).json()
    rows = {r["endpoint"]: r for r in doc["endpoints"]}
    # The "Test et" probe is an active check: its refused call is kept out of the traffic statistics.
    assert rows["tts"]["state"] == "unknown" and rows["tts"]["calls_24h"] == 0 and rows["tts"]["recent"] == []
    assert rows["tts"]["hourly"] == [] and len(doc["boot"]) == 16
    assert rows["higgsfield"]["state"] == "unknown"
    # With ``since`` every call after it comes too (the api keeps them); the probe's own call is not one of
    # them, as it is not in the counts above (on-site P0: "Test et" stays out of the traffic). The shape of a
    # kept call is covered in packages/observability/tests/test_endpoints.py.
    assert "calls" not in client.get("/internal/telemetry", headers=AUTH).json()
    calls = client.get("/internal/telemetry?since=0", headers=AUTH).json()["calls"]
    assert not [c for c in calls if c["endpoint"] == "tts"]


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

    good, bad = parse(
        {
            "tts.url": "ftp://x",
            "stt.url": "",
            "media.video.cloud_model": "a" * 200,
            "media.video.cloud_video_input": "Bad Name",
            "media.video.cloud_sync_mode": "sideways",
            "media.video.cloud_audio_input": "input_audio",
        }
    )
    assert good == {"stt.url": "", "media.video.cloud_audio_input": "input_audio"}
    assert set(bad) == {
        "tts.url",
        "media.video.cloud_model",
        "media.video.cloud_video_input",
        "media.video.cloud_sync_mode",
    }


def test_speech_shapes_from_the_panel_reach_every_adapter(make_client):
    client = make_client(deployment="onprem", tts_adapter="http", tts_url=TTS, stt_adapter="http", stt_url="")
    svc = client.app.state.services
    svc.runtime.apply(
        {
            "stt.wire": "multipart",
            "stt.file_field": "audio",
            "stt.form_fields": {"task": "transcribe"},
            "stt.text_path": "result.text",
            "tts.wire": "template",
            "tts.body_template": {"text": "{text}", "speed": 1.0},
            "tts.response": "base64",
            "tts.audio_path": "audio",
            "tts.secondary_url": "http://10.0.0.9:9100/synthesize",
            "tts.secondary_audio_path": "result.wav",
        }
    )
    stt = svc.relay.adapter.shape
    assert (stt.wire, stt.file_field, dict(stt.form_fields), stt.text_path) == (
        "multipart",
        "audio",
        {"task": "transcribe"},
        "result.text",
    )
    for adapter in (svc.live.adapter, svc.media.voice["on_prem"].adapter):
        assert (adapter.shape.wire, adapter.shape.response, adapter.shape.audio_path) == (
            "template",
            "base64",
            "audio",
        )
        url, secondary = adapter.endpoint("secondary")
        assert url == "http://10.0.0.9:9100/synthesize" and secondary.audio_path == "result.wav"


async def test_the_speech_probes_answer_with_what_they_found(make_client, router):
    stt_url, second = "http://127.0.0.1:8793/transcribe", "http://127.0.0.1:8794/synthesize"
    router.post(stt_url).mock(return_value=httpx.Response(200, json={"segments": [{"text": ""}]}))
    router.post(second).mock(
        return_value=httpx.Response(200, content=b"not audio", headers={"content-type": "text/html"})
    )
    client = make_client(
        deployment="onprem", tts_adapter="http", tts_url=TTS, stt_adapter="http", stt_url=stt_url
    )
    client.app.state.services.runtime.apply({"tts.secondary_url": second, "stt.wire": "multipart"})
    stt = client.post("/internal/endpoint-probe/stt", headers=AUTH).json()
    assert stt["ok"] and stt["detail"]["response"]["text_path"] == "segments[].text"
    assert stt["detail"]["request"]["wire"] == "multipart" and stt["detail"]["configured"] is True
    tts2 = client.post("/internal/endpoint-probe/tts_secondary", headers=AUTH).json()
    assert (tts2["ok"], tts2["code"]) == (False, "not_audio")
    rows = {r["endpoint"]: r for r in client.get("/internal/telemetry", headers=AUTH).json()["endpoints"]}
    # The route's probes are untracked: none of them counts as traffic.
    assert (rows["stt"]["calls_1h"], rows["tts_secondary"]["calls_1h"], rows["tts"]["calls_1h"]) == (0, 0, 0)
    svc = client.app.state.services
    await connections.probe("stt", svc)  # the same requests, outside an active check
    await connections.probe("tts_secondary", svc)
    rows = {r["endpoint"]: r for r in client.get("/internal/telemetry", headers=AUTH).json()["endpoints"]}
    # All three share one loopback host; each call is still recorded under its own endpoint.
    assert (rows["stt"]["calls_1h"], rows["tts_secondary"]["calls_1h"], rows["tts"]["calls_1h"]) == (1, 1, 0)
    assert rows["stt"]["hourly"][-1]["ok"] == 1


def test_the_adapter_kind_changes_from_the_panel_with_no_restart(make_client):
    client = make_client(deployment="onprem", tts_adapter="fake", stt_adapter="fake")
    svc = client.app.state.services
    assert svc.relay.adapter.name == "fake" and "on_prem" not in svc.media.voice
    svc.runtime.apply(
        {"stt.wire": "multipart", "tts.wire": "template", "tts.body_template": {"prompt": "{text}"}}
    )
    svc.runtime.apply(
        {
            "stt.wire": "multipart",
            "tts.wire": "template",
            "tts.body_template": {"prompt": "{text}"},
            "stt.adapter": "http",
            "stt.url": "http://127.0.0.1:9401/transcribe",
            "tts.adapter": "http",
            "tts.url": "http://127.0.0.1:9402/synthesize",
        }
    )
    stt, tts = svc.relay.adapter, svc.live.adapter
    assert (stt.name, stt._url, stt.shape.wire) == ("http", "http://127.0.0.1:9401/transcribe", "multipart")
    assert (tts.name, tts._url, dict(tts.shape.body_template)) == (
        "http",
        "http://127.0.0.1:9402/synthesize",
        {"prompt": "{text}"},
    )
    on_prem = svc.media.voice["on_prem"].adapter
    assert on_prem._url == tts._url and on_prem.shape.wire == "template", "the clip renderer follows too"
    svc.runtime.apply({"stt.adapter": "fake", "tts.adapter": "http"})
    assert svc.relay.adapter.name == "fake" and svc.live.adapter is tts


async def test_a_changed_speech_setting_starts_the_endpoints_since_change_view(make_client, router):
    """On-site report: after the TTS body was fixed in the panel, the row read "Hata" for an hour."""
    router.post(TTS).mock(return_value=httpx.Response(400))
    client = make_client(deployment="onprem", tts_adapter="http", tts_url=TTS)
    svc = client.app.state.services
    svc.runtime.apply({"tts.url": TTS})  # the first pull at start: nothing was changed by anyone
    # A failing call of the booth's traffic (the panel's "Test et" probe is kept out of the statistics).
    assert (await connections.probe("tts", svc))["ok"] is False
    rows = client.get("/internal/telemetry", headers=AUTH).json()["endpoints"]
    row = {r["endpoint"]: r for r in rows}["tts"]
    assert row["state"] == "down" and row["since_change"] is None
    svc.runtime.apply({"tts.url": TTS, "tts.wire": "template"})
    rows = {r["endpoint"]: r for r in client.get("/internal/telemetry", headers=AUTH).json()["endpoints"]}
    assert rows["tts"]["state"] == "changed" and rows["tts"]["since_change"]["calls"] == 0
    assert rows["tts_secondary"]["changed_at"] is not None and rows["stt"]["changed_at"] is None


def test_the_second_voice_server_is_a_standby_until_it_is_used(make_client):
    """Site N4: the second TTS server is a fallback (used only when the first fails); it is reported as
    ``standby`` so the panel says "Yedek (kullanılmadı)" instead of "Çağrı yok"."""
    client = make_client(deployment="onprem", tts_adapter="http", tts_url=TTS)
    rows = {r["endpoint"]: r for r in client.get("/internal/telemetry", headers=AUTH).json()["endpoints"]}
    assert "availability" not in rows["tts_secondary"] or rows["tts_secondary"]["availability"]["mode"] != (
        "standby"
    )
    client.app.state.services.runtime.apply({"tts.secondary_url": "http://127.0.0.1:8793/tts"})
    rows = {r["endpoint"]: r for r in client.get("/internal/telemetry", headers=AUTH).json()["endpoints"]}
    assert rows["tts_secondary"]["availability"] == {"mode": "standby", "reason": "secondary_fallback"}
    assert rows["tts_secondary"]["state"] == "unknown" and "availability" not in rows["tts"]


def test_on_prem_what_is_off_on_purpose_or_not_set_says_so(make_client):
    """Site N5: on the on-prem profile the paid cloud services are off_onprem, an address nobody set is
    not_configured (with a closed reason), and the managed GPU of the cloud deployment is not listed."""
    client = make_client(deployment="onprem")
    rows = {r["endpoint"]: r for r in client.get("/internal/telemetry", headers=AUTH).json()["endpoints"]}
    modes = {name: (row.get("availability") or {}).get("mode") for name, row in rows.items()}
    assert modes["elevenlabs"] == modes["higgsfield"] == "off_onprem"
    assert rows["elevenlabs"]["availability"]["reason"] == "paid_cloud"
    for name in ("mascot_generator", "object_store", "openbao", "tts_secondary"):
        assert modes[name] == "not_configured", name
    assert "lambda" not in rows
    assert modes.get("model") is None  # its calls say it all
    cloud = make_client()
    rows = {r["endpoint"]: r for r in cloud.get("/internal/telemetry", headers=AUTH).json()["endpoints"]}
    assert "lambda" in rows and "availability" not in rows["elevenlabs"]
