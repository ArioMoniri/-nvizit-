"""The whole stack from an extracted tree: `onvizitctl run`, then `onvizitctl health` exits 0 against the
stand-in servers in the commissioning phase. Needs PostgreSQL (``ONVIZIT_TEST_PG``, as the api suite);
the test creates its own database and drops it again."""

from __future__ import annotations

import asyncio
import json
import os
import secrets
import shutil
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from conftest import EXAMPLE, REPO, free_port

from onvizit_ctl import config, supervisor, verify

PG = os.environ.get("ONVIZIT_TEST_PG", "")
pytestmark = pytest.mark.skipif(not PG, reason="ONVIZIT_TEST_PG is not set")


def _admin(statement: str) -> None:
    import asyncpg

    async def go() -> None:
        connection = await asyncpg.connect(dsn=PG)
        try:
            await connection.execute(statement)
        finally:
            await connection.close()

    asyncio.run(go())


@pytest.fixture
def database() -> Iterator[str]:
    name = f"onvizit_ctl_{secrets.token_hex(6)}"
    _admin(f'CREATE DATABASE "{name}"')
    try:
        yield name
    finally:
        _admin(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')


def ctl(path: Path, *argv: str, timeout: float = 120) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603
        [sys.executable, "-m", "onvizit_ctl", "--config", str(path), *argv],
        capture_output=True, text=True, timeout=timeout, check=False,
    )  # fmt: skip


def test_run_brings_the_stack_up_and_health_passes_against_stand_ins(tmp_path: Path, database: str) -> None:
    pg = urlsplit(PG)
    prefix = tmp_path / "pod"
    ports = {
        name: free_port()
        for name in ("api", "inference", "booth", "admin", "model", "stt", "tts", "appointment")
    }
    text = EXAMPLE.read_text(encoding="utf-8")
    for old, new in (
        ('prefix = "/opt/onvizit"', f'prefix = "{prefix}"'),
        ("stubs = []", 'stubs = ["model", "stt", "tts", "appointment"]'),
        (
            "postgresql://onvizit@127.0.0.1:5432/onvizit",
            f"postgresql://{pg.username}@{pg.hostname}:{pg.port}/{database}",
        ),
        ('base_url = "http://127.0.0.1:8790"', 'base_url = ""'),
        ('api = "127.0.0.1:8000"', f'api = "127.0.0.1:{ports["api"]}"'),
        ('inference = "127.0.0.1:8001"', f'inference = "127.0.0.1:{ports["inference"]}"'),
        ('api_url = "http://127.0.0.1:8000"', f'api_url = "http://127.0.0.1:{ports["api"]}"'),
        (
            'inference_url = "http://127.0.0.1:8001"',
            f'inference_url = "http://127.0.0.1:{ports["inference"]}"',
        ),
        ("booth_port = 8443", f"booth_port = {ports['booth']}"),
        ("admin_port = 8444", f"admin_port = {ports['admin']}"),
        ("model = 8790", f"model = {ports['model']}"),
        ("stt = 8791", f"stt = {ports['stt']}"),
        ("tts = 8792", f"tts = {ports['tts']}"),
        ("appointment = 8793", f"appointment = {ports['appointment']}"),
    ):
        assert old in text, old
        text = text.replace(old, new)
    path = prefix / "etc" / "onvizit.toml"
    for folder in ("etc", "var/media/mascot", "web/patient", "web/admin", "media/clips"):
        (prefix / folder).mkdir(parents=True)
    path.write_text(text, encoding="utf-8")
    for panel in ("patient", "admin"):
        (prefix / "web" / panel / "index.html").write_text("<!doctype html><title>t</title>")
    # The signed content as it is in the repository; the clip files are not in git, so this tree
    # declares none (the booth then speaks through the text-to-speech endpoint).
    knowledge = prefix / "knowledge" / "current"
    shutil.copytree(REPO / "content", knowledge / "content")
    (knowledge / "content" / "clips" / "manifest.json").write_text("{}")
    verify.write_manifest(knowledge)

    password = tmp_path / "pw"
    password.write_text(pg.password or "")
    assert ctl(path, "keys", "init").returncode == 0
    assert (
        ctl(path, "secrets", "set", "ONVIZIT_DATABASE_PASSWORD", "--from-file", str(password)).returncode == 0
    )
    migrate = ctl(path, "migrate")
    assert migrate.returncode == 0, migrate.stderr[-2000:]

    cfg = config.load(path)
    log = (tmp_path / "run.log").open("w")
    stack = subprocess.Popen(  # noqa: S603
        [sys.executable, "-m", "onvizit_ctl", "--config", str(path), "run"],
        stdout=log,
        stderr=subprocess.STDOUT,
    )
    try:
        deadline = time.monotonic() + 120
        while time.monotonic() < deadline:
            state = supervisor.status(cfg.run_dir) or {"processes": {}}
            if len(state["processes"]) == 8 and all(p["ready"] for p in state["processes"].values()):
                break
            assert stack.poll() is None, (tmp_path / "run.log").read_text()[-2000:]
            time.sleep(0.5)
        else:
            raise AssertionError((tmp_path / "run.log").read_text()[-2000:])

        health = ctl(path, "health", "--json")
        report = json.loads(health.stdout)
        checks = {c["name"]: c for c in report["checks"]}
        assert health.returncode == 0, health.stdout
        assert report["phase"] == "commissioning" and report["status"] == "warn"
        for name in ("api", "inference", "gateway-booth", "gateway-admin"):
            assert checks[f"process.{name}"]["status"] == "ok"
        assert checks["database"]["status"] == "ok"
        for name in ("model", "stt", "tts", "appointments"):
            assert (checks[f"endpoint.{name}"]["status"], checks[f"endpoint.{name}"]["code"]) == (
                "warn",
                "stand_in",
            )

        assert ctl(path, "stop").returncode == 0
        assert stack.wait(timeout=60) == 0
    finally:
        if stack.poll() is None:
            stack.kill()
        log.close()
    logs = "".join(p.read_text(errors="replace") for p in cfg.log_dir.glob("*.log*"))
    for value in config.read_secrets(cfg).values():
        assert value not in logs


def test_database_check_against_a_real_server(tree, database: str) -> None:
    from onvizit_ctl import health

    pg = urlsplit(PG)
    path = tree()
    path.write_text(
        path.read_text().replace(
            "postgresql://onvizit@127.0.0.1:5432/onvizit",
            f"postgresql://{pg.username}@{pg.hostname}:{pg.port}/{database}",
        )
    )
    cfg = config.load(path)
    password = pg.password or ""
    assert health.check_database(cfg, password, 5.0)["code"] == "not_migrated"
    _admin_in(database, "CREATE TABLE alembic_version (version_num text)")
    _admin_in(database, "INSERT INTO alembic_version VALUES ('0010')")
    check = health.check_database(cfg, password, 5.0)
    assert (check["status"], check["code"], check["detail"]) == ("ok", "reachable", {"revision": "0010"})
    (cfg.prefix / "BUNDLE.json").write_text('{"schema_head": "0011"}')
    check = health.check_database(cfg, password, 5.0)
    assert (check["status"], check["code"]) == ("fail", "schema_differs")
    assert check["detail"] == {"revision": "0010", "expected": "0011"}
    (cfg.prefix / "BUNDLE.json").write_text('{"schema_head": "0010"}')
    assert health.check_database(cfg, password, 5.0)["status"] == "ok"


def _admin_in(database: str, statement: str) -> None:
    import asyncpg

    pg = urlsplit(PG)

    async def go() -> None:
        connection = await asyncpg.connect(
            host=pg.hostname, port=pg.port, user=pg.username, password=pg.password, database=database
        )
        try:
            await connection.execute(statement)
        finally:
            await connection.close()

    asyncio.run(go())


def test_table_owner_check_against_a_real_server(tree, database: str) -> None:
    """Owner decision 67: we create the tables, so the login we run as owns them. A pre-visit table owned by
    someone else fails the report, because the erase command would be refused."""
    from onvizit_ctl import health

    pg = urlsplit(PG)
    path = tree()
    path.write_text(
        path.read_text().replace(
            "postgresql://onvizit@127.0.0.1:5432/onvizit",
            f"postgresql://{pg.username}@{pg.hostname}:{pg.port}/{database}",
        )
    )
    cfg = config.load(path)
    password = pg.password or ""
    check = health.check_table_owner(cfg, password, 5.0)
    assert (check["status"], check["code"], check["required"]) == ("skipped", "not_migrated", False)
    for table in ("previsit_record", "previsit_revision", "events"):
        _admin_in(database, f"CREATE TABLE {table} (id int)")
    check = health.check_table_owner(cfg, password, 5.0)
    assert (check["status"], check["code"], check["required"]) == ("ok", "owns_tables", True)
    assert check["detail"] == {"tables": 3, "not_owned": 0}

    role = f"onvizit_ctl_other_{secrets.token_hex(4)}"
    _admin(f"CREATE ROLE {role} NOLOGIN")
    try:
        _admin_in(database, f"ALTER TABLE events OWNER TO {role}")
        check = health.check_table_owner(cfg, password, 5.0)
        assert (check["status"], check["code"]) == ("warn", "other_owner")
        assert check["detail"] == {"tables": 3, "not_owned": 1}
        _admin_in(database, f"ALTER TABLE previsit_revision OWNER TO {role}")
        check = health.check_table_owner(cfg, password, 5.0)
        assert (check["status"], check["code"]) == ("fail", "not_table_owner")
        assert check["detail"] == {"tables": 3, "not_owned": 2}
    finally:
        _admin(f'DROP DATABASE IF EXISTS "{database}" WITH (FORCE)')
        _admin(f"DROP ROLE IF EXISTS {role}")
