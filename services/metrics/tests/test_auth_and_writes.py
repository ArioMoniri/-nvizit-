import httpx
import pytest
from doubles import INFERENCE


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
    assert lines[0].startswith("realm,account_id") and len(lines) == 4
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
        "model": "qwen2.5-7b",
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


def test_gpu_warm_terminate_audited(client, auth, upstreams):
    h = auth()
    assert client.post("/ops/v1/gpu/warm", headers=h).json()["data"] == {"state": "launching"}
    assert client.post("/ops/v1/gpu/terminate", headers=h).json()["data"] == {"state": "draining"}
    assert upstreams.audit.call_count == 2
    assert upstreams.warm.calls.last.request.headers["authorization"] == h["Authorization"]


def test_gpu_refused_when_audit_fails(client, auth, upstreams):
    upstreams.audit.mock(return_value=httpx.Response(500))
    r = client.post("/ops/v1/gpu/warm", headers=auth())
    assert r.status_code == 502 and r.json()["error"]["code"] == "audit_unavailable"
    assert upstreams.warm.call_count == 0


def test_inference_error_passthrough(client, auth, upstreams):
    upstreams.router.post(f"{INFERENCE}/internal/gpu/warm").mock(
        return_value=httpx.Response(
            409, json={"error": {"code": "already_running", "message_tr": "GPU zaten açık."}}
        )
    )
    r = client.post("/ops/v1/gpu/warm", headers=auth())
    assert r.status_code == 409 and r.json()["error"]["message_tr"] == "GPU zaten açık."


def test_approve_forwards_approver_token(client, upstreams, make_token):
    tok = make_token(roles=("content_reviewer",), sub="u-ops-9", authenticator="cred-Z")
    r = client.post("/ops/v1/actions/act-0193-1/approve", headers={"Authorization": f"Bearer {tok}"})
    assert r.status_code == 200, r.text
    assert upstreams.approve.calls.last.request.headers["authorization"] == f"Bearer {tok}"


@pytest.mark.parametrize(
    "kw,code",
    [
        ({"sub": "u-ops-1"}, "same_person"),
        ({"authenticator": "cred-A"}, "same_authenticator"),
        ({"authenticator": None}, "authenticator_unknown"),
    ],
)
def test_approve_four_eyes_rules(client, auth, kw, code):
    r = client.post("/ops/v1/actions/act-0193-1/approve", headers=auth(**kw))
    assert r.status_code == 403 and r.json()["error"]["code"] == code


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
        "message_tr": "prometheus kaynağına ulaşılamadı.",
        "retryable": True,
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
