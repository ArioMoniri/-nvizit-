from __future__ import annotations

import contextlib
import json
import socket
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
import uvicorn
from onvizit_gateway.config import GatewaySettings
from stub_api import StubApi

SCRIPT_HASH = "'sha256-AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA='"


def make_web_root(root: Path) -> Path:
    """A small static export: the same layout `next build` writes with `trailingSlash`."""
    (root / "_next" / "static" / "chunks").mkdir(parents=True)
    (root / "kapasite").mkdir()
    (root / "index.html").write_text("<!doctype html><title>kabin</title>", encoding="utf-8")
    (root / "kapasite" / "index.html").write_text("<!doctype html><title>kapasite</title>", encoding="utf-8")
    (root / "404.html").write_text("<!doctype html><title>yok</title>", encoding="utf-8")
    (root / "_next" / "static" / "chunks" / "app.js").write_text("console.log(1)", encoding="utf-8")
    (root / "robots.txt").write_text("User-agent: *\nDisallow: /\n", encoding="utf-8")
    (root / "runtime-config.json").write_text('{"api_base": "", "api_port": null}', encoding="utf-8")
    (root / "csp.json").write_text(
        json.dumps({"script-src": [SCRIPT_HASH], "style-src": []}), encoding="utf-8"
    )
    (root / ".secret").write_text("no", encoding="utf-8")
    return root


@pytest.fixture
def web_root(tmp_path: Path) -> Path:
    return make_web_root(tmp_path / "web")


@pytest.fixture
def stub() -> StubApi:
    return StubApi()


@pytest.fixture
def settings(web_root: Path, tmp_path: Path) -> GatewaySettings:
    return GatewaySettings(
        panel="booth",
        scheme="https",
        port=8443,
        web_root=web_root,
        tls_cert=tmp_path / "tls" / "server.crt",
        tls_key=tmp_path / "tls" / "server.key",
    )


def free_socket() -> socket.socket:
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", 0))
    return sock


@contextlib.contextmanager
def running(app: object, sock: socket.socket | None = None, **config: object) -> Iterator[int]:
    """Runs an ASGI app on a loopback port in a thread; yields the port."""
    sock = sock or free_socket()
    server = uvicorn.Server(
        uvicorn.Config(app, log_level="warning", access_log=False, lifespan="on", **config)
    )
    thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started and time.monotonic() < deadline:
        time.sleep(0.01)
    assert server.started, "server did not start"
    try:
        yield sock.getsockname()[1]
    finally:
        server.should_exit = True
        thread.join(timeout=10)
        sock.close()
