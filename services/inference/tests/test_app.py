from __future__ import annotations

import httpx
import pytest
from starlette.websockets import WebSocketDisconnect

from tests.conftest import AUTH, BFF_AUTH, METRICS_AUTH, OUTBOUND_TOKEN, TOKEN

LAMBDA = "https://cloud.lambdalabs.com/api/v1"


def test_service_endpoints(client):
    assert client.get("/healthz").json() == {"status": "ok"}
    ready = client.get("/readyz")
    assert ready.status_code == 200 and ready.json()["gpu"] == "cold"
    version = client.get("/version").json()
    assert version["service"] == "onvizit-inference"
    assert version["prompts"]["extraction"].startswith("extraction.v")
    metrics = client.get("/metrics").text
    assert 'onvizit_inference_gpu_state{state="cold"} 1.0' in metrics


def test_models_endpoint_hides_credentials(client):
    body = client.get("/internal/models", headers=AUTH).json()
    lanes = {lane["lane"]: lane for lane in body["lanes"]}
    assert set(lanes) >= {"ranker", "planner", "extraction", "summary", "tts", "stt"}
    assert lanes["ranker"]["endpoint_host"] == "llm.test.invalid"
    assert "llm-key" not in str(body) and "el-key" not in str(body)
    assert client.get("/internal/models").status_code == 401


def test_gpu_endpoints_when_controller_disabled(client):
    assert client.get("/internal/gpu/status", headers=AUTH).json()["enabled"] is False
    warm = client.post("/internal/gpu/warm", headers=METRICS_AUTH)
    assert warm.status_code == 409 and warm.json()["error"]["code"] == "gpu_controller_disabled"
    term = client.post("/internal/gpu/terminate", headers=METRICS_AUTH)
    assert term.status_code == 409


def test_gpu_endpoints_roles_and_flow(make_client, router):
    router.get(f"{LAMBDA}/instances").mock(return_value=httpx.Response(200, json={"data": []}))
    c = make_client(lambda_api_key="lk")
    warm = c.post("/internal/gpu/warm", headers={**BFF_AUTH, "X-Onvizit-Actor-Role": "booth_bff"})
    assert warm.status_code == 202 and warm.json()["state"] == "launching"
    status = c.get("/internal/gpu/status", headers=AUTH).json()
    assert set(status) >= {
        "state",
        "since",
        "instance_type",
        "region",
        "hourly_cents",
        "last_used_at",
        "idle_terminate_at",
    }
    act = c.post("/internal/gpu/activity", json={"active_sessions": 3}, headers=AUTH)
    assert act.status_code == 200
    assert c.post("/internal/gpu/terminate", headers=BFF_AUTH).status_code == 403
    term = c.post("/internal/gpu/terminate", headers={**METRICS_AUTH, "X-Onvizit-Actor-Role": "metrics"})
    assert term.status_code == 202 and term.json()["state"] == "draining"


def test_gpu_warm_fails_closed_without_a_configured_checkpoint(make_client, router):
    router.get(f"{LAMBDA}/instances").mock(return_value=httpx.Response(200, json={"data": []}))
    c = make_client(lambda_api_key="lk", gpu_checkpoints={})
    warm = c.post("/internal/gpu/warm", headers=AUTH)
    assert warm.status_code == 409 and warm.json()["error"]["code"] == "checkpoint_not_configured"
    assert c.get("/internal/gpu/status", headers=AUTH).json()["state"] == "cold"


def test_no_internal_token_configured_refuses_everything(make_client):
    c = make_client(internal_tokens={})
    assert c.post("/internal/gpu/activity", json={"active_sessions": 1}, headers=AUTH).status_code == 401


def test_role_comes_from_the_per_caller_token_not_a_header(make_client, router):
    """Regression: the role was a self-asserted X-Onvizit-Actor-Role header next to one shared token."""
    router.get(f"{LAMBDA}/instances").mock(return_value=httpx.Response(200, json={"data": []}))
    c = make_client(lambda_api_key="lk")
    # The booth BFF cannot claim another role to terminate the GPU or reach the lanes.
    forged = {**BFF_AUTH, "X-Onvizit-Actor-Role": "metrics"}
    assert c.post("/internal/gpu/terminate", headers=forged).status_code == 403
    assert c.post("/internal/gpu/terminate", headers=BFF_AUTH).status_code == 403
    assert c.post("/internal/rank", json={}, headers=BFF_AUTH).status_code == 403
    # The api's token alone (no role header) reaches the lanes, and warms the GPU.
    assert c.post("/internal/gpu/warm", headers=AUTH).status_code == 202
    assert c.get("/internal/gpu/status", headers=METRICS_AUTH).status_code == 200
    # Only the metrics service (ops console, operator role checked there) terminates.
    assert c.post("/internal/gpu/terminate", headers=METRICS_AUTH).status_code == 202
    # The X-Onvizit-Internal-Token header alone, or inference's own outbound token, is not accepted.
    assert c.post("/internal/gpu/warm", headers={"X-Onvizit-Internal-Token": TOKEN}).status_code == 401
    out = {"Authorization": f"Bearer {OUTBOUND_TOKEN}"}
    assert c.post("/internal/gpu/warm", headers=out).status_code == 401
    # A role header naming another caller is refused even where the token's own caller is allowed.
    assert c.post("/tts", json={"text_tr": "x"}, headers=forged).status_code == 403
    # STT is the api's relay only.
    stt = c.websocket_connect("/internal/stt/s-9", headers=BFF_AUTH)
    with pytest.raises(WebSocketDisconnect) as closed, stt:
        pass
    assert closed.value.code == 4403


def test_internal_tokens_parse_caller_pairs(monkeypatch):
    from onvizit_inference.config import load_settings

    monkeypatch.setenv("ONVIZIT_INTERNAL_TOKENS", "api=a1=,booth_bff=b2, metrics = m3 ")
    monkeypatch.setenv("ONVIZIT_INTERNAL_TOKEN", "own")
    s = load_settings()
    assert s.internal_tokens == {"api": "a1=", "booth_bff": "b2", "metrics": "m3"}
    assert s.internal_token == "own"  # noqa: S105
