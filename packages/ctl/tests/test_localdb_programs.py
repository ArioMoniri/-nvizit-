"""localdb against stand-in PostgreSQL programs (small shell scripts that record their arguments): the
version checks, start and stop for installer steps, backup and restore, and how a failing program is
reported. The real server is exercised in test_localdb.py where a build is at hand."""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from conftest import free_port

from onvizit_ctl import config, keys, localdb
from onvizit_ctl.config import Bootstrap, ConfigError

SCRIPTS = {
    "postgres": 'echo "postgres (PostgreSQL) ${FAKE_PG_MAJOR:-16}.4"',
    "pg_isready": "exit 1",
    "pg_ctl": 'echo "pg_ctl $*" >> "$(dirname "$0")/calls"',
    "pg_dump": (
        'echo "pg_dump $*" >> "$(dirname "$0")/calls"\n'
        'while [ "$#" -gt 0 ]; do if [ "$1" = "--file" ]; then echo PGDMP > "$2"; fi; shift; done'
    ),
    "pg_restore": 'echo "pg_restore $*" >> "$(dirname "$0")/calls"',
    "initdb": 'echo "initdb: could not create directory" >&2; exit 1',
}


def _programs(root: Path, **override: str) -> Path:
    bin_dir = root / "fakepg"
    bin_dir.mkdir()
    for name, body in {**SCRIPTS, **override}.items():
        script = bin_dir / name
        script.write_text(f"#!/bin/sh\n{body}\n")
        script.chmod(0o755)
    return bin_dir


def _cfg(tree, tmp_path: Path, **override: str) -> tuple[Bootstrap, Path]:  # type: ignore[no-untyped-def]
    bin_dir = _programs(tmp_path, **override)
    path = tree(
        ports={
            "bundled = false": "bundled = true",
            "postgresql://onvizit@127.0.0.1:5432/onvizit": f"postgresql://onvizit@127.0.0.1:{free_port()}/onvizit",
            '# bundled_bin = "current/postgres/bin"': f'bundled_bin = "{bin_dir}"',
        }
    )
    cfg = config.load(path)
    keys.init(cfg)
    return cfg, bin_dir / "calls"


@pytest.fixture
def service_account(monkeypatch: pytest.MonkeyPatch) -> None:
    """As the service account even where the tests run as root (the root check is tested on its own)."""
    monkeypatch.setattr(localdb, "_no_root", lambda: None)


def test_versions_of_the_programs_and_the_data(tree, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg, _ = _cfg(tree, tmp_path)
    db = cfg.bundled_db
    assert db is not None
    assert localdb.binaries_major(db) == 16
    assert localdb.data_major(db) is None, "no data directory yet"
    db.data.mkdir(parents=True)
    (db.data / "PG_VERSION").write_text("sixteen\n")
    assert localdb.data_major(db) is None, "an unreadable version is no database"
    (db.data / "PG_VERSION").write_text("15\n")
    with pytest.raises(ConfigError, match="from PostgreSQL 15, this release carries 16"):
        localdb._check_versions(db)
    monkeypatch.setenv("FAKE_PG_MAJOR", "x")
    monkeypatch.setattr(localdb, "_run", lambda argv, **kw: "postgres (PostgreSQL)")
    with pytest.raises(ConfigError, match="did not report its version"):
        localdb.binaries_major(db)


def test_a_failing_program_is_named_with_its_last_line(tree, tmp_path: Path) -> None:
    cfg, _ = _cfg(tree, tmp_path)
    assert cfg.bundled_db is not None
    with pytest.raises(ConfigError, match="^initdb failed: initdb: could not create directory$"):
        localdb._run([str(cfg.bundled_db.program("initdb"))])
    with pytest.raises(ConfigError, match="^missing: FileNotFoundError$"):
        localdb._run([str(tmp_path / "missing")])


def test_never_as_root(tree, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg, calls = _cfg(tree, tmp_path)
    monkeypatch.setattr(localdb.os, "geteuid", lambda: 0)
    for step in (localdb.start, localdb.stop, localdb.init_local):
        with pytest.raises(ConfigError, match="never runs as root"):
            step(cfg)
    assert not calls.exists()


def test_start_and_stop_for_an_installer_step(tree, tmp_path: Path, service_account: None) -> None:
    cfg, calls = _cfg(tree, tmp_path)
    db = cfg.bundled_db
    assert db is not None
    assert localdb.stop(cfg) is False, "nothing runs on the data directory"
    with localdb.running(cfg):
        (db.data).mkdir(parents=True, exist_ok=True)
        (db.data / "postmaster.pid").write_text("1\n")
    start, stop = calls.read_text().splitlines()
    assert start.startswith(f"pg_ctl -D {db.data} -l {cfg.log_dir / 'postgres-maintenance.log'} -o ")
    assert "listen_addresses=127.0.0.1" in start and start.endswith("-w -t 120 start")
    assert stop == f"pg_ctl -D {db.data} -m fast -w -t 120 stop"


def test_start_leaves_a_server_that_answers(tree, tmp_path: Path, service_account: None) -> None:
    cfg, calls = _cfg(tree, tmp_path, pg_isready="exit 0")
    assert localdb.ready(cfg)
    assert localdb.start(cfg) is False
    with localdb.running(cfg):
        pass
    assert not calls.exists(), "neither started nor stopped"


def test_init_refuses_a_data_directory_without_its_password_file(
    tree, tmp_path: Path, service_account: None
) -> None:
    cfg, _ = _cfg(tree, tmp_path)
    db = cfg.bundled_db
    assert db is not None
    db.data.mkdir(parents=True)
    (db.data / "PG_VERSION").write_text("16\n")
    with pytest.raises(ConfigError, match="superuser password file is gone"):
        localdb.init_local(cfg)


def test_init_refuses_a_folder_that_holds_something_else(tree, tmp_path: Path, service_account: None) -> None:
    cfg, _ = _cfg(tree, tmp_path)
    db = cfg.bundled_db
    assert db is not None
    db.data.mkdir(parents=True)
    (db.data / "notes.txt").write_text("x")
    with pytest.raises(ConfigError, match="not empty and holds no database"):
        localdb.init_local(cfg)
    assert db.superuser_password_file.stat().st_mode & 0o777 == 0o600, "made before the check"
    with pytest.raises(ConfigError, match="superuser's password file is missing"):
        localdb._superuser_password(type(db)(db.bin_dir, db.data, db.port, tmp_path / "gone"))


def test_backup_is_owner_only_and_restore_starts_the_bundled_server(
    tree, tmp_path: Path, service_account: None
) -> None:
    cfg, calls = _cfg(tree, tmp_path)
    dest = localdb.backup(cfg, localdb.backup_path(cfg, "before-upgrade"))
    assert dest == cfg.prefix / "var" / "backups" / "before-upgrade.dump"
    assert dest.read_text() == "PGDMP\n" and dest.stat().st_mode & 0o777 == 0o600
    assert localdb.backup_path(cfg).name.startswith("onvizit-")
    localdb.restore(cfg, dest)
    dump, start, restore = calls.read_text().splitlines()[:3]
    assert dump.startswith("pg_dump --format=custom --no-owner --file ") and dump.endswith(" onvizit")
    assert start.startswith("pg_ctl ") and start.endswith(" start")
    assert restore.startswith(
        "pg_restore --clean --if-exists --no-owner --single-transaction --host 127.0.0.1"
    )
    assert restore.endswith(f"--dbname onvizit {dest}")
    with pytest.raises(ConfigError, match="cannot be read"):
        localdb.restore(cfg, tmp_path / "nothing.dump")


def test_the_operators_database_uses_the_machines_tools(
    tree, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = config.load(tree())
    keys.init(cfg)
    assert cfg.bundled_db is None
    monkeypatch.setattr(localdb.shutil, "which", lambda name: None)
    with pytest.raises(ConfigError, match="pg_dump is not installed"):
        localdb.backup(cfg, tmp_path / "x.dump")
    calls = tmp_path / "calls"
    bin_dir = _programs(tmp_path)
    monkeypatch.setattr(localdb.shutil, "which", lambda name: str(bin_dir / name))
    dump = tmp_path / "x.dump"
    dump.write_text("PGDMP\n")
    localdb.restore(cfg, dump)
    assert (bin_dir / "calls").read_text().startswith("pg_restore --clean")
    assert not calls.exists()
    assert os.environ.get("PGPASSWORD") is None, "the password goes to the program only"
