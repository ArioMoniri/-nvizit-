"""The whole no-certificate kiosk path, where OpenSSH is installed: kiosk-tunnel.sh with the real ssh
client, a real sshd holding the line `onvizitctl kiosk add` writes, and the booth gateway's plain-HTTP
loopback listener behind it. The kiosk's http://localhost:<port> serves the booth page.
"""

from __future__ import annotations

import contextlib
import os
import shutil
import socket
import subprocess
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
import uvicorn
from onvizit_ctl import kiosk
from onvizit_gateway.app import KIOSK_COOKIE, create_app
from onvizit_gateway.config import GatewaySettings

TUNNEL = Path(__file__).resolve().parents[1] / "kiosk" / "kiosk-tunnel.sh"
SSHD = shutil.which("sshd") or ("/usr/sbin/sshd" if Path("/usr/sbin/sshd").exists() else None)

pytestmark = pytest.mark.skipif(
    SSHD is None or shutil.which("ssh") is None or shutil.which("ssh-keygen") is None,
    reason="OpenSSH (ssh, ssh-keygen, sshd) is not installed",
)


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def _wait_port(port: int, timeout: float = 15.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with socket.socket() as sock:
            if sock.connect_ex(("127.0.0.1", port)) == 0:
                return True
        time.sleep(0.1)
    return False


@contextlib.contextmanager
def _booth_tunnel_listener(tmp_path: Path, port: int) -> Iterator[None]:
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("<!doctype html><title>kabin</title>", encoding="utf-8")
    (web / "404.html").write_text("<!doctype html><title>yok</title>", encoding="utf-8")
    (web / "csp.json").write_text('{"script-src": [], "style-src": []}', encoding="utf-8")
    settings = GatewaySettings(
        panel="booth", port=8443, web_root=web, api_url=f"http://127.0.0.1:{_free_port()}"
    )
    server = uvicorn.Server(uvicorn.Config(create_app(settings, tunnel=True), host="127.0.0.1", port=port,
                                           log_level="warning", lifespan="on"))  # fmt: skip
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    try:
        assert _wait_port(port), "the gateway's tunnel listener did not start"
        yield
    finally:
        server.should_exit = True
        thread.join(timeout=10)


@contextlib.contextmanager
def _sshd(tmp_path: Path, authorized: Path, port: int) -> Iterator[None]:
    separation = Path("/run/sshd")
    if not separation.is_dir():
        try:
            separation.mkdir(mode=0o755)
        except OSError:
            pytest.skip("sshd needs /run/sshd, which this account cannot make")
    host_key = tmp_path / "host_ed25519"
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(host_key)], check=True)  # noqa: S603, S607
    conf = tmp_path / "sshd_config"
    conf.write_text(
        f"Port {port}\nListenAddress 127.0.0.1\nHostKey {host_key}\nAuthorizedKeysFile {authorized}\n"
        f"PidFile {tmp_path / 'sshd.pid'}\nStrictModes no\nUsePAM no\nPasswordAuthentication no\n"
        "KbdInteractiveAuthentication no\nPermitRootLogin prohibit-password\nAllowTcpForwarding yes\n"
        "LogLevel ERROR\n",
        encoding="utf-8",
    )
    daemon = subprocess.Popen([str(SSHD), "-D", "-e", "-f", str(conf)], stderr=subprocess.PIPE)  # noqa: S603
    try:
        if not _wait_port(port):
            daemon.terminate()
            pytest.fail(f"sshd did not start: {daemon.communicate(timeout=10)[1].decode(errors='replace')}")
        yield
    finally:
        daemon.terminate()
        daemon.wait(timeout=10)


def test_the_kiosk_opens_the_booth_at_http_localhost_through_ssh(tmp_path: Path) -> None:
    home = tmp_path / "kiosk-home"
    (home / ".ssh").mkdir(parents=True, mode=0o700)
    key = home / ".ssh" / "onvizit_kiosk"
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True)  # noqa: S603, S607
    booth_port, ssh_port, local_port = _free_port(), _free_port(), _free_port()
    authorized = tmp_path / "authorized_keys"
    kiosk.add(authorized, "kiosk-1", key.with_suffix(".pub").read_text(), booth_port)
    user = os.environ.get("USER") or "root"
    with _booth_tunnel_listener(tmp_path, booth_port), _sshd(tmp_path, authorized, ssh_port):
        tunnel = subprocess.Popen(  # noqa: S603
            [
                "/bin/bash",
                str(TUNNEL),
                "--host",
                f"{user}@127.0.0.1",
                "--ssh-port",
                str(ssh_port),
                "--port",
                str(booth_port),
                "--local-port",
                str(local_port),
                "--max-tries",
                "1",
            ],  # fmt: skip
            env={**os.environ, "HOME": str(home)},
            stderr=subprocess.PIPE,
        )
        try:
            if not _wait_port(local_port):
                tunnel.terminate()
                pytest.fail(f"the tunnel did not come up: {tunnel.communicate(timeout=10)[1].decode()}")
            page = httpx.get(f"http://localhost:{local_port}/", trust_env=False, timeout=10)
            assert page.status_code == 200 and "kabin" in page.text
            assert KIOSK_COOKIE in page.headers["set-cookie"] and "Secure" not in page.headers["set-cookie"]
            assert "strict-transport-security" not in page.headers
            # The pod's host key was learnt on the first connection (accept-new): no prompt, no step.
            assert (home / ".ssh" / "onvizit_known_hosts").read_text().strip()
        finally:
            tunnel.terminate()
            tunnel.wait(timeout=10)
