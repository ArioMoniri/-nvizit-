from __future__ import annotations

import dataclasses

import pytest
from onvizit_gateway.app import create_app
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect


def client_from(settings, address: str) -> TestClient:
    return TestClient(create_app(settings), client=(address, 50000))


def test_no_list_means_every_address(settings):
    with client_from(settings, "198.51.100.20") as c:
        assert c.get("/").status_code == 200


def test_an_address_outside_the_list_is_refused(settings):
    cfg = dataclasses.replace(settings, allowed_cidrs=("192.0.2.0/24", "2001:db8::/32"))
    with client_from(cfg, "192.0.2.14") as c:
        assert c.get("/").status_code == 200
    with client_from(cfg, "2001:db8::5") as c:
        assert c.get("/").status_code == 200
    with client_from(cfg, "198.51.100.20") as c:
        for path in ("/", "/api/v1/booth/languages", "/healthz"):
            res = c.get(path, headers={"X-Forwarded-For": "192.0.2.14"})
            assert res.status_code == 403
            assert res.json() == {"error": {"code": "address_not_allowed"}}
        with pytest.raises(WebSocketDisconnect), c.websocket_connect("/api/v1/sessions/s1/stt"):
            pass


def test_loopback_is_always_allowed_for_local_health_checks(settings):
    cfg = dataclasses.replace(settings, allowed_cidrs=("192.0.2.0/24",))
    with client_from(cfg, "127.0.0.1") as c:
        assert c.get("/healthz").status_code == 200


def test_unreadable_peer_address_is_refused_when_a_list_is_set(settings):
    cfg = dataclasses.replace(settings, allowed_cidrs=("192.0.2.0/24",))
    with client_from(cfg, "not-an-address") as c:
        assert c.get("/").status_code == 403
