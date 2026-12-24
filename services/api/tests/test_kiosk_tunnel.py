"""The kiosks' SSH tunnel to http://localhost (docs/handoff/kiosk-access.md).

The pod's gateway takes the tunnel on a plain-HTTP loopback listener and marks those requests with
``X-Onvizit-Listener: loopback-http``. There the booth cookie has no ``Secure`` flag and no ``__Host-``
name (a browser keeps neither from an http page everywhere), every other path keeps the hardened cookie,
and only the gateway on this machine can make the mark count.
"""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from starlette.websockets import WebSocket

from onvizit_api.deps import (
    COOKIE_NAME,
    KIOSK_COOKIE,
    PLAIN_COOKIE_NAME,
    booth_token,
    via_tunnel,
)
from tests.conftest import client_for
from tests.flows import start

pytestmark = pytest.mark.integration

TUNNEL = {
    "x-onvizit-listener": "loopback-http",
    "x-forwarded-proto": "http",
    "x-forwarded-host": "localhost:8080",
}


def _wire(app: Any, peer: str) -> httpx.AsyncClient:
    """A client whose connection comes from ``peer`` (the gateway is a loopback peer)."""
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app, client=(peer, 5000)), base_url="http://localhost:8080"
    )


async def test_the_tunnel_gets_a_plain_cookie_and_the_network_the_hardened_one(app, staff_headers):
    async with _wire(app, "127.0.0.1") as tunnel:
        sid = await start(tunnel, {**staff_headers, **TUNNEL})
        cookie = tunnel.cookies.get(PLAIN_COOKIE_NAME)
        assert cookie and tunnel.cookies.get(COOKIE_NAME) is None
        r = await tunnel.get(f"/api/v1/sessions/{sid}/state", headers=TUNNEL)
        assert r.status_code == 200
        # The hardened name means nothing on the tunnel, and the plain one nothing elsewhere.
        tunnel.cookies.clear()
        hardened = {**TUNNEL, "cookie": f"{COOKIE_NAME}={cookie}"}
        assert (await tunnel.get(f"/api/v1/sessions/{sid}/state", headers=hardened)).status_code == 401
    async with client_for(app) as network:
        plain = {"cookie": f"{PLAIN_COOKIE_NAME}={cookie}"}
        assert (await network.get(f"/api/v1/sessions/{sid}/state", headers=plain)).status_code == 401
        await start(network, staff_headers)
        assert network.cookies.get(COOKIE_NAME)


async def test_the_tunnel_cookie_slides_too(app, staff_headers):
    """The booth cookie P0 (owner's Chrome visit, 2026-12-24) on the tunnel: an accepted booth call re-sends
    the plain cookie (no ``Secure``, no ``__Host-``) with a fresh Max-Age, never the hardened one."""
    async with _wire(app, "127.0.0.1") as tunnel:
        sid = await start(tunnel, {**staff_headers, **TUNNEL})
        cookie = tunnel.cookies.get(PLAIN_COOKIE_NAME)
        r = await tunnel.get(f"/api/v1/sessions/{sid}/state", headers=TUNNEL)
    assert r.status_code == 200
    sent = [v for k, v in r.headers.multi_items() if k == "set-cookie"]
    assert len(sent) == 1 and sent[0].startswith(f"{PLAIN_COOKIE_NAME}={cookie};")
    assert "Max-Age=600" in sent[0] and "secure" not in sent[0].lower()


async def test_the_cookie_flags_on_each_path(app, staff_headers):
    body = {"first_name": "Ayşe", "last_name": "Yılmaz", "protocol_no": "P-1", "language": "tr"}
    async with _wire(app, "127.0.0.1") as tunnel:
        r = await tunnel.post("/api/v1/booth/sessions", json=body, headers={**staff_headers, **TUNNEL})
    assert r.status_code == 201
    flags = r.headers["set-cookie"].lower()
    assert flags.startswith(f"{PLAIN_COOKIE_NAME}=") and "secure" not in flags
    assert "httponly" in flags and "samesite=strict" in flags and "path=/" in flags
    async with client_for(app) as network:
        r = await network.post("/api/v1/booth/sessions", json=body, headers=staff_headers)
    flags = r.headers["set-cookie"].lower()
    assert flags.startswith(f"{COOKIE_NAME.lower()}=") and "secure" in flags


async def test_only_the_gateway_on_this_machine_can_mark_the_tunnel(app, staff_headers):
    body = {"first_name": "A", "last_name": "B", "protocol_no": "P-2", "language": "tr"}
    async with _wire(app, "192.0.2.50") as outside:
        r = await outside.post("/api/v1/booth/sessions", json=body, headers={**staff_headers, **TUNNEL})
    assert r.status_code == 201
    assert r.headers["set-cookie"].startswith(f"{COOKIE_NAME}=") and "Secure" in r.headers["set-cookie"]


async def test_the_idle_answer_clears_the_cookie_of_its_own_path(app_factory, staff_headers):
    app = app_factory(idle_minutes=0)
    body = {"first_name": "A", "last_name": "B", "protocol_no": "P-3", "language": "tr"}
    async with _wire(app, "127.0.0.1") as tunnel:
        made = await tunnel.post("/api/v1/booth/sessions", json=body, headers={**staff_headers, **TUNNEL})
        sid, token = made.json()["session_id"], made.headers["set-cookie"].split(";")[0]
        tunnel.cookies.clear()  # the cookie lives 0 minutes here: sent by hand
        r = await tunnel.get(f"/api/v1/sessions/{sid}/state", headers={**TUNNEL, "cookie": token})
    assert r.status_code == 401 and r.json()["error"]["code"] == "session_idle"
    cleared = r.headers["set-cookie"]
    assert cleared.startswith(f"{PLAIN_COOKIE_NAME}=;") and "Secure" not in cleared


def _socket(app: Any, peer: str, headers: dict[str, str]) -> WebSocket:
    scope = {
        "type": "websocket",
        "path": "/api/v1/sessions/s/stt",
        "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()],
        "client": (peer, 5000),
        "app": app,
    }

    async def nothing() -> dict[str, Any]:
        return {}

    async def ignore(_message: Any) -> None:
        return None

    return WebSocket(scope, nothing, ignore)


async def test_the_speech_socket_reads_the_cookie_of_its_path(app):
    both = f"{COOKIE_NAME}=hardened; {PLAIN_COOKIE_NAME}=plain; {KIOSK_COOKIE}=kiosk-label-0123456789"
    tunnel = _socket(app, "127.0.0.1", {**TUNNEL, "cookie": both})
    assert via_tunnel(tunnel) and booth_token(tunnel) == "plain"
    network = _socket(app, "127.0.0.1", {"cookie": both})
    assert not via_tunnel(network) and booth_token(network) == "hardened"
    spoofed = _socket(app, "192.0.2.50", {**TUNNEL, "cookie": both})
    assert not via_tunnel(spoofed) and booth_token(spoofed) == "hardened"
