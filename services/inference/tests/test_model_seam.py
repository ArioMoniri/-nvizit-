"""The seam keeps the existing chat adapter unchanged and carries the lanes to the new provider."""

from __future__ import annotations

import asyncio
import json
import re
from pathlib import Path

import httpx
import pytest
import respx
from onvizit_inference.config import Settings, load_settings
from onvizit_inference.llm import LlmClient, LlmError
from onvizit_inference.metrics import Metrics
from onvizit_inference.model import ModelGateway, ModelRequest
from onvizit_inference.model.gateway import outcome_of
from onvizit_inference.registry import OPENAI_RESPONSES, LaneConfig, ResolvedLane, env_lanes

from tests.conftest import AUTH, LLM, METRICS_AUTH, chat_response, llm_bodies, medlog_bodies

SRC = Path(__file__).resolve().parents[1] / "src" / "onvizit_inference"
CHAT_LANE = ResolvedLane(
    LaneConfig("extraction", "openai_compatible", LLM, "m-1", 1000), LLM, "key", managed=False
)
MESSAGES = [{"role": "system", "content": "S"}, {"role": "user", "content": "U"}]
SCHEMA = {"type": "object", "properties": {"n": {"type": "integer"}}, "required": ["n"]}
ELIGIBLE = ["chest_pain_onset", "chest_pain_radiation", "dyspnea"]


def sample(metrics: Metrics, name: str, **labels: str) -> float:
    return metrics.registry.get_sample_value(name, labels) or 0.0


def test_no_lane_imports_the_old_client_directly():
    offenders = [
        p.name
        for p in (SRC / "lanes").glob("*.py")
        if re.search(r"onvizit_inference\.llm\b|import llm\b", p.read_text(encoding="utf-8"))
    ]
    assert offenders == []


async def test_chat_through_the_seam_sends_the_same_request_as_the_old_client():
    kwargs = {"structured": {"json": SCHEMA}, "max_tokens": 77, "timeout_s": 3.0, "retries": 0}
    async with httpx.AsyncClient() as client:
        with respx.mock() as router:
            route = router.post(f"{LLM}/chat/completions").mock(return_value=chat_response('{"n": 1}', "m-1"))
            old = await LlmClient(client).chat(CHAT_LANE, MESSAGES, **kwargs)
            metrics = Metrics()
            gateway = ModelGateway(client, Settings(), metrics)
            gateway.guard.max_tokens = {}  # the lane's own budget (model.max_output: test_model_guard.py)
            new = await gateway.chat(CHAT_LANE, MESSAGES, **kwargs)
    first, second = (c.request for c in route.calls)
    # The same request, and the model guard's thinking switch (off by default, site P0 2026-12-23).
    assert json.loads(second.content) == {
        **json.loads(first.content),
        "chat_template_kwargs": {"enable_thinking": False},
    }
    assert first.headers["authorization"] == second.headers["authorization"] == "Bearer key"
    assert new == old
    labels = {"lane": "extraction", "outcome": "ok"}
    assert sample(metrics, "onvizit_inference_model_requests_total", **labels) == 1


async def test_chat_through_the_seam_keeps_the_old_error_codes():
    metrics = Metrics()
    async with httpx.AsyncClient() as client:
        with respx.mock() as router:
            router.post(f"{LLM}/chat/completions").mock(return_value=httpx.Response(429))
            with pytest.raises(LlmError, match="http_429"):
                await ModelGateway(client, Settings(), metrics).chat(CHAT_LANE, MESSAGES)
    labels = {"lane": "extraction", "outcome": "http_4xx"}
    assert sample(metrics, "onvizit_inference_model_requests_total", **labels) == 1


async def test_complete_on_the_chat_provider_uses_chat_completions_and_validates():
    async with httpx.AsyncClient() as client:
        with respx.mock() as router:
            router.post(f"{LLM}/chat/completions").mock(return_value=chat_response('{"n": 4}', "m-1"))
            result = await ModelGateway(client, Settings(), Metrics()).complete(
                CHAT_LANE, ModelRequest(job="note", instructions="S", input="U", schema=SCHEMA)
            )
            sent = llm_bodies(router)[0]
    assert result.data == {"n": 4} and result.schema_valid is True
    assert sent["messages"] == MESSAGES
    # Only OpenAI chat fields: the schema as response_format json_schema, no vLLM extension.
    assert sent["response_format"] == {
        "type": "json_schema",
        "json_schema": {"name": "note", "schema": SCHEMA, "strict": True},
    }
    assert "structured_outputs" not in sent


def test_outcome_labels_are_a_closed_set():
    assert outcome_of("http_429") == "http_4xx"
    assert outcome_of("http_503") == "http_5xx"
    assert outcome_of("timeout") == "timeout"
    assert outcome_of("anything else") == "error"


def test_provider_parallelism_and_retries_come_from_settings(monkeypatch):
    monkeypatch.delenv("LAMBDA_API_KEY", raising=False)
    monkeypatch.setenv("ONVIZIT_LLM_BASE_URL", "http://127.0.0.1:8790/v1/responses")
    monkeypatch.setenv("ONVIZIT_LLM_PROVIDER", "openai_responses")
    monkeypatch.setenv("ONVIZIT_LLM_MAX_PARALLEL", "256")
    monkeypatch.setenv("ONVIZIT_LLM_RETRIES", "2")
    monkeypatch.setenv("ONVIZIT_LLM_BACKOFF_MS", "50")
    monkeypatch.setenv("ONVIZIT_LLM_TIMEOUT_MS", "8000")
    settings = load_settings()
    assert settings.llm_max_parallel == 256 and settings.llm_retries == 2 and settings.llm_backoff_ms == 50
    lanes = env_lanes(settings)
    assert lanes["extraction"].provider == OPENAI_RESPONSES
    assert lanes["extraction"].timeout_ms == 8000


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("ONVIZIT_LLM_MAX_PARALLEL", "257"),
        ("ONVIZIT_LLM_MAX_PARALLEL", "0"),
        ("ONVIZIT_LLM_RETRIES", "6"),
        ("ONVIZIT_LLM_PROVIDER", "something_else"),
    ],
)
def test_out_of_range_settings_fail_startup(monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    with pytest.raises(ValueError, match=name):
        load_settings()


def test_defaults_keep_todays_provider():
    assert env_lanes(Settings(llm_base_url=LLM))["ranker"].provider == "openai_compatible"


# ---- the existing lanes over the Responses provider (through the app, as the API calls them)


def responses_reply(text: str) -> httpx.Response:
    return httpx.Response(
        200, json={"output": [{"type": "message", "content": [{"type": "output_text", "text": text}]}]}
    )


def rank_body() -> dict:
    return {
        "session_id": "s-1",
        "eligible": ELIGIBLE,
        "context": {"department": "kardiyoloji", "answered": ["chest_pain"]},
        "deadline_ms": 800,
        "ai_processing_cross_border": True,
    }


def reasoned(pick: str) -> str:
    return json.dumps(
        {
            "hypotheses": [{"label": "h", "why_item_ids": ["chest_pain"]}],
            "candidates": [
                {"item_id": i, "discriminates": [0], "value": 0.9 if i == pick else 0.1} for i in ELIGIBLE
            ],
            "pick": pick,
        }
    )


def test_rank_lane_works_over_the_responses_provider(make_client, router):
    route = router.post(f"{LLM}/responses").mock(
        return_value=responses_reply("```json\n" + reasoned("dyspnea") + "\n```")
    )
    client = make_client(llm_provider="openai_responses")
    resp = client.post("/internal/rank", json=rank_body(), headers=AUTH)
    assert resp.status_code == 200 and resp.json()["item_id"] == "dyspnea"
    sent = json.loads(route.calls[0].request.content)
    assert set(sent) == {"model", "instructions", "input", "chat_template_kwargs"}
    assert sent["chat_template_kwargs"] == {"enable_thinking": False}
    assert json.loads(sent["input"])  # the lane's user payload, unchanged
    assert medlog_bodies(router)[0]["schema_valid"] is True


def test_medlog_input_reference_does_not_depend_on_the_provider(make_client, router):
    router.post(f"{LLM}/chat/completions").mock(return_value=chat_response(reasoned("dyspnea")))
    router.post(f"{LLM}/responses").mock(return_value=responses_reply(reasoned("dyspnea")))
    make_client().post("/internal/rank", json=rank_body(), headers=AUTH)
    make_client(llm_provider="openai_responses").post("/internal/rank", json=rank_body(), headers=AUTH)
    first, second = medlog_bodies(router)
    assert first["input_ref"] == second["input_ref"]
    assert first["output_ref"] == second["output_ref"]


def test_rank_lane_falls_back_when_the_responses_endpoint_is_down(make_client, router):
    router.post(f"{LLM}/responses").mock(return_value=httpx.Response(500))
    client = make_client(llm_provider="openai_responses")
    resp = client.post("/internal/rank", json=rank_body(), headers=AUTH)
    assert resp.status_code == 502
    assert resp.json()["error"]["code"] == "http_5xx"


# ---- probe


def test_probe_endpoint_reports_latency_and_capabilities(make_client, router):
    def handler(request: httpx.Request) -> httpx.Response:
        body = json.loads(request.content)
        if "text" in body:
            return httpx.Response(400, json={"error": "unknown field"})
        assert "ping" in body["input"]
        return httpx.Response(
            200, json={"output_text": "ok", "usage": {"input_tokens": 5, "output_tokens": 1}}
        )

    router.post(f"{LLM}/responses").mock(side_effect=handler)
    client = make_client(llm_provider="openai_responses")
    resp = client.post("/internal/probe/extraction", headers=METRICS_AUTH)
    assert resp.status_code == 200
    report = resp.json()
    assert report["ok"] is True and report["code"] == "ok"
    assert isinstance(report["latency_ms"], int)
    assert report["usage_reported"] is True
    assert report["token_limit"] is True and report["structured"] == "prompt"
    # The accepted optional fields are now used by the lane; the refused one is not.
    router.post(f"{LLM}/responses").mock(return_value=responses_reply(reasoned("dyspnea")))
    client.post("/internal/rank", json=rank_body(), headers=AUTH)
    lane_calls = [
        json.loads(c.request.content) for c in router.calls if c.request.url.path.endswith("/responses")
    ]
    sent = lane_calls[-1]
    assert sent["temperature"] == 0 and "max_output_tokens" in sent and "text" not in sent


def test_probe_endpoint_reports_a_dead_endpoint_and_needs_a_token(make_client, router):
    router.post(f"{LLM}/responses").mock(side_effect=httpx.ConnectError("down"))
    client = make_client(llm_provider="openai_responses")
    assert client.post("/internal/probe/extraction").status_code == 401
    report = client.post("/internal/probe/extraction", headers=AUTH).json()
    assert report["ok"] is False and report["code"] == "unreachable"
    assert client.post("/internal/probe/tts", headers=AUTH).status_code == 404
    assert client.post("/internal/probe/nope", headers=AUTH).status_code == 404


def test_probe_command_prints_latency(capsys, monkeypatch):
    from onvizit_inference.model.probe import CANARY_INPUT, main

    for name in ("ONVIZIT_LLM_BASE_URL", "ONVIZIT_LLM_PROVIDER", "ONVIZIT_LLM_MODEL"):
        monkeypatch.delenv(name, raising=False)
    seen: list[dict] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(json.loads(request.content))
        return httpx.Response(200, json={"output_text": '{"ok": true}'})

    client = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    code = main(["--endpoint", "http://127.0.0.1:8790/v1/responses", "--model", "m-1"], client=client)
    out = capsys.readouterr().out
    assert code == 0
    assert re.search(r"^latency_ms: \d+$", out, re.M) and "ok: yes" in out and "structured: native" in out
    assert seen[0] == {
        "model": "m-1",
        "instructions": seen[0]["instructions"],
        "input": CANARY_INPUT,
        "chat_template_kwargs": {"enable_thinking": False},
    }

    assert main([], client=client) == 2  # no endpoint configured


def test_probe_command_exit_code_on_failure(capsys):
    from onvizit_inference.model.probe import main

    client = httpx.AsyncClient(transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    code = main(["--endpoint", "http://127.0.0.1:8790/v1", "--model", "m-1", "--json"], client=client)
    assert code == 1
    assert json.loads(capsys.readouterr().out)["code"] == "http_5xx"


# ---- a failed or cancelled call gives its slot back (the path today's lanes use)


async def test_chat_lane_error_releases_the_slot():
    async with httpx.AsyncClient() as client:
        gw = ModelGateway(client, Settings(llm_max_parallel=1), Metrics())
        with respx.mock() as router:
            route = router.post(f"{LLM}/chat/completions")
            route.mock(return_value=httpx.Response(429))
            with pytest.raises(LlmError, match="http_429"):
                await gw.chat(CHAT_LANE, MESSAGES)
            assert gw.in_flight == 0
            route.mock(return_value=chat_response("ok", "m-1"))
            answer = await asyncio.wait_for(gw.chat(CHAT_LANE, MESSAGES), timeout=2)
    assert answer.text == "ok" and gw.in_flight == 0


async def test_chat_lane_cancelled_by_a_deadline_releases_the_slot():
    async def stall(request: httpx.Request) -> httpx.Response:
        await asyncio.sleep(30)
        return chat_response("late", "m-1")

    metrics = Metrics()
    async with httpx.AsyncClient() as client:
        gw = ModelGateway(client, Settings(llm_max_parallel=1), metrics)
        with respx.mock() as router:
            route = router.post(f"{LLM}/chat/completions")
            route.mock(side_effect=stall)
            with pytest.raises(asyncio.TimeoutError):
                await asyncio.wait_for(gw.chat(CHAT_LANE, MESSAGES, retries=0), timeout=0.05)
            assert gw.in_flight == 0
            route.mock(side_effect=None, return_value=chat_response("ok", "m-1"))
            answer = await asyncio.wait_for(gw.chat(CHAT_LANE, MESSAGES), timeout=2)
    assert answer.text == "ok" and gw.in_flight == 0
    labels = {"lane": "extraction", "outcome": "error"}
    assert sample(metrics, "onvizit_inference_model_requests_total", **labels) == 1


async def test_complete_error_releases_the_slot():
    async with httpx.AsyncClient() as client:
        gw = ModelGateway(client, Settings(llm_max_parallel=1), Metrics())
        req = ModelRequest(job="note", instructions="S", input="U", retries=0)
        with respx.mock() as router:
            route = router.post(f"{LLM}/chat/completions")
            route.mock(return_value=httpx.Response(429))
            with pytest.raises(LlmError, match="http_429"):
                await gw.complete(CHAT_LANE, req)
            assert gw.in_flight == 0
            route.mock(return_value=chat_response("ok", "m-1"))
            result = await asyncio.wait_for(gw.complete(CHAT_LANE, req), timeout=2)
    assert result.text == "ok" and gw.in_flight == 0


async def test_chat_lane_keeps_one_retry_whatever_the_retry_setting():
    # ONVIZIT_LLM_RETRIES is for the Responses provider; today's chat lanes stay as they were.
    async with httpx.AsyncClient() as client:
        with respx.mock() as router:
            route = router.post(f"{LLM}/chat/completions").mock(return_value=httpx.Response(503))
            with pytest.raises(LlmError, match="http_503"):
                await ModelGateway(client, Settings(llm_retries=3), Metrics()).chat(CHAT_LANE, MESSAGES)
    assert route.call_count == 2
