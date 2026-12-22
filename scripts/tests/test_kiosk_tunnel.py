"""scripts/kiosk: the SSH tunnel fallback for a kiosk that cannot reach the booth port.

The shell script runs against a fake ``ssh`` (records its arguments, fails at once) and a fake
``sleep`` (records the wait), so the retry loop and its backoff are checked without a network.
"""

from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import pytest

KIOSK = Path(__file__).resolve().parents[1] / "kiosk"
SH = KIOSK / "kiosk-tunnel.sh"
PS1 = KIOSK / "kiosk-tunnel.ps1"


def _fakes(tmp_path: Path, ssh_exit: int = 255) -> dict[str, str]:
    ssh, sleep = tmp_path / "ssh", tmp_path / "sleep"
    ssh.write_text(f'#!/bin/sh\nprintf "%s\\n" "$*" >> "{tmp_path}/ssh.log"\nexit {ssh_exit}\n')
    sleep.write_text(f'#!/bin/sh\nprintf "%s\\n" "$1" >> "{tmp_path}/sleep.log"\n')
    for f in (ssh, sleep):
        f.chmod(0o755)
    return {**os.environ, "KIOSK_SSH": str(ssh), "KIOSK_SLEEP": str(sleep), "HOME": str(tmp_path)}


def _run(env: dict[str, str], *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603
        ["/bin/bash", str(SH), *args], env=env, capture_output=True, text=True, timeout=30, check=False
    )


def test_the_tunnel_retries_with_doubling_backoff_and_gives_up_when_told(tmp_path: Path) -> None:
    env = _fakes(tmp_path)
    done = _run(env, "--host", "kiosk@pod.example", "--max-tries", "8")
    assert done.returncode == 1 and "giving up after 8 attempts" in done.stderr
    assert (tmp_path / "sleep.log").read_text().split() == ["1", "2", "4", "8", "16", "32", "60"]
    calls = (tmp_path / "ssh.log").read_text().splitlines()
    assert len(calls) == 8
    first = calls[0].split()
    assert first[0] == "-N" and first[-1] == "kiosk@pod.example"
    assert "127.0.0.1:8443:127.0.0.1:8443" in first
    assert "127.0.0.1:8444:127.0.0.1:8444" not in first, "the admin panel only with --admin"
    for option in ("ServerAliveInterval=15", "ExitOnForwardFailure=yes", "BatchMode=yes"):
        assert option in first
    assert f"{tmp_path}/.ssh/onvizit_kiosk" in first


def test_admin_forward_key_and_port_are_passed(tmp_path: Path) -> None:
    env = _fakes(tmp_path)
    done = _run(env, "--host", "it@pod.example", "--admin", "--key", "/k", "--ssh-port", "2222",
                "--max-tries", "1")  # fmt: skip
    assert done.returncode == 1
    call = (tmp_path / "ssh.log").read_text().split()
    assert "127.0.0.1:8444:127.0.0.1:8444" in call and call[call.index("-i") + 1] == "/k"
    assert call[call.index("-p") + 1] == "2222"


@pytest.mark.parametrize("bad", [[], ["--host"], ["--host", "h", "--ssh-port", "x"], ["--nope"]])
def test_bad_arguments_exit_2_without_connecting(tmp_path: Path, bad: list[str]) -> None:
    env = _fakes(tmp_path)
    assert _run(env, *bad).returncode == 2
    assert not (tmp_path / "ssh.log").exists()


def test_shellcheck_is_clean() -> None:
    if shutil.which("shellcheck") is None:
        pytest.skip("shellcheck not installed")
    subprocess.run(["shellcheck", "--severity=style", str(SH)], check=True)  # noqa: S603, S607


def test_the_windows_script_keeps_the_same_forward_and_options() -> None:
    text = PS1.read_text(encoding="utf-8")
    for needle in ("'-N'", "'127.0.0.1:8443:127.0.0.1:8443'", "'ServerAliveInterval=15'",
                   "'ExitOnForwardFailure=yes'", "'BatchMode=yes'", "OpenSSH\\ssh.exe",
                   "if ($Admin) { $sshArgs += @('-L', '127.0.0.1:8444:127.0.0.1:8444') }",
                   "[Math]::Min($wait * 2, 60)", "--kiosk"):  # fmt: skip
        assert needle in text, needle
    if shutil.which("pwsh"):
        # The path is part of the command: with -Command, pwsh passes no $args to the script block.
        path = str(PS1).replace("'", "''")
        parse = (
            "$e = $null; $null = [System.Management.Automation.Language.Parser]::ParseFile("
            f"'{path}', [ref]$null, [ref]$e); "
            "if ($e) { $e | ForEach-Object { $_.Message, $_.Extent.StartLineNumber }; exit 1 }"
        )
        subprocess.run(["pwsh", "-NoProfile", "-NonInteractive", "-Command", parse], check=True)  # noqa: S603, S607
