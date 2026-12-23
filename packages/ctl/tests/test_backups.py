"""Scheduled database backups (``[backup]``, :mod:`onvizit_ctl.backups`): due only after the interval (or
an hour after a failure), read back before they count, checksummed, copied to ``copy_to`` and pruned
there and here; the supervisor's hourly job and the systemd timer; health's ``backup`` line; and the
dump check against a real ``pg_dump`` when a test database is there."""

# ruff: noqa: S603, S607 - the PostgreSQL client programs of the test machine
from __future__ import annotations

import dataclasses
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


@pytest.fixture(autouse=True)
def _no_panel(monkeypatch: pytest.MonkeyPatch) -> None:
    """No admin panel value unless a test gives one: the bootstrap file's ``copy_to`` stands."""
    monkeypatch.setattr(backups, "panel_copy_to", lambda _cfg, timeout=10.0: None)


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


def test_the_panel_folder_is_read_every_round_and_wins_over_the_file(tree, tmp_path: Path) -> None:
    """Owner decision 186: ``backup.copy_to`` set in the admin panel applies to the next round with no
    restart; while the panel has none the file's stands; with neither the dumps stay on the server."""
    file_share, panel_share = tmp_path / "file-share", tmp_path / "panel-share"
    panel_share.mkdir()
    cfg, clock = _cfg(tree, copy_to=str(file_share)), Clock()
    answers: list[str | None] = [None, str(panel_share), str(panel_share), ""]

    def panel(_cfg: config.Bootstrap) -> str | None:
        return answers.pop(0)

    take = {"now": clock, "backup": _dump, "check": lambda _c, _p: 1, "panel": panel}
    state = backups.take(cfg, **take)
    assert (state["copied"], state["copy_source"]) == ("ok", "file") and len(list(file_share.iterdir())) == 2
    clock.at += 25 * HOUR
    state = backups.take(cfg, **take)  # set in the panel since: no restart, this round copies there
    assert (state["copied"], state["copy_source"]) == ("ok", "settings")
    assert {p.name for p in panel_share.iterdir()} == {state["file"], state["file"] + ".sha256"}
    assert len(list(file_share.iterdir())) == 2
    assert str(panel_share) not in json.dumps(state)  # last.json never names the folder
    clock.at += 25 * HOUR
    panel_share.rmdir() if not any(panel_share.iterdir()) else shutil.rmtree(panel_share)
    state = backups.take(cfg, **take)  # an unmounted share is not filled on the system disk
    assert state["status"] == "ok" and state["copied"] == "failed:not_a_folder" and not panel_share.exists()
    assert health.check_backup(cfg, now=clock.at + HOUR)["code"] == "copy_failed"
    clock.at += 25 * HOUR
    state = backups.take(cfg, **take)  # emptied in the panel: no copy, even with the file's folder
    assert (state["copied"], state["copy_source"]) == ("off", "none")
    check = health.check_backup(cfg, now=clock.at + HOUR)
    assert check["code"] == "recent" and check["detail"]["note"].startswith(
        "kopya yok: yedekler yalnızca sunucuda"
    )


def test_a_panel_value_that_is_not_a_folder_of_this_server_is_never_used(tree, tmp_path: Path) -> None:
    cfg = _cfg(tree)
    for bad in ("relative/dir", "//host/share", "smb://u:p@host/share", "/mnt/u@host", "/mnt/../etc",
                "/mnt/a\\b", "/mnt/a\nb", str(backups.folder(cfg)), str(backups.folder(cfg) / "x"),
                str(cfg.prefix)):  # fmt: skip
        assert backups.panel_folder(cfg, bad) is None, bad
        assert backups.copy_target(cfg, lambda _c, v=bad: v) == (None, "settings"), bad
    assert backups.panel_folder(cfg, "/mnt/yedek/onvizit") == Path("/mnt/yedek/onvizit")
    assert backups.copy_target(cfg, lambda _c: None) == (None, "none")
    state = backups.take(cfg, now=Clock(), backup=_dump, check=lambda _c, _p: 1, panel=lambda _c: "smb://x")
    assert state["status"] == "ok" and state["copied"] == "failed:not_a_folder"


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
    assert (
        f"ReadWritePaths={cfg.prefix}/var {tmp_path / 'share'} -/mnt -/media -/srv\n"
        in units[systemd.BACKUP_SERVICE]
    )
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


@pytest.mark.skipif(not PG, reason="needs ONVIZIT_TEST_PG")
def test_the_panel_value_is_read_from_the_settings_table(tree, monkeypatch) -> None:
    import asyncio

    import asyncpg

    monkeypatch.undo()  # the real reader, not the autouse stand-in
    database = "onvizit_backup_setting"
    parts = urlsplit(PG)

    async def sql(dsn: str, *statements: str) -> None:
        connection = await asyncpg.connect(dsn)
        try:
            for statement in statements:
                await connection.execute(statement)
        finally:
            await connection.close()

    asyncio.run(sql(PG, f"DROP DATABASE IF EXISTS {database}", f"CREATE DATABASE {database}"))
    try:
        dsn = parts._replace(path=f"/{database}").geturl()
        cfg = dataclasses.replace(config.load(tree()), dsn=dsn)
        monkeypatch.setattr(config, "read_secrets", lambda _cfg: {})  # the test server's password is in dsn
        asyncio.run(sql(dsn, "CREATE TABLE runtime_settings (key text PRIMARY KEY, value jsonb NOT NULL)"))
        assert backups.panel_copy_to(cfg) is None  # no row: the file's value stands
        insert = """INSERT INTO runtime_settings VALUES ('backup.copy_to', '"/mnt/yedek/onvizit"')"""
        asyncio.run(sql(dsn, insert))
        assert backups.panel_copy_to(cfg) == "/mnt/yedek/onvizit"
        asyncio.run(sql(dsn, """UPDATE runtime_settings SET value = '""' WHERE key = 'backup.copy_to'"""))
        assert backups.panel_copy_to(cfg) == ""
    finally:
        asyncio.run(sql(PG, f"DROP DATABASE IF EXISTS {database}"))
    nowhere = dataclasses.replace(config.load(tree()), dsn="postgresql://127.0.0.1:1/none")
    assert backups.panel_copy_to(nowhere, timeout=2) is None  # no database: the file's value stands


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
