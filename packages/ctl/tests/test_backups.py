"""Scheduled database backups (``[backup]``, :mod:`onvizit_ctl.backups`): due only after the interval (or
an hour after a failure), read back before they count, checksummed, copied to ``copy_to`` and pruned
there and here; the supervisor's hourly job and the systemd timer; health's ``backup`` line; and the
dump check against a real ``pg_dump`` when a test database is there."""

# ruff: noqa: S603, S607 - the PostgreSQL client programs of the test machine
from __future__ import annotations

import json
import os
import shutil
import subprocess
import threading
import time
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from onvizit_ctl import backups, cli, config, health, supervisor, systemd
from onvizit_ctl.config import ConfigError

HOUR = 3600.0


def _cfg(tree, **backup: object) -> config.Bootstrap:
    path = tree()
    text = path.read_text()
    for key, value in backup.items():
        rendered = json.dumps(value) if not isinstance(value, bool) else str(value).lower()
        text = text.replace(f"\n{key} = ", f"\n{key} = {rendered}  # was ", 1)
    path.write_text(text)
    return config.load(path)


class Clock:
    def __init__(self, at: float = 1_900_000_000.0) -> None:
        self.at = at

    def __call__(self) -> float:
        return self.at


def _dump(cfg: config.Bootstrap, dest: Path) -> Path:
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(b"PGDMP fake dump " + os.urandom(8))
    return dest


def test_the_section_is_checked(tree) -> None:
    cfg = _cfg(tree)
    assert cfg.backup == config.BackupPolicy(enabled=True, interval_hours=24, keep=7, copy_to=None)
    assert _cfg(tree, keep=3, copy_to="/mnt/yedek").backup.copy_to == Path("/mnt/yedek")
    for bad in ({"keep": 0}, {"interval_hours": 200}, {"copy_to": "var/backups"}, {"enabled": "yes"}):
        with pytest.raises(ConfigError, match="backup"):
            _cfg(tree, **bad)


def test_a_round_takes_verifies_checksums_and_says_so_then_waits_for_the_interval(tree) -> None:
    cfg, clock = _cfg(tree), Clock()
    state = backups.scheduled_round(cfg, now=clock, backup=_dump, check=lambda _c, _p: 42)
    assert state is not None and state["status"] == "ok" and state["tables"] == 42 and state["kept"] == 1
    dump = backups.folder(cfg) / state["file"]
    assert backups.SCHEDULED.match(dump.name)
    digest = dump.with_name(dump.name + ".sha256").read_text().split()[0]
    assert digest == backups.sha256(dump)
    assert backups.read_state(cfg) == state
    assert oct((backups.folder(cfg) / backups.STATE_FILE).stat().st_mode & 0o777) == "0o600"
    clock.at += 23 * HOUR
    assert backups.scheduled_round(cfg, now=clock, backup=_dump, check=lambda _c, _p: 42) is None
    clock.at += 1 * HOUR
    assert backups.scheduled_round(cfg, now=clock, backup=_dump, check=lambda _c, _p: 42) is not None


def test_a_dump_that_does_not_read_back_is_no_backup_and_is_tried_again_an_hour_later(tree) -> None:
    cfg, clock = _cfg(tree), Clock()

    def unreadable(_cfg: config.Bootstrap, _dump: Path) -> int:
        raise ConfigError("pg_restore failed: input file does not appear to be a valid archive")

    state = backups.scheduled_round(cfg, now=clock, backup=_dump, check=unreadable)
    assert state is not None and state["status"] == "failed" and "valid archive" in state["reason"]
    assert not any(backups.SCHEDULED.match(p.name) for p in backups.folder(cfg).iterdir())  # removed
    clock.at += 30 * 60
    assert backups.scheduled_round(cfg, now=clock, backup=_dump, check=unreadable) is None
    clock.at += 31 * 60
    state = backups.scheduled_round(cfg, now=clock, backup=_dump, check=lambda _c, _p: 3)
    assert state is not None and state["status"] == "ok"


def test_only_the_newest_are_kept_here_and_in_the_copy_folder_and_nothing_else_is_touched(
    tree, tmp_path: Path
) -> None:
    share = tmp_path / "share"
    cfg, clock = _cfg(tree, keep=3, copy_to=str(share)), Clock()
    here = backups.folder(cfg)
    here.mkdir(parents=True)
    for name in ("pre-0.9.0.dump", "pre-1.0.0.dump", "pre-1.1.0.dump", "restore-drill-x.dump", "mine.sql"):
        (here / name).write_bytes(b"x")
        clock.at += 1
        os.utime(here / name, (clock.at, clock.at))
    names = []
    for _ in range(5):
        clock.at += 25 * HOUR
        state = backups.take(cfg, now=clock, backup=_dump, check=lambda _c, _p: 1)
        names.append(state["file"])
        assert state["copied"] == "ok"
    kept = sorted(p.name for p in here.iterdir() if backups.SCHEDULED.match(p.name))
    assert kept == sorted(names[-3:]) and state["kept"] == 3
    assert sorted(p.name for p in share.iterdir()) == sorted(
        [*names[-3:], *(n + ".sha256" for n in names[-3:])]
    )
    left = {p.name for p in here.iterdir()}
    assert {"pre-1.0.0.dump", "pre-1.1.0.dump", "restore-drill-x.dump", "mine.sql"} <= left
    assert "pre-0.9.0.dump" not in left  # the newest two pre-upgrade dumps stay


def test_health_says_none_yet_recent_stale_failed_and_copy_failed(tree) -> None:
    cfg, clock = _cfg(tree), Clock()
    assert health.check_backup(cfg)["code"] == "none_yet"
    backups.take(cfg, now=clock, backup=_dump, check=lambda _c, _p: 9)
    check = health.check_backup(cfg, now=clock.at + HOUR)
    assert (check["status"], check["code"], check["required"]) == ("ok", "recent", False)
    assert check["detail"]["tables"] == 9 and check["detail"]["age_h"] == 1.0
    assert health.check_backup(cfg, now=clock.at + 27 * HOUR)["code"] == "stale"
    state = backups.read_state(cfg) or {}
    backups._write_state(cfg, {**state, "copied": "failed:PermissionError"})
    assert health.check_backup(cfg, now=clock.at + HOUR)["code"] == "copy_failed"
    backups._write_state(cfg, {**state, "status": "failed", "reason": "pg_dump failed: x"})
    check = health.check_backup(cfg, now=clock.at + HOUR)
    assert (check["status"], check["code"]) == ("warn", "failed")
    assert str(cfg.prefix) not in json.dumps(check)
    assert health.check_backup(_cfg(tree, enabled=False))["code"] == "scheduling_off"


def test_the_supervisor_runs_the_job_on_its_timer_and_survives_a_failing_one(tmp_path: Path) -> None:
    seen: list[str] = []

    def failing() -> None:
        seen.append("bad")
        raise RuntimeError("boom")

    jobs = [supervisor.Job("good", 0.05, lambda: seen.append("good")), supervisor.Job("bad", 0.05, failing)]
    out = tmp_path / "out.txt"
    with out.open("w") as handle:
        sup = supervisor.Supervisor([], run_dir=tmp_path / "run", log_dir=tmp_path / "log", poll=0.01,
                                    out=handle, jobs=jobs)  # fmt: skip
        thread = threading.Thread(target=sup.run, daemon=True)
        thread.start()
        deadline = time.monotonic() + 10
        while seen.count("good") < 3 and time.monotonic() < deadline:
            time.sleep(0.02)
        sup.request_stop()
        thread.join(timeout=10)
    assert seen.count("good") >= 3 and seen.count("bad") >= 2
    assert "job_failed name=bad reason=RuntimeError" in out.read_text()


def test_systemd_has_an_hourly_timer_that_runs_the_scheduled_backup(tree, tmp_path: Path) -> None:
    cfg = _cfg(tree, copy_to=str(tmp_path / "share"))
    units = systemd.render(cfg, service_user="onvizit", ctl=Path("/opt/x/bin/onvizitctl"))
    assert (
        f"ExecStart=/opt/x/bin/onvizitctl --config {cfg.path} db backup --scheduled\n"
        in units[systemd.BACKUP_SERVICE]
    )
    assert f"ReadWritePaths={cfg.prefix}/var {tmp_path / 'share'}\n" in units[systemd.BACKUP_SERVICE]
    assert "OnUnitActiveSec=1h" in units[systemd.BACKUP_TIMER]
    assert systemd.BACKUP_TIMER in units[systemd.TARGET]


def test_db_backup_scheduled_and_verify_from_the_command_line(tree, capsys, monkeypatch) -> None:
    cfg = _cfg(tree)
    monkeypatch.setattr(backups.localdb, "backup", _dump)
    monkeypatch.setattr(backups, "verify", lambda _c, _p: 5)
    assert cli.main(["--config", str(cfg.path), "db", "backup", "--scheduled"]) == 0
    assert "backup: ok onvizit-" in capsys.readouterr().out
    assert cli.main(["--config", str(cfg.path), "db", "backup", "--scheduled"]) == 0
    assert "not due" in capsys.readouterr().out
    dump = next(p for p in backups.folder(cfg).iterdir() if backups.SCHEDULED.match(p.name))
    assert cli.main(["--config", str(cfg.path), "db", "verify", str(dump)]) == 0
    assert "verified: 5 tables with data, sha256 " in capsys.readouterr().out


PG = os.environ.get("ONVIZIT_TEST_PG", "")


@pytest.mark.skipif(not PG or not shutil.which("pg_dump"), reason="needs ONVIZIT_TEST_PG and pg_dump")
def test_a_real_dump_reads_back_and_a_broken_one_does_not(tree, tmp_path: Path) -> None:
    parts = urlsplit(PG)
    dump = tmp_path / "real.dump"
    env = {**os.environ, "PGPASSWORD": parts.password or ""}
    database = "onvizit_backup_check"
    base = ["--host", parts.hostname or "127.0.0.1", "--port", str(parts.port or 5432),
            "--username", parts.username or "postgres"]  # fmt: skip
    subprocess.run(["dropdb", "--if-exists", *base, database], env=env, check=True)
    subprocess.run(["createdb", *base, database], env=env, check=True)
    try:
        sql = "CREATE TABLE t (n int); INSERT INTO t VALUES (1);"
        subprocess.run(["psql", *base, "-d", database, "-c", sql], env=env, check=True, capture_output=True)
        subprocess.run(
            ["pg_dump", "--format=custom", "--file", str(dump), *base, database], env=env, check=True
        )
    finally:
        subprocess.run(["dropdb", "--if-exists", *base, database], env=env, check=False)
    cfg = config.load(tree())
    assert backups.verify(cfg, dump) == 1
    dump.write_bytes(dump.read_bytes()[:40])
    with pytest.raises(ConfigError, match="pg_restore"):
        backups.verify(cfg, dump)
