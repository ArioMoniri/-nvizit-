"""Health overview, firing alerts, GlitchTip issues and allow-listed time series for the ops panel."""

from __future__ import annotations

import httpx
import pytest
from doubles import API, GLITCHTIP, PROM

# --- health -------------------------------------------------------------------------------------------------


def _component(data: dict, cid: str) -> dict:
    return next(c for c in data["components"] if c["id"] == cid)


def test_health_gives_every_component_a_state_reason_since_and_action(client, auth):
    r = client.get("/ops/v1/health", headers=auth(roles=("auditor",)))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["source"] == "prometheus"
    data = body["data"]
    ids = [c["id"] for c in data["components"]]
    assert ids[:5] == ["api", "inference", "metrics", "patient-web", "ops-web"]
    assert {"keycloak", "openbao", "glitchtip", "caddy"} <= set(ids)
    for c in data["components"]:
        assert c["state"] in {"ok", "warning", "error", "unknown"}
        assert c["name_tr"] and c["reason_tr"] and c["action_tr"]
        assert c["reason_tr"].endswith(".") and "\n" not in c["reason_tr"]
    api = _component(data, "api")
    assert api["state"] == "ok" and api["since"] == data["window_start"] and api["since_exact"] is False
    glitch = _component(data, "glitchtip")
    assert glitch["state"] == "error"
    assert "yanıt vermiyor" in glitch["reason_tr"]
    assert glitch["since"] == "2026-12-09T10:30:00Z" and glitch["since_exact"] is True
    ops_web = _component(data, "ops-web")
    assert ops_web["state"] == "warning"
    assert "ölçüm" in ops_web["reason_tr"] and "/metrics" in ops_web["action_tr"]
    assert ops_web["since"] == "2026-12-09T08:10:00Z"
    kc = _component(data, "keycloak")
    # Probe up again since 06:35, but the slow identity burn is still firing: a warning that says why.
    assert kc["state"] == "warning" and "hata bütçesi" in kc["reason_tr"]
    assert data["counts"] == {
        "ok": sum(c["state"] == "ok" for c in data["components"]),
        "warning": sum(c["state"] == "warning" for c in data["components"]),
        "error": 1,
        "unknown": sum(c["state"] == "unknown" for c in data["components"]),
    }


def test_health_without_probe_data_is_unknown_not_ok(client, auth, upstreams):
    upstreams.empty = True
    data = client.get("/ops/v1/health", headers=auth()).json()["data"]
    assert {c["state"] for c in data["components"]} == {"unknown"}
    assert all(c["since"] is None for c in data["components"])


def test_health_names_prometheus_when_it_fails(client, auth, upstreams):
    upstreams.router.get(f"{PROM}/api/v1/query").mock(return_value=httpx.Response(503))
    r = client.get("/ops/v1/health", headers=auth())
    assert r.status_code == 502
    err = r.json()["error"]
    assert err["code"] == "prometheus_http_503" and err["source"] == "prometheus"


# --- alerts -------------------------------------------------------------------------------------------------


def test_alerts_lists_firing_and_pending_with_human_turkish_text(client, auth):
    r = client.get("/ops/v1/alerts", headers=auth(roles=("content_author",)))
    assert r.status_code == 200, r.text
    alerts = r.json()["data"]["alerts"]
    names = [a["name"] for a in alerts]
    assert names == ["PlatformIdentityErrorBudgetBurnSlow", "ScrapeTargetDown", "KeycloakAdminApiFailing"]
    scrape = alerts[1]
    assert scrape["state"] == "firing" and scrape["severity"] == "ticket"
    assert scrape["component"] == "ops-web" and scrape["since"] == "2026-12-09T08:10:00Z"
    assert "İzleme merkezi" in scrape["text_tr"] and "ölçüm" in scrape["text_tr"]
    assert "/metrics" in scrape["action_tr"]
    identity = alerts[0]
    assert identity["component"] == "keycloak" and "yavaş" in identity["text_tr"]
    admin = alerts[2]
    assert admin["state"] == "pending" and "ONVIZIT_KEYCLOAK_ADMIN_URL" in admin["action_tr"]
    # Raw PromQL and free-form labels never leave the server.
    for a in alerts:
        assert set(a) == {"name", "state", "severity", "component", "since", "text_tr", "action_tr", "labels"}
        assert set(a["labels"]) <= {"job", "instance", "service", "slo", "target_service", "lane"}


def test_alert_with_unknown_name_falls_back_to_its_summary(client, auth, upstreams):
    upstreams.router.get(f"{PROM}/api/v1/alerts").mock(
        return_value=httpx.Response(
            200,
            json={
                "status": "success",
                "data": {
                    "alerts": [
                        {
                            "labels": {"alertname": "SomethingNew", "severity": "page", "note": "free text"},
                            "annotations": {"summary": "Disk almost full"},
                            "state": "firing",
                            "activeAt": "2026-12-09T11:00:00.123Z",
                        }
                    ]
                },
            },
        )
    )
    a = client.get("/ops/v1/alerts", headers=auth()).json()["data"]["alerts"][0]
    assert a["text_tr"] == "SomethingNew: Disk almost full."
    assert a["labels"] == {} and a["since"] == "2026-12-09T11:00:00Z" and a["component"] is None


# --- upstream errors keep their source and code -----------------------------------------------------------


def test_api_error_code_and_source_reach_the_panel(client, auth, upstreams):
    upstreams.router.get(f"{API}/internal/ops/access").mock(
        return_value=httpx.Response(
            503,
            json={
                "error": {
                    "code": "auth_unavailable",
                    "message_tr": "Kimlik sağlayıcısının yönetim arayüzü yanıt vermedi (404).",
                    "retryable": True,
                    "source": "keycloak_admin",
                    "reason": "http_404",
                }
            },
        )
    )
    r = client.get("/ops/v1/access", headers=auth())
    assert r.status_code == 502
    err = r.json()["error"]
    assert err["code"] == "auth_unavailable" and err["source"] == "keycloak_admin"
    assert err["reason"] == "http_404" and "404" in err["message_tr"] and err["retryable"] is True


def test_api_error_without_body_is_named_by_service(client, auth, upstreams):
    upstreams.router.get(f"{API}/internal/ops/packs").mock(return_value=httpx.Response(500, text="boom"))
    err = client.get("/ops/v1/packs", headers=auth()).json()["error"]
    assert err["code"] == "api_http_500" and err["source"] == "api" and err["reason"] == "http_500"


# --- GlitchTip issues ---------------------------------------------------------------------------------------


@pytest.fixture
def glitchtip_client(settings, upstreams):
    from dataclasses import replace

    from conftest import NOW
    from fastapi.testclient import TestClient
    from onvizit_metrics.app import create_app

    s = replace(
        settings,
        glitchtip_url=GLITCHTIP,
        glitchtip_org="onvizit",
        glitchtip_token="gt-test-token",  # noqa: S106
        glitchtip_public_url="https://errors.example.test",
    )
    with TestClient(create_app(s, clock=lambda: NOW, telemetry=False)) as c:
        yield c


def test_errors_lists_recent_issues_server_side_without_free_text(glitchtip_client, auth, upstreams):
    r = glitchtip_client.get("/ops/v1/errors", headers=auth(roles=("auditor",)))
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["source"] == "glitchtip"
    data = body["data"]
    assert data["configured"] is True and data["link"] == "https://errors.example.test/onvizit/issues"
    first = data["issues"][0]
    assert first == {
        "id": "101",
        "title": "KeyError",
        "culprit": "onvizit_api.ops_service in packs_view",
        "count": 14,
        "first_seen": "2026-12-08T09:00:00Z",
        "last_seen": "2026-12-09T11:02:00Z",
        "level": "error",
        "service": "api",
        "release": "6934160",
        "link": "https://errors.example.test/onvizit/issues/101",
    }
    second = data["issues"][1]
    # A message that slipped through is cut to its exception type; ids in the culprit are masked.
    assert second["title"] == "TypeError" and "Ayşe" not in str(data)
    assert "0193" not in second["culprit"]
    # Service from the reporting process's server_name tag, else the GlitchTip project.
    assert second["service"] == "ops-web" and second["release"] is None
    req = upstreams.glitchtip_issues.calls.last.request
    assert req.headers["authorization"] == "Bearer gt-test-token"
    assert "is:unresolved" in req.url.params["query"]
    assert "gt-test-token" not in r.text


def test_errors_without_token_say_so_honestly(client, auth):
    data = client.get("/ops/v1/errors", headers=auth()).json()["data"]
    assert data == {"configured": False, "issues": [], "link": None}


def test_errors_glitchtip_failure_names_the_source(glitchtip_client, auth, upstreams):
    upstreams.glitchtip_issues.mock(return_value=httpx.Response(401))
    err = glitchtip_client.get("/ops/v1/errors", headers=auth()).json()["error"]
    assert err["code"] == "glitchtip_http_401" and err["source"] == "glitchtip"


# --- time series --------------------------------------------------------------------------------------------


@pytest.mark.parametrize(("range_", "step"), [("1h", 60), ("24h", 300), ("7d", 3600)])
def test_timeseries_panels_use_fixed_queries_and_steps(client, auth, upstreams, range_, step):
    r = client.get(f"/ops/v1/timeseries?panel=api_latency&range={range_}", headers=auth())
    assert r.status_code == 200, r.text
    d = r.json()["data"]
    assert d["panel"] == "api_latency" and d["range"] == range_ and d["step_s"] == step
    assert d["unit"] == "ms"
    assert [s["key"] for s in d["series"]] == ["p50", "p95"]
    assert all(p["value"] >= 0 for s in d["series"] for p in s["points"])
    assert d["series"][1]["points"], "p95 series empty"
    sent = [q for q in upstreams.queries if 'job="api"}' in q]
    assert any("histogram_quantile(0.5," in q for q in sent) and any(
        "histogram_quantile(0.95," in q for q in sent
    )


def test_timeseries_error_rate_and_sessions(client, auth):
    d = client.get("/ops/v1/timeseries?panel=error_rate&range=24h", headers=auth()).json()["data"]
    assert d["unit"] == "ratio" and {s["key"] for s in d["series"]} == {"api", "ops-web"}
    d = client.get("/ops/v1/timeseries?panel=sessions&range=24h", headers=auth()).json()["data"]
    assert [s["key"] for s in d["series"]] == ["active", "started"]


def test_timeseries_refuses_unknown_panels_and_raw_promql(client, auth):
    assert client.get("/ops/v1/timeseries?panel=up&range=1h", headers=auth()).status_code == 422
    r = client.get("/ops/v1/timeseries?panel=api_latency&range=1h&query=up", headers=auth())
    assert r.status_code == 200
    assert "up" not in r.json()["data"]["series"][0]["key"]
    assert client.get("/ops/v1/timeseries?panel=api_latency&range=30d", headers=auth()).status_code == 422
