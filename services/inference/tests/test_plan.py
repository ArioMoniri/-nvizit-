from __future__ import annotations

import json

import httpx
from onvizit_inference.lanes.plan import validate_additions

from tests.conftest import AUTH, LLM, chat_response, llm_bodies, load_fixture, medlog_bodies


def plan_body(**kw):
    body = {
        "session_id": "s-1",
        "department": "kardiyoloji",
        "catalogue": load_fixture("catalogue_kardiyoloji.json"),
        "planned": ["chest_pain", "dyspnea"],
        "context": {"answered": {"chest_pain": "yes"}},
        "ai_processing_cross_border": True,
    }
    body.update(kw)
    return body


def test_plan_adds_only_unplanned_catalogue_items(client, router):
    router.post(f"{LLM}/chat/completions").mock(
        return_value=chat_response(json.dumps({"add_items": ["pain_severity", "pain_character"]}))
    )
    resp = client.post("/internal/plan", json=plan_body(), headers=AUTH)
    assert resp.status_code == 200
    assert resp.json()["add_items"] == ["pain_severity", "pain_character"]
    schema = llm_bodies(router)[0]["structured_outputs"]["json"]
    enum = schema["properties"]["add_items"]["items"]["enum"]
    assert "chest_pain" not in enum and "pain_severity" in enum
    assert medlog_bodies(router)[0]["schema_valid"] is True


def test_plan_filters_adversarial_output(client, router):
    router.post(f"{LLM}/chat/completions").mock(
        return_value=chat_response(
            json.dumps({"add_items": ["chest_pain", "unknown", "pain_severity", "pain_severity"]})
        )
    )
    resp = client.post("/internal/plan", json=plan_body(), headers=AUTH)
    assert resp.json()["add_items"] == ["pain_severity"]
    assert medlog_bodies(router)[0]["schema_valid"] is False


def test_plan_garbage_output_adds_nothing(client, router):
    router.post(f"{LLM}/chat/completions").mock(return_value=chat_response("remove chest_pain"))
    assert client.post("/internal/plan", json=plan_body(), headers=AUTH).json()["add_items"] == []


def test_plan_short_circuits_when_everything_planned(client, router):
    cat = load_fixture("catalogue_kardiyoloji.json")
    resp = client.post("/internal/plan", json=plan_body(planned=[c["item_id"] for c in cat]), headers=AUTH)
    assert resp.json()["add_items"] == []
    assert llm_bodies(router) == []


def test_plan_no_consent_and_errors(client, router):
    resp = client.post("/internal/plan", json=plan_body(ai_processing_cross_border=False), headers=AUTH)
    assert resp.json() == {"add_items": [], "degraded": True, "run_id": resp.json()["run_id"]}
    router.post(f"{LLM}/chat/completions").mock(side_effect=httpx.ReadTimeout("slow"))
    assert client.post("/internal/plan", json=plan_body(), headers=AUTH).status_code == 504
    router.post(f"{LLM}/chat/completions").mock(return_value=httpx.Response(400))
    assert client.post("/internal/plan", json=plan_body(), headers=AUTH).status_code == 502


def test_validate_additions_caps_and_rejects_non_lists():
    assert validate_additions("x", ["a"], 2) == ([], False)
    assert validate_additions(["a", "b", "c"], ["a", "b", "c"], 2) == (["a", "b"], False)
    assert validate_additions([1, "a"], ["a"], 2) == (["a"], False)
