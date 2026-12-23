"""``onvizitctl auth clock-offset`` (a server whose clock is behind, no NTP yet): the bounded offset in the
bootstrap file, the api's environment, root only, the browser measurement that is never applied without a
typed yes, health's warning, and ``admin reset`` restarting an account's enrolment."""

from __future__ import annotations

import json
import os
import socket
import struct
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
    assert "nothing applied. To apply it: onvizitctl auth clock-offset 630 (or add --yes)" in out
    assert config.load(path).totp_clock_offset_s == 0 and restarts == [] and not probe.exists()
    # At a terminal, anything but "y" or "yes" changes nothing.
    monkeypatch.setattr(sys, "stdin", _Tty("n"))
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


class _Pipe:
    """Standard input from a pipe (``echo y | onvizitctl ...``)."""

    def __init__(self, text: str) -> None:
        self.text = text

    def isatty(self) -> bool:
        return False

    def readline(self) -> str:
        text, self.text = self.text, ""
        return text


@pytest.mark.parametrize(
    ("stdin", "extra", "applied"),
    [
        (_Pipe("y\n"), [], True),
        (_Pipe("YES\n"), [], True),
        (_Pipe("no\n"), [], False),
        (_Pipe(""), [], False),
        (_Pipe(""), ["--yes"], True),
        (_Tty("y"), [], True),
    ],
    ids=["piped-y", "piped-yes", "piped-no", "nothing-piped", "yes-flag", "typed-y"],
)
def test_from_ntp_applies_after_y_typed_or_piped_or_with_yes(
    tree, capsys, as_root, restarts, monkeypatch: pytest.MonkeyPatch, stdin, extra, applied
) -> None:
    from onvizit_ctl import sntp

    path = tree()
    monkeypatch.setattr(sntp, "offset", lambda server, timeout: 634.2)
    monkeypatch.setattr(sys, "stdin", stdin)
    code, out, _ = run(capsys, "--config", path, "auth", "clock-offset", "--from-ntp", "ntp.pod.test", *extra)
    assert code == 0, out
    assert "measured: +634.200 s from the time server ntp.pod.test" in out
    assert config.load(path).totp_clock_offset_s == (634 if applied else 0)
    assert restarts == ([["api"]] if applied else [])
    if not applied:
        assert "onvizitctl auth clock-offset 634" in out and "--yes" in out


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


def test_acceptance_patient_reads_the_tc_from_a_file_and_hands_it_on_stdin(
    tree, capsys, monkeypatch, tmp_path
):
    path = tree()
    seen: list[tuple[list[str], str | None]] = []

    def fake_run(argv, env, input=None, text=None, check=None):  # noqa: A002
        seen.append((argv, input))
        return type("Done", (), {"returncode": 0})()

    monkeypatch.setattr(cli.subprocess, "run", fake_run)
    monkeypatch.setattr(cli.subprocess, "call", lambda argv, env: seen.append((argv, None)) or 0)
    number = tmp_path / "tc.txt"
    number.write_text("10000000146\n")
    argv = ["--config", path, "acceptance-patient", "add", "--label", "kabul-1", "--tc-file", number,
            "--department", "kardiyoloji", "--time", "10:30"]  # fmt: skip
    assert run(capsys, *argv)[0] == 0
    ((add, stdin),) = seen
    assert add[-8:] == [
        "acceptance",
        "add",
        "--label",
        "kabul-1",
        "--department",
        "kardiyoloji",
        "--time",
        "10:30",
    ]
    assert "10000000146" not in add and stdin == "10000000146\n"
    monkeypatch.setattr(sys, "stdin", type("In", (), {"read": staticmethod(lambda: "10000000146\n")})())
    assert run(capsys, *argv[:-5], "-", *argv[-4:])[0] == 0
    assert seen[-1][1] == "10000000146\n"
    assert run(capsys, "--config", path, "acceptance-patient", "list")[0] == 0
    assert seen[-1][0][-2:] == ["acceptance", "list"]
    assert run(capsys, "--config", path, "acceptance-patient", "remove", "--label", "kabul-1")[0] == 0
    assert seen[-1][0][-4:] == ["acceptance", "remove", "--label", "kabul-1"]
    number.write_text("1\n2\n")
    code, _, err = run(capsys, *argv)
    assert code == 2 and "one line" in err
    code, _, err = run(capsys, "--config", path, "acceptance-patient", "add", "--label", "x")
    assert code == 2 and "--tc-file and --department" in err


def test_test_data_purge_runs_the_api_tool_with_its_filters(tree, capsys, monkeypatch) -> None:
    path = tree()
    calls: list[list[str]] = []
    monkeypatch.setattr(cli.subprocess, "call", lambda argv, env: calls.append(argv) or 0)
    base = ["--config", path, "test-data", "purge"]
    assert run(capsys, *base)[0] == 0
    assert run(capsys, *base, "--before", "2026-12-23", "--label", "kabul", "--dry-run")[0] == 0
    assert calls[0][-2:] == ["test-data", "purge"]
    assert calls[1][-7:] == ["test-data", "purge", "--before", "2026-12-23", "--label", "kabul", "--dry-run"]
    monkeypatch.setattr(cli.subprocess, "call", lambda argv, env: 2)  # the api refused: the code is passed on
    assert run(capsys, *base)[0] == 2
    with pytest.raises(SystemExit):
        run(capsys, "--config", path, "test-data", "drop")


def test_department_route_runs_the_api_tool(tree, capsys, monkeypatch) -> None:
    path = tree()
    calls: list[list[str]] = []
    monkeypatch.setattr(cli.subprocess, "call", lambda argv, env: calls.append(argv) or 0)
    base = ["--config", path, "department-route"]
    assert run(capsys, *base, "set", "--match", "KARDİYOLOJİ POLİKLİNİĞİ", "--pack", "kardiyoloji")[0] == 0
    assert run(capsys, *base, "list")[0] == 0
    assert run(capsys, *base, "remove", "--match", "0012")[0] == 0
    assert run(capsys, *base, "discovered")[0] == 0
    assert calls[3][-2:] == ["department-route", "discovered"]
    assert calls[0][-6:] == [
        "department-route",
        "set",
        "--match",
        "KARDİYOLOJİ POLİKLİNİĞİ",
        "--pack",
        "kardiyoloji",
    ]
    assert calls[1][-2:] == ["department-route", "list"]
    assert calls[2][-4:] == ["department-route", "remove", "--match", "0012"]
    code, _, err = run(capsys, *base, "set", "--match", "x")
    assert code == 2 and "--match and --pack" in err


def test_department_route_import_passes_the_list_on_standard_input(
    tree, tmp_path, capsys, monkeypatch
) -> None:
    path = tree()
    seen: list[tuple[list[str], bytes | None]] = []

    def fake_run(argv, env, input=None, check=None):  # noqa: A002
        seen.append((argv, input))
        return type("Done", (), {"returncode": 0})()

    monkeypatch.setattr(cli.subprocess, "run", fake_run)
    listing = tmp_path / "bolumler.csv"
    listing.write_bytes("SERVISKODU,ID,SERVISADI,AKTIF\n01,7,Örnek Bölüm,1\n".encode())
    base = ["--config", path, "department-route", "import"]
    assert run(capsys, *base, listing, "--dry-run", "--pack-column", "pack")[0] == 0
    ((argv, data),) = seen
    assert argv[-5:] == ["department-route", "import", "--dry-run", "--pack-column", "pack"]
    assert data == listing.read_bytes() and str(listing) not in argv  # the file's bytes, not its path
    assert run(capsys, *base, listing, "--columns", "code=Kod,name=Ad")[0] == 0
    assert seen[-1][0][-4:] == ["department-route", "import", "--columns", "code=Kod,name=Ad"]
    code, _, err = run(capsys, *base)
    assert code == 2 and "needs the CSV file" in err
    code, _, err = run(capsys, *base, tmp_path / "yok.csv")
    assert code == 2 and "cannot be read" in err


class _FakeDriver:
    class UndefinedTableError(Exception):
        pass

    class PostgresError(Exception):
        pass

    class InterfaceError(Exception):
        pass

    def __init__(self, rows=None, missing=False) -> None:
        self.rows, self.missing = rows or [], missing

    async def connect(self, **_kw):
        driver = self

        class Connection:
            async def fetch(self, _sql, timeout=None):
                if driver.missing:
                    raise _FakeDriver.UndefinedTableError
                return driver.rows

            async def close(self):
                return None

        return Connection()


def test_health_lists_the_unmapped_departments_of_the_last_7_days(tree, monkeypatch) -> None:
    cfg = config.load(tree())
    monkeypatch.setattr(health, "_load_driver", lambda: _FakeDriver([]))
    check = health.check_department_routes(cfg, "", 1.0)
    assert (check["status"], check["code"], check["required"]) == ("ok", "all_mapped", False)
    rows = [{"match_key": "777", "code": "777", "count": 4}, {"match_key": "goz", "code": "", "count": 1}]
    monkeypatch.setattr(health, "_load_driver", lambda: _FakeDriver(rows))
    check = health.check_department_routes(cfg, "", 1.0)
    assert (check["status"], check["code"]) == ("warn", "unmapped_codes")
    assert check["detail"] == {"days": 7, "codes": 2, "unmapped": "777 (4), goz (1)"}
    monkeypatch.setattr(health, "_load_driver", lambda: _FakeDriver(missing=True))
    assert health.check_department_routes(cfg, "", 1.0)["code"] == "not_migrated"
    monkeypatch.setattr(health, "_load_driver", lambda: None)
    assert health.check_department_routes(cfg, "", 1.0)["code"] == "driver_missing"


def test_health_fails_when_the_running_api_uses_another_offset(tree, monkeypatch) -> None:
    path = tree()
    path.write_text(path.read_text().replace("totp_clock_offset_s = 0", "totp_clock_offset_s = 633"))
    cfg = config.load(path)
    monkeypatch.setattr(health, "running_clock_offset", lambda _cfg, _t: 0)
    check = health.check_clock_offset(cfg)
    assert (check["status"], check["code"], check["required"]) == ("fail", "offset_not_applied", True)
    assert check["detail"]["offset_s"] == 633 and check["detail"]["running_offset_s"] == 0
    monkeypatch.setattr(health, "running_clock_offset", lambda _cfg, _t: 633)
    check = health.check_clock_offset(cfg)
    assert (check["status"], check["detail"]["running_offset_s"]) == ("warn", 633)
    monkeypatch.setattr(health, "running_clock_offset", lambda _cfg, _t: None)  # the api does not answer
    assert health.check_clock_offset(cfg)["status"] == "warn"


def test_log_level_writes_the_bootstrap_file_and_restarts_the_api(tree, capsys, restarts) -> None:
    path = tree()
    assert config.load(path).log_levels == "onvizit=INFO"
    code, out, _ = run(capsys, "--config", path, "log-level", "onvizit.local_auth", "debug")
    assert code == 0 and "logging.levels = onvizit=INFO,onvizit.local_auth=DEBUG" in out
    assert restarts == [["api"]]
    cfg = config.load(path)
    assert config.render_env(cfg, "api", config.read_secrets(cfg))["ONVIZIT_LOG_LEVELS"] == (
        "onvizit=INFO,onvizit.local_auth=DEBUG"
    )
    code, out, _ = run(capsys, "--config", path, "log-level")
    assert "onvizit.local_auth" in out and "DEBUG" in out
    code, _, err = run(capsys, "--config", path, "log-level", "uvicorn", "INFO")
    assert code == 2 and "onvizit[.name]" in err


# --- the offset from a time server (auth.ntp_host, --from-ntp) ---------------------------------------

_EPOCH = 2_208_988_800
_PACKET = struct.Struct("!B B b b 11I")


class _TimeServer:
    """A stand-in SNTP server on loopback whose clock is ``ahead_s`` ahead of this machine's."""

    def __init__(self, ahead_s: float, stratum: int = 2) -> None:
        self.ahead_s, self.stratum = ahead_s, stratum
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.settimeout(0.2)
        self.address = f"127.0.0.1:{self.sock.getsockname()[1]}"
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._serve, daemon=True)

    def _serve(self) -> None:
        while not self.stop.is_set():
            try:
                data, peer = self.sock.recvfrom(512)
            except TimeoutError:
                continue
            origin = _PACKET.unpack_from(data)[13:15]
            now = time.time() + self.ahead_s
            stamp = (int(now) + _EPOCH, int((now % 1) * 2**32))
            self.sock.sendto(
                _PACKET.pack(0b00_100_100, self.stratum, 6, -20, 0, 0, 0, 0, 0, *origin, *stamp, *stamp), peer
            )

    def __enter__(self) -> _TimeServer:
        self.thread.start()
        return self

    def __exit__(self, *exc: object) -> None:
        self.stop.set()
        self.thread.join()
        self.sock.close()


def test_the_time_server_is_bounded_and_reaches_the_api_only_when_set(tree) -> None:
    cfg = config.load(tree())
    assert cfg.ntp_host == ""
    assert "ONVIZIT_ADMIN_NTP_HOST" not in config.render_env(cfg, "api", config.read_secrets(cfg))
    for good in ("ntp.hastane.test", "10.20.0.1", "10.20.0.1:1123", "[fd00::1]:123"):
        path = tree()
        path.write_text(path.read_text().replace('ntp_host = ""', f'ntp_host = "{good}"'))
        cfg = config.load(path)
        assert config.render_env(cfg, "api", config.read_secrets(cfg))["ONVIZIT_ADMIN_NTP_HOST"] == good
    for bad in ('"two words"', '"host:99999"', "123"):
        path.write_text(path.read_text().replace(f'ntp_host = "{good}"', f"ntp_host = {bad}"))
        with pytest.raises(ConfigError, match="auth.ntp_host"):
            config.load(path)
        path.write_text(path.read_text().replace(f"ntp_host = {bad}", f'ntp_host = "{good}"'))


def test_network_allowed_hosts_reaches_the_api_and_the_speech_service_only_when_set(tree) -> None:
    cfg = config.load(tree())
    assert cfg.allowed_hosts == ()
    for process in ("api", "inference"):
        assert "ONVIZIT_NETWORK_ALLOWED_HOSTS" not in config.render_env(
            cfg, process, config.read_secrets(cfg)
        )
    path = tree()
    text = path.read_text()
    assert "\nallowed_hosts = []\n" in text
    listed = 'allowed_hosts = ["STT.pod.test", "appointments.pod.test."]'
    path.write_text(text.replace("allowed_hosts = []", listed, 1))
    cfg = config.load(path)
    assert cfg.allowed_hosts == ("stt.pod.test", "appointments.pod.test")
    for process in ("api", "inference"):
        env = config.render_env(cfg, process, config.read_secrets(cfg))
        assert env["ONVIZIT_NETWORK_ALLOWED_HOSTS"] == "stt.pod.test,appointments.pod.test"
    for bad in (
        '"stt.pod.test"',
        '["https://stt.pod.test"]',
        '["*.pod.test"]',
        '["stt.pod.test:443"]',
        "[1]",
    ):
        path.write_text(text.replace("allowed_hosts = []", f"allowed_hosts = {bad}", 1))
        with pytest.raises(ConfigError, match="network.allowed_hosts"):
            config.load(path)


def test_from_a_time_server_it_is_measured_and_applied_only_after_a_typed_yes(
    tree, capsys, as_root, restarts, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tree()
    with _TimeServer(630.2) as server:
        # No terminal: the measurement and the command to apply it; nothing changes.
        code, out, _ = run(capsys, "--config", path, "auth", "clock-offset", "--from-ntp", server.address)
        assert code == 0, out
        assert f"from the time server {server.address}" in out and "630 s behind the time server's" in out
        assert "nothing applied. To apply it: onvizitctl auth clock-offset 630 (or add --yes)" in out
        assert config.load(path).totp_clock_offset_s == 0 and restarts == []
        monkeypatch.setattr(sys, "stdin", _Tty("no"))
        assert run(capsys, "--config", path, "auth", "clock-offset", "--from-ntp", server.address)[0] == 0
        assert config.load(path).totp_clock_offset_s == 0
        # The host from the bootstrap file when none is given.
        path.write_text(path.read_text().replace('ntp_host = ""', f'ntp_host = "{server.address}"'))
        monkeypatch.setattr(sys, "stdin", _Tty("yes"))
        code, out, _ = run(capsys, "--config", path, "auth", "clock-offset", "--from-ntp")
    assert code == 0 and config.load(path).totp_clock_offset_s == 630 and restarts == [["api"]]
    with _TimeServer(-4000.0) as far:  # beyond the bound: the clock must be set instead
        code, _, err = run(capsys, "--config", path, "auth", "clock-offset", "--from-ntp", far.address)
    assert code == 1 and "set the clock instead" in err
    with _TimeServer(5.0, stratum=0) as lost:
        code, _, err = run(capsys, "--config", path, "auth", "clock-offset", "--from-ntp", lost.address)
    assert code == 1 and "no usable time (unsynchronised)" in err
    quiet = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    quiet.bind(("127.0.0.1", 0))
    try:
        argv = [
            "auth",
            "clock-offset",
            "--from-ntp",
            f"127.0.0.1:{quiet.getsockname()[1]}",
            "--ntp-timeout",
            "0.3",
        ]
        code, _, err = run(capsys, "--config", path, *argv)
    finally:
        quiet.close()
    assert code == 1 and "(timeout)" in err and config.load(path).totp_clock_offset_s == 630
    code, _, err = run(capsys, "--config", path, "auth", "clock-offset", "--from-ntp", "two words")
    assert code == 2 and "--from-ntp" in err
    path.write_text(path.read_text().replace(f'ntp_host = "{server.address}"', 'ntp_host = ""'))
    code, _, err = run(capsys, "--config", path, "auth", "clock-offset", "--from-ntp")
    assert code == 2 and "needs a HOST" in err
    code, _, err = run(capsys, "--config", path, "auth", "clock-offset", "10", "--from-ntp", "x")
    assert code == 2 and "--from-ntp HOST" in err


def test_health_shows_the_source_of_the_offset(tree, monkeypatch) -> None:
    path = tree()
    path.write_text(path.read_text().replace('ntp_host = ""', 'ntp_host = "ntp.hastane.test"'))
    cfg = config.load(path)
    monkeypatch.setattr(health, "running_clock_offset", lambda _cfg, _t: 641)
    monkeypatch.setattr(health, "running_clock_source", lambda _cfg, _t: {"source": "ntp", "ntp": "ok"})
    check = health.check_clock_offset(cfg)  # the file says 0: the time server's value is not a fault
    assert (check["status"], check["code"], check["required"]) == ("warn", "offset_in_use", False)
    assert check["detail"]["source"] == "ntp" and check["detail"]["offset_s"] == 641
    monkeypatch.setattr(health, "running_clock_offset", lambda _cfg, _t: 0)
    assert health.check_clock_offset(cfg)["status"] == "ok"
    monkeypatch.setattr(health, "running_clock_source", lambda _cfg, _t: {"source": "ntp", "ntp": "failed"})
    check = health.check_clock_offset(cfg)
    assert (check["status"], check["code"]) == ("warn", "ntp_failed")
    assert "ntp.hastane.test gave no usable time; the last offset is kept" in check["detail"]["note"]
    monkeypatch.setattr(health, "running_clock_offset", lambda _cfg, _t: 30)
    monkeypatch.setattr(
        health, "running_clock_source", lambda _cfg, _t: {"source": "bootstrap", "ntp": "off"}
    )
    check = health.check_clock_offset(cfg)  # root's value that never reached the api is still a fault
    assert (check["status"], check["code"], check["detail"]["source"]) == (
        "fail",
        "offset_not_applied",
        "bootstrap",
    )


def test_the_running_api_says_where_its_offset_comes_from(tree, monkeypatch) -> None:
    cfg = config.load(tree())
    doc = {"totp_clock_offset_s": 12, "clock_offset_source": "ntp", "ntp_status": "ok"}
    monkeypatch.setattr(health, "_auth_info", lambda _cfg, _t: doc)
    assert health.running_clock_offset(cfg, 1.0) == 12
    assert health.running_clock_source(cfg, 1.0) == {"source": "ntp", "ntp": "ok"}
    monkeypatch.setattr(health, "_auth_info", lambda _cfg, _t: None)
    assert health.running_clock_offset(cfg, 1.0) is None and health.running_clock_source(cfg, 1.0) == {}


# --- this machine's clock against the hospital's (the on-site pod was 634 s behind) --------------------


def _with_endpoint(path: Path, name: str, url: str) -> None:
    text = path.read_text().replace(
        f'[defaults.{name}]\nadapter = "fake"   # fake | http\nurl = ""',
        f'[defaults.{name}]\nadapter = "http"\nurl = "{url}"',
    )
    path.write_text(text)


def test_the_time_source_may_be_an_https_address(tree) -> None:
    path = tree()
    text = path.read_text()
    path.write_text(text.replace('ntp_host = ""', 'ntp_host = "https://randevu.hastane.test:8443"'))
    assert config.load(path).ntp_host == "https://randevu.hastane.test:8443"
    path.write_text(text.replace('ntp_host = ""', 'ntp_host = "https://u:p@randevu.hastane.test"'))
    with pytest.raises(ConfigError, match="https?"):
        config.load(path)


def test_the_reference_is_the_time_source_else_an_outside_service_never_one_on_this_machine(tree) -> None:
    path = tree()
    cfg = config.load(path)
    assert health.clock_reference(cfg, health.live_endpoints(cfg, None)) is None
    _with_endpoint(path, "stt", "http://127.0.0.1:9/v1/audio/transcriptions")  # a stand-in shares this clock
    cfg = config.load(path)
    assert health.clock_reference(cfg, health.live_endpoints(cfg, None)) is None
    _with_endpoint(path, "appointments", "https://randevu.hastane.test/v1/x")
    cfg = config.load(path)
    assert health.clock_reference(cfg, health.live_endpoints(cfg, None)) == (
        "endpoint.appointments", "https://randevu.hastane.test/v1/x",
    )  # fmt: skip
    path.write_text(path.read_text().replace('ntp_host = ""', 'ntp_host = "ntp.hastane.test"'))
    cfg = config.load(path)
    assert health.clock_reference(cfg, health.live_endpoints(cfg, None)) == (
        "auth.ntp_host",
        "ntp.hastane.test",
    )


@pytest.mark.parametrize(
    ("measured", "offset", "status", "code"),
    [
        (2.4, 0, "ok", "in_sync"),
        (634.4, 0, "warn", "skew"),
        (634.4, 630, "warn", "skew_covered"),
        (-75.0, 0, "warn", "skew"),
    ],
)
def test_health_measures_this_clock_and_says_whether_the_offset_covers_it(
    tree, monkeypatch: pytest.MonkeyPatch, measured, offset, status, code
) -> None:
    path = tree()
    path.write_text(path.read_text().replace("totp_clock_offset_s = 0", f"totp_clock_offset_s = {offset}"))
    _with_endpoint(path, "appointments", "https://randevu.hastane.test/v1/x")
    cfg = config.load(path)
    monkeypatch.setattr(health, "running_clock_offset", lambda _cfg, _t: None)  # the api does not answer
    asked: list[str] = []
    check = health.check_host_clock(
        cfg,
        health.live_endpoints(cfg, None),
        measure=lambda source, timeout: asked.append(source) or measured,
    )
    assert asked == ["https://randevu.hastane.test/v1/x"]
    assert (check["status"], check["code"], check["required"]) == (status, code, False)
    assert check["detail"]["reference"] == "endpoint.appointments"
    assert "hastane" not in json.dumps(check)  # the label, never the address
    loud = health.attention({"checks": [check]})
    if code == "skew":
        assert f"onvizitctl auth clock-offset {round(measured)}" in check["detail"]["note"]
        assert loud and loud[0].startswith("ATTENTION: this machine's clock is")
    if code == "skew_covered":
        assert "covers one-time codes and the appointment day" in check["detail"]["note"] and loud
    if code == "in_sync":
        assert loud == []


def test_health_says_when_the_reference_does_not_answer(tree) -> None:
    from onvizit_ctl import sntp

    path = tree()
    path.write_text(path.read_text().replace('ntp_host = ""', 'ntp_host = "ntp.hastane.test"'))
    cfg = config.load(path)

    def silent(_source: str, timeout: float) -> float:
        raise sntp.SntpError("timeout")

    check = health.check_host_clock(cfg, {}, measure=silent)
    assert (check["status"], check["code"], check["detail"]) == (
        "warn", "reference_unanswered", {"reference": "auth.ntp_host", "reason": "timeout"},
    )  # fmt: skip


def test_the_clock_is_read_from_a_date_header(monkeypatch: pytest.MonkeyPatch) -> None:
    import email.utils
    import http.server

    from onvizit_ctl import sntp

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_HEAD(self) -> None:  # noqa: N802 - the http.server name
            self.send_response_only(405)
            self.send_header("Date", email.utils.formatdate(time.time() + 634, usegmt=True))
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, *_args: object) -> None:
            return

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{server.server_address[1]}/v1/x"
        assert sntp.offset(url, timeout=1.0) == pytest.approx(634, abs=1.0)
    finally:
        server.shutdown()
        server.server_close()


def test_from_ntp_without_a_time_server_measures_against_the_appointment_service(
    tree, capsys, as_root, restarts, monkeypatch: pytest.MonkeyPatch
) -> None:
    from onvizit_ctl import sntp

    path = tree()
    _with_endpoint(path, "appointments", "https://randevu.hastane.test/v1/x")
    asked: list[str] = []
    monkeypatch.setattr(sntp, "offset", lambda server, timeout: asked.append(server) or 634.0)
    monkeypatch.setattr(health, "live_endpoint_settings", lambda *_a: None)
    code, out, _ = run(capsys, "--config", path, "auth", "clock-offset", "--from-ntp", "--yes")
    assert code == 0, out
    assert asked == ["https://randevu.hastane.test/v1/x"]
    assert "time reference: endpoint.appointments (its Date header)" in out
    assert config.load(path).totp_clock_offset_s == 634 and restarts == [["api"]]
