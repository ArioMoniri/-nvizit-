"""Kit 3f (#460): the model metrics carry the booth route (services/api ``X-Onvizit-Route``) from a closed
set, finer latency buckets around the booth's budgets, and the tokens of each call as a histogram. Labels
are lane names, codes and that closed set only: never an id, a header's own value or any text."""

from __future__ import annotations

import json

from onvizit_inference.metrics import MODEL_BUCKETS, ROUTES, route_label
from prometheus_client import generate_latest

from tests.conftest import AUTH, LLM, chat_response
from tests.test_plan import plan_body


def test_route_labels_are_a_closed_set():
    assert route_label("answers") == "answers" and route_label(" End_Check ") == "end_check"
    for junk in ("", None, "patient Ayşe 12345678901", "answers;drop", "x" * 300):
        assert route_label(junk) == "other"
    assert ROUTES == ("narrative", "answers", "confirmations", "end_check", "other")
    assert MODEL_BUCKETS == (0.5, 1, 1.5, 2, 2.5, 3, 3.2, 3.5, 4, 5, 6, 8, 12, 25)


def test_a_planner_call_is_measured_by_route_with_its_tokens(client, router):
    usage = {"prompt_tokens": 321, "completion_tokens": 12}
    reply = chat_response(json.dumps({"add_items": ["pain_severity"]}))
    body = json.loads(reply.content)
    router.post(f"{LLM}/chat/completions").respond(200, json={**body, "usage": usage})
    for route in ("answers", "Hasta-Adi 10000000146"):
        r = client.post("/internal/plan", json=plan_body(), headers={**AUTH, "X-Onvizit-Route": route})
        assert r.status_code == 200, r.text
    reg = client.app.state.services.metrics.registry
    lane = "onvizit_inference_lane_latency_seconds_count"
    for route in ("answers", "other"):
        assert reg.get_sample_value(lane, {"lane": "planner", "outcome": "ok", "route": route}) == 1
        assert (
            reg.get_sample_value(
                "onvizit_inference_model_latency_seconds_count",
                {"lane": "planner", "stage": "upstream", "route": route},
            )
            == 1
        )
        tokens = "onvizit_inference_model_call_tokens_sum"
        assert reg.get_sample_value(tokens, {"lane": "planner", "kind": "input", "route": route}) == 321
        assert reg.get_sample_value(tokens, {"lane": "planner", "kind": "output", "route": route}) == 12
    bucket = reg.get_sample_value(
        "onvizit_inference_model_latency_seconds_bucket",
        {"lane": "planner", "stage": "upstream", "route": "answers", "le": "3.2"},
    )
    assert bucket == 1
    text = generate_latest(reg).decode()
    assert "Hasta" not in text and "10000000146" not in text and "pain_severity" not in text
