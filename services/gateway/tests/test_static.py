from __future__ import annotations

import dataclasses

import pytest
from onvizit_gateway.app import create_app
from onvizit_gateway.static import resolve
from starlette.testclient import TestClient


@pytest.fixture
def client(settings):
    with TestClient(create_app(settings), follow_redirects=False) as c:
        yield c


def test_pages_and_assets(client):
    home = client.get("/")
    assert home.status_code == 200 and "kabin" in home.text
    assert home.headers["content-type"].startswith("text/html")
    assert home.headers["cache-control"] == "no-store"
    assert "kapasite" in client.get("/kapasite/").text
    asset = client.get("/_next/static/chunks/app.js")
    assert asset.headers["cache-control"] == "public, max-age=31536000, immutable"
    assert client.get("/runtime-config.json").headers["cache-control"] == "no-cache"
    assert client.get("/robots.txt").text.startswith("User-agent: *")


def test_directory_without_slash_redirects_and_keeps_the_query(client):
    res = client.get("/kapasite?gun=7")
    assert res.status_code == 308
    assert res.headers["location"] == "/kapasite/?gun=7"


def test_unknown_path_is_the_404_page(client):
    res = client.get("/olmayan/sayfa/")
    assert res.status_code == 404 and "yok" in res.text


@pytest.mark.parametrize(
    "path",
    [
        "/csp.json",
        "/.secret",
        "/%2e%2e/%2e%2e/etc/passwd",
        "/kapasite/%2e%2e/%2e%2e/web/index.html",
        "/a%00b",
    ],
)
def test_private_and_outside_paths_are_not_served(client, path):
    res = client.get(path)
    assert res.status_code == 404
    assert "location" not in res.headers


def test_symlink_out_of_the_root_is_not_followed(settings, tmp_path):
    outside = tmp_path / "outside.txt"
    outside.write_text("secret")
    (settings.web_root / "leak.txt").symlink_to(outside)
    with TestClient(create_app(settings)) as c:
        assert c.get("/leak.txt").status_code == 404


def test_only_get_and_head(client):
    assert client.post("/").status_code == 405
    assert client.head("/").status_code == 200


def test_conditional_and_range_requests(client):
    first = client.get("/_next/static/chunks/app.js")
    again = client.get("/_next/static/chunks/app.js", headers={"If-None-Match": first.headers["etag"]})
    assert again.status_code == 304
    part = client.get("/_next/static/chunks/app.js", headers={"Range": "bytes=0-6"})
    assert part.status_code == 206 and part.text == "console"


def test_media_mount(settings, tmp_path):
    media = tmp_path / "mascot"
    (media / "speaking").mkdir(parents=True)
    (media / "speaking" / "q.mp4").write_bytes(b"\x00\x00\x00\x18ftypmp42")
    cfg = dataclasses.replace(settings, mounts={"/media/mascot": media})
    with TestClient(create_app(cfg)) as c:
        res = c.get("/media/mascot/speaking/q.mp4")
        assert res.status_code == 200 and res.headers["content-type"] == "video/mp4"
        assert c.get("/media/mascot/speaking/q.mp4", headers={"Range": "bytes=0-3"}).status_code == 206
        assert c.get("/media/mascot/yok.mp4").status_code == 404
        assert c.get("/media/mascot/%2e%2e/web/index.html").status_code == 404


@pytest.mark.parametrize(
    "path", ["//example.org", "//example.org/", "/kapasite//", "/a\\b", "kapasite", "/../web/index.html"]
)
def test_paths_that_are_never_resolved_or_redirected(settings, path):
    assert resolve(settings.web_root, path) is None


def test_pages_are_never_stored_or_revalidated(client):
    """RB-66: no copy of a page is kept, so Back or a bfcache restore never shows an earlier patient."""
    first = client.get("/")
    assert first.headers["cache-control"] == "no-store"
    again = client.get("/", headers={"If-None-Match": first.headers.get("etag", '"x"')})
    assert again.status_code == 200 and again.headers["cache-control"] == "no-store"
    assert client.get("/kapasite/").headers["cache-control"] == "no-store"
    assert client.get("/olmayan/").headers["cache-control"] == "no-store"
