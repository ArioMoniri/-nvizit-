"""Today's BFF route table, replayed through the gateway against a stand-in API.

The gateway has no per-endpoint code: whatever the API answers on `/api/v1/**` (booth) or `/admin/v1/**`
(admin) reaches the browser with the same status and body.
"""

from __future__ import annotations

import dataclasses

import httpx
import pytest
from onvizit_gateway.app import create_app
from onvizit_gateway.config import GatewaySettings
from onvizit_gateway.proxy import forwardable_path
from starlette.testclient import TestClient
from stub_api import CLIP, CLIP_ETAG, StubApi

SHA = "3f9a1c0de2b44a7f8c5d6e7f8091a2b3c4d5e6f708192a3b4c5d6e7f8091a2b3"
# apps/patient-web/src/app/api/v1/** as of the static export (RB-08): (method, path, body).
SESSION_GET = ["state", "summary", "done"]
SESSION_POST = [
    "consent",
    "department",
    "narrative",
    "confirmations",
    "answers",
    "finish-early",
    "mode",
    "summary/edits",
    "summary/approve",
    "summary/tts",
    "readback",
    "recordings/intake",
    "signature",
    "research",
    "research/passage",
    "research/readalong",
    "answers/q_onset/interpret",
    "answers/q_meds/clarify",
]
BFF_ROUTES: list[tuple[str, str, bytes | None]] = [
    ("GET", "/api/v1/booth/languages", None),
    ("GET", "/api/v1/booth/phrases", None),
    ("POST", "/api/v1/booth/sessions", b'{"language":"tr"}'),
    ("GET", f"/api/v1/clips/{SHA}.mp3", None),
    ("POST", "/api/v1/tts", b'{"text_tr":"Merhaba"}'),
    ("POST", "/api/v1/tts", b""),
    *[("GET", f"/api/v1/sessions/s1/{sub}", None) for sub in SESSION_GET],
    *[("POST", f"/api/v1/sessions/s1/{sub}", b'{"value":"evet"}') for sub in SESSION_POST],
    ("PUT", "/api/v1/sessions/s1/answers/q_onset", b'{"value":"hayir"}'),
    ("GET", "/api/v1/sessions/gone/state", None),
]


def gateway(settings: GatewaySettings, stub: StubApi) -> TestClient:
    return TestClient(create_app(settings, upstream_transport=httpx.ASGITransport(app=stub.app)))


@pytest.mark.parametrize(
    ("method", "path", "body"), BFF_ROUTES, ids=lambda v: v if isinstance(v, str) else None
)
def test_same_status_and_body_as_the_api(settings, stub, method, path, body):
    headers = {"Content-Type": "application/json"} if body is not None else {}
    with TestClient(stub.app) as direct, gateway(settings, stub) as via:
        want = direct.request(method, path, content=body, headers=headers)
        got = via.request(method, path, content=body, headers=headers)
    assert got.status_code == want.status_code
    assert got.content == want.content
    assert got.headers.get("content-type") == want.headers.get("content-type")
    assert [s.path for s in stub.seen] == [path, path]


def test_query_body_and_cookies_reach_the_api_unchanged(settings, stub):
    body = b'{"value":"\xc3\xa7ok a\xc4\x9fr\xc4\xb1yor"}'
    with gateway(settings, stub) as via:
        via.cookies.set("__Host-onvizit_booth", "tok-1")
        via.post(
            "/api/v1/sessions/s1/answers?a=1&b=%C3%A7",
            content=body,
            headers={"Content-Type": "application/json", "X-Request-Id": "r-1"},
        )
    (seen,) = stub.seen
    assert (seen.method, seen.path, seen.query, seen.body) == (
        "POST",
        "/api/v1/sessions/s1/answers",
        "a=1&b=%C3%A7",
        body,
    )
    assert seen.headers["cookie"] == "__Host-onvizit_booth=tok-1"
    assert seen.headers["content-type"] == "application/json"
    assert seen.headers["x-request-id"] == "r-1"


def test_every_set_cookie_line_is_passed_on(settings, stub):
    with gateway(settings, stub) as via:
        res = via.post("/api/v1/booth/sessions", content=b"{}")
    lines = res.headers.get_list("set-cookie")
    assert len(lines) == 2
    assert lines[0].startswith("__Host-onvizit_booth=tok-1")
    assert "HttpOnly" in lines[0] and "Secure" in lines[0]


def test_conditional_request_for_a_clip(settings, stub):
    with gateway(settings, stub) as via:
        first = via.get(f"/api/v1/clips/{SHA}.mp3")
        again = via.get(f"/api/v1/clips/{SHA}.mp3", headers={"If-None-Match": CLIP_ETAG})
    assert first.content == CLIP and first.headers["etag"] == CLIP_ETAG
    assert first.headers["cache-control"] == "private, max-age=3600"
    assert again.status_code == 304 and again.content == b""


def test_api_answers_are_not_cached_unless_the_api_says_so(settings, stub):
    with gateway(settings, stub) as via:
        assert via.get("/api/v1/sessions/s1/state").headers["cache-control"] == "no-store"


def test_forwarded_headers_are_the_gateways_own(settings, stub):
    spoofed = {
        "X-Forwarded-For": "203.0.113.9",
        "X-Forwarded-Proto": "gopher",
        "Forwarded": "for=203.0.113.9",
    }
    client = TestClient(
        create_app(settings, upstream_transport=httpx.ASGITransport(app=stub.app)),
        client=("192.0.2.7", 40000),
    )
    with client as via:
        via.get("/api/v1/booth/languages", headers={**spoofed, "X-Real-Ip": "203.0.113.9"})
    (seen,) = stub.seen
    assert seen.headers["x-forwarded-for"] == "192.0.2.7"
    assert seen.headers["x-forwarded-proto"] == "https"
    assert seen.headers["x-forwarded-host"] == "testserver"
    assert "forwarded" not in seen.headers and "x-real-ip" not in seen.headers


def test_upstream_server_banner_is_dropped(settings, stub):
    with gateway(settings, stub) as via:
        res = via.get("/api/v1/booth/languages")
    assert "server" not in res.headers and "x-powered-by" not in res.headers


@pytest.mark.parametrize(
    "path",
    [
        "/internal/x",
        "/api/v1/%2e%2e/internal/x",
        "/api/v1/sessions/%2e%2e/%2e%2e/%2e%2e/internal/x",
        "/api/v2/x",
        "/api/v1",
    ],
)
def test_nothing_outside_the_prefix_reaches_the_api(settings, stub, path):
    with gateway(settings, stub) as via:
        res = via.get(path)
    assert res.status_code == 404
    assert stub.seen == []


@pytest.mark.parametrize(
    ("path", "ok"),
    [
        ("/api/v1/sessions/s1/state", True),
        ("/api/v1/../internal/x", False),
        ("/api/v1/./x", False),
        ("/api/v1//x", False),
        ("/api/v1/a\\b", False),
        ("/api/v1/a\x00b", False),
    ],
)
def test_forwardable_path(path, ok):
    assert forwardable_path(path) is ok


def test_panels_proxy_only_their_own_prefix(settings, stub):
    admin = dataclasses.replace(settings, panel="admin", port=8444)
    with gateway(admin, stub) as via:
        assert via.get("/admin/v1/access").status_code == 200
        assert via.get("/api/v1/booth/languages").status_code == 404
    with gateway(settings, stub) as via:
        assert via.get("/admin/v1/access").status_code == 404
    assert [s.path for s in stub.seen] == ["/admin/v1/access"]


def test_unreachable_api_is_a_502_in_the_bff_error_shape(settings):
    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    with TestClient(create_app(settings, upstream_transport=httpx.MockTransport(refuse))) as via:
        res = via.get("/api/v1/sessions/s1/state")
    assert res.status_code == 502
    assert res.json() == {
        "error": {
            "code": "upstream_unreachable",
            "message_tr": "Bağlantı kurulamadı. Lütfen tekrar deneyin.",
            "retryable": True,
        }
    }
    assert res.headers["cache-control"] == "no-store"


def test_health_endpoints(settings, stub):
    with gateway(settings, stub) as via:
        assert via.get("/healthz").json() == {"status": "ok"}
        assert via.get("/readyz").json() == {"status": "ok", "api": "ok"}
        assert via.get("/version").json()["service"] == "gateway-booth"

    def refuse(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    with TestClient(create_app(settings, upstream_transport=httpx.MockTransport(refuse))) as via:
        res = via.get("/readyz")
    assert res.status_code == 503 and res.json() == {"status": "unavailable", "api": "unreachable"}
