"""The model client seam over a local Responses-style server (loopback, no network)."""

from __future__ import annotations

import asyncio
import json
import logging

import httpx
import pytest
from onvizit_inference.config import Settings
from onvizit_inference.llm import LlmError
from onvizit_inference.metrics import Metrics
from onvizit_inference.model import ModelClient, ModelGateway, ModelRequest
from onvizit_inference.model.base import ERROR_CODES
from onvizit_inference.registry import OPENAI_RESPONSES, LaneConfig, ResolvedLane

from .fakes.responses_server import FakeResponsesServer, Reply, flat, nested

MODEL = "pod-model"
SCHEMA = {
    "type": "object",
    "properties": {"pick": {"type": "string", "enum": ["a", "b"]}},
    "required": ["pick"],
    "additionalProperties": False,
}
# Synthetic canaries: a TC-shaped number and a name-like token that must never reach logs or metrics.
CANARY_NUMBER = "10000000146"
CANARY_WORD = "Zzcanaryname"


@pytest.fixture
def server():
    srv = FakeResponsesServer().start()
    yield srv
    srv.stop()


@pytest.fixture
async def http():
    async with httpx.AsyncClient(trust_env=False) as client:
        yield client


def lane(server: FakeResponsesServer, *, timeout_ms: int = 2000, name: str = "extraction") -> ResolvedLane:
    cfg = LaneConfig(name, OPENAI_RESPONSES, server.base_url, MODEL, timeout_ms)
    return ResolvedLane(cfg, server.base_url, "", managed=False)


def gateway(http: httpx.AsyncClient, metrics: Metrics | None = None, **overrides) -> ModelGateway:
    settings = Settings(llm_backoff_ms=1, **overrides)
    return ModelGateway(http, settings, metrics or Metrics())


def sample(metrics: Metrics, name: str, **labels: str) -> float:
    return metrics.registry.get_sample_value(name, labels) or 0.0


async def test_gateway_is_a_model_client_and_posts_the_owner_request_shape(server, http):
    server.script = [flat("merhaba")]
    gw = gateway(http)
    assert isinstance(gw, ModelClient)
    result = await gw.complete(lane(server), ModelRequest(job="note", instructions="I", input="X"))
    assert result.text == "merhaba"
    assert result.schema_valid is True and result.data is None
    assert result.model == MODEL and result.attempts == 1
    assert result.input_tokens is None and result.output_tokens is None  # unknown, never estimated
    assert server.paths == ["/v1/responses"]
    assert server.requests == [
        {
            "model": MODEL,
            "instructions": "I",
            "input": "X",
            "chat_template_kwargs": {"enable_thinking": False},
        }
    ]


async def test_endpoint_may_be_the_full_responses_url(server, http):
    full = server.base_url + "/responses"
    cfg = LaneConfig("note", OPENAI_RESPONSES, full, MODEL, 2000)
    await gateway(http).complete(
        ResolvedLane(cfg, full, "", managed=False), ModelRequest(job="note", instructions="I", input="X")
    )
    assert server.paths == ["/v1/responses"]


async def test_parses_nested_output_skips_reasoning_strips_think_and_reads_usage(server, http):
    server.script = [
        nested("<think>hm</think>", '{"pick":', ' "a"}', usage={"input_tokens": 7, "output_tokens": 3})
    ]
    metrics = Metrics()
    result = await gateway(http, metrics).complete(
        lane(server), ModelRequest(job="extraction", instructions="I", input="X", schema=SCHEMA)
    )
    assert result.data == {"pick": "a"} and result.schema_valid is True
    assert (result.input_tokens, result.output_tokens) == (7, 3)
    assert sample(metrics, "onvizit_inference_model_tokens_total", lane="extraction", kind="input") == 7
    assert sample(metrics, "onvizit_inference_model_tokens_total", lane="extraction", kind="output") == 3


async def test_schema_is_sent_as_a_prompt_hint_not_as_a_server_side_constraint(server, http):
    server.script = [flat('Sure: {"pick": "b"}')]
    result = await gateway(http).complete(
        lane(server), ModelRequest(job="extraction", instructions="I", input="X", schema=SCHEMA)
    )
    assert result.data == {"pick": "b"}
    body = server.requests[0]
    assert set(body) == {"model", "instructions", "input", "chat_template_kwargs"}
    assert body["instructions"].startswith("I") and '"enum":["a","b"]' in body["instructions"]
    assert body["input"] == "X"


async def test_invalid_output_gets_exactly_one_repair_call(server, http):
    server.script = [flat("not json at all"), flat('{"pick": "a"}')]
    metrics = Metrics()
    result = await gateway(http, metrics).complete(
        lane(server), ModelRequest(job="extraction", instructions="I", input="X", schema=SCHEMA)
    )
    assert result.schema_valid is True and result.data == {"pick": "a"}
    assert len(server.requests) == 2
    assert server.requests[1]["input"] == "X"
    assert "not_json" in server.requests[1]["instructions"]
    assert sample(metrics, "onvizit_inference_model_repairs_total", lane="extraction", outcome="ok") == 1
    assert sample(metrics, "onvizit_inference_model_requests_total", lane="extraction", outcome="ok") == 1


async def test_second_invalid_output_returns_schema_invalid_without_a_third_call(server, http):
    server.script = [flat('{"pick": "zzz"}'), flat('{"pick": "still wrong"}'), flat('{"pick": "a"}')]
    metrics = Metrics()
    result = await gateway(http, metrics).complete(
        lane(server), ModelRequest(job="extraction", instructions="I", input="X", schema=SCHEMA)
    )
    assert result.schema_valid is False
    assert result.data == {"pick": "still wrong"}  # the lane's own validator decides what to do with it
    assert len(server.requests) == 2
    assert "schema_mismatch" in server.requests[1]["instructions"]
    assert sample(metrics, "onvizit_inference_model_repairs_total", lane="extraction", outcome="failed") == 1
    assert (
        sample(metrics, "onvizit_inference_model_requests_total", lane="extraction", outcome="schema_invalid")
        == 1
    )


async def test_repair_can_be_switched_off(server, http):
    server.script = [flat("nope")]
    result = await gateway(http, llm_repair=False).complete(
        lane(server), ModelRequest(job="extraction", instructions="I", input="X", schema=SCHEMA)
    )
    assert result.schema_valid is False and len(server.requests) == 1


async def test_choices_are_checked_and_repaired(server, http):
    server.script = [flat("maybe item_9"), flat('"item_2"')]
    result = await gateway(http).complete(
        lane(server, name="ranker"),
        ModelRequest(job="ranker", instructions="I", input="X", choices=("item_1", "item_2")),
    )
    assert result.text == "item_2" and result.schema_valid is True
    assert "item_1" in server.requests[0]["instructions"]
    assert "not_in_choices" in server.requests[1]["instructions"]


@pytest.mark.parametrize("status", [429, 502, 503])
async def test_retries_with_backoff_on_429_502_503(server, http, status):
    server.script = [Reply(status=status, body={"error": "busy"}), flat("ok")]
    metrics = Metrics()
    result = await gateway(http, metrics).complete(
        lane(server), ModelRequest(job="note", instructions="I", input="X")
    )
    assert result.text == "ok" and result.attempts == 2
    assert sample(metrics, "onvizit_inference_model_retries_total", lane="note", reason=f"http_{status}") == 1


async def test_retries_are_bounded(server, http):
    server.default = Reply(status=503, body={})
    with pytest.raises(LlmError) as err:
        await gateway(http, llm_retries=2).complete(
            lane(server), ModelRequest(job="note", instructions="I", input="X")
        )
    assert err.value.code == "http_5xx"
    assert len(server.requests) == 3  # one call + two retries


async def test_request_retries_override_the_setting(server, http):
    server.default = Reply(status=503, body={})
    with pytest.raises(LlmError):
        await gateway(http, llm_retries=3).complete(
            lane(server), ModelRequest(job="ranker", instructions="I", input="X", retries=0)
        )
    assert len(server.requests) == 1


async def test_backoff_doubles_with_jitter_and_honours_retry_after(server, http):
    from onvizit_inference.model.responses import ResponsesAdapter

    sleeps: list[float] = []

    async def sleep(seconds: float) -> None:
        sleeps.append(seconds)

    adapter = ResponsesAdapter(http, retries=3, backoff_ms=200, sleep=sleep, jitter=lambda: 1.0)
    server.script = [
        Reply(status=503, body={}),
        Reply(status=503, body={}),
        Reply(status=429, body={}, headers={"Retry-After": "30"}),
        flat("ok"),
    ]
    out = await adapter.send(lane(server), ModelRequest(job="note", instructions="I", input="X"))
    assert out.text == "ok" and out.attempts == 4
    assert sleeps == [0.2, 0.4, 2.0]  # 200 ms x 2^n, Retry-After capped at 2 s


async def test_connection_error_is_retried_then_unreachable(http):
    cfg = LaneConfig("note", OPENAI_RESPONSES, "http://127.0.0.1:9/v1", MODEL, 500)
    metrics = Metrics()
    with pytest.raises(LlmError) as err:
        await gateway(http, metrics).complete(
            ResolvedLane(cfg, cfg.endpoint, "", managed=False),
            ModelRequest(job="note", instructions="I", input="X"),
        )
    assert err.value.code == "unreachable"
    assert sample(metrics, "onvizit_inference_model_retries_total", lane="note", reason="unreachable") == 1
    assert sample(metrics, "onvizit_inference_model_requests_total", lane="note", outcome="unreachable") == 1


async def test_timeout_is_not_retried(server, http):
    server.script = [Reply(body={"output_text": "late"}, delay_s=0.5)]
    with pytest.raises(LlmError) as err:
        await gateway(http).complete(
            lane(server), ModelRequest(job="note", instructions="I", input="X", timeout_s=0.1)
        )
    assert err.value.code == "timeout"
    assert len(server.requests) == 1


async def test_lane_timeout_is_the_default(server, http):
    server.script = [Reply(body={"output_text": "late"}, delay_s=0.5)]
    with pytest.raises(LlmError) as err:
        await gateway(http).complete(
            lane(server, timeout_ms=100), ModelRequest(job="probe", instructions="I", input="X")
        )
    assert err.value.code == "timeout"


@pytest.mark.parametrize(
    ("reply", "code"),
    [
        (Reply(status=404, body={}), "http_4xx"),
        (Reply(status=500, body={}), "http_5xx"),
        (Reply(body="<html>not json</html>"), "bad_response"),
        (Reply(body={"output": "wrong shape"}), "bad_response"),
        (Reply(body={"output": [{"type": "reasoning"}]}), "bad_response"),
    ],
)
async def test_error_codes_come_from_the_closed_set(server, http, reply, code):
    server.script = [reply]
    with pytest.raises(LlmError) as err:
        await gateway(http, llm_retries=0).complete(
            lane(server), ModelRequest(job="note", instructions="I", input="X")
        )
    assert err.value.code == code and code in ERROR_CODES


async def test_bearer_key_is_sent_when_the_lane_has_one(http):
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"output_text": "ok"})

    async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
        cfg = LaneConfig("note", OPENAI_RESPONSES, "http://127.0.0.1:8790/v1", MODEL, 1000)
        await gateway(client).complete(
            ResolvedLane(cfg, cfg.endpoint, "k-1", managed=False),
            ModelRequest(job="note", instructions="I", input="X"),
        )
        await gateway(client).complete(
            ResolvedLane(cfg, cfg.endpoint, "", managed=False),
            ModelRequest(job="note", instructions="I", input="X"),
        )
    assert seen[0].headers["authorization"] == "Bearer k-1"
    assert "authorization" not in seen[1].headers


async def test_concurrency_limit_holds_and_in_flight_returns_to_zero(server, http):
    server.default = Reply(body={"output_text": "ok"}, delay_s=0.05)
    metrics = Metrics()
    gw = gateway(http, metrics, llm_max_parallel=3)
    results = await asyncio.gather(
        *(gw.complete(lane(server), ModelRequest(job="icd", instructions="I", input="X")) for _ in range(12))
    )
    assert len(results) == 12
    assert server.max_in_flight == 3
    assert gw.in_flight == 0
    assert sample(metrics, "onvizit_inference_model_in_flight") == 0
    assert max(r.queue_ms for r in results) > 0


async def test_limit_can_be_changed_without_restart_and_is_clamped(server, http):
    server.default = Reply(body={"output_text": "ok"}, delay_s=0.05)
    gw = gateway(http, llm_max_parallel=1)
    gw.set_max_parallel(4)
    await asyncio.gather(
        *(gw.complete(lane(server), ModelRequest(job="icd", instructions="I", input="X")) for _ in range(8))
    )
    assert server.max_in_flight == 4
    gw.set_max_parallel(100000)
    assert gw.max_parallel == 256
    gw.set_max_parallel(0)
    assert gw.max_parallel == 1


async def test_a_cancelled_call_gives_its_slot_back(server, http):
    server.script = [Reply(body={"output_text": "late"}, delay_s=0.4)]
    gw = gateway(http, llm_max_parallel=1)
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(
            gw.complete(lane(server), ModelRequest(job="ranker", instructions="I", input="X")), 0.05
        )
    assert gw.in_flight == 0
    again = await gw.complete(lane(server), ModelRequest(job="ranker", instructions="I", input="X"))
    assert again.text == "ok"


async def test_latency_histograms_have_queue_and_upstream_phases(server, http):
    metrics = Metrics()
    await gateway(http, metrics).complete(lane(server), ModelRequest(job="note", instructions="I", input="X"))
    name = "onvizit_inference_model_latency_seconds_count"
    assert sample(metrics, name, lane="note", stage="queue", route="other") == 1
    assert sample(metrics, name, lane="note", stage="upstream", route="other") == 1


async def test_no_prompt_or_response_text_in_logs_or_metrics(server, http, caplog):
    from prometheus_client import generate_latest

    secret_out = f"{CANARY_WORD} {CANARY_NUMBER}"
    server.script = [
        flat(f"not json {secret_out}"),
        flat(f"still not json {secret_out}"),
        Reply(status=500, body={}),
    ]
    metrics = Metrics()
    gw = gateway(http, metrics, llm_retries=0)
    req = ModelRequest(
        job="extraction",
        instructions=f"I {CANARY_WORD}",
        input=json.dumps({"text": f"{CANARY_WORD} {CANARY_NUMBER}"}),
        schema=SCHEMA,
    )
    with caplog.at_level(logging.DEBUG):
        result = await gw.complete(lane(server), req)
        assert result.schema_valid is False
        with pytest.raises(LlmError) as err:
            await gw.complete(lane(server), req)
    exposition = generate_latest(metrics.registry).decode()
    haystack = "\n".join([caplog.text, exposition, str(err.value), repr(err.value)])
    assert CANARY_WORD not in haystack and CANARY_NUMBER not in haystack
    assert "127.0.0.1" not in exposition and MODEL not in exposition


# ---- review round: the lane-style chat() call honours the configured retry count


def chat_messages() -> list[dict[str, str]]:
    return [{"role": "system", "content": "I"}, {"role": "user", "content": "X"}]


async def test_lane_style_chat_uses_the_configured_retry_count(server, http):
    server.script = [Reply(status=503, body={})] * 3 + [flat("tamam")]
    gw = gateway(http, llm_retries=3)
    answer = await gw.chat(lane(server), chat_messages())
    assert answer.text == "tamam"
    assert len(server.requests) == 4  # one call + three retries


async def test_lane_style_chat_with_zero_configured_retries_sends_one_request(server, http):
    server.script = [Reply(status=503, body={})]
    gw = gateway(http, llm_retries=0)
    with pytest.raises(LlmError, match="http_5xx"):
        await gw.chat(lane(server), chat_messages())
    assert len(server.requests) == 1


async def test_lane_style_chat_explicit_retries_override_the_configured_count(server, http):
    # rank and rank_plan pass retries=0 whatever the setting says.
    server.script = [Reply(status=503, body={})]
    gw = gateway(http, llm_retries=3)
    with pytest.raises(LlmError, match="http_5xx"):
        await gw.chat(lane(server), chat_messages(), retries=0)
    assert len(server.requests) == 1


async def test_set_retries_changes_lane_style_chat_while_running(server, http):
    server.script = [Reply(status=503, body={})] * 2 + [flat("tamam")]
    gw = gateway(http, llm_retries=0)
    gw.set_retries(2)
    assert (await gw.chat(lane(server), chat_messages())).text == "tamam"
    assert len(server.requests) == 3


async def test_http_500_is_not_retried(server, http):
    server.script = [Reply(status=500, body={})]
    gw = gateway(http, llm_retries=3)
    with pytest.raises(LlmError, match="http_5xx"):
        await gw.complete(lane(server), ModelRequest(job="extraction", instructions="I", input="X"))
    assert len(server.requests) == 1


async def test_reasoning_item_with_content_is_not_part_of_the_answer(server, http):
    server.script = [
        Reply(
            body={
                "output": [
                    {"type": "reasoning", "content": [{"type": "output_text", "text": "dusunce "}]},
                    {"type": "message", "content": [{"type": "output_text", "text": "cevap"}]},
                ]
            }
        )
    ]
    result = await gateway(http).complete(
        lane(server), ModelRequest(job="extraction", instructions="I", input="X")
    )
    assert result.text == "cevap"
