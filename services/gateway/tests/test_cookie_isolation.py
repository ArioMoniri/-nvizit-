"""The gateway keeps no cookies: one booth's cookie never rides on another caller's request."""

from __future__ import annotations

import httpx
import pytest
from onvizit_gateway.app import create_app
from onvizit_gateway.config import GatewaySettings
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.routing import Route

NAME = "__Host-onvizit_booth"


def upstream(secure: bool) -> Starlette:
    async def start(request: Request) -> JSONResponse:
        r = JSONResponse({"ok": True})
        r.set_cookie(NAME, "token-of-patient-a", path="/", httponly=True, samesite="strict", secure=secure)
        return r

    async def echo(request: Request) -> JSONResponse:
        return JSONResponse({"cookie": request.headers.get("cookie")})

    return Starlette(
        routes=[
            Route("/api/v1/booth/sessions", start, methods=["POST"]),
            Route("/api/v1/sessions/s1/state", echo),
        ]
    )


@pytest.mark.parametrize("secure", [True, False], ids=["secure", "not-secure"])
def test_a_cookie_set_for_one_booth_is_not_sent_for_the_next_caller(
    settings: GatewaySettings, secure: bool
) -> None:
    from starlette.testclient import TestClient

    app = create_app(settings, upstream_transport=httpx.ASGITransport(app=upstream(secure)))
    with TestClient(app) as a, TestClient(app) as b:
        started = a.post("/api/v1/booth/sessions", json={})
        assert started.status_code == 200
        assert NAME in started.headers.get("set-cookie", "")  # still passed through to the booth that asked
        b.cookies.clear()
        seen = b.get("/api/v1/sessions/s1/state")
        assert seen.status_code == 200
        assert seen.json()["cookie"] is None
