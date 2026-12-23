"""`onvizitctl kiosk list|add|remove`: the kiosks' restricted SSH keys (docs/handoff/kiosk-access.md).

The line each kiosk gets allows one local forward, to the booth's plain-HTTP loopback listener, and
nothing else. Where OpenSSH is installed, a real sshd proves it: the forward to the booth works, a
forward anywhere else and a command are refused.
"""

from __future__ import annotations

import contextlib
import http.server
import json
import os
import shutil
import socket
import stat
import subprocess
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import pytest
from conftest import free_port
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519

from onvizit_ctl import cli, config, kiosk
from onvizit_ctl.config import ConfigError

OPTIONS = 'restrict,port-forwarding,permitopen="127.0.0.1:8080",command="/bin/false"'


def keypair() -> tuple[bytes, str]:
    """A private key (OpenSSH PEM) and its public line, as ssh-keygen would write them."""
    key = ed25519.Ed25519PrivateKey.generate()
    private = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.OpenSSH, serialization.NoEncryption()
    )
    public = key.public_key().public_bytes(serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH)
    return private, public.decode() + " onvizit-kiosk:laptop"


def test_the_line_allows_the_booth_forward_and_nothing_else() -> None:
    _, public = keypair()
    line = kiosk.authorized_line("kiosk-3", public, 8080)
    key_type, blob = public.split()[:2]
    assert line == f"{OPTIONS} {key_type} {blob} onvizit-kiosk:kiosk-3"
    assert "8443" not in line and "8444" not in line, "never the TLS ports, never the admin panel"


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "-----BEGIN OPENSSH PRIVATE KEY-----",
        'command="sh" ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIA== x',
        "ssh-dss AAAAB3NzaC1kc3MAAACBAP== x",
        "ssh-ed25519 not-base64!! x",
        "ssh-ed25519 AAAAB3NzaC1yc2EAAAADAQABAAABAQ== x",  # an RSA blob under the ed25519 name
    ],
)
def test_anything_but_one_public_key_line_is_refused(bad: str) -> None:
    with pytest.raises(ConfigError, match="--pubkey"):
        kiosk.authorized_line("k1", bad, 8080)


def test_the_private_key_is_refused() -> None:
    private, _ = keypair()
    with pytest.raises(ConfigError, match="never the private key"):
        kiosk.authorized_line("k1", private.decode(), 8080)


@pytest.mark.parametrize("name", ["", "Kiosk", "kiosk 3", "-k", "k" * 33, "kiosk_3"])
def test_names_are_short_plain_labels(name: str) -> None:
    _, public = keypair()
    with pytest.raises(ConfigError, match="kiosk name"):
        kiosk.authorized_line(name, public, 8080)


def test_add_list_remove_keep_every_other_line(tmp_path: Path) -> None:
    path = tmp_path / "home" / ".ssh" / "authorized_keys"
    path.parent.mkdir(parents=True, mode=0o700)
    owner = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIHBvZG93bmVyLWtleS1ieXRlcy1oZXJlLTAxMjM0NTY= owner@mac"
    path.write_text(f"# the owner's own key\n{owner}\n", encoding="utf-8")
    _, one = keypair()
    _, two = keypair()
    kiosk.add(path, "kiosk-1", one, 8080)
    kiosk.add(path, "kiosk-2", two, 8080)
    assert [k.name for k in kiosk.kiosks(path)] == ["kiosk-1", "kiosk-2"]
    assert kiosk.kiosks(path)[0].permitopen == "127.0.0.1:8080"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    with pytest.raises(ConfigError, match="already added"):
        kiosk.add(path, "kiosk-1", keypair()[1], 8080)
    with pytest.raises(ConfigError, match="in the file already"):
        kiosk.add(path, "kiosk-9", one, 8080)
    assert kiosk.remove(path, "kiosk-1") is True
    assert kiosk.remove(path, "kiosk-1") is False
    lines = path.read_text(encoding="utf-8").splitlines()
    assert lines[:2] == ["# the owner's own key", owner]
    assert [k.name for k in kiosk.kiosks(path)] == ["kiosk-2"]


def test_a_missing_ssh_folder_is_made_owner_only(tmp_path: Path) -> None:
    path = tmp_path / "var" / ".ssh" / "authorized_keys"
    kiosk.add(path, "kiosk-1", keypair()[1], 8080)
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


@pytest.mark.skipif(os.geteuid() != 0, reason="only root writes another account's file")
def test_root_leaves_the_file_to_the_account_it_belongs_to(tmp_path: Path) -> None:
    home = tmp_path / "someone"
    home.mkdir()
    os.chown(home, 4321, 4321)
    path = home / ".ssh" / "authorized_keys"
    kiosk.add(path, "kiosk-1", keypair()[1], 8080)
    for made in (path.parent, path):
        assert (made.stat().st_uid, made.stat().st_gid) == (4321, 4321)
    kiosk.add(path, "kiosk-2", keypair()[1], 8080)
    assert path.stat().st_uid == 4321


def test_no_line_while_the_tunnel_listener_is_off(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="booth_loopback_port is 0"):
        kiosk.add(tmp_path / "authorized_keys", "kiosk-1", keypair()[1], 0)


def test_the_fingerprint_is_the_one_ssh_keygen_shows(tmp_path: Path) -> None:
    keygen = shutil.which("ssh-keygen")
    if keygen is None:
        pytest.skip("OpenSSH is not installed")
    path = tmp_path / "authorized_keys"
    kiosk.add(path, "kiosk-1", keypair()[1], 8080)
    shown = subprocess.run([keygen, "-l", "-f", str(path)], capture_output=True, text=True, check=True)  # noqa: S603
    assert kiosk.kiosks(path)[0].fingerprint in shown.stdout, "sshd reads the line, options and all"


def test_the_cli(tree, tmp_path: Path, capsys) -> None:
    cfg = config.load(tree())
    path = tmp_path / "keys"
    _, public = keypair()
    base = ["--config", str(cfg.path), "kiosk"]
    assert (
        cli.main([*base, "add", "kiosk-1", "--pubkey", public, "--print", "--authorized-keys", str(path)])
        == 0
    )
    assert capsys.readouterr().out.startswith(OPTIONS) and not path.exists(), "--print changes nothing"
    assert cli.main([*base, "add", "kiosk-1", "--pubkey", public, "--authorized-keys", str(path)]) == 0
    out = capsys.readouterr().out
    assert "kiosk kiosk-1 added" in out and "127.0.0.1:8080" in out
    pub = tmp_path / "k2.pub"
    pub.write_text(keypair()[1] + "\n", encoding="utf-8")
    assert cli.main([*base, "add", "kiosk-2", "--pubkey-file", str(pub), "--authorized-keys", str(path)]) == 0
    capsys.readouterr()
    assert cli.main([*base, "list", "--json", "--authorized-keys", str(path)]) == 0
    listed = json.loads(capsys.readouterr().out)
    assert [k["name"] for k in listed] == ["kiosk-1", "kiosk-2"]
    assert listed[0]["fingerprint"].startswith("SHA256:")
    assert cli.main([*base, "remove", "kiosk-1", "--authorized-keys", str(path)]) == 0
    assert cli.main([*base, "remove", "kiosk-1", "--authorized-keys", str(path)]) == 1
    assert cli.main([*base, "add", "kiosk-3", "--authorized-keys", str(path)]) == 2
    assert "--pubkey" in capsys.readouterr().err
    assert cli.main([*base, "add", "--pubkey", public, "--authorized-keys", str(path)]) == 2
    assert cli.main([*base, "list", "--authorized-keys", str(path)]) == 0
    assert "kiosk-2" in capsys.readouterr().out


# ── a real sshd ─────────────────────────────────────────────────────────────────────────────────────────


class _Booth(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:  # noqa: N802 - the standard library's name
        body = b"kabin"
        self.send_response(200)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args: object) -> None:
        return


@contextlib.contextmanager
def _http(port: int) -> Iterator[None]:
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), _Booth)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield
    finally:
        server.shutdown()
        server.server_close()


def _wait_port(port: int, timeout: float = 10.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        with socket.socket() as sock:
            if sock.connect_ex(("127.0.0.1", port)) == 0:
                return True
        time.sleep(0.1)
    return False


def _get(port: int) -> bytes:
    with socket.create_connection(("127.0.0.1", port), timeout=5) as sock:
        sock.sendall(b"GET / HTTP/1.0\r\nHost: localhost\r\n\r\n")
        data = b""
        with contextlib.suppress(OSError):
            while chunk := sock.recv(4096):
                data += chunk
        return data


@pytest.mark.skipif(
    shutil.which("sshd") is None and not Path("/usr/sbin/sshd").exists(), reason="no sshd here"
)
@pytest.mark.skipif(shutil.which("ssh") is None, reason="no ssh client here")
def test_a_real_sshd_forwards_the_booth_and_refuses_the_rest(tmp_path: Path) -> None:
    sshd = shutil.which("sshd") or "/usr/sbin/sshd"
    separation = Path("/run/sshd")  # sshd's privilege separation folder
    if not separation.is_dir():
        try:
            separation.mkdir(mode=0o755)
        except OSError:
            pytest.skip("sshd needs /run/sshd, which this account cannot make")
    home = tmp_path / "pod"
    host_key = home / "host_ed25519"
    home.mkdir()
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(host_key)], check=True)  # noqa: S603, S607
    client_key = tmp_path / "kiosk" / "onvizit_kiosk"
    client_key.parent.mkdir()
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(client_key)], check=True)  # noqa: S603, S607
    booth_port, other_port, ssh_port, local_port = free_port(), free_port(), free_port(), free_port()
    keys = home / "authorized_keys"
    kiosk.add(keys, "kiosk-1", (client_key.with_suffix(".pub")).read_text(), booth_port)
    conf = home / "sshd_config"
    conf.write_text(
        f"Port {ssh_port}\nListenAddress 127.0.0.1\nHostKey {host_key}\nAuthorizedKeysFile {keys}\n"
        f"PidFile {home / 'sshd.pid'}\nStrictModes no\nUsePAM no\nPasswordAuthentication no\n"
        "KbdInteractiveAuthentication no\nPermitRootLogin prohibit-password\nAllowTcpForwarding yes\n"
        "LogLevel ERROR\n",
        encoding="utf-8",
    )
    daemon = subprocess.Popen([sshd, "-D", "-e", "-f", str(conf)], stderr=subprocess.PIPE)  # noqa: S603
    common = [
        "ssh", "-i", str(client_key), "-p", str(ssh_port), "-o", "BatchMode=yes",
        "-o", "StrictHostKeyChecking=accept-new", "-o", f"UserKnownHostsFile={tmp_path / 'known_hosts'}",
        "-o", "ExitOnForwardFailure=yes", "-o", "ConnectTimeout=5",
    ]  # fmt: skip
    user = os.environ.get("USER") or "root"
    try:
        if not _wait_port(ssh_port):
            daemon.terminate()
            pytest.fail(f"sshd did not start: {daemon.communicate(timeout=10)[1].decode(errors='replace')}")
        with _http(booth_port), _http(other_port):
            tunnel = subprocess.Popen(  # noqa: S603
                [
                    *common,
                    "-N",
                    "-L",
                    f"127.0.0.1:{local_port}:127.0.0.1:{booth_port}",
                    "-L",
                    f"127.0.0.1:{local_port + 1}:127.0.0.1:{other_port}",
                    f"{user}@127.0.0.1",
                ],  # fmt: skip
                stderr=subprocess.PIPE,
            )
            try:
                assert _wait_port(local_port), "the tunnel did not come up"
                assert b"kabin" in _get(local_port), "the booth is reached through the tunnel"
                assert b"kabin" not in _get(local_port + 1), "permitopen refuses every other port"
            finally:
                tunnel.terminate()
                tunnel.wait(timeout=10)
            shell = subprocess.run(  # noqa: S603
                [*common, f"{user}@127.0.0.1", "echo", "shell-open"],
                capture_output=True,
                text=True,
                timeout=20,
            )
            assert "shell-open" not in shell.stdout and shell.returncode != 0, "no command runs with the key"
    finally:
        daemon.terminate()
        daemon.wait(timeout=10)
