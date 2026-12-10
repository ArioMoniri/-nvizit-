from __future__ import annotations

import httpx
import pytest
import respx

from onvizit_inference.config import Settings
from onvizit_inference.egress import EgressPolicy, guarded_client
from onvizit_inference.llm import LlmClient, LlmError, parse_json_object
from onvizit_inference.metrics import Metrics
from onvizit_inference.registry import LaneConfig, ModelRegistry, ResolvedLane, _parse_registry, env_lanes

API = "http://api:8000"


class Tick:
    def __init__(self) -> None:
        self.t = 0.0

    def __call__(self) -> float:
        return self.t


def make_registry(settings: Settings, endpoint=lambda: None):
    policy = EgressPolicy.from_settings(settings)
    tick = Tick()
    reg = ModelRegistry(
        settings, guarded_client(policy), Metrics(), managed_endpoint=endpoint, monotonic=tick
    )
    return reg, tick


async def test_registry_fetches_merges_and_caches():
    settings = Settings(llm_base_url="https://llm.example.org/v1", registry_ttl_s=10, internal_token="t")  # noqa: S106
    reg, tick = make_registry(settings)
    with respx.mock() as router:
        route = router.get(f"{API}/internal/models").mock(
            return_value=httpx.Response(
                200,
                json={
                    "data": {
                        "lanes": [
                            {
                                "lane": "ranker",
                                "provider": "openai_compatible",
                                "endpoint": "https://r.example/v1",
                                "model": "Qwen/Qwen3-4B-Instruct-2507",
                                "timeout_ms": 700,
                                "enabled": True,
                            },
                            {"lane": "tts", "voice_id": "voice-2"},
                        ]
                    }
                },
            )
        )
        lanes = await reg.lanes()
        assert lanes["ranker"].model == "Qwen/Qwen3-4B-Instruct-2507"
        assert lanes["ranker"].timeout_ms == 700
        assert lanes["tts"].voice_id == "voice-2"
        assert lanes["extraction"].endpoint == "https://llm.example.org/v1"
        await reg.lanes()
        assert route.call_count == 1
        assert route.calls[0].request.headers["authorization"] == "Bearer t"
        tick.t = 11
        router.get(f"{API}/internal/models").mock(return_value=httpx.Response(500))
        assert (await reg.lanes())["ranker"].timeout_ms == 700  # last good copy


async def test_registry_env_fallback_and_resolution(monkeypatch):
    settings = Settings(llm_base_url="https://llm.example.org/v1/", llm_api_key="main-key")
    reg, _ = make_registry(settings)
    monkeypatch.setenv("ONVIZIT_LLM_API_KEY_RANKER", "ranker-key")
    with respx.mock() as router:
        router.get(f"{API}/internal/models").mock(side_effect=httpx.ConnectError("down"))
        r = await reg.resolve("ranker")
        assert r.base_url == "https://llm.example.org/v1" and r.api_key == "ranker-key" and not r.managed
        assert (await reg.resolve("summary")).api_key == "main-key"
        assert (await reg.lane("stt")).model == "scribe_v2_realtime"


async def test_registry_managed_lane_resolution():
    settings = Settings(lambda_api_key="lk")
    endpoint = {"value": None}
    reg, _ = make_registry(settings, endpoint=lambda: endpoint["value"])
    with respx.mock() as router:
        router.get(f"{API}/internal/models").mock(
            return_value=httpx.Response(200, json={"ranker": {"provider": "lambda_managed"}})
        )
        assert await reg.resolve("ranker") is None
        endpoint["value"] = ("https://h.sslip.io/v1", "k")
        r = await reg.resolve("ranker")
        assert r.managed and r.base_url == "https://h.sslip.io/v1" and r.api_key == "k"


def test_parse_registry_shapes_and_public_view():
    assert _parse_registry({"ranker": {"model": "m"}, "bad": 1}) == {"ranker": {"model": "m"}}
    assert _parse_registry([{"lane": "x"}, {"nolane": 1}]) == {"x": {"lane": "x"}}
    assert _parse_registry("junk") == {}
    lanes = env_lanes(Settings(llm_base_url="https://u:p@llm.example.org/v1?key=secret"))
    public = lanes["ranker"].public()
    assert public["endpoint_host"] == "llm.example.org"
    assert "secret" not in str(public)
    assert lanes["tts"].public()["voice_id"] == "Hvrobr8BhLPfiaSv2cHi"
    assert (
        LaneConfig("x", "lambda_managed", "managed:lambda", "m", 1).public()["endpoint_host"]
        == "managed:lambda"
    )


def lane(url="https://llm.example.org/v1") -> ResolvedLane:
    return ResolvedLane(LaneConfig("ranker", "openai_compatible", url, "m", 1000), url, "key", managed=False)


async def make_llm():
    policy = EgressPolicy(["llm.example.org"])
    return LlmClient(guarded_client(policy))


async def test_llm_retries_only_transport_and_503():
    llm = await make_llm()
    with respx.mock() as router:
        route = router.post("https://llm.example.org/v1/chat/completions").mock(
            side_effect=[
                httpx.ConnectError("x"),
                httpx.Response(503),
                httpx.Response(
                    200,
                    json={"model": "m", "choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}]},
                ),
            ]
        )
        result = await llm.chat(lane(), [{"role": "user", "content": "x"}], retries=2)
        assert result.text == "ok" and route.call_count == 3
        assert route.calls[0].request.headers["authorization"] == "Bearer key"


async def test_llm_error_codes():
    llm = await make_llm()
    with respx.mock() as router:
        url = "https://llm.example.org/v1/chat/completions"
        router.post(url).mock(side_effect=httpx.ConnectError("x"))
        with pytest.raises(LlmError, match="unreachable"):
            await llm.chat(lane(), [], retries=0)
        router.post(url).mock(side_effect=httpx.ReadTimeout("x"))
        with pytest.raises(LlmError, match="timeout"):
            await llm.chat(lane(), [])
        router.post(url).mock(return_value=httpx.Response(200, json={"choices": []}))
        with pytest.raises(LlmError, match="bad_response"):
            await llm.chat(lane(), [])
        router.post(url).mock(return_value=httpx.Response(429))
        with pytest.raises(LlmError, match="http_429"):
            await llm.chat(lane(), [])
    with pytest.raises(LlmError, match="unreachable"):
        await llm.chat(lane("https://elsewhere.example/v1"), [], retries=0)


def test_parse_json_object():
    assert parse_json_object('{"a": 1}') == {"a": 1}
    assert parse_json_object("[1]") is None
    assert parse_json_object("nope") is None
