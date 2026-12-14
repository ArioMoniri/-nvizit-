"""Keycloak admin API calls go to the internal admin base URL, never to the public issuer host.

Pod finding 2026-12-14: the ops issuer is a public tunnel host where Caddy deliberately does not route
``/admin``; deriving the admin base from it gave 404 on every access-review read (Erişim 503).
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from prometheus_client import REGISTRY

from onvizit_api.config import Settings
from onvizit_api.keycloak_admin import CredentialLookupError, KeycloakCredentialResolver

PUBLIC_ISSUER = "https://auth.public.example/realms/ops"
INTERNAL_BASE = "http://keycloak:8080"


def _recording_transport(seen: list[httpx.Request], admin_status: int = 200) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path.endswith("/protocol/openid-connect/token"):
            return httpx.Response(200, json={"access_token": "t", "expires_in": 300})
        if admin_status != 200:
            return httpx.Response(admin_status)
        if request.url.path.endswith("/users"):
            return httpx.Response(200, json=[{"id": "u1", "username": "op1", "enabled": True}])
        if request.url.path.endswith("/role-mappings/realm"):
            return httpx.Response(200, json=[{"name": "platform_operator"}])
        if request.url.path.endswith(("/events", "/credentials")):
            return httpx.Response(200, json=[])
        return httpx.Response(404)

    return httpx.MockTransport(handler)


def _sample(name: str, labels: dict[str, str]) -> float:
    return REGISTRY.get_sample_value(name, labels) or 0.0


def test_settings_default_admin_base_is_the_compose_service():
    assert Settings(env="test").keycloak_admin_url == INTERNAL_BASE


async def test_token_and_admin_calls_use_the_internal_base_and_realm_from_issuer():
    seen: list[httpx.Request] = []
    async with httpx.AsyncClient(transport=_recording_transport(seen)) as http:
        r = KeycloakCredentialResolver(PUBLIC_ISSUER, "c", "s", http, admin_base=INTERNAL_BASE)
        assert r.realm == "ops"
        accounts = await r.accounts(60)
    assert [a["account_id"] for a in accounts] == ["u1"]
    assert seen, "no admin calls were made"
    assert {req.url.host for req in seen} == {"keycloak"}
    assert all(req.url.port == 8080 for req in seen)
    assert "auth.public.example" not in " ".join(str(req.url) for req in seen)
    paths = [req.url.path for req in seen]
    assert paths[0] == "/realms/ops/protocol/openid-connect/token"
    assert all(p.startswith("/admin/realms/ops/") for p in paths[1:])


async def test_public_issuer_host_is_never_used_for_admin_even_with_a_trailing_slash():
    seen: list[httpx.Request] = []
    async with httpx.AsyncClient(transport=_recording_transport(seen)) as http:
        r = KeycloakCredentialResolver(PUBLIC_ISSUER, "c", "s", http, admin_base=INTERNAL_BASE + "/")
        await r.resolve("u1", None)
    assert all(req.url.host == "keycloak" for req in seen)
    assert not any("//admin" in str(req.url) for req in seen)


async def test_admin_status_error_is_a_config_error_not_a_rejected_credential():
    seen: list[httpx.Request] = []
    auth_before = _sample("onvizit_api_auth_failures_total", {"realm": "ops", "reason": "admin_api"})
    kc_before = _sample("onvizit_api_keycloak_admin_errors_total", {"reason": "http_404"})
    async with httpx.AsyncClient(transport=_recording_transport(seen, admin_status=404)) as http:
        r = KeycloakCredentialResolver(PUBLIC_ISSUER, "c", "s", http, admin_base=INTERNAL_BASE)
        with pytest.raises(CredentialLookupError) as exc:
            await r.accounts(60)
    assert exc.value.reason == "http_404"
    assert _sample("onvizit_api_keycloak_admin_errors_total", {"reason": "http_404"}) == kc_before + 1
    assert _sample("onvizit_api_auth_failures_total", {"realm": "ops", "reason": "admin_api"}) == auth_before


async def test_unreachable_admin_api_has_its_own_reason():
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("down")

    before = _sample("onvizit_api_keycloak_admin_errors_total", {"reason": "unreachable"})
    async with httpx.AsyncClient(transport=httpx.MockTransport(down)) as http:
        r = KeycloakCredentialResolver(PUBLIC_ISSUER, "c", "s", http, admin_base=INTERNAL_BASE)
        with pytest.raises(CredentialLookupError) as exc:
            await r.accounts(60)
    assert exc.value.reason == "unreachable"
    assert _sample("onvizit_api_keycloak_admin_errors_total", {"reason": "unreachable"}) == before + 1


def test_create_app_wires_the_admin_base(app_factory: Any):
    app = app_factory(keycloak_admin_url="http://kc-internal:8080")
    creds = app.state.services.credentials
    assert creds.base == "http://kc-internal:8080" and creds.realm == "ops"


async def test_access_503_names_the_source_and_reason(client, issuer):
    issuer.admin_available = False
    r = await client.get("/internal/ops/access", headers={"X-Onvizit-Internal-Token": "metrics-test-token"})
    assert r.status_code == 503
    err = r.json()["error"]
    assert err["code"] == "auth_unavailable"
    assert err["source"] == "keycloak_admin" and err["reason"] == "http_503"
    assert "503" in err["message_tr"]
