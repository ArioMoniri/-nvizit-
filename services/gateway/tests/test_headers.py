"""The header set of every response, per panel and per scheme."""

from __future__ import annotations

import dataclasses

import httpx
import pytest
from conftest import SCRIPT_HASH
from onvizit_gateway.app import create_app
from onvizit_gateway.headers import content_security_policy, load_csp_sources, security_headers
from starlette.testclient import TestClient

HTML_CSP = (
    f"default-src 'self'; script-src 'self' {SCRIPT_HASH}; style-src 'self'; style-src-attr 'unsafe-inline'; "
    "img-src 'self' data: blob:; media-src 'self' blob:; font-src 'self'; connect-src 'self'; "
    "worker-src 'self'; "
    "object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
)
OTHER_CSP = "frame-ancestors 'none'; base-uri 'self'; object-src 'none'; form-action 'self'"
PERMISSIONS = "microphone=({}), camera=(), geolocation=(), payment=(), usb=(), interest-cohort=()"
BOOTH = {
    "x-content-type-options": "nosniff",
    "referrer-policy": "no-referrer",
    "cross-origin-opener-policy": "same-origin",
    "cross-origin-resource-policy": "same-origin",
    "x-frame-options": "DENY",
    "permissions-policy": PERMISSIONS.format("self"),
    "x-robots-tag": "noindex, nofollow",
}
ADMIN = {
    **BOOTH,
    "permissions-policy": PERMISSIONS.format(""),
    "x-robots-tag": "noindex, nofollow, noarchive",
}
SECURITY = {*BOOTH, "content-security-policy", "strict-transport-security"}


def snapshot(res: httpx.Response) -> dict[str, str]:
    return {k: v for k, v in res.headers.items() if k in SECURITY}


@pytest.mark.parametrize("scheme", ["https", "http"])
@pytest.mark.parametrize(("panel", "want"), [("booth", BOOTH), ("admin", ADMIN)])
def test_header_snapshot(settings, stub, scheme, panel, want):
    cfg = dataclasses.replace(settings, panel=panel, scheme=scheme)
    prefix = "/api/v1" if panel == "booth" else "/admin/v1"
    with TestClient(create_app(cfg, upstream_transport=httpx.ASGITransport(app=stub.app))) as via:
        page = via.get("/")
        missing = via.get("/yok/")
        asset = via.get("/_next/static/chunks/app.js")
        proxied = via.get(f"{prefix}/x")
        health = via.get("/healthz")
    assert snapshot(page) == {**want, "content-security-policy": HTML_CSP}
    assert snapshot(missing) == {**want, "content-security-policy": HTML_CSP}
    for res in (asset, proxied, health):
        assert snapshot(res) == {**want, "content-security-policy": OTHER_CSP}
    for res in (page, missing, asset, proxied, health):
        assert "server" not in res.headers and "x-powered-by" not in res.headers


def test_hsts_is_opt_in_and_never_sent_on_plain_http(settings):
    on = dataclasses.replace(settings, hsts_max_age=31536000)
    with TestClient(create_app(on)) as via:
        assert via.get("/").headers["strict-transport-security"] == "max-age=31536000"
    with TestClient(create_app(dataclasses.replace(on, scheme="http"))) as via:
        assert "strict-transport-security" not in via.get("/").headers


def test_policy_has_no_unsafe_script_source_and_no_host():
    policy = content_security_policy({"script-src": [SCRIPT_HASH], "style-src": ["'sha256-BBBB='"]})
    script = next(d for d in policy.split("; ") if d.startswith("script-src "))
    assert "unsafe" not in script and "nonce" not in policy
    assert "style-src 'self' 'sha256-BBBB='" in policy
    assert "http" not in policy and "ws:" not in policy


def test_csp_file_is_read_strictly(tmp_path):
    assert load_csp_sources(tmp_path) == {"script-src": [], "style-src": []}
    (tmp_path / "csp.json").write_text(
        '{"script-src": ["\'unsafe-inline\'", "x; img-src *"], "style-src": 3}'
    )
    assert load_csp_sources(tmp_path) == {"script-src": [], "style-src": []}
    (tmp_path / "csp.json").write_text("not json")
    assert load_csp_sources(tmp_path) == {"script-src": [], "style-src": []}


def test_security_headers_replace_what_the_upstream_sent():
    start = [(b"x-frame-options", b"ALLOWALL"), (b"server", b"x"), (b"content-type", b"application/json")]
    out = dict(security_headers(start, panel="booth", scheme="http", html_csp="x", hsts_max_age=0))
    assert out[b"x-frame-options"] == b"DENY"
    assert b"server" not in out


def test_a_page_is_never_stored_whoever_served_it():
    """RB-66: an HTML document, also one an upstream marked cacheable, reaches the browser as no-store."""
    page = [(b"content-type", b"text/html; charset=utf-8"), (b"cache-control", b"public, max-age=600")]
    out = security_headers(page, panel="booth", scheme="http", html_csp="x", hsts_max_age=0)
    assert [v for k, v in out if k == b"cache-control"] == [b"no-store"]
    data = [(b"content-type", b"application/json"), (b"cache-control", b"private, max-age=3600")]
    out = dict(security_headers(data, panel="booth", scheme="http", html_csp="x", hsts_max_age=0))
    assert out[b"cache-control"] == b"private, max-age=3600"
