from __future__ import annotations

import httpx

from tests.conftest import AUTH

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
    warm = client.post("/internal/gpu/warm", headers={**AUTH, "X-Onvizit-Actor-Role": "platform_operator"})
    assert warm.status_code == 409 and warm.json()["error"]["code"] == "gpu_controller_disabled"
    term = client.post(
        "/internal/gpu/terminate", headers={**AUTH, "X-Onvizit-Actor-Role": "platform_operator"}
    )
    assert term.status_code == 409


def test_gpu_endpoints_roles_and_flow(make_client, router):
    router.get(f"{LAMBDA}/instances").mock(return_value=httpx.Response(200, json={"data": []}))
    c = make_client(lambda_api_key="lk")
    assert c.post("/internal/gpu/warm", headers=AUTH).status_code == 403
    warm = c.post("/internal/gpu/warm", headers={**AUTH, "X-Onvizit-Actor-Role": "booth_bff"})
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
    assert (
        c.post("/internal/gpu/terminate", headers={**AUTH, "X-Onvizit-Actor-Role": "booth_bff"}).status_code
        == 403
    )
    term = c.post("/internal/gpu/terminate", headers={**AUTH, "X-Onvizit-Actor-Role": "platform_operator"})
    assert term.status_code == 202 and term.json()["state"] == "draining"


def test_no_internal_token_configured_refuses_everything(make_client):
    c = make_client(internal_token="")
    assert c.post("/internal/gpu/activity", json={"active_sessions": 1}, headers=AUTH).status_code == 401
