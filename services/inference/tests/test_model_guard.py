"""Site P0 2026-12-23: the hospital's model thinks before it answers and every lane ran into its timeout.

The model guard (model/guard.py): no built-in name (empty = no call), an optional allow list (set: a name off
it is refused with nothing sent), thinking off by default (``chat_template_kwargs.enable_thinking: false``)
with a per-lane switch, ``model.extra_body`` merged into every request, a per-lane ``max_tokens``, and a
``reasoning_content`` that is never read, logged or kept. Plus the booth's interactive budget on the lanes
the patient waits on (a ``deadline_ms`` the lane cuts its model call at).
"""

from __future__ import annotations

import asyncio
import json
import logging
import time

import httpx
import pytest
import respx
from onvizit_inference import connections
from onvizit_inference.config import Settings
from onvizit_inference.llm import LlmError
from onvizit_inference.metrics import Metrics
from onvizit_inference.model import ModelGateway, ModelRequest
from onvizit_inference.model.guard import (
    ModelGuard,
    merge,
    redact,
    valid_extra_body,
)
from onvizit_inference.model.probe import probe_lane
from onvizit_inference.registry import OPENAI_RESPONSES, LaneConfig, ResolvedLane
from onvizit_inference.runtime_settings import apply_settings, parse

from tests.conftest import AUTH, LLM, TEST_MODEL, llm_bodies, load_fixture, medlog_bodies
from tests.fakes.chat_server import VllmLikeServer

SCHEMA = {"type": "object", "properties": {"n": {"type": "integer"}}, "required": ["n"]}
MESSAGES = [{"role": "system", "content": "S"}, {"role": "user", "content": "U"}]
#: Stands for patient words a thinking model may repeat in its reasoning: never to be logged or kept.
CANARY = "hasta-metni-kanarya"


def chat_lane(model: str = TEST_MODEL, lane: str = "planner") -> ResolvedLane:
    return ResolvedLane(LaneConfig(lane, "openai_compatible", LLM, model, 2000), LLM, "key", managed=False)


def responses_lane(model: str = TEST_MODEL, lane: str = "planner") -> ResolvedLane:
    return ResolvedLane(LaneConfig(lane, OPENAI_RESPONSES, LLM, model, 2000), LLM, "", managed=False)


def thinking_reply(
    content: str | None, reasoning: str, tokens: int = 40, thought: int = 31
) -> httpx.Response:
    """A chat answer of a thinking model: the answer in ``content``, its thinking in ``reasoning_content``."""
    return httpx.Response(
        200,
        json={
            "model": TEST_MODEL,
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": content, "reasoning_content": reasoning},
                    "finish_reason": "stop",
                }
            ],
            "usage": {
                "completion_tokens": tokens,
                "completion_tokens_details": {"reasoning_tokens": thought},
            },
        },
    )


def plain(content: str) -> httpx.Response:
    return thinking_reply(content, "", tokens=3, thought=0)


def sample(metrics: Metrics, name: str, **labels: str) -> float:
    return metrics.registry.get_sample_value(name, labels) or 0.0


# --- the request body ---------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("thinking", "lanes", "job", "expected"),
    [
        ("off", {}, "planner", False),
        ("on", {}, "planner", True),
        ("off", {"note": "on"}, "note", True),
        ("on", {"planner": "off"}, "planner", False),
    ],
)
async def test_thinking_is_off_unless_switched_on_globally_or_for_the_lane(thinking, lanes, job, expected):
    async with httpx.AsyncClient() as client:
        with respx.mock() as router:
            route = router.post(f"{LLM}/chat/completions").mock(return_value=plain('{"n": 1}'))
            gateway = ModelGateway(client, Settings(), Metrics())
            gateway.set_guard(thinking=thinking, thinking_lanes=lanes)
            await gateway.chat(chat_lane(lane=job), MESSAGES, structured={"json": SCHEMA})
    body = json.loads(route.calls[0].request.content)
    assert body["chat_template_kwargs"] == {"enable_thinking": expected}


async def test_the_default_sends_thinking_off_on_both_api_styles():
    async with httpx.AsyncClient() as client:
        with respx.mock() as router:
            chat = router.post(f"{LLM}/chat/completions").mock(return_value=plain('{"n": 1}'))
            resp = router.post(f"{LLM}/responses").mock(
                return_value=httpx.Response(200, json={"output_text": '{"n": 1}'})
            )
            gateway = ModelGateway(client, Settings(), Metrics())
            await gateway.chat(chat_lane(), MESSAGES, structured={"json": SCHEMA})
            await gateway.complete(responses_lane(), ModelRequest(job="planner", instructions="I", input="X"))
    for route in (chat, resp):
        assert json.loads(route.calls[0].request.content)["chat_template_kwargs"] == {
            "enable_thinking": False
        }


async def test_the_extra_body_is_merged_into_every_request_and_never_replaces_the_model():
    extra = {"chat_template_kwargs": {"custom": 1}, "top_k": 20, "model": "other-model"}
    assert not valid_extra_body(extra)  # refused when set...
    async with httpx.AsyncClient() as client:
        with respx.mock() as router:
            chat = router.post(f"{LLM}/chat/completions").mock(return_value=plain('{"n": 1}'))
            resp = router.post(f"{LLM}/responses").mock(
                return_value=httpx.Response(200, json={"output_text": "ok"})
            )
            gateway = ModelGateway(client, Settings(), Metrics())
            gateway.set_guard(extra_body={"chat_template_kwargs": {"custom": 1}, "top_k": 20})
            gateway.guard.extra_body["model"] = "other-model"  # ...and dropped here, should one get in
            await gateway.chat(chat_lane(), MESSAGES, structured={"json": SCHEMA})
            await gateway.complete(responses_lane(), ModelRequest(job="planner", instructions="I", input="X"))
    for route in (chat, resp):
        body = json.loads(route.calls[0].request.content)
        assert body["model"] == TEST_MODEL
        assert body["top_k"] == 20
        assert body["chat_template_kwargs"] == {"enable_thinking": False, "custom": 1}
    chat_body = json.loads(chat.calls[0].request.content)
    assert chat_body["response_format"]["type"] == "json_schema" and chat_body["messages"]


def test_merge_is_one_level_deep_and_redaction_hides_secrets():
    body = {"model": "m", "chat_template_kwargs": {"enable_thinking": False}, "temperature": 0}
    out = merge(dict(body), {"chat_template_kwargs": {"x": 1}, "temperature": 0.2, "messages": []})
    assert out == {
        "model": "m",
        "chat_template_kwargs": {"enable_thinking": False, "x": 1},
        "temperature": 0.2,
    }
    assert redact({"api_key": "s", "a": {"X-Auth-Token": "t", "b": 1}, "c": [{"secret": "z"}]}) == {
        "api_key": "***",
        "a": {"X-Auth-Token": "***", "b": 1},
        "c": [{"secret": "***"}],
    }


async def test_an_endpoint_that_refuses_the_thinking_field_still_answers_without_it(caplog):
    """A server that knows only OpenAI's fields (400 naming ``chat_template_kwargs``): the fields are dropped
    for that endpoint, logged once with codes only, and the same request goes again without them."""
    server = VllmLikeServer(
        lambda body: {"n": 1}, model=TEST_MODEL, latency_s=0.0, strict_openai=True
    ).start()
    caplog.set_level(logging.INFO, logger="onvizit.inference.model")
    try:
        lane = ResolvedLane(
            LaneConfig("planner", "openai_compatible", server.base_url, TEST_MODEL, 5000),
            server.base_url,
            "",
            managed=False,
        )
        async with httpx.AsyncClient(trust_env=False) as client:
            gateway = ModelGateway(client, Settings(), Metrics())
            first = await gateway.chat(lane, MESSAGES, structured={"json": SCHEMA})
            second = await gateway.chat(lane, MESSAGES, structured={"json": SCHEMA})
    finally:
        server.stop()
    assert json.loads(first.text) == json.loads(second.text) == {"n": 1}
    assert server.statuses == [400, 200, 200]
    assert "chat_template_kwargs" in server.requests[0]
    assert all("chat_template_kwargs" not in body for body in server.requests[1:])
    assert all(body["response_format"]["type"] == "json_schema" for body in server.requests)
    assert [r.getMessage() for r in caplog.records].count("model_extra_fields_refused") == 1


async def test_a_responses_endpoint_that_refuses_the_field_still_answers_without_it():
    async with httpx.AsyncClient() as client:
        with respx.mock() as router:
            route = router.post(f"{LLM}/responses").mock(
                side_effect=[
                    httpx.Response(
                        400, json={"error": {"message": "Unknown parameter: 'chat_template_kwargs'"}}
                    ),
                    httpx.Response(200, json={"output_text": "ok"}),
                    httpx.Response(200, json={"output_text": "ok"}),
                ]
            )
            gateway = ModelGateway(client, Settings(), Metrics())
            req = ModelRequest(job="planner", instructions="I", input="X")
            assert (await gateway.complete(responses_lane(), req)).text == "ok"
            assert (await gateway.complete(responses_lane(), req)).text == "ok"
    sent = [json.loads(c.request.content) for c in route.calls]
    assert "chat_template_kwargs" in sent[0] and all("chat_template_kwargs" not in b for b in sent[1:])


# --- no name, and the allow list ------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("name", "allowed", "code"),
    [("", (), "model_not_configured"), ("test-model-b", ("test-model-a",), "model_not_allowed")],
)
async def test_no_name_or_a_name_off_the_list_is_refused_with_nothing_sent(caplog, name, allowed, code):
    rows: list[dict] = []
    metrics = Metrics()
    caplog.set_level(logging.INFO, logger="onvizit.inference.model")
    async with httpx.AsyncClient() as client:
        with respx.mock(assert_all_called=False) as router:
            chat = router.post(f"{LLM}/chat/completions").mock(return_value=plain('{"n": 1}'))
            resp = router.post(f"{LLM}/responses").mock(return_value=httpx.Response(200, json={}))
            settings = Settings(llm_allowed_names=allowed, llm_usage_rows=True)
            gateway = ModelGateway(client, settings, metrics, on_usage=rows.append)
            with pytest.raises(LlmError) as one:
                await gateway.chat(chat_lane(name), MESSAGES, structured={"json": SCHEMA})
            with pytest.raises(LlmError) as two:
                await gateway.complete(
                    responses_lane(name), ModelRequest(job="note", instructions="I", input="X")
                )
            report = await probe_lane(gateway, responses_lane(name))
    assert one.value.code == two.value.code == report.code == code and report.ok is False
    assert not chat.called and not resp.called, "no request was sent"
    assert gateway.in_flight == 0 and gateway.live()["breaker"] == "closed"
    assert sample(metrics, "onvizit_inference_model_requests_total", lane="planner", outcome=code) == 1
    assert [r["outcome"] for r in rows] == [code, code]
    refused = [r for r in caplog.records if r.getMessage() == "model_call_refused"]
    assert [r.__dict__["error"] for r in refused] == [code, code]
    if name:
        assert name not in caplog.text, "the name is never logged"


async def test_an_empty_allow_list_puts_no_limit_on_the_name():
    async with httpx.AsyncClient() as client:
        with respx.mock() as router:
            route = router.post(f"{LLM}/chat/completions").mock(return_value=plain('{"n": 1}'))
            gateway = ModelGateway(client, Settings(llm_allowed_names=()), Metrics())
            await gateway.chat(chat_lane("test-model-b"), MESSAGES, structured={"json": SCHEMA})
    assert json.loads(route.calls[0].request.content)["model"] == "test-model-b"


def test_a_lane_with_no_model_name_takes_its_rules_path_without_a_request(make_client, router):
    chat = router.post(f"{LLM}/chat/completions").mock(return_value=plain('{"add_items": []}'))
    client = make_client(llm_model="")
    resp = client.post("/internal/plan", json=_plan_body(), headers=AUTH)
    assert resp.status_code == 502 and resp.json()["error"]["code"] == "model_not_configured"
    assert not chat.called and llm_bodies(router) == []
    assert medlog_bodies(router)[0]["outcome"] == "error"


def test_the_model_row_says_not_allowed_or_not_configured(make_client, router):
    guard = ModelGuard()
    assert connections.model_availability("model", TEST_MODEL, guard) is None
    assert connections.model_availability("stt", "", guard) is None
    guard.set(allowed=["test-model-b"])
    assert connections.model_availability("model", TEST_MODEL, guard) == {
        "mode": "not_allowed",
        "reason": "model_not_allowed",
    }
    assert connections.model_availability("model", "test-model-b", guard) is None
    assert connections.model_availability("model", "", guard) == {
        "mode": "not_configured",
        "reason": "model_name_not_set",
    }
    client = make_client(llm_allowed_names=("test-model-b",))
    rows = {r["endpoint"]: r for r in client.get("/internal/telemetry", headers=AUTH).json()["endpoints"]}
    assert rows["model"]["availability"] == {"mode": "not_allowed", "reason": "model_not_allowed"}


# --- what a thinking model returns ------------------------------------------------------------------------


async def test_reasoning_content_is_never_the_answer_and_never_logged_or_kept(make_client, router, caplog):
    """The answer is read from ``content`` only. The thinking (it may repeat the patient's words) is in no
    log line, no MEDLOG record and no usage row; only its token count is kept, in a metric."""
    thought = f'{{"add_items": ["pain_character"]}} {CANARY}'
    router.post(f"{LLM}/chat/completions").mock(
        return_value=thinking_reply(
            json.dumps({"add_items": ["pain_severity"]}), thought, tokens=60, thought=48
        )
    )
    caplog.set_level(logging.DEBUG)
    client = make_client()
    resp = client.post("/internal/plan", json=_plan_body(), headers=AUTH)
    assert resp.status_code == 200 and resp.json()["add_items"] == ["pain_severity"]
    assert CANARY not in caplog.text
    assert CANARY not in json.dumps(medlog_bodies(router))
    metrics = client.app.state.services.metrics
    assert sample(metrics, "onvizit_inference_model_tokens_total", lane="planner", kind="reasoning") == 48
    assert sample(metrics, "onvizit_inference_model_tokens_total", lane="planner", kind="output") == 60


async def test_an_answer_only_in_the_reasoning_is_no_answer():
    async with httpx.AsyncClient() as client:
        with respx.mock() as router:
            router.post(f"{LLM}/chat/completions").mock(return_value=thinking_reply(None, '{"n": 7}'))
            result = await ModelGateway(client, Settings(), Metrics()).chat(
                chat_lane(), MESSAGES, structured={"json": SCHEMA}
            )
    assert result.text == "" and "7" not in result.text
    assert result.reasoning_tokens == 31


async def test_responses_reasoning_items_are_skipped_and_counted():
    body = {
        "output": [
            {"type": "reasoning", "content": [{"type": "reasoning_text", "text": f'{{"n": 9}} {CANARY}'}]},
            {
                "type": "message",
                "content": [
                    {"type": "reasoning_text", "text": CANARY},
                    {"type": "output_text", "text": '{"n": 1}'},
                ],
            },
        ],
        "reasoning": {"summary": CANARY},
        "usage": {"input_tokens": 5, "output_tokens": 30, "output_tokens_details": {"reasoning_tokens": 22}},
    }
    metrics = Metrics()
    async with httpx.AsyncClient() as client:
        with respx.mock() as router:
            router.post(f"{LLM}/responses").mock(return_value=httpx.Response(200, json=body))
            result = await ModelGateway(client, Settings(), metrics).complete(
                responses_lane(lane="extraction"),
                ModelRequest(job="extraction", instructions="I", input="X", schema=SCHEMA),
            )
    assert result.data == {"n": 1} and CANARY not in result.text
    assert sample(metrics, "onvizit_inference_model_tokens_total", lane="extraction", kind="reasoning") == 22


# --- output budgets per lane ----------------------------------------------------------------------------


def test_no_lane_budget_is_set_by_default_and_only_lanes_are_named():
    # Empty by default: each lane keeps its own per-request sizing; a set lane overrides only itself.
    guard = ModelGuard()
    assert guard.max_tokens == {}
    assert guard.output_tokens("extraction", 128) == 128 and guard.output_tokens("planner", 512) == 512
    guard.max_tokens = {"planner": 64}
    assert guard.output_tokens("planner", 512) == 64 and guard.output_tokens("extraction", 128) == 128
    good, bad = parse(
        {
            "model.max_output": {"planner": 64},
            "model.thinking_lanes": {"nope": "on"},
            "model.extra_body": {"messages": []},
            "model.allowed_names": ["two words"],
        }
    )
    assert good == {"model.max_output": {"planner": 64}}
    assert sorted(bad) == ["model.allowed_names", "model.extra_body", "model.thinking_lanes"]


def test_the_lanes_max_tokens_is_sent_as_set_in_the_panel(make_client, router):
    router.post(f"{LLM}/chat/completions").mock(return_value=plain('{"add_items": []}'))
    client = make_client()
    svc = client.app.state.services
    assert client.post("/internal/plan", json=_plan_body(), headers=AUTH).status_code == 200
    apply_settings(
        {"model.max_output": {"planner": 64}}, gateway=svc.deps.llm, relay=svc.relay, live=svc.live
    )
    assert client.post("/internal/plan", json=_plan_body(), headers=AUTH).status_code == 200
    sent = [b["max_tokens"] for b in llm_bodies(router)]
    assert sent == [256, 64]


def test_the_guard_keys_are_applied_from_the_panel():
    gateway = ModelGateway(httpx.AsyncClient(), Settings(), Metrics())
    apply_settings(
        {
            "model.allowed_names": ["test-model-a"],
            "model.thinking": "on",
            "model.thinking_lanes": {"planner": "off"},
            "model.extra_body": {"top_k": 20},
        },
        gateway=gateway,
        relay=None,
        live=None,
    )
    guard = gateway.guard
    assert guard.allowed == {"test-model-a"} and guard.thinks("note") and not guard.thinks("planner")
    assert guard.body_extra("note") == {"chat_template_kwargs": {"enable_thinking": True}, "top_k": 20}
    assert guard.public()["allowed_count"] == 1


# --- the booth's interactive budget ----------------------------------------------------------------------


@pytest.mark.parametrize("path", ["/internal/plan", "/internal/interpret"])
def test_a_lane_the_patient_waits_on_cuts_its_model_call_at_the_deadline(make_client, router, path):
    asked: list[bool] = []

    async def slow(request: httpx.Request) -> httpx.Response:
        asked.append(True)
        await asyncio.sleep(20)  # a model that thinks
        return plain('{"add_items": []}')

    router.post(f"{LLM}/chat/completions").mock(side_effect=slow)
    client = make_client()
    body = _plan_body() if path == "/internal/plan" else _interpret_body()
    started = time.monotonic()
    resp = client.post(path, json={**body, "deadline_ms": 400}, headers=AUTH)
    took = time.monotonic() - started
    assert asked and took < 0.4 + 1.5
    if path == "/internal/plan":
        assert resp.status_code == 504 and resp.json()["error"]["code"] == "timeout"
    else:
        assert resp.status_code == 200 and resp.json()["degraded"] is True
    gateway = client.app.state.services.deps.llm
    assert gateway.in_flight == 0 and gateway.live()["breaker"] == "closed"


def _plan_body(**kw) -> dict:
    return {
        "session_id": "s-1",
        "department": "kardiyoloji",
        "catalogue": load_fixture("catalogue_kardiyoloji.json"),
        "planned": ["chest_pain", "dyspnea"],
        "context": {"answered": {"chest_pain": "yes"}},
        "ai_processing_cross_border": True,
        **kw,
    }


def _interpret_body() -> dict:
    item = next(c for c in load_fixture("catalogue_kardiyoloji.json") if c["item_id"] == "pain_severity")
    return {
        "session_id": "s-1",
        "item": item,
        "text": "biraz fazla",
        "language": "tr",
        "ai_processing_cross_border": True,
    }
