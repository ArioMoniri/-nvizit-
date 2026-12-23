"""The booth's plain-HTTP loopback listener: the far end of the kiosks' SSH tunnel.

The kiosk opens http://localhost:8080; SSH carries it to 127.0.0.1:8080 on the pod. The listener must
only ever bind a loopback address, serve the booth alone, mark its requests for the API (which then
sets cookies without ``Secure``), give each kiosk browser a label of its own and relay the speech socket
for a page served from http://localhost.
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
import ssl
import threading
import time

import httpx
import pytest
import uvicorn
from conftest import free_socket, make_web_root, running
from onvizit_gateway import app as gateway_app
from onvizit_gateway.app import (
    KIOSK_COOKIE,
    Envelope,
    bind_loopback_socket,
    build_server,
    create_app,
    main,
)
from onvizit_gateway.config import ConfigError, load_settings
from onvizit_gateway.tls import ensure_certificate
from websockets.asyncio.client import connect
from websockets.exceptions import InvalidStatus

STT = "/api/v1/sessions/s1/stt"


def free_port() -> int:
    sock = free_socket()
    port = sock.getsockname()[1]
    sock.close()
    return port


def base_env(tmp_path, **extra: str) -> dict[str, str]:
    web = make_web_root(tmp_path / "web")
    return {
        "ONVIZIT_GATEWAY_WEB_ROOT": str(web),
        "ONVIZIT_GATEWAY_BIND": "127.0.0.1",
        "ONVIZIT_GATEWAY_TLS_CERT": str(tmp_path / "tls" / "server.crt"),
        "ONVIZIT_GATEWAY_TLS_KEY": str(tmp_path / "tls" / "server.key"),
        **extra,
    }


# ── settings ────────────────────────────────────────────────────────────────────────────────────────────


def test_the_booth_listens_on_loopback_8080_by_default_and_the_admin_panel_never(tmp_path):
    env = base_env(tmp_path)
    booth = load_settings("booth", env)
    assert (booth.loopback_http_port, booth.loopback_http_bind) == (8080, "127.0.0.1")
    assert load_settings("admin", env).loopback_http_port == 0
    assert load_settings("booth", env, loopback_http_port=0).loopback_http_port == 0
    assert load_settings("booth", env, loopback_http_port=9090).loopback_http_port == 9090
    with pytest.raises(ConfigError, match="booth only"):
        load_settings("admin", env, loopback_http_port=8080)
    with pytest.raises(ConfigError, match="booth only"):
        load_settings("admin", {**env, "ONVIZIT_GATEWAY_LOOPBACK_HTTP_PORT": "8080"})


def test_the_port_comes_from_the_bootstrap_file(tmp_path):
    make_web_root(tmp_path / "web" / "patient")
    toml = tmp_path / "onvizit.toml"
    toml.write_text(
        f'[deployment]\nprefix = "{tmp_path}"\n[access]\nbooth_port = 9443\nbooth_loopback_port = 9080\n',
        encoding="utf-8",
    )
    assert load_settings("booth", {"ONVIZIT_CONFIG_FILE": str(toml)}).loopback_http_port == 9080


@pytest.mark.parametrize(
    ("extra", "needle"),
    [
        ({"ONVIZIT_GATEWAY_LOOPBACK_HTTP_BIND": "0.0.0.0"}, "loopback address"),  # noqa: S104
        ({"ONVIZIT_GATEWAY_LOOPBACK_HTTP_BIND": "192.0.2.10"}, "loopback address"),
        ({"ONVIZIT_GATEWAY_LOOPBACK_HTTP_BIND": "localhost.example"}, "loopback address"),
        ({"ONVIZIT_GATEWAY_LOOPBACK_HTTP_PORT": "80"}, "1024 and 65535"),
        ({"ONVIZIT_GATEWAY_LOOPBACK_HTTP_PORT": "x"}, "1024 and 65535"),
        ({"ONVIZIT_GATEWAY_LOOPBACK_HTTP_PORT": "8443", "ONVIZIT_GATEWAY_PORT": "8443"}, "a port of its own"),
    ],
)
def test_a_listener_off_loopback_or_on_a_bad_port_is_refused(tmp_path, extra, needle):
    with pytest.raises(ConfigError, match=needle):
        load_settings("booth", base_env(tmp_path, **extra))


@pytest.mark.parametrize("host", ["0.0.0.0", "192.0.2.10", "::"])  # noqa: S104
def test_the_socket_refuses_a_non_loopback_bind(host):
    with pytest.raises(ConfigError, match="loopback address"):
        bind_loopback_socket(host, free_port())


def test_the_socket_binds_loopback():
    port = free_port()
    sock = bind_loopback_socket("127.0.0.1", port)
    try:
        assert sock.getsockname() == ("127.0.0.1", port)
    finally:
        sock.close()


def test_the_admin_panel_has_no_tunnel_app(settings):
    with pytest.raises(ConfigError, match="booth only"):
        create_app(dataclasses.replace(settings, panel="admin"), tunnel=True)


# ── traffic ─────────────────────────────────────────────────────────────────────────────────────────────


@pytest.fixture
def tunnel(settings, stub):
    """The booth's tunnel app on a loopback port; HSTS on in the settings, to show it is never sent."""
    with running(stub.app) as api_port:
        cfg = dataclasses.replace(settings, api_url=f"http://127.0.0.1:{api_port}", hsts_max_age=31536000)
        with running(create_app(cfg, tunnel=True)) as port:
            yield port


def test_pages_are_plain_http_without_hsts_and_carry_the_kiosk_label(tunnel):
    with httpx.Client(base_url=f"http://localhost:{tunnel}", trust_env=False) as client:
        page = client.get("/")
        assert page.status_code == 200 and "kabin" in page.text
        assert "strict-transport-security" not in page.headers
        assert "microphone=(self)" in page.headers["permissions-policy"]
        label = page.cookies[KIOSK_COOKIE]
        set_cookie = page.headers["set-cookie"]
        assert "HttpOnly" in set_cookie and "SameSite=Strict" in set_cookie and "Secure" not in set_cookie
        # The browser keeps it: the next page sets no new one, and the API is sent the same label.
        again = client.get("/kapasite/")
        assert KIOSK_COOKIE not in again.headers.get("set-cookie", "")
        client.get("/api/v1/booth/presentation")
    assert len(label) >= 16


def test_api_requests_are_marked_as_the_tunnel_and_a_browser_cannot_claim_it(tunnel, stub):
    headers = {"x-onvizit-listener": "network", "x-forwarded-proto": "https", "Origin": "http://localhost"}
    res = httpx.post(
        f"http://localhost:{tunnel}/api/v1/booth/sessions", json={}, headers=headers, trust_env=False
    )
    assert res.status_code == 201
    seen = stub.seen[-1].headers
    assert seen["x-onvizit-listener"] == "loopback-http"
    assert seen["x-forwarded-proto"] == "http"
    assert seen["x-forwarded-host"] == f"localhost:{tunnel}"
    assert seen["origin"] == "http://localhost"
    assert KIOSK_COOKIE not in res.headers.get("set-cookie", ""), "the label is set by pages only"


def test_the_network_listener_never_marks_a_request_as_the_tunnel(settings, stub):
    with running(stub.app) as api_port:
        cfg = dataclasses.replace(settings, scheme="http", api_url=f"http://127.0.0.1:{api_port}")
        with running(create_app(cfg)) as port:
            res = httpx.get(
                f"http://127.0.0.1:{port}/", headers={"x-onvizit-listener": "loopback-http"}, trust_env=False
            )
            assert KIOSK_COOKIE not in res.headers.get("set-cookie", "")
            httpx.get(
                f"http://127.0.0.1:{port}/api/v1/x",
                headers={"x-onvizit-listener": "loopback-http"},
                trust_env=False,
            )
    assert "x-onvizit-listener" not in stub.seen[-1].headers


def test_the_speech_socket_on_ws_localhost(tunnel):
    async def scenario() -> None:
        origin = f"http://localhost:{tunnel}"
        url = f"ws://localhost:{tunnel}{STT}"
        cookie = {"Cookie": "onvizit_booth=tok-1"}
        async with connect(url, origin=origin, additional_headers=cookie, proxy=None) as ws:  # type: ignore[arg-type]
            hello = json.loads(await ws.recv())
            assert hello["listener"] == "loopback-http" and hello["forwarded_proto"] == "http"
            assert hello["cookie"] == "onvizit_booth=tok-1"
            await ws.send(b"\x01\x02")
            assert await ws.recv() == b"\x01\x02"
        # Another page open in the kiosk browser cannot ride on the booth's cookie.
        with pytest.raises(InvalidStatus):
            async with connect(url, origin="http://elsewhere.example", proxy=None) as ws:  # type: ignore[arg-type]
                await ws.recv()

    asyncio.run(scenario())


def test_only_loopback_peers_are_served(settings):
    app = create_app(settings, tunnel=True)
    assert isinstance(app, Envelope)
    assert app.allowed({"client": ("127.0.0.1", 50000)}) and app.allowed({"client": ("::1", 50000)})
    assert not app.allowed({"client": ("192.0.2.5", 50000)})
    assert not app.allowed({"client": None})


# ── one process, two listeners ──────────────────────────────────────────────────────────────────────────


def _serve_main(env: dict[str, str], monkeypatch) -> tuple[threading.Thread, list[uvicorn.Server], list[int]]:
    servers: list[uvicorn.Server] = []
    real = build_server

    def capture(*args, **kwargs):
        servers.append(real(*args, **kwargs))
        return servers[-1]

    monkeypatch.setattr(gateway_app, "build_server", capture)
    result: list[int] = []
    thread = threading.Thread(target=lambda: result.append(main(["--panel", "booth"], env=env)), daemon=True)
    thread.start()
    return thread, servers, result


def _wait_started(servers: list[uvicorn.Server], count: int) -> None:
    deadline = time.monotonic() + 10
    while (len(servers) < count or not all(s.started for s in servers)) and time.monotonic() < deadline:
        time.sleep(0.01)
    assert len(servers) == count and all(s.started for s in servers)


def test_main_serves_https_on_its_port_and_http_on_loopback(tmp_path, capsys, monkeypatch):
    port, loop = free_port(), free_port()
    env = base_env(tmp_path, ONVIZIT_GATEWAY_PORT=str(port), ONVIZIT_GATEWAY_LOOPBACK_HTTP_PORT=str(loop))
    ensure_certificate(tmp_path / "tls" / "server.crt", tmp_path / "tls" / "server.key", hosts=["127.0.0.1"])
    thread, servers, result = _serve_main(env, monkeypatch)
    try:
        _wait_started(servers, 2)
        verify = ssl.create_default_context(cafile=str(tmp_path / "tls" / "server.crt"))
        secure = httpx.get(f"https://127.0.0.1:{port}/", verify=verify, trust_env=False)
        plain = httpx.get(f"http://127.0.0.1:{loop}/", trust_env=False)
        assert secure.status_code == plain.status_code == 200
        assert KIOSK_COOKIE not in secure.headers.get("set-cookie", "")
        assert KIOSK_COOKIE in plain.headers["set-cookie"]
        with pytest.raises(httpx.HTTPError):
            httpx.get(f"http://127.0.0.1:{port}/", trust_env=False)  # the booth port stays TLS only
    finally:
        servers[0].should_exit = True  # one stopping stops the other
        thread.join(timeout=10)
    assert result == [0] and not thread.is_alive()
    assert f"http://localhost:{loop}" in capsys.readouterr().out


def test_a_taken_tunnel_port_leaves_the_booth_up(tmp_path, capsys, monkeypatch):
    taken = free_socket()
    taken.listen()
    port = free_port()
    env = base_env(
        tmp_path,
        ONVIZIT_GATEWAY_SCHEME="http",
        ONVIZIT_GATEWAY_PORT=str(port),
        ONVIZIT_GATEWAY_LOOPBACK_HTTP_PORT=str(taken.getsockname()[1]),
    )
    thread, servers, result = _serve_main(env, monkeypatch)
    try:
        _wait_started(servers, 1)
        assert httpx.get(f"http://127.0.0.1:{port}/", trust_env=False).status_code == 200
    finally:
        servers[0].should_exit = True
        thread.join(timeout=10)
        taken.close()
    assert result == [0]
    err = capsys.readouterr().err
    assert "kiosk tunnel listener off" in err and "access.booth_loopback_port" in err
