"""The database of the pod: the bundled PostgreSQL's data directory, and backups of either database.

    onvizitctl db init-local     create the bundled database once (install.sh --local-db); idempotent
    onvizitctl db start-local    start the bundled server outside the supervisor (installer steps)
    onvizitctl db stop-local     stop a server started that way
    onvizitctl db backup         pg_dump of the pod's database into var/backups (owner-only)
    onvizitctl db restore FILE   pg_restore of such a dump; the services must be stopped

The bundled server (``database.bundled``) runs as the service account, never as root, with its data in
``var/pgdata``: SCRAM-SHA-256 for every login, listening on 127.0.0.1 only, no Unix socket. Two
passwords are generated here and never printed: the app login's in the secrets file
(``ONVIZIT_DATABASE_PASSWORD``), the superuser's (``postgres``) in its own owner-only file next to it.
Backups use the bundle's ``pg_dump``/``pg_restore`` when the database is the bundled one, otherwise the
machine's.
"""

from __future__ import annotations

import asyncio
import contextlib
import os
import re
import secrets as random
import shlex
import shutil
import subprocess
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from onvizit_ctl import config, health, keys, processes
from onvizit_ctl.config import Bootstrap, BundledDatabase, ConfigError

SUPERUSER = "postgres"
_NAME = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")
_VERSION = re.compile(r"\(PostgreSQL\)\s+(\d+)")


def _bundled(cfg: Bootstrap) -> BundledDatabase:
    if cfg.bundled_db is None:
        raise ConfigError("database.bundled: this pod uses its operator's PostgreSQL, not the bundled one")
    if not cfg.bundled_db.program("postgres").is_file():
        raise ConfigError(
            "database.bundled_bin: this release carries no PostgreSQL (built --without-postgres)"
        )
    return cfg.bundled_db


def _login(cfg: Bootstrap) -> tuple[str, str]:
    """The app login and its database, from ``database.dsn``."""
    parts = urlsplit(cfg.dsn)
    user, name = parts.username or "", parts.path.lstrip("/")
    if not (_NAME.match(user) and _NAME.match(name)):
        raise ConfigError("database.dsn: login and database names are lower-case letters, digits and _")
    return user, name


def _run(argv: list[str], *, env: dict[str, str] | None = None, timeout: float = 300) -> str:
    """Runs a PostgreSQL program; on failure the error names the program and its last output line."""
    try:
        done = subprocess.run(  # noqa: S603 - the bundle's programs, fixed arguments
            argv, stdin=subprocess.DEVNULL, capture_output=True, text=True, timeout=timeout, check=False,
            env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8", **(env or {})},
        )  # fmt: skip
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise ConfigError(f"{Path(argv[0]).name}: {type(exc).__name__}") from None
    if done.returncode != 0:
        last = (done.stderr or done.stdout).strip().splitlines()[-1:] or ["no output"]
        raise ConfigError(f"{Path(argv[0]).name} failed: {last[0]}")
    return done.stdout


def binaries_major(db: BundledDatabase) -> int:
    match = _VERSION.search(_run([str(db.program("postgres")), "--version"]))
    if not match:
        raise ConfigError("the bundled postgres did not report its version")
    return int(match[1])


def data_major(db: BundledDatabase) -> int | None:
    try:
        return int((db.data / "PG_VERSION").read_text(encoding="ascii").strip())
    except (OSError, ValueError):
        return None


def _check_versions(db: BundledDatabase) -> None:
    found, carried = data_major(db), binaries_major(db)
    if found is not None and found != carried:
        raise ConfigError(
            f"database.bundled_data: the data directory is from PostgreSQL {found}, this release carries "
            f"{carried}; take a backup with the previous release and restore it (pg_upgrade is not run here)"
        )


def ready(cfg: Bootstrap) -> bool:
    spec = processes.postgres(cfg)
    return spec is not None and spec.ready_command is not None and health.probe_command(spec.ready_command)


def _server_options(cfg: Bootstrap) -> str:
    spec = processes.postgres(cfg)
    assert spec is not None
    return shlex.join(spec.argv[3:])  # everything after `postgres -D DATA`


def _no_root() -> None:
    if os.geteuid() == 0:
        raise ConfigError("the bundled PostgreSQL never runs as root: run this as the service account")


def start(cfg: Bootstrap, timeout: int = 120) -> bool:
    """Starts the bundled server for an installer step. False when a server already answers."""
    db = _bundled(cfg)
    _no_root()
    if ready(cfg):
        return False
    _check_versions(db)
    cfg.log_dir.mkdir(parents=True, exist_ok=True)
    _run(
        [str(db.program("pg_ctl")), "-D", str(db.data), "-l", str(cfg.log_dir / "postgres-maintenance.log"),
         "-o", _server_options(cfg), "-w", "-t", str(timeout), "start"],
        timeout=timeout + 30,
    )  # fmt: skip
    return True


def stop(cfg: Bootstrap, timeout: int = 120) -> bool:
    """Stops a server started with :func:`start`. False when none runs on the data directory."""
    db = _bundled(cfg)
    _no_root()
    if not (db.data / "postmaster.pid").exists():
        return False
    _run([str(db.program("pg_ctl")), "-D", str(db.data), "-m", "fast", "-w", "-t", str(timeout), "stop"],
         timeout=timeout + 30)  # fmt: skip
    return True


@contextlib.contextmanager
def running(cfg: Bootstrap) -> Iterator[None]:
    """The bundled server answers inside the block; stopped again after it if it was started for it."""
    started = start(cfg)
    try:
        yield
    finally:
        if started:
            stop(cfg)


def _write_owner_only(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_CLOEXEC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        handle.write(text + "\n")


def _superuser_password(db: BundledDatabase) -> str:
    try:
        return db.superuser_password_file.read_text(encoding="utf-8").strip()
    except OSError:
        raise ConfigError(
            "database.bundled_superuser_password_file: the superuser's password file is missing"
        ) from None


def _quote_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


async def _ensure_login(cfg: Bootstrap, superuser_password: str, password: str, explorer: str) -> list[str]:
    import asyncpg

    user, name = _login(cfg)
    assert cfg.bundled_db is not None
    connection = await asyncpg.connect(
        host="127.0.0.1", port=cfg.bundled_db.port, user=SUPERUSER, database="postgres",
        password=superuser_password, timeout=10,
    )  # fmt: skip
    made: list[str] = []
    try:
        # A role password cannot be a bind parameter; it is a quoted literal, hashed (SCRAM) by the server.
        verb = (
            "ALTER"
            if await connection.fetchval("SELECT 1 FROM pg_roles WHERE rolname = $1", user)
            else "CREATE"
        )
        await connection.execute(f'{verb} ROLE "{user}" LOGIN PASSWORD {_quote_literal(password)}')
        if verb == "CREATE":
            made.append("login")
        if not await connection.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", name):
            await connection.execute(
                f'CREATE DATABASE "{name}" OWNER "{user}" ENCODING \'UTF8\' TEMPLATE template0'
            )
            made.append("database")
        await ensure_explorer_roles(connection, name, explorer)
    finally:
        await connection.close()
    return made


#: The admin panel's SQL explorer (the api's migration 0030): ``onvizit_readonly`` may read the masked
#: views and nothing else; ``onvizit_explorer_login`` is the explorer's own login, NOINHERIT and a member of
#: that role only, so no query can reach the main login's privileges. Its password is made here and kept
#: in the secrets file, never in the repository.
EXPLORER_ROLE = "onvizit_readonly"
EXPLORER_LOGIN = "onvizit_explorer_login"
EXPLORER_SECRET = "ONVIZIT_SQL_EXPLORER_DATABASE_PASSWORD"  # noqa: S105 - a variable name
_LOGIN_LIMITS = "NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS CONNECTION LIMIT 8"


async def ensure_explorer_roles(connection: Any, database: str, password: str) -> None:
    """Makes the explorer's reader role and its login (or sets the login's password) from an administrator
    connection, and lets the login connect to ``database``. Safe to run again."""
    if not _NAME.match(database):
        raise ConfigError("database.dsn: login and database names are lower-case letters, digits and _")
    if not await connection.fetchval("SELECT 1 FROM pg_roles WHERE rolname = $1", EXPLORER_ROLE):
        await connection.execute(
            f"CREATE ROLE {EXPLORER_ROLE} NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION"
        )
    literal = _quote_literal(password)
    there = await connection.fetchval("SELECT 1 FROM pg_roles WHERE rolname = $1", EXPLORER_LOGIN)
    verb = "ALTER" if there else "CREATE"
    await connection.execute(f"{verb} ROLE {EXPLORER_LOGIN} LOGIN {_LOGIN_LIMITS} PASSWORD {literal}")
    # Belt and braces: even a session of the login that sheds the role cannot write.
    await connection.execute(f"ALTER ROLE {EXPLORER_LOGIN} SET default_transaction_read_only = on")
    await connection.execute(f"GRANT {EXPLORER_ROLE} TO {EXPLORER_LOGIN}")
    await connection.execute(f'GRANT CONNECT ON DATABASE "{database}" TO {EXPLORER_LOGIN}')


def explorer_password(cfg: Bootstrap) -> str:
    """The explorer login's password from the secrets file, made and stored there when it has none."""
    current = config.read_secrets(cfg) if os.path.lexists(cfg.secrets_file) else {}
    password = current.get(EXPLORER_SECRET, "")
    if not password:
        password = random.token_urlsafe(32)
        keys.set_secret(cfg, EXPLORER_SECRET, password)
    return password


def ensure_explorer_login(cfg: Bootstrap) -> None:
    """``onvizitctl db explorer-login``: the explorer's login on the bundled database (also run by the
    installer on an upgrade). A database the pod does not run needs its administrator:
    scripts/sql/explorer_role.sql."""
    import asyncpg

    db = _bundled(cfg)
    _no_root()
    _, name = _login(cfg)
    password = explorer_password(cfg)

    async def go() -> None:
        assert cfg.bundled_db is not None
        connection = await asyncpg.connect(
            host="127.0.0.1", port=cfg.bundled_db.port, user=SUPERUSER, database="postgres",
            password=_superuser_password(db), timeout=10,
        )  # fmt: skip
        try:
            await ensure_explorer_roles(connection, name, password)
        finally:
            await connection.close()

    with running(cfg):
        asyncio.run(go())


def init_local(cfg: Bootstrap) -> list[str]:
    """Creates what is missing: the data directory, the superuser's password, the app login's password,
    the login and its database. Returns the names of what was made; a second run makes nothing."""
    db = _bundled(cfg)
    _no_root()
    _login(cfg)
    made: list[str] = []
    if not db.superuser_password_file.exists():
        if data_major(db) is not None:
            raise ConfigError(
                "database.bundled_data: a data directory exists but its superuser password file is gone; "
                "restore the file from a backup of etc/, or move the data directory away"
            )
        _write_owner_only(db.superuser_password_file, random.token_urlsafe(32))
        made.append("superuser password")
    if data_major(db) is None:
        if db.data.exists() and any(db.data.iterdir()):
            raise ConfigError("database.bundled_data: the folder is not empty and holds no database")
        _run([
            str(db.program("initdb")), "-D", str(db.data), "-U", SUPERUSER,
            f"--pwfile={db.superuser_password_file}", "--auth-host=scram-sha-256",
            "--auth-local=scram-sha-256", "--encoding=UTF8", "--no-locale", "--no-instructions",
        ])  # fmt: skip
        made.append("data directory")
    current = config.read_secrets(cfg) if os.path.lexists(cfg.secrets_file) else {}
    password = current.get("ONVIZIT_DATABASE_PASSWORD", "")
    if not password:
        password = random.token_urlsafe(32)
        keys.set_secret(cfg, "ONVIZIT_DATABASE_PASSWORD", password)
        made.append("login password")
    explorer = explorer_password(cfg)
    with running(cfg):
        made += asyncio.run(_ensure_login(cfg, _superuser_password(db), password, explorer))
    return made


# ── backup and restore ──────────────────────────────────────────────────────────────────────────────


def _tool(cfg: Bootstrap, name: str) -> str:
    if cfg.bundled_db is not None:
        return str(_bundled(cfg).program(name))
    found = shutil.which(name)
    if found is None:
        raise ConfigError(
            f"{name} is not installed: install the PostgreSQL client tools of the server's version"
        )
    return found


def _connection_args(cfg: Bootstrap) -> tuple[list[str], dict[str, str]]:
    parts = urlsplit(cfg.dsn)
    password = config.read_secrets(cfg).get("ONVIZIT_DATABASE_PASSWORD", "")
    argv = ["--host", parts.hostname or "127.0.0.1", "--port", str(parts.port or 5432),
            "--username", parts.username or ""]  # fmt: skip
    return argv, {"PGPASSWORD": password, "PGCONNECT_TIMEOUT": "10"}


def backup_path(cfg: Bootstrap, label: str = "") -> Path:
    stamp = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    return cfg.prefix / "var" / "backups" / f"{label or 'onvizit-' + stamp}.dump"


def backup(cfg: Bootstrap, dest: Path) -> Path:
    """A custom-format dump of the pod's database, owner-only. The database must be running."""
    argv, env = _connection_args(cfg)
    dest.parent.mkdir(parents=True, exist_ok=True)
    old = os.umask(0o077)
    try:
        _run([_tool(cfg, "pg_dump"), "--format=custom", "--no-owner", "--file", str(dest), *argv,
              urlsplit(cfg.dsn).path.lstrip("/")], env=env, timeout=3600)  # fmt: skip
    finally:
        os.umask(old)
    return dest


def restore(cfg: Bootstrap, source: Path) -> None:
    """Replaces the pod's tables with those of a dump made by :func:`backup`. Refused while the API runs;
    the bundled server is started for it when it is not running."""
    if not source.is_file():
        raise ConfigError("the dump file cannot be read")
    if health.probe_ready(f"http://{cfg.api.host}:{cfg.api.port}/readyz"):
        raise ConfigError("the services are running: stop them first (onvizitctl stop), then restore")
    argv, env = _connection_args(cfg)
    command = [_tool(cfg, "pg_restore"), "--clean", "--if-exists", "--no-owner", "--single-transaction",
               *argv, "--dbname", urlsplit(cfg.dsn).path.lstrip("/"), str(source)]  # fmt: skip
    if cfg.bundled_db is not None:
        with running(cfg):
            _run(command, env=env, timeout=3600)
    else:
        _run(command, env=env, timeout=3600)
