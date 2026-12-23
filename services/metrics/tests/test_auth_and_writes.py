import json
import logging

import httpx
import pytest


def test_missing_token_401(client):
    r = client.get("/ops/v1/overview")
    assert r.status_code == 401 and r.headers["www-authenticate"] == "Bearer"


@pytest.mark.parametrize("header", ["Basic abc", "Bearer not.a.jwt", "Bearer "])
def test_malformed_token(client, header):
    assert client.get("/ops/v1/overview", headers={"Authorization": header}).status_code == 401


def test_requires_webauthn(client, auth):
    r = client.get("/ops/v1/overview", headers=auth(amr=("pwd", "otp")))
    assert r.status_code == 403 and r.json()["error"]["code"] == "webauthn_required"


def test_acr_webauthn_accepted(client, auth):
    assert client.get("/ops/v1/packs", headers=auth(amr=("pwd",), acr="webauthn")).status_code == 200


def test_amr_as_string(client, auth, make_token):
    tok = make_token(amr=(), amr_override=None)
    import jwt as pyjwt

    claims = pyjwt.decode(tok, options={"verify_signature": False})
    assert claims["amr"] == []
    assert client.get("/ops/v1/packs", headers=auth(amr="hwk")).status_code in (200, 403)


def test_no_ops_role(client, auth):
    r = client.get("/ops/v1/overview", headers=auth(roles=("clinician",)))
    assert r.status_code == 403 and r.json()["error"]["code"] == "no_ops_role"


def test_wrong_audience_and_issuer(client, auth):
    assert client.get("/ops/v1/packs", headers=auth(aud="clinician-web")).status_code == 401
    assert client.get("/ops/v1/packs", headers=auth(iss="http://evil/realms/ops")).status_code == 401


def test_expired(client, auth):
    r = client.get("/ops/v1/packs", headers=auth(exp=1000, iat=900))
    assert r.json()["error"]["code"] == "token_expired"


def test_unknown_kid(client, auth):
    r = client.get("/ops/v1/packs", headers=auth(kid="other"))
    assert r.status_code == 401 and r.json()["error"]["code"] == "unknown_key"


def test_hs256_rejected(client):
    import jwt as pyjwt

    tok = pyjwt.encode({"sub": "x"}, "k" * 32, algorithm="HS256", headers={"kid": "ops-test-key"})
    assert client.get("/ops/v1/packs", headers={"Authorization": f"Bearer {tok}"}).status_code == 401


def test_jwks_unreachable(client, auth, upstreams):
    from doubles import JWKS

    upstreams.router.get(JWKS).mock(return_value=httpx.Response(503))
    r = client.get("/ops/v1/packs", headers=auth())
    assert r.status_code == 503 and r.json()["error"]["code"] == "jwks_unavailable"


def test_access_requires_operator_or_auditor(client, auth):
    assert client.get("/ops/v1/access", headers=auth(roles=("content_author",))).status_code == 403
    assert client.get("/ops/v1/access", headers=auth(roles=("auditor",))).status_code == 200


def test_access_csv(client, auth):
    r = client.get("/ops/v1/access/review.csv", headers=auth(roles=("auditor",)))
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/csv")
    assert "erisim-gozden-gecirme-20261209.csv" in r.headers["content-disposition"]
    lines = r.text.strip().splitlines()
    assert lines[0].startswith("realm,account_id") and len(lines) == 3
    assert "'=cmd" in r.text


def test_promote_creates_four_eyes_action_with_requester_token(client, auth, upstreams):
    headers = auth(roles=("content_author",))
    r = client.post("/ops/v1/packs/kardiyoloji@2.5.0/promote", json={"canary_percent": 50}, headers=headers)
    assert r.status_code == 202 and r.json()["data"]["state"] == "pending"
    sent = upstreams.actions.calls.last.request
    assert sent.headers["authorization"] == headers["Authorization"]
    assert sent.headers["x-onvizit-internal-token"] == "internal-test-token"
    assert b'"pack.promote"' in sent.content


def test_auditor_cannot_write(client, auth):
    h = auth(roles=("auditor",))
    assert client.post("/ops/v1/packs/p1/promote", json={"canary_percent": 5}, headers=h).status_code == 403
    assert client.post("/ops/v1/gpu/warm", headers=h).status_code == 403
    assert client.post("/ops/v1/actions/act-0193-1/approve", headers=h).status_code == 403


def test_put_model_validates_and_requires_operator(client, auth, upstreams):
    body = {
        "provider": "vllm",
        "endpoint": "http://llm-gpu:8000/v1",
        "model": "test-model-a",
        "timeout_ms": 700,
        "enabled": True,
    }
    assert (
        client.put("/ops/v1/models/ranker", json=body, headers=auth(roles=("content_reviewer",))).status_code
        == 403
    )
    assert client.put("/ops/v1/models/unknown", json=body, headers=auth()).status_code == 422
    assert (
        client.put("/ops/v1/models/ranker", json={**body, "timeout_ms": 1}, headers=auth()).status_code == 422
    )
    r = client.put("/ops/v1/models/ranker", json=body, headers=auth())
    assert r.status_code == 202
    assert b'"model.update"' in upstreams.actions.calls.last.request.content


def test_gpu_start_stop_by_one_admin_audited_in_the_api(client, auth, upstreams):
    """Owner decision 2026-12-14: "Şimdi başlat" / "Şimdi kapat" need no second approver. services/api
    records the command and its audit event (with the estimated cost); no four-eyes action is created."""
    h = auth()
    assert client.post("/ops/v1/gpu/warm", headers=auth(roles=("auditor",))).status_code == 403
    r = client.post("/ops/v1/gpu/warm", headers=h)
    assert r.status_code == 202 and r.json()["data"]["estimate"]["usd_per_hour"] == 1.29
    assert client.post("/ops/v1/gpu/terminate", headers=h).status_code == 202
    paths = [c.request.url.path for c in upstreams.gpu_command.calls]
    assert paths == ["/internal/ops/gpu/start", "/internal/ops/gpu/stop"]
    assert upstreams.gpu_command.calls.last.request.headers["authorization"] == h["Authorization"]
    assert upstreams.actions.call_count == 0
    assert upstreams.warm.call_count == 0 and upstreams.terminate.call_count == 0


def test_gpu_start_refused_at_the_daily_cost_cap(client, auth, upstreams):
    upstreams.gpu_command.mock(
        return_value=httpx.Response(
            409,
            json={
                "error": {
                    "code": "daily_cost_cap_reached",
                    "message_tr": "Günlük maliyet sınırına ulaşıldı; GPU bugün başlatılamaz.",
                }
            },
        )
    )
    r = client.post("/ops/v1/gpu/warm", headers=auth())
    assert r.status_code == 409 and r.json()["error"]["code"] == "daily_cost_cap_reached"
    assert upstreams.warm.call_count == 0


def test_inference_calls_match_the_inference_contract(client, auth, upstreams):
    """Regression: the internal token went in X-Onvizit-Internal-Token and the user JWT in Authorization,
    so inference (which reads only Authorization) answered 401; without a role header, 403."""
    h = auth()
    client.get("/ops/v1/gpu", headers=h)
    status = next(c.request for c in upstreams.router.calls if c.request.url.path == "/internal/gpu/status")
    assert status.headers["authorization"] == "Bearer internal-test-token"
    assert status.headers["x-onvizit-actor-role"] == "metrics"
    assert "x-onvizit-internal-token" not in status.headers
    assert h["Authorization"].split()[1] not in str(dict(status.headers))
    # services/api keeps its contract: internal token header plus the ops user's JWT.
    calls = upstreams.router.calls
    ledger = next(c.request for c in calls if c.request.url.path == "/internal/ops/gpu/usage")
    assert ledger.headers["x-onvizit-internal-token"] == "internal-test-token"
    assert ledger.headers["authorization"] == h["Authorization"]


def test_gpu_policy_is_validated_and_four_eyes(client, auth, upstreams):
    body = {
        "schedule": [{"days": ["mon", "tue"], "start": "08:00", "end": "17:30"}],
        "idle_minutes": 30,
        "daily_cost_cap_usd": 15,
    }
    assert client.put("/ops/v1/gpu/policy", json=body, headers=auth(roles=("auditor",))).status_code == 403
    bad = {**body, "schedule": [{"days": ["mon"], "start": "18:00", "end": "08:00"}]}
    assert client.put("/ops/v1/gpu/policy", json=bad, headers=auth()).status_code == 422
    assert client.put("/ops/v1/gpu/policy", json={"idle_minutes": 1}, headers=auth()).status_code == 422
    assert client.put("/ops/v1/gpu/policy", json=body, headers=auth()).status_code == 202
    sent = json.loads(upstreams.actions.calls.last.request.content)
    payload = {**body, "daily_cost_cap_usd": 15.0}
    assert sent == {"kind": "gpu.policy", "target": "llm_gpu", "payload": payload}


def test_stats_reset_is_four_eyes(client, auth, upstreams):
    assert client.post("/ops/v1/stats/models/reset", headers=auth(roles=("auditor",))).status_code == 403
    assert client.post("/ops/v1/stats/everything/reset", headers=auth()).status_code == 422
    assert client.post("/ops/v1/stats/voice/reset", headers=auth()).status_code == 202
    sent = json.loads(upstreams.actions.calls.last.request.content)
    assert sent == {"kind": "stats.reset", "target": "voice", "payload": {}}
    resets = client.get("/ops/v1/stats/resets", headers=auth(roles=("auditor",))).json()["data"]
    assert resets["models"]["approved_by"] == "u-ops-2" and resets["gpu"] is None


def test_provider_key_is_write_only(client, auth, upstreams, caplog):
    key = "-".join(["fake", "provider", "value", "bbbb"])  # low entropy, built at runtime
    auditor = auth(roles=("auditor",))
    assert client.put("/ops/v1/secrets/elevenlabs", json={"value": key}, headers=auditor).status_code == 403
    r = client.put("/ops/v1/secrets/elevenlabs", json={"value": "short"}, headers=auth())
    assert r.status_code == 422 and key not in r.text
    assert client.put("/ops/v1/secrets/unknown", json={"value": key}, headers=auth()).status_code == 422
    with caplog.at_level(logging.DEBUG):
        r = client.put("/ops/v1/secrets/elevenlabs", json={"value": key}, headers=auth())
    assert r.status_code == 202 and key not in r.text
    assert json.loads(upstreams.secret_put.calls.last.request.content) == {"value": key}
    assert upstreams.secret_put.calls.last.request.url.path == "/internal/ops/secrets/elevenlabs"
    assert key not in caplog.text
    status = client.get("/ops/v1/secrets", headers=auth()).json()
    assert status["source"] == "openbao"
    by = {p["provider"]: p for p in status["data"]["providers"]}
    assert by["elevenlabs"]["set"] is True and by["elevenlabs"]["fingerprint"] == "3f9a01c2"
    assert by["llm"]["set"] is False
    assert client.get("/ops/v1/secrets", headers=auth(roles=("content_author",))).status_code == 403


def test_approve_forwards_approver_token(client, upstreams, make_token):
    tok = make_token(roles=("content_reviewer",), sub="u-ops-9")
    r = client.post("/ops/v1/actions/act-0193-1/approve", headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 200, r.text
    assert upstreams.approve.calls.last.request.headers["authorization"] == f"Bearer {tok}"


@pytest.mark.parametrize(
    "kw,code",
    [
        ({"sub": "u-ops-1"}, "same_person"),
        ({"amr": ("pwd",)}, "webauthn_required"),
    ],
)
def test_approve_four_eyes_rules(client, auth, kw, code):
    r = client.post("/ops/v1/actions/act-0193-1/approve", headers=auth(**kw))
    assert r.status_code == 403 and r.json()["error"]["code"] == code


def test_approve_without_authenticator_claim_is_resolved_by_the_api(client, upstreams, make_token):
    """Regression: the ops realm has no authenticator_id mapper, so every approval failed with 403
    authenticator_unknown. services/api resolves the WebAuthn credential via the Keycloak admin API."""
    tok = make_token(roles=("platform_operator",), sub="u-ops-9", acr="webauthn", amr=("hwk",))
    r = client.post("/ops/v1/actions/act-0193-1/approve", headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 200, r.text
    assert upstreams.approve.call_count == 1
    # The API's own same-authenticator refusal reaches the console unchanged.
    upstreams.approve.mock(
        return_value=httpx.Response(
            403,
            json={"error": {"code": "four_eyes_same_authenticator", "message_tr": "Farklı anahtar gerekli."}},
        )
    )
    r = client.post("/ops/v1/actions/act-0193-1/approve", headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "four_eyes_same_authenticator"


def test_approve_expired_and_missing(client, auth):
    r = client.post("/ops/v1/actions/act-0193-2/approve", headers=auth())
    assert r.status_code == 410 and r.json()["error"]["code"] == "expired"
    assert client.post("/ops/v1/actions/nope/approve", headers=auth()).status_code == 404


def test_reviewer_cannot_approve_model_change(client, auth):
    r = client.post("/ops/v1/actions/act-0193-2/approve", headers=auth(roles=("content_reviewer",)))
    assert r.status_code == 403


def test_upstream_down_gives_retryable_error(client, auth, upstreams):
    from doubles import PROM

    upstreams.router.get(f"{PROM}/api/v1/query").mock(side_effect=httpx.ConnectError("down"))
    r = client.get("/ops/v1/overview", headers=auth())
    assert r.status_code == 502
    assert r.json()["error"] == {
        "code": "prometheus_unreachable",
        "message_tr": "Prometheus kaynağına ulaşılamadı.",
        "retryable": True,
        "source": "prometheus",
        "reason": "unreachable",
    }


def test_prometheus_error_status(client, auth, upstreams):
    from doubles import PROM

    upstreams.router.get(f"{PROM}/api/v1/rules").mock(
        return_value=httpx.Response(200, json={"status": "error"})
    )
    assert client.get("/ops/v1/monitors", headers=auth()).json()["error"]["code"] == "prometheus_query_failed"
    upstreams.router.get(f"{PROM}/api/v1/rules").mock(return_value=httpx.Response(500))
    assert client.get("/ops/v1/monitors", headers=auth()).json()["error"]["code"] == "prometheus_http_500"
    upstreams.router.get(f"{PROM}/api/v1/rules").mock(return_value=httpx.Response(200, text="<html>"))
    assert client.get("/ops/v1/monitors", headers=auth()).json()["error"]["code"] == "prometheus_bad_json"


def test_health_endpoints(client):
    assert client.get("/healthz").json() == {"status": "ok"}
    assert client.get("/readyz").status_code == 200
    assert client.get("/version").json()["service"] == "onvizit-metrics"
    assert client.get("/metrics").status_code == 200
