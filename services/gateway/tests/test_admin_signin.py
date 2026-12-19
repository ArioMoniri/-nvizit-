"""The admin panel's sign-in through the gateway, over HTTPS and over plain HTTP on a trusted network.

The gateway holds no login: it serves the sign-in page with the page policy and hands `/admin/v1/**` to
the API unchanged. What has to hold for the sign-in to work by address and port is checked here: the
page and its policy, the session cookie exactly as the API set it for the scheme, and the headers the
API's origin and CSRF checks read. The API stand-in below sets its cookie by the rule of
services/api (`deps._scheme_cookie`): `__Host-` and `Secure` over HTTPS; over HTTP neither, because a
browser drops a `__Host-` cookie that is not `Secure`.
"""

from __future__ import annotations

import dataclasses
import json
from http.cookies import SimpleCookie

import httpx
import pytest
from conftest import SCRIPT_HASH
from onvizit_gateway.app import create_app
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route
from starlette.testclient import TestClient

ADDRESS = "192.0.2.10:8444"
PASSWORD = "deneme parolasi bir iki"  # noqa: S105 - made up for the test


class AdminApi:
    """What services/api answers on the routes the sign-in uses, for one access scheme."""

    def __init__(self, scheme: str) -> None:
        self.scheme = scheme
        self.seen: list[dict[str, str]] = []
        self.cookie = "__Host-onvizit_admin" if scheme == "https" else "onvizit_admin"
        self.app = Starlette(routes=[Route("/{path:path}", self.http, methods=["GET", "POST", "PUT"])])

    def origin_ok(self, request: Request) -> bool:
        return request.headers.get("origin") == f"{self.scheme}://{request.headers.get('x-forwarded-host')}"

    async def http(self, request: Request) -> Response:
        self.seen.append({k.lower(): v for k, v in request.headers.items()})
        path = request.url.path
        if path == "/admin/v1/auth/info":
            return JSONResponse({"scheme": self.scheme, "warnings": []})
        if request.method != "GET" and not self.origin_ok(request):
            return JSONResponse({"error": {"code": "origin_mismatch"}}, status_code=403)
        if path == "/admin/v1/auth/login":
            body = json.loads(await request.body())
            if body.get("password") != PASSWORD:
                return JSONResponse(
                    {"error": {"code": "too_many_attempts", "message_tr": "x", "retryable": True}},
                    status_code=429,
                    headers={"Retry-After": "900"},
                )
            res = JSONResponse(
                {"status": "ok", "csrf_token": "c" * 64}, headers={"Cache-Control": "no-store"}
            )
            res.set_cookie(
                self.cookie,
                "session-token-1",
                max_age=8 * 3600,
                path="/",
                secure=self.scheme == "https",
                httponly=True,
                samesite="strict",
            )
            return res
        if path == "/admin/v1/auth/session":
            signed_in = request.cookies.get(self.cookie) == "session-token-1"
            return JSONResponse(
                {"username": "yonetici-a"} if signed_in else {}, status_code=200 if signed_in else 401
            )
        if path == "/admin/v1/settings/voice.rate_default":
            ok = request.headers.get("x-csrf") == "c" * 64 and request.headers.get("if-match") == "7"
            return JSONResponse(
                {"version": 8} if ok else {"error": {"code": "csrf_failed"}}, status_code=200 if ok else 403
            )
        return JSONResponse({"error": {"code": "not_found"}}, status_code=404)


@pytest.fixture
def admin_root(web_root):
    """The admin export as `next build` writes it: the sign-in page and the panel's pages are directories."""
    for page in ("giris", "ayarlar", "hesaplar", "hesabim"):
        (web_root / page).mkdir()
        (web_root / page / "index.html").write_text(f"<!doctype html><title>{page}</title>", encoding="utf-8")
    return web_root


def panel(settings, admin_root, scheme: str) -> tuple[TestClient, AdminApi]:
    api = AdminApi(scheme)
    cfg = dataclasses.replace(settings, panel="admin", scheme=scheme, port=8444, web_root=admin_root)
    client = TestClient(
        create_app(cfg, upstream_transport=httpx.ASGITransport(app=api.app)),
        base_url=f"{scheme}://{ADDRESS}",
        client=("192.0.2.77", 40000),
    )
    return client, api


@pytest.mark.parametrize("scheme", ["https", "http"])
def test_sign_in_page_is_served_with_the_page_policy(settings, admin_root, scheme):
    client, _ = panel(settings, admin_root, scheme)
    with client as via:
        page = via.get("/giris/")
        assert page.status_code == 200 and "<title>giris</title>" in page.text
        # The shell sends a visitor here with the page to return to; the redirect keeps it.
        bare = via.get("/giris?neden=sure&geri=%2Fayarlar%2F", follow_redirects=False)
        assert bare.status_code in (301, 308)
        assert bare.headers["location"] == "/giris/?neden=sure&geri=%2Fayarlar%2F"
        for path in ("/ayarlar/", "/hesaplar/", "/hesabim/"):
            assert via.get(path).status_code == 200
    policy = dict(d.split(" ", 1) for d in page.headers["content-security-policy"].split("; "))
    # The form posts nowhere but here, the page calls nothing but its own origin, and no inline script
    # runs that is not one of the export's own (by hash).
    assert policy["form-action"] == "'self'" and policy["connect-src"] == "'self'"
    assert policy["script-src"] == f"'self' {SCRIPT_HASH}"
    assert policy["frame-ancestors"] == "'none'" and policy["base-uri"] == "'self'"
    # Nothing in the policy assumes TLS: the same pages open by address and port over plain HTTP.
    assert "upgrade-insecure-requests" not in page.headers["content-security-policy"]
    assert "block-all-mixed-content" not in page.headers["content-security-policy"]
    assert "strict-transport-security" not in page.headers
    assert page.headers["x-frame-options"] == "DENY"
    assert page.headers["referrer-policy"] == "no-referrer"
    assert page.headers["x-robots-tag"] == "noindex, nofollow, noarchive"
    assert page.headers["cache-control"] in ("no-cache", "no-store")


@pytest.mark.parametrize(
    ("scheme", "name", "secure"), [("https", "__Host-onvizit_admin", True), ("http", "onvizit_admin", False)]
)
def test_session_cookie_reaches_the_browser_as_the_api_set_it(settings, admin_root, scheme, name, secure):
    client, api = panel(settings, admin_root, scheme)
    origin = f"{scheme}://{ADDRESS}"
    with client as via:
        r = via.post(
            "/admin/v1/auth/login",
            json={"username": "yonetici-a", "password": PASSWORD, "code": "123456"},
            headers={"Origin": origin},
        )
        assert r.status_code == 200, r.text
        assert r.headers["cache-control"] == "no-store"
        (line,) = r.headers.get_list("set-cookie")
        cookie = SimpleCookie(line)
        (morsel,) = cookie.values()
        assert morsel.key == name
        assert bool(morsel["secure"]) is secure
        assert morsel["httponly"] is True
        assert morsel["samesite"].lower() == "strict"
        assert morsel["path"] == "/"
        # A host-only cookie: no Domain, so it is tied to this address (and, with __Host-, to this origin).
        assert morsel["domain"] == ""
        # The browser sends it back and the API sees it under the same name.
        via.cookies.set(name, morsel.value)
        assert via.get("/admin/v1/auth/session").json() == {"username": "yonetici-a"}
    login = api.seen[0]
    # What the API's origin check compares: the Origin the browser sent and the address it was opened on.
    assert login["origin"] == origin
    assert login["x-forwarded-host"] == ADDRESS
    assert login["x-forwarded-proto"] == scheme
    assert login["x-forwarded-for"] == "192.0.2.77"


@pytest.mark.parametrize("scheme", ["https", "http"])
def test_csrf_and_version_headers_reach_the_api(settings, admin_root, scheme):
    client, api = panel(settings, admin_root, scheme)
    with client as via:
        r = via.put(
            "/admin/v1/settings/voice.rate_default",
            json={"value": 1.4},
            headers={"Origin": f"{scheme}://{ADDRESS}", "X-CSRF": "c" * 64, "If-Match": "7"},
        )
        assert (r.status_code, r.json()) == (200, {"version": 8})
        # Without the header the API refuses, and the refusal comes back as it is.
        r = via.put(
            "/admin/v1/settings/voice.rate_default",
            json={"value": 1.4},
            headers={"Origin": f"{scheme}://{ADDRESS}", "If-Match": "7"},
        )
        assert (r.status_code, r.json()["error"]["code"]) == (403, "csrf_failed")


@pytest.mark.parametrize("scheme", ["https", "http"])
def test_a_page_of_another_site_cannot_pass_as_the_panel(settings, admin_root, scheme):
    client, api = panel(settings, admin_root, scheme)
    body = {"username": "yonetici-a", "password": PASSWORD}
    with client as via:
        other = via.post("/admin/v1/auth/login", json=body, headers={"Origin": "https://baska-site.example"})
        assert (other.status_code, other.json()["error"]["code"]) == (403, "origin_mismatch")
        # The address the panel was opened on is the gateway's statement; a browser cannot claim another.
        spoofed = via.post(
            "/admin/v1/auth/login",
            json=body,
            headers={"Origin": "https://baska-site.example", "X-Forwarded-Host": "baska-site.example"},
        )
        assert spoofed.status_code == 403
        assert api.seen[-1]["x-forwarded-host"] == ADDRESS
        # The other scheme of the same address is another origin as well.
        wrong = "http" if scheme == "https" else "https"
        r = via.post("/admin/v1/auth/login", json=body, headers={"Origin": f"{wrong}://{ADDRESS}"})
        assert r.status_code == 403
    assert all("set-cookie" not in r.headers for r in (other, spoofed))


def test_the_hold_after_failed_sign_ins_keeps_its_wait(settings, admin_root):
    client, _ = panel(settings, admin_root, "http")
    with client as via:
        r = via.post(
            "/admin/v1/auth/login",
            json={"username": "yonetici-a", "password": "yanlis-bir-deneme-parolasi"},
            headers={"Origin": f"http://{ADDRESS}"},
        )
    assert r.status_code == 429
    assert r.headers["retry-after"] == "900"
    assert r.json()["error"]["code"] == "too_many_attempts"
    assert r.headers["cache-control"] == "no-store"


def test_the_booth_port_does_not_reach_the_sign_in(settings, admin_root):
    api = AdminApi("https")
    cfg = dataclasses.replace(settings, panel="booth", web_root=admin_root)
    with TestClient(create_app(cfg, upstream_transport=httpx.ASGITransport(app=api.app))) as via:
        r = via.post("/admin/v1/auth/login", json={"username": "yonetici-a", "password": PASSWORD})
        assert r.status_code in (404, 405)  # not a file of the booth, and nothing there takes a POST
    assert api.seen == []
