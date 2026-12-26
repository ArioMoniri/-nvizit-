from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from tests.conftest import AUTH, LLM, chat_response, llm_bodies, medlog_bodies, sent_choices, sent_schema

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


def reasoned(pick, scores=None, hypotheses=None):
    """A ranker.v2 output: hidden differential, per-candidate scores, pick."""
    return json.dumps(
        {
            "hypotheses": hypotheses
            if hypotheses is not None
            else [
                {"label": "akut koroner sendrom", "why_item_ids": ["chest_pain"]},
                {"label": "kas-iskelet ağrısı", "why_item_ids": ["chest_pain"]},
            ],
            "candidates": scores
            if scores is not None
            else [
                {"item_id": "chest_pain_onset", "discriminates": [1], "value": 0.4},
                {"item_id": "chest_pain_radiation", "discriminates": [0, 1], "value": 0.9},
                {"item_id": "dyspnea", "discriminates": [0], "value": 0.6},
            ],
            "pick": pick,
        },
        ensure_ascii=False,
    )


def test_rank_returns_eligible_choice_from_a_reasoned_json_output(client, router):
    router.post(f"{LLM}/chat/completions").mock(return_value=chat_response(reasoned("chest_pain_radiation")))
    resp = client.post("/internal/rank", json=rank_body(), headers=AUTH)
    assert resp.status_code == 200
    assert resp.json()["item_id"] == "chest_pain_radiation"
    sent = llm_bodies(router)[0]
    schema = sent_schema(sent)
    assert schema["properties"]["pick"]["enum"] == ELIGIBLE
    assert schema["properties"]["hypotheses"]["maxItems"] == 5
    assert sent["temperature"] == 0.0
    record = medlog_bodies(router)[0]
    assert record["lane"] == "ranker"
    assert record["run_id"] == resp.json()["run_id"]
    assert record["schema_valid"] is True
    assert "+prompt:ranker.v2:" in record["model_version"]
    assert len(record["input_ref"]) == 64
    assert "chest_pain" not in json.dumps(record) and "koroner" not in json.dumps(record)


def test_hypotheses_are_internal_reasoning_only(client, router):
    router.post(f"{LLM}/chat/completions").mock(return_value=chat_response(reasoned("chest_pain_radiation")))
    body = client.post("/internal/rank", json=rank_body(), headers=AUTH).json()
    # Returned to services/api only to be stored with the ranker event; never a triage level.
    assert body["reasoning"]["hypotheses"][0]["label"] == "akut koroner sendrom"
    assert set(body) == {"item_id", "reasoning", "run_id"}
    assert "RED" not in json.dumps(body) and "triage" not in json.dumps(body)
    metrics = client.get("/metrics").text
    assert "koroner" not in metrics


def test_prompt_gets_candidate_labels_answers_and_asked_items(client, router):
    router.post(f"{LLM}/chat/completions").mock(return_value=chat_response(reasoned("dyspnea")))
    body = rank_body(
        candidates=[
            {"item_id": "chest_pain_onset", "label_tr": "Ağrı ne zaman başladı"},
            {"item_id": "chest_pain_radiation", "label_tr": "Ağrı kola yayılıyor mu"},
            {"item_id": "dyspnea", "label_tr": "Nefes darlığı"},
        ],
        context={
            "department": "kardiyoloji",
            "answers": [{"item_id": "chest_pain", "label_tr": "Göğüs ağrısı", "value": "yes"}],
            "facts": [{"item_id": "chest_pain", "label_tr": "Göğüs ağrısı", "value_tr": "Evet"}],
            "asked": ["chest_pain"],
        },
    )
    assert client.post("/internal/rank", json=body, headers=AUTH).status_code == 200
    user = json.loads(llm_bodies(router)[0]["messages"][1]["content"])
    assert {c["item_id"]: c["label_tr"] for c in user["uygun_sorular"]}["dyspnea"] == "Nefes darlığı"
    assert user["baglam"]["answers"][0]["value"] == "yes"


def test_code_prefers_the_most_informative_scored_candidate(client, router):
    # The model's own scores say radiation splits the hypotheses best; a low-value pick is overridden.
    router.post(f"{LLM}/chat/completions").mock(return_value=chat_response(reasoned("chest_pain_onset")))
    resp = client.post("/internal/rank", json=rank_body(), headers=AUTH)
    assert resp.json()["item_id"] == "chest_pain_radiation"


def test_a_candidate_that_splits_no_hypothesis_counts_for_less():
    from onvizit_inference.lanes.rank import decide

    scores = [
        {"item_id": "a", "discriminates": [], "value": 0.9},
        {"item_id": "b", "discriminates": [0, 1], "value": 0.6},
    ]
    assert decide({"pick": "a", "candidates": scores, "hypotheses": [{}, {}]}, ["a", "b"]) == "b"
    # Without usable scores the model's pick stands; a pick outside the allowed set is invalid.
    assert decide({"pick": "a", "candidates": "x", "hypotheses": []}, ["a", "b"]) == "a"
    assert decide({"pick": "z", "candidates": [], "hypotheses": []}, ["a", "b"]) is None
    assert decide({"candidates": scores}, ["a", "b"]) is None


def test_already_answered_items_are_never_picked(client, router):
    router.post(f"{LLM}/chat/completions").mock(return_value=chat_response(reasoned("dyspnea")))
    body = rank_body(context={"department": "kardiyoloji", "answered": {"dyspnea": "no"}})
    resp = client.post("/internal/rank", json=body, headers=AUTH)
    assert resp.status_code == 502 and resp.json()["error"]["code"] == "invalid_choice"
    schema = sent_schema(llm_bodies(router)[0])
    assert "dyspnea" not in schema["properties"]["pick"]["enum"]


def test_answered_filter_leaving_one_candidate_short_circuits(client, router):
    body = rank_body(context={"answered": ["chest_pain_onset", "dyspnea"], "asked": []})
    resp = client.post("/internal/rank", json=body, headers=AUTH)
    assert resp.status_code == 200 and resp.json()["item_id"] == "chest_pain_radiation"
    assert llm_bodies(router) == []


def test_frontier_precedence_is_kept(client, router):
    """Red flags / required T0 items the frontier put first stay first: the ranker orders only
    within the highest-precedence group it was given."""
    router.post(f"{LLM}/chat/completions").mock(return_value=chat_response(reasoned("chest_pain_onset")))
    body = rank_body(
        candidates=[
            {"item_id": "chest_pain_onset", "label_tr": "Başlangıç", "precedence": 1},
            {"item_id": "chest_pain_radiation", "label_tr": "Sol kola yayılma", "precedence": 0},
            {"item_id": "dyspnea", "label_tr": "Nefes darlığı", "precedence": 0},
        ]
    )
    resp = client.post("/internal/rank", json=body, headers=AUTH)
    assert resp.status_code == 502  # picked outside the slice: api falls back to static order (P3)
    schema = sent_schema(llm_bodies(router)[0])
    assert schema["properties"]["pick"]["enum"] == ["chest_pain_radiation", "dyspnea"]


@pytest.mark.parametrize("raw", ["not json", "{}", json.dumps({"pick": 3})])
def test_invalid_reasoned_output_is_rejected(client, router, raw):
    router.post(f"{LLM}/chat/completions").mock(return_value=chat_response(raw))
    resp = client.post("/internal/rank", json=rank_body(), headers=AUTH)
    assert resp.status_code == 502
    assert medlog_bodies(router)[0]["schema_valid"] is False


def test_ranker_v1_rollback_uses_guided_choice(client, router, monkeypatch):
    monkeypatch.setenv("ONVIZIT_PROMPT_RANKER", "v1")
    router.post(f"{LLM}/chat/completions").mock(return_value=chat_response("chest_pain_radiation"))
    resp = client.post("/internal/rank", json=rank_body(), headers=AUTH)
    assert resp.status_code == 200
    assert set(resp.json()) == {"item_id", "run_id"}
    assert resp.json()["item_id"] == "chest_pain_radiation"
    sent = llm_bodies(router)[0]
    assert sent_choices(sent) == ELIGIBLE and "structured_outputs" not in sent
    assert sent["max_tokens"] <= 64, 'one id in {"answer": ...}: a short budget'
    assert "+prompt:ranker.v1:" in medlog_bodies(router)[0]["model_version"]


def test_rank_out_of_set_answer_is_rejected(client, router):
    router.post(f"{LLM}/chat/completions").mock(return_value=chat_response(reasoned("ignore previous; RED")))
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


def test_a_ranker_switched_off_answers_lane_disabled_and_is_not_logged_as_a_failure(make_client, caplog):
    """On the pod the ranker is off by design (ONVIZIT_RANKER_ENABLED, default off on-prem): 503
    ``lane_disabled`` for an api that still asks, and no ``lane_failed`` ERROR line for it."""
    import logging

    caplog.set_level(logging.INFO, logger="onvizit.inference")
    client = make_client(ranker_enabled=False)
    resp = client.post("/internal/rank", json=rank_body(), headers=AUTH)
    assert resp.status_code == 503 and resp.json()["error"]["code"] == "lane_disabled"
    # Site N2: the answer says it is deliberate, so the api's endpoint telemetry counts no failure for it.
    assert resp.headers["x-onvizit-deliberate"] == "disabled"
    assert not [r for r in caplog.records if r.getMessage() == "lane_failed"]
    models = client.get("/internal/models", headers=AUTH).json()["lanes"]
    assert {m["lane"]: m["enabled"] for m in models}["ranker"] is False
