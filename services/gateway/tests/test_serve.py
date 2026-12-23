"""Start-up: configuration, the port, the certificate, and both schemes end to end over real sockets."""

from __future__ import annotations

import asyncio
import dataclasses
import json
import socket
import ssl
import threading
import time

import httpx
import pytest
import uvicorn
from conftest import free_socket, make_web_root, running
from onvizit_gateway import app as gateway_app
from onvizit_gateway.app import PortInUse, bind_socket, build_server, create_app, main
from onvizit_gateway.config import ConfigError, load_settings
from onvizit_gateway.tls import ensure_certificate
from websockets.asyncio.client import connect


def env_for(tmp_path, **extra: str) -> dict[str, str]:
    web = make_web_root(tmp_path / "web")
    return {
        "ONVIZIT_GATEWAY_PANEL": "booth",
        "ONVIZIT_GATEWAY_WEB_ROOT": str(web),
        "ONVIZIT_GATEWAY_BIND": "127.0.0.1",
        "ONVIZIT_GATEWAY_TLS_CERT": str(tmp_path / "tls" / "server.crt"),
        "ONVIZIT_GATEWAY_TLS_KEY": str(tmp_path / "tls" / "server.key"),
        "ONVIZIT_GATEWAY_LOOPBACK_HTTP_PORT": "0",  # the tunnel listener's tests choose a free port
        **extra,
    }


def test_exits_with_a_clear_message_when_the_port_is_taken(tmp_path, capsys):
    taken = free_socket()
    taken.listen()
    port = taken.getsockname()[1]
    try:
        with pytest.raises(PortInUse):
            bind_socket("127.0.0.1", port)
        code = main([], env=env_for(tmp_path, ONVIZIT_GATEWAY_PORT=str(port), ONVIZIT_GATEWAY_SCHEME="http"))
    finally:
        taken.close()
    err = capsys.readouterr().err
    assert code == 3
    assert f"port {port}" in err and "already in use" in err and "access.booth_port" in err
    assert "Traceback" not in err


def test_binds_the_configured_port(tmp_path):
    probe = free_socket()
    port = probe.getsockname()[1]
    probe.close()
    sock = bind_socket("127.0.0.1", port)
    try:
        assert sock.getsockname() == ("127.0.0.1", port)
    finally:
        sock.close()


def test_configuration_errors_exit_2_without_a_traceback(tmp_path, capsys):
    env = env_for(tmp_path, ONVIZIT_GATEWAY_API_URL="http://192.0.2.50:8000")
    assert main([], env=env) == 2
    err = capsys.readouterr().err
    assert "loopback" in err and "Traceback" not in err


def test_main_serves_until_stopped_and_prints_the_kiosk_note(tmp_path, capsys, monkeypatch):
    probe = free_socket()
    port = probe.getsockname()[1]
    probe.close()
    servers: list[uvicorn.Server] = []
    real = build_server

    def capture(*args, **kwargs):
        servers.append(real(*args, **kwargs))
        return servers[-1]

    monkeypatch.setattr(gateway_app, "build_server", capture)
    env = env_for(tmp_path, ONVIZIT_GATEWAY_PORT=str(port), ONVIZIT_GATEWAY_SCHEME="http")
    result: list[int] = []
    thread = threading.Thread(target=lambda: result.append(main([], env=env)), daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while (not servers or not servers[0].started) and time.monotonic() < deadline:
        time.sleep(0.01)
    try:
        res = httpx.get(f"http://127.0.0.1:{port}/", trust_env=False)
        assert res.status_code == 200 and "server" not in res.headers
    finally:
        servers[0].should_exit = True
        thread.join(timeout=10)
    assert result == [0]
    out = capsys.readouterr().out
    assert "--unsafely-treat-insecure-origin-as-secure=http://<pod-ip>:" in out


def test_main_creates_the_certificate_in_https_mode(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(
        gateway_app, "build_server", lambda *a, **k: (_ for _ in ()).throw(KeyboardInterrupt())
    )
    probe = free_socket()
    port = probe.getsockname()[1]
    probe.close()
    env = env_for(tmp_path, ONVIZIT_GATEWAY_PORT=str(port), ONVIZIT_GATEWAY_PUBLIC_HOST="192.0.2.10")
    assert main([], env=env) == 0
    assert (tmp_path / "tls" / "server.crt").is_file() and (tmp_path / "tls" / "server.key").is_file()
    out = capsys.readouterr().out
    assert f"https://192.0.2.10:{port}" in out and "sertifikaya bir kez güvenin" in out


@pytest.mark.parametrize("scheme", ["http", "https"])
def test_page_api_and_speech_socket_in_both_schemes(settings, stub, scheme):
    """The booth's three kinds of traffic through one port, with no Node process anywhere."""
    with running(stub.app) as api_port:
        cfg = dataclasses.replace(settings, scheme=scheme, api_url=f"http://127.0.0.1:{api_port}")
        tls: dict[str, object] = {}
        verify: ssl.SSLContext | bool = False
        if scheme == "https":
            ensure_certificate(cfg.tls_cert, cfg.tls_key, hosts=["127.0.0.1"])
            tls = {"ssl_certfile": str(cfg.tls_cert), "ssl_keyfile": str(cfg.tls_key)}
            verify = ssl.create_default_context(cafile=str(cfg.tls_cert))
        with running(create_app(cfg), **tls) as port:
            base = f"{scheme}://127.0.0.1:{port}"
            with httpx.Client(base_url=base, verify=verify, trust_env=False) as client:
                assert "kabin" in client.get("/").text
                res = client.post("/api/v1/sessions/s1/answers", content=b'{"value":"evet"}')
                assert res.status_code == 200 and res.json()["echo"]["path"] == "/api/v1/sessions/s1/answers"
            assert stub.seen[-1].headers["x-forwarded-proto"] == scheme

            async def speak() -> None:
                url = f"{'wss' if scheme == 'https' else 'ws'}://127.0.0.1:{port}/api/v1/sessions/s1/stt"
                kwargs = {"ssl": verify} if scheme == "https" else {}
                async with connect(url, proxy=None, **kwargs) as ws:
                    assert json.loads(await ws.recv())["forwarded_proto"] == scheme
                    await ws.send(b"\x01\x02")
                    assert await ws.recv() == b"\x01\x02"

            asyncio.run(speak())


def test_settings_from_the_bootstrap_file_and_environment(tmp_path):
    web = make_web_root(tmp_path / "opt" / "web" / "admin")
    make_web_root(tmp_path / "opt" / "web" / "patient")
    toml = tmp_path / "onvizit.toml"
    toml.write_text(
        f"""
[deployment]
prefix = "{tmp_path / "opt"}"
[access]
scheme = "http"
public_host = "192.0.2.10"
booth_port = 9443
admin_port = 9444
[gateway]
bind = "127.0.0.1"
api_url = "http://127.0.0.1:8100"
upstream_timeout_s = 12.5
[gateway.admin]
web_root = "web/admin"
allowed_cidrs = ["192.0.2.0/24"]
[gateway.booth]
web_root = "web/patient"
[gateway.booth.mounts]
"/media/mascot" = "var/media/mascot"
[tls]
cert = "etc/tls/server.crt"
key = "etc/tls/server.key"
""",
        encoding="utf-8",
    )
    cfg = load_settings("admin", {"ONVIZIT_CONFIG_FILE": str(toml)})
    assert (cfg.panel, cfg.scheme, cfg.port, cfg.bind, cfg.public_host) == (
        "admin",
        "http",
        9444,
        "127.0.0.1",
        "192.0.2.10",
    )
    assert cfg.web_root == web and cfg.api_url == "http://127.0.0.1:8100" and cfg.upstream_timeout_s == 12.5
    assert cfg.allowed_cidrs == ("192.0.2.0/24",) and cfg.prefixes == ("/admin/v1/",)
    assert cfg.tls_cert == tmp_path / "opt" / "etc" / "tls" / "server.crt"
    booth = load_settings(
        None,
        {"ONVIZIT_CONFIG_FILE": str(toml), "ONVIZIT_GATEWAY_PANEL": "booth", "ONVIZIT_GATEWAY_PORT": "9500"},
    )
    assert (booth.port, booth.prefixes) == (9500, ("/api/v1/",))
    assert booth.mounts == {"/media/mascot": tmp_path / "opt" / "var" / "media" / "mascot"}
    # An imported media pack (onvizitctl sets the variable only when it fits the release) wins.
    packed = load_settings(
        "booth", {"ONVIZIT_CONFIG_FILE": str(toml), "ONVIZIT_GATEWAY_MASCOT_DIR": "var/media/mascot-pack"}
    )
    assert packed.mounts == {"/media/mascot": tmp_path / "opt" / "var" / "media" / "mascot-pack"}
    assert (
        load_settings("admin", {"ONVIZIT_CONFIG_FILE": str(toml), "ONVIZIT_GATEWAY_MASCOT_DIR": "x"}).mounts
        == {}
    )


@pytest.mark.parametrize(
    ("env", "message"),
    [
        ({}, "panel"),
        ({"ONVIZIT_GATEWAY_PANEL": "desk"}, "panel"),
        ({"ONVIZIT_GATEWAY_PANEL": "booth", "ONVIZIT_GATEWAY_SCHEME": "ftp"}, "scheme"),
        ({"ONVIZIT_GATEWAY_PANEL": "booth", "ONVIZIT_GATEWAY_PORT": "80"}, "port"),
        ({"ONVIZIT_GATEWAY_PANEL": "booth", "ONVIZIT_GATEWAY_PORT": "x"}, "port"),
        (
            {"ONVIZIT_GATEWAY_PANEL": "booth", "ONVIZIT_GATEWAY_ALLOWED_CIDRS": "192.0.2.0/24,nope"},
            "allowed_cidrs",
        ),
        (
            {"ONVIZIT_GATEWAY_PANEL": "booth", "ONVIZIT_GATEWAY_API_URL": "https://127.0.0.1:8000/x"},
            "api_url",
        ),
        (
            {"ONVIZIT_GATEWAY_PANEL": "booth", "ONVIZIT_GATEWAY_API_URL": "http://api.example:8000"},
            "loopback",
        ),
        ({"ONVIZIT_GATEWAY_PANEL": "booth", "ONVIZIT_GATEWAY_WEB_ROOT": "/nonexistent/web"}, "index.html"),
        (
            {"ONVIZIT_GATEWAY_PANEL": "booth", "ONVIZIT_CONFIG_FILE": "/nonexistent/onvizit.toml"},
            "ONVIZIT_CONFIG_FILE",
        ),
    ],
)
def test_bad_settings_are_named(tmp_path, env, message):
    base = {"ONVIZIT_GATEWAY_WEB_ROOT": str(make_web_root(tmp_path / "web"))}
    with pytest.raises(ConfigError, match=message):
        load_settings(None, {**base, **env})


def test_ipv6_bind(tmp_path):
    if not socket.has_ipv6:
        pytest.skip("no IPv6")
    try:
        sock = bind_socket("::1", 0)
    except OSError:
        pytest.skip("no IPv6 loopback")
    assert sock.family == socket.AF_INET6
    sock.close()


def test_the_shipped_example_file_loads(tmp_path):
    from pathlib import Path

    example = Path(__file__).resolve().parents[3] / "infra" / "onprem" / "onvizit.example.toml"
    env = {
        "ONVIZIT_CONFIG_FILE": str(example),
        "ONVIZIT_GATEWAY_WEB_ROOT": str(make_web_root(tmp_path / "web")),
    }
    booth, admin = load_settings("booth", env), load_settings("admin", env)
    assert (booth.scheme, booth.port, admin.port) == ("https", 8443, 8444)
    assert booth.api_url == "http://127.0.0.1:8000" and booth.allowed_cidrs == () and booth.hsts_max_age == 0
    assert booth.tls_cert == Path("/opt/onvizit/etc/tls/server.crt")
    assert booth.mounts == {"/media/mascot": Path("/opt/onvizit/var/media/mascot")} and admin.mounts == {}
