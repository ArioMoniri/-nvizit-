"""scripts/kiosk: the kiosk's SSH tunnel to http://localhost:8080 and its one-time setup.

The shell scripts run against a fake ``ssh`` (records its arguments, fails at once), a fake ``sleep``
(records the wait) and a fake ``ssh-keygen``, so the retry loop, the forward and the files the setup
writes are checked without a network. The PowerShell scripts are parsed (and the tunnel run against the
same fake ``ssh``) where ``pwsh`` is installed.
"""

from __future__ import annotations

import os
import plistlib
import shutil
import subprocess
from pathlib import Path

import pytest

KIOSK = Path(__file__).resolve().parents[1] / "kiosk"
SH = KIOSK / "kiosk-tunnel.sh"
PS1 = KIOSK / "kiosk-tunnel.ps1"
SETUP_SH = KIOSK / "setup-kiosk.sh"
SETUP_PS1 = KIOSK / "setup-kiosk.ps1"
PUBLIC = "ssh-ed25519 AAAAC3NzaC1lZDI1NTE5AAAAIGZha2Uta2lvc2sta2V5LWZvci10aGUtdGVzdHMtMDEy"


def _fakes(tmp_path: Path, ssh_exit: int = 255) -> dict[str, str]:
    ssh, sleep, keygen = tmp_path / "ssh", tmp_path / "sleep", tmp_path / "ssh-keygen"
    ssh.write_text(f'#!/bin/sh\nprintf "%s\\n" "$*" >> "{tmp_path}/ssh.log"\nexit {ssh_exit}\n')
    sleep.write_text(f'#!/bin/sh\nprintf "%s\\n" "$1" >> "{tmp_path}/sleep.log"\n')
    # Writes the key pair where -f says, with the comment -C gives; records its arguments.
    keygen.write_text(
        "#!/bin/sh\n"
        f'printf "%s\\n" "$*" >> "{tmp_path}/keygen.log"\n'
        'while [ $# -gt 0 ]; do case "$1" in -f) f=$2; shift;; -C) c=$2; shift;; esac; shift; done\n'
        'printf "PRIVATE\\n" > "$f"\n'
        f'printf "%s %s\\n" "{PUBLIC}" "$c" > "$f.pub"\n'
    )
    for f in (ssh, sleep, keygen):
        f.chmod(0o755)
    home = tmp_path / "home"
    home.mkdir(exist_ok=True)
    return {
        **os.environ,
        "KIOSK_SSH": str(ssh),
        "KIOSK_SLEEP": str(sleep),
        "KIOSK_KEYGEN": str(keygen),
        "KIOSK_LAUNCHCTL": str(tmp_path / "no-launchctl"),
        "HOME": str(home),
        "XDG_CONFIG_HOME": str(home / ".config"),
    }


def _run(script: Path, env: dict[str, str], *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603
        ["/bin/bash", str(script), *args], env=env, capture_output=True, text=True, timeout=30, check=False
    )


# ── the tunnel ──────────────────────────────────────────────────────────────────────────────────────────


def test_the_tunnel_forwards_localhost_8080_and_retries_with_doubling_backoff(tmp_path: Path) -> None:
    env = _fakes(tmp_path)
    done = _run(SH, env, "--host", "kiosk@pod.example", "--max-tries", "8")
    assert done.returncode == 1 and "giving up after 8 attempts" in done.stderr
    assert (tmp_path / "sleep.log").read_text().split() == ["1", "2", "4", "8", "16", "32", "60"]
    calls = (tmp_path / "ssh.log").read_text().splitlines()
    assert len(calls) == 8
    first = calls[0].split()
    assert first[0] == "-N" and first[-1] == "kiosk@pod.example"
    assert first[first.index("-L") + 1] == "127.0.0.1:8080:127.0.0.1:8080"
    assert first.count("-L") == 1, "the booth only: never the admin panel, never the TLS ports"
    assert "8443" not in calls[0] and "8444" not in calls[0]
    for option in ("ServerAliveInterval=15", "ExitOnForwardFailure=yes", "BatchMode=yes",
                   "StrictHostKeyChecking=accept-new"):  # fmt: skip
        assert option in first
    assert f"{tmp_path}/home/.ssh/onvizit_kiosk" in first
    assert f'UserKnownHostsFile="{tmp_path}/home/.ssh/onvizit_known_hosts"' in first


def test_key_ports_are_passed(tmp_path: Path) -> None:
    env = _fakes(tmp_path)
    done = _run(SH, env, "--host", "it@pod.example", "--key", "/k", "--ssh-port", "2222",
                "--port", "9080", "--local-port", "18080", "--max-tries", "1")  # fmt: skip
    assert done.returncode == 1
    call = (tmp_path / "ssh.log").read_text().split()
    assert call[call.index("-i") + 1] == "/k" and call[call.index("-p") + 1] == "2222"
    assert "127.0.0.1:18080:127.0.0.1:9080" in call


@pytest.mark.parametrize(
    "bad",
    [
        [],
        ["--host"],
        ["--host", "h", "--ssh-port", "x"],
        ["--host", "h", "--port", "8o8o"],
        ["--nope"],
        ["--host", "h", "--admin"],
    ],  # fmt: skip
)
def test_bad_arguments_exit_2_without_connecting(tmp_path: Path, bad: list[str]) -> None:
    env = _fakes(tmp_path)
    assert _run(SH, env, *bad).returncode == 2
    assert not (tmp_path / "ssh.log").exists()


def test_the_browser_opens_http_localhost_with_the_kiosk_flags() -> None:
    text = SH.read_text(encoding="utf-8")
    for needle in ('URL="http://localhost:$LOCAL_PORT"', "--kiosk", "--use-fake-ui-for-media-stream",
                   "--autoplay-policy=no-user-gesture-required", '"--user-data-dir=$PROFILE"',
                   "microsoft-edge", "Google Chrome", "Microsoft Edge"):  # fmt: skip
        assert needle in text, needle
    assert "unsafely-treat-insecure-origin-as-secure" not in text, "localhost needs no flag"
    assert "https://" not in text


def test_shellcheck_is_clean() -> None:
    if shutil.which("shellcheck") is None:
        pytest.skip("shellcheck not installed")
    subprocess.run(["shellcheck", "--severity=style", str(SH), str(SETUP_SH)], check=True)  # noqa: S603, S607


# ── the one-time setup ──────────────────────────────────────────────────────────────────────────────────


def test_setup_on_linux_makes_the_key_autostart_and_shortcut_and_prints_the_pod_line(tmp_path: Path) -> None:
    env = {**_fakes(tmp_path), "KIOSK_OS": "Linux"}
    done = _run(SETUP_SH, env, "--host", "root@203.0.113.7", "--name", "kiosk-3", "--ssh-port", "2222")
    assert done.returncode == 0, done.stderr
    home = tmp_path / "home"
    assert (home / ".ssh" / "onvizit_kiosk").is_file()
    assert (home / ".ssh").stat().st_mode & 0o777 == 0o700
    keygen = (tmp_path / "keygen.log").read_text()
    assert "-t ed25519" in keygen and "-C onvizit-kiosk:kiosk-3" in keygen
    tunnel = home / ".onvizit-kiosk" / "kiosk-tunnel.sh"
    assert tunnel.read_text() == SH.read_text() and os.access(tunnel, os.X_OK)
    autostart = (home / ".config" / "autostart" / "onvizit-kiosk.desktop").read_text()
    exec_line = next(line for line in autostart.splitlines() if line.startswith("Exec="))
    assert exec_line == (
        f'Exec="/bin/bash" "{tunnel}" "--host" "root@203.0.113.7" "--ssh-port" "2222" "--port" "8080" '
        '"--local-port" "8080" "--open"'
    )
    shortcut = home / "Desktop" / "onvizit-kiosk.desktop"
    assert shortcut.read_text() == autostart and os.access(shortcut, os.X_OK)
    line = f"onvizitctl kiosk add kiosk-3 --pubkey '{PUBLIC} onvizit-kiosk:kiosk-3'"
    assert line in done.stdout and "logged in as root" in done.stdout
    assert "http://localhost:8080" in done.stdout
    # Again: the key is kept, the rest written the same.
    again = _run(SETUP_SH, env, "--host", "root@203.0.113.7", "--name", "kiosk-3", "--ssh-port", "2222")
    assert again.returncode == 0 and (tmp_path / "keygen.log").read_text() == keygen
    assert (home / ".config" / "autostart" / "onvizit-kiosk.desktop").read_text() == autostart


def test_setup_on_macos_writes_a_launch_agent_and_a_command_file(tmp_path: Path) -> None:
    launchctl = tmp_path / "launchctl"
    launchctl.write_text(f'#!/bin/sh\nprintf "%s\\n" "$*" >> "{tmp_path}/launchctl.log"\n')
    launchctl.chmod(0o755)
    env = {**_fakes(tmp_path), "KIOSK_OS": "Darwin", "KIOSK_LAUNCHCTL": str(launchctl)}
    done = _run(SETUP_SH, env, "--host", "onvizit@pod.example", "--name", "mac-1", "--local-port", "18080")
    assert done.returncode == 0, done.stderr
    home = tmp_path / "home"
    agent = home / "Library" / "LaunchAgents" / "tr.onvizit.kiosk-tunnel.plist"
    plist = plistlib.loads(agent.read_bytes())
    assert plist["Label"] == "tr.onvizit.kiosk-tunnel" and plist["RunAtLoad"] and plist["KeepAlive"]
    assert plist["ProgramArguments"] == [
        "/bin/bash", str(home / ".onvizit-kiosk" / "kiosk-tunnel.sh"), "--host", "onvizit@pod.example",
        "--ssh-port", "22", "--port", "8080", "--local-port", "18080", "--open",
    ]  # fmt: skip
    assert f"load -w {agent}" in (tmp_path / "launchctl.log").read_text()
    command = home / "Desktop" / "Önvizit Kiosk.command"
    assert os.access(command, os.X_OK) and "--open" in command.read_text()
    assert "http://localhost:18080" in done.stdout


def test_setup_can_leave_out_the_autostart_and_the_shortcut(tmp_path: Path) -> None:
    env = {**_fakes(tmp_path), "KIOSK_OS": "Linux"}
    done = _run(SETUP_SH, env, "--host", "root@pod", "--name", "k1", "--no-autostart", "--no-shortcut")
    assert done.returncode == 0, done.stderr
    assert not (tmp_path / "home" / ".config" / "autostart").exists()
    assert not (tmp_path / "home" / "Desktop").exists()
    assert "Autostart : none" in done.stdout


@pytest.mark.parametrize(
    "bad",
    [
        [],
        ["--host", "pod.example"],
        ["--host", "root@pod", "--name", "Kiosk 3"],
        ["--host", "root@pod", "--ssh-port", "x"],
        ["--host", "root@pod", "--nope"],
        ["--host", "root@pod;rm -rf ~"],
    ],  # fmt: skip
)
def test_setup_refuses_bad_arguments_and_writes_nothing(tmp_path: Path, bad: list[str]) -> None:
    env = {**_fakes(tmp_path), "KIOSK_OS": "Linux"}
    assert _run(SETUP_SH, env, *bad).returncode == 2
    assert not (tmp_path / "keygen.log").exists() and not (tmp_path / "home" / ".onvizit-kiosk").exists()


# ── Windows ─────────────────────────────────────────────────────────────────────────────────────────────


def test_the_windows_scripts_keep_the_same_forward_options_and_files() -> None:
    tunnel = PS1.read_text(encoding="utf-8")
    for needle in ("'-N'", '"127.0.0.1:${LocalPort}:127.0.0.1:${Port}"', "'ServerAliveInterval=15'",
                   "'ExitOnForwardFailure=yes'", "'BatchMode=yes'", "'StrictHostKeyChecking=accept-new'",
                   "onvizit_known_hosts",
                   "OpenSSH\\ssh.exe", "[int]$Port = 8080", '$url = "http://localhost:$LocalPort"',
                   "[Math]::Min($wait * 2, 60)", "'--kiosk'", "'--use-fake-ui-for-media-stream'",
                   "msedge.exe", "chrome.exe"):  # fmt: skip
        assert needle in tunnel, needle
    assert "8443" not in tunnel and "8444" not in tunnel and "$Admin" not in tunnel
    setup = SETUP_PS1.read_text(encoding="utf-8")
    for needle in ("OpenSSH\\ssh-keygen.exe", "-t ed25519", '"onvizit-kiosk:$Name"',
                   "GetFolderPath('Startup')", "GetFolderPath('Desktop')", "WScript.Shell",
                   "onvizitctl kiosk add $Name --pubkey '$public'", "-WindowStyle Hidden"):  # fmt: skip
        assert needle in setup, needle


def _pwsh() -> str:
    found = shutil.which("pwsh")
    if found is None:
        pytest.skip("pwsh not installed")
    return found


@pytest.mark.parametrize("script", [PS1, SETUP_PS1], ids=["tunnel", "setup"])
def test_the_windows_scripts_parse(script: Path) -> None:
    # The path is part of the command: with -Command, pwsh passes no $args to the script block.
    path = str(script).replace("'", "''")
    parse = (
        "$e = $null; $null = [System.Management.Automation.Language.Parser]::ParseFile("
        f"'{path}', [ref]$null, [ref]$e); "
        "if ($e) { $e | ForEach-Object { $_.Message, $_.Extent.StartLineNumber }; exit 1 }"
    )
    subprocess.run([_pwsh(), "-NoProfile", "-NonInteractive", "-Command", parse], check=True)  # noqa: S603


def test_the_windows_tunnel_runs_ssh_with_the_forward(tmp_path: Path) -> None:
    pwsh = _pwsh()
    env = {**_fakes(tmp_path), "SystemRoot": str(tmp_path), "USERPROFILE": str(tmp_path / "home")}
    done = subprocess.run(  # noqa: S603
        [
            pwsh,
            "-NoProfile",
            "-NonInteractive",
            "-File",
            str(PS1),
            "-SshHost",
            "root@pod.example",
            "-Port",
            "9080",
            "-LocalPort",
            "18080",
            "-MaxTries",
            "2",
        ],  # fmt: skip
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    assert done.returncode == 1, done.stdout + done.stderr
    calls = (tmp_path / "ssh.log").read_text().splitlines()
    assert len(calls) == 2
    first = calls[0].split()
    assert (
        first[first.index("-L") + 1] == "127.0.0.1:18080:127.0.0.1:9080" and first[-1] == "root@pod.example"
    )
    assert "StrictHostKeyChecking=accept-new" in first
