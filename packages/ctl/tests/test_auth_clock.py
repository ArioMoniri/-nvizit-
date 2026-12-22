"""``onvizitctl auth clock-offset`` (a server whose clock is behind, no NTP yet): the bounded offset in the
bootstrap file, the api's environment, root only, the browser measurement that is never applied without a
typed yes, health's warning, and ``admin reset`` restarting an account's enrolment."""

from __future__ import annotations

import json
import os
import sys
import threading
import time
import tomllib
from pathlib import Path

import pytest

from onvizit_ctl import cli, config, health, supervisor
from onvizit_ctl.config import ConfigError


def run(capsys: pytest.CaptureFixture[str], *argv: str | Path) -> tuple[int, str, str]:
    code = cli.main([str(a) for a in argv])
    out = capsys.readouterr()
    return code, out.out, out.err


@pytest.fixture
def as_root(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ONVIZIT_INVOKED_AS_ROOT", "1")


@pytest.fixture
def restarts(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    asked: list[list[str]] = []
    monkeypatch.setattr(supervisor, "request_restart", lambda _run, names: asked.append(list(names)) or True)
    return asked


def test_the_offset_is_bounded_and_reaches_the_api(tree) -> None:
    cfg = config.load(tree())
    assert cfg.totp_clock_offset_s == 0
    assert config.render_env(cfg, "api", config.read_secrets(cfg))["ONVIZIT_ADMIN_TOTP_CLOCK_OFFSET_S"] == "0"
    for good in (630, -3600, 3600):
        path = tree()
        text = path.read_text().replace("totp_clock_offset_s = 0", f"totp_clock_offset_s = {good}")
        path.write_text(text)
        cfg = config.load(path)
        env = config.render_env(cfg, "api", config.read_secrets(cfg))
        assert cfg.totp_clock_offset_s == good and env["ONVIZIT_ADMIN_TOTP_CLOCK_OFFSET_S"] == str(good)
        assert env["ONVIZIT_ADMIN_CLOCK_PROBE_FILE"].endswith("var/run/clock-probe.json")
    for bad in ("3601", "-3601", "true", '"630"', "1.5"):
        path.write_text(text.replace(f"totp_clock_offset_s = {good}", f"totp_clock_offset_s = {bad}"))
        with pytest.raises(ConfigError, match="totp_clock_offset_s"):
            config.load(path)


def test_root_sets_it_the_file_keeps_its_comments_and_the_api_restarts(
    tree, capsys, as_root, restarts
) -> None:
    path = tree()
    code, out, _ = run(capsys, "--config", path, "auth", "clock-offset", "630")
    assert code == 0, out
    assert "auth.totp_clock_offset_s = 630" in out and "fix the clock (NTP)" in out
    assert restarts == [["api"]]
    assert tomllib.loads(path.read_text())["auth"]["totp_clock_offset_s"] == 630
    assert "# Seconds added to this machine's clock" in path.read_text()
    report = health.collect(config.load(path), database=False, timeout=0.2)
    check = next(c for c in report["checks"] if c["name"] == "clock_offset")
    assert (check["status"], check["code"], check["detail"]["offset_s"]) == ("warn", "offset_in_use", 630)
    assert check["detail"]["note"] == "clock offset in use; fix NTP" and check["required"] is False
    assert "clock offset in use; fix NTP" in health.format_text(report)
    assert run(capsys, "--config", path, "auth", "clock-offset", "0")[0] == 0
    check = next(c for c in health.collect(config.load(path), database=False, timeout=0.2)["checks"]
                 if c["name"] == "clock_offset")  # fmt: skip
    assert check["status"] == "ok"
    code, _, err = run(capsys, "--config", path, "auth", "clock-offset", "4000")
    assert code == 2 and "-3600 and 3600" in err
    assert tomllib.loads(path.read_text())["auth"]["totp_clock_offset_s"] == 0


def test_a_bootstrap_file_from_before_gets_the_section(tree, capsys, as_root, restarts) -> None:
    path = tree()
    text = path.read_text()
    start = text.index("[auth]")
    path.write_text(text[:start] + text[text.index("[access]") :])
    assert "[auth]" not in path.read_text()
    assert run(capsys, "--config", path, "auth", "clock-offset", "-120")[0] == 0
    assert config.load(path).totp_clock_offset_s == -120


def test_only_root(tree, capsys, monkeypatch: pytest.MonkeyPatch) -> None:
    if os.geteuid() == 0:
        pytest.skip("running as root")
    path = tree()
    monkeypatch.delenv("ONVIZIT_INVOKED_AS_ROOT", raising=False)
    monkeypatch.setattr(cli, "_as_root", lambda _cfg: False)
    code, _, err = run(capsys, "--config", path, "auth", "clock-offset", "630")
    assert code == 2 and "for root" in err
    assert config.load(path).totp_clock_offset_s == 0


def _browser(probe: Path, ahead_ms: int) -> threading.Thread:
    """What the api does when the sign-in page posts the browser's time (clock_probe_store.record)."""

    def answer() -> None:
        for _ in range(100):
            if probe.exists():
                doc = json.loads(probe.read_text())
                now = int(time.time() * 1000)
                doc.update({"browser_time_ms": now + ahead_ms, "server_time_ms": now})
                probe.write_text(json.dumps(doc))
                return
            time.sleep(0.05)

    thread = threading.Thread(target=answer)
    thread.start()
    return thread


class _Tty:
    def __init__(self, answer: str) -> None:
        self.answer = answer

    def isatty(self) -> bool:
        return True

    def readline(self) -> str:
        return self.answer + "\n"


def test_from_the_browser_it_is_measured_and_applied_only_after_a_typed_yes(
    tree, capsys, as_root, restarts, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tree()
    probe = path.parent.parent / "var" / "run" / "clock-probe.json"
    # No terminal: the measurement is shown with the command to apply it; nothing changes.
    thread = _browser(probe, 630_400)
    code, out, _ = run(capsys, "--config", path, "auth", "clock-offset", "--from-browser", "--wait", "10")
    thread.join()
    assert code == 0, out
    assert "/giris/?saat=" in out and "clock is 630 s behind the browser's" in out
    assert "nothing applied. To apply it: onvizitctl auth clock-offset 630" in out
    assert config.load(path).totp_clock_offset_s == 0 and restarts == [] and not probe.exists()
    # At a terminal, anything but "yes" changes nothing.
    monkeypatch.setattr(sys, "stdin", _Tty("y"))
    thread = _browser(probe, 630_000)
    code, out, _ = run(capsys, "--config", path, "auth", "clock-offset", "--from-browser", "--wait", "10")
    thread.join()
    assert code == 0 and config.load(path).totp_clock_offset_s == 0
    monkeypatch.setattr(sys, "stdin", _Tty("yes"))
    thread = _browser(probe, 630_000)
    code, out, _ = run(capsys, "--config", path, "auth", "clock-offset", "--from-browser", "--wait", "10")
    thread.join()
    assert code == 0 and config.load(path).totp_clock_offset_s == 630 and restarts == [["api"]]
    # Nobody opens the link: nothing changes.
    code, _, err = run(capsys, "--config", path, "auth", "clock-offset", "--from-browser", "--wait", "1")
    assert code == 1 and "no browser answered" in err and not probe.exists()
    # Beyond the bound: refused, the clock must be set instead.
    thread = _browser(probe, 4_000_000)
    code, _, err = run(capsys, "--config", path, "auth", "clock-offset", "--from-browser", "--wait", "10")
    thread.join()
    assert code == 1 and "set the clock instead" in err


def test_admin_reset_restarts_enrolment_through_the_api_tool(tree, capsys, monkeypatch) -> None:
    path = tree()
    calls: list[list[str]] = []
    monkeypatch.setattr(cli.subprocess, "call", lambda argv, env: calls.append(argv) or 0)
    assert run(capsys, "--config", path, "admin", "reset", "--username", "yonetici-1")[0] == 0
    assert (
        run(capsys, "--config", path, "admin", "reset", "--username", "yonetici-1", "--valid-hours", "4")[0]
        == 0
    )
    assert calls[0][-3:] == ["reset-admin", "--username", "yonetici-1"]
    assert calls[1][-5:] == ["reset-admin", "--username", "yonetici-1", "--valid-hours", "4"]
