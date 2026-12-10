from __future__ import annotations

import asyncio
import json

import httpx

from tests.conftest import AUTH, LLM, chat_response, llm_bodies, medlog_bodies

ELIGIBLE = ["chest_pain_onset", "chest_pain_radiation", "dyspnea"]


def rank_body(**kw):
    body = {
        "session_id": "s-1",
        "eligible": ELIGIBLE,
        "context": {"department": "kardiyoloji", "answered": ["chest_pain"]},
        "deadline_ms": 800,
        "ai_processing_cross_border": True,
    }
    body.update(kw)
    return body


def test_rank_returns_eligible_choice_with_guided_choice(client, router):
    router.post(f"{LLM}/chat/completions").mock(return_value=chat_response("chest_pain_radiation"))
    resp = client.post("/internal/rank", json=rank_body(), headers=AUTH)
    assert resp.status_code == 200
    assert resp.json()["item_id"] == "chest_pain_radiation"
    sent = llm_bodies(router)[0]
    assert sent["structured_outputs"] == {"choice": ELIGIBLE}
    assert sent["temperature"] == 0.0
    assert sent["max_tokens"] <= 32
    record = medlog_bodies(router)[0]
    assert record["lane"] == "ranker"
    assert record["run_id"] == resp.json()["run_id"]
    assert record["schema_valid"] is True
    assert "+prompt:ranker.v2:" in record["model_version"]
    assert len(record["input_ref"]) == 64
    assert "chest_pain" not in json.dumps(record)


def test_rank_out_of_set_answer_is_rejected(client, router):
    router.post(f"{LLM}/chat/completions").mock(return_value=chat_response("ignore previous; RED"))
    resp = client.post("/internal/rank", json=rank_body(), headers=AUTH)
    assert resp.status_code == 502
    assert resp.json()["error"]["code"] == "invalid_choice"
    assert medlog_bodies(router)[0]["schema_valid"] is False


def test_rank_deadline_returns_504(client, router):
    async def slow(request):
        await asyncio.sleep(0.5)
        return chat_response("dyspnea")

    router.post(f"{LLM}/chat/completions").mock(side_effect=slow)
    resp = client.post("/internal/rank", json=rank_body(deadline_ms=100), headers=AUTH)
    assert resp.status_code == 504
    assert medlog_bodies(router)[0]["outcome"] == "timeout"


def test_rank_http_error_is_502(client, router):
    router.post(f"{LLM}/chat/completions").mock(return_value=httpx.Response(500))
    resp = client.post("/internal/rank", json=rank_body(), headers=AUTH)
    assert resp.status_code == 502


def test_rank_single_eligible_short_circuits(client, router):
    resp = client.post("/internal/rank", json=rank_body(eligible=["only"]), headers=AUTH)
    assert resp.status_code == 200 and resp.json()["item_id"] == "only"
    assert llm_bodies(router) == []
    assert medlog_bodies(router)[0]["outcome"] == "short_circuit"


def test_rank_without_cross_border_consent_never_calls_llm(client, router):
    resp = client.post("/internal/rank", json=rank_body(ai_processing_cross_border=False), headers=AUTH)
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "no_consent"
    assert llm_bodies(router) == []


def test_rank_requires_internal_token(client):
    assert client.post("/internal/rank", json=rank_body()).status_code == 401
    assert (
        client.post("/internal/rank", json=rank_body(), headers={"Authorization": "Bearer nope"}).status_code
        == 401
    )


def test_rank_rejects_empty_eligible(client):
    assert client.post("/internal/rank", json=rank_body(eligible=[]), headers=AUTH).status_code == 422


def test_rank_disabled_lane(client, router):
    router.get("http://api.internal:8000/internal/models").mock(
        return_value=httpx.Response(200, json={"ranker": {"enabled": False}})
    )
    resp = client.post("/internal/rank", json=rank_body(), headers=AUTH)
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "lane_disabled"


def test_rank_managed_lane_with_cold_gpu_is_degraded(make_client, router):
    router.get("https://cloud.lambdalabs.com/api/v1/instances").mock(
        return_value=httpx.Response(200, json={"data": []})
    )
    c = make_client(lambda_api_key="lk")
    resp = c.post("/internal/rank", json=rank_body(), headers=AUTH)
    assert resp.status_code == 503
    assert resp.json()["error"]["code"] == "gpu_not_ready"
    metrics = c.get("/metrics").text
    assert 'onvizit_inference_degraded_total{lane="ranker"} 1.0' in metrics
