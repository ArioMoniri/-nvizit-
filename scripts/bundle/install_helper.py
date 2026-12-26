"""Database and certificate steps of ``install.sh``, run with the bundle's own Python environment.

    python -I install_helper.py db-check     --config ETC/onvizit.toml
    python -I install_helper.py db-create    --config ETC/onvizit.toml --admin-dsn DSN --db-name N --db-user U
    python -I install_helper.py db-owner     --config ETC/onvizit.toml
    python -I install_helper.py db-revision  --config ETC/onvizit.toml
    python -I install_helper.py tls          --config ETC/onvizit.toml [--host H ...]
    onvizitctl health --json | python -I install_helper.py health-ready [--require-external] [--outages F]
                                       exit 0 once our own processes and data are ready (the ready gate)
    onvizitctl health --json | python -I install_helper.py health-why [--require-external]
                                       one line: what keeps the gate shut (own: ... | external: ... | none)
    onvizitctl health --json | python -I install_helper.py health-summary   lines for the operator
    onvizitctl health --json | python -I install_helper.py health-external [--outages F]
    onvizitctl health --json | python -I install_helper.py health-degraded
                                       the WARNING for a pod that runs degraded (its consent texts)
                                       the WARN block: outside services that do not answer, since when,
                                       and what the booth does meanwhile (empty when every one answers)

The ready gate is ``onvizit_ctl.health.ready_gate`` of the release this installer came with, so a switch
back to an older release is judged by the same rule: an outside service (the hospital's model, speech or
appointment service) never blocks the switch and never causes a rollback unless ``--require-external``.

It runs as the service user, because the secrets file must be owned by the account that reads it. A
password never arrives as an argument: the pod login's password is read from the secrets file, and the
administrator password for ``db-create`` from standard input (one line). Nothing here prints a password,
a token or an address; every answer is one JSON line of names, codes and numbers.

Exit codes: 0 fine, 2 a usage or settings mistake, 3 the login was refused, 4 the server cannot be
reached, 5 the login lacks a right it needs, 6 the server is older than the oldest supported version,
7 tables of ours belong to another login.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import re
import secrets
import sys
from typing import Any
from urllib.parse import quote, urlsplit, urlunsplit

#: gen_random_uuid() is built in from PostgreSQL 13; the suite runs on 16.
MIN_SERVER_VERSION = 130000
TESTED_SERVER_VERSION = 160000
_NAME = re.compile(r"^[a-z_][a-z0-9_]{0,62}$")


class Stop(Exception):
    def __init__(self, code: int, reason: str, **detail: Any) -> None:
        super().__init__(reason)
        self.code, self.reason, self.detail = code, reason, detail


def _say(doc: dict[str, Any]) -> None:
    sys.stdout.write(json.dumps(doc, sort_keys=True) + "\n")


def _load(path: str) -> Any:
    from onvizit_ctl import config

    try:
        return config.load(path)
    except config.ConfigError as exc:
        raise Stop(2, "config", message=str(exc)) from None


def _password(cfg: Any) -> str:
    from onvizit_ctl import config

    try:
        return config.read_secrets(cfg).get("ONVIZIT_DATABASE_PASSWORD", "")
    except config.ConfigError:
        return ""


async def _connect(dsn: str, password: str) -> Any:
    import asyncpg

    try:
        return await asyncpg.connect(dsn=dsn, password=password or None, timeout=10)
    except asyncpg.InvalidPasswordError:
        raise Stop(3, "login_refused") from None
    except asyncpg.InvalidAuthorizationSpecificationError:
        raise Stop(3, "login_refused") from None
    except asyncpg.InvalidCatalogNameError:
        raise Stop(4, "database_missing") from None
    except (OSError, TimeoutError, asyncpg.PostgresError, asyncpg.InterfaceError):
        raise Stop(4, "unreachable") from None


async def _revision(connection: Any) -> str:
    """The Alembic revision of the database, empty before the first migration."""
    if await connection.fetchval("SELECT to_regclass('alembic_version') IS NULL"):
        return ""
    return str(await connection.fetchval("SELECT max(version_num) FROM alembic_version") or "")


async def db_check(cfg: Any) -> dict[str, Any]:
    """Can the pod's login reach its database, and may it create our objects there?"""
    connection = await _connect(cfg.dsn, _password(cfg))
    try:
        version = int(await connection.fetchval("SHOW server_version_num"))
        rights = await connection.fetchrow(
            "SELECT has_database_privilege(current_user, current_database(), 'CONNECT') AS connect,"
            " has_schema_privilege(current_user, 'public', 'CREATE') AS create_in_public"
        )
        from onvizit_ctl.health import OWNER_SQL

        owners = await connection.fetchrow(OWNER_SQL)
        revision = await _revision(connection)
    finally:
        await connection.close()
    doc = {
        "server_version_num": version,
        "tested": version >= TESTED_SERVER_VERSION,
        "create_in_public": bool(rights["create_in_public"]),
        "tables": int(owners["tables"]),
        "tables_not_owned": int(owners["not_owned"]),
        "revision": revision or "",
    }
    if version < MIN_SERVER_VERSION:
        raise Stop(6, "server_too_old", **doc)
    if not rights["create_in_public"] and not revision:
        raise Stop(5, "cannot_create_tables", **doc)
    if owners["previsit_not_owned"]:
        raise Stop(7, "not_table_owner", **doc)
    return doc


def _with_database(dsn: str, database: str) -> str:
    parts = urlsplit(dsn)
    return urlunsplit((parts.scheme, parts.netloc, "/" + quote(database), parts.query, ""))


async def db_create(cfg: Any, admin_dsn: str, admin_password: str, name: str, user: str) -> dict[str, Any]:
    """Creates the pod's login and its database from an administrator connection. An existing login
    or database is kept; the login gets a new password only when the secrets file has none that works.
    The bootstrap file's ``database.dsn`` must name the same login and database."""
    from onvizit_ctl import keys, localdb

    if not (_NAME.match(name) and _NAME.match(user)):
        raise Stop(2, "names", message="database and login names: lower-case letters, digits and _")
    target = urlsplit(cfg.dsn)
    if target.username != user or target.path.lstrip("/") != name:
        raise Stop(2, "dsn_mismatch", message="database.dsn must name the login and database to create")
    if urlsplit(admin_dsn).password is not None:
        raise Stop(2, "admin_dsn", message="leave the administrator password out of the address")
    stored = _password(cfg)
    if stored:
        try:
            connection = await _connect(cfg.dsn, stored)
            await connection.close()
            return {"created": [], "password": "kept"}
        except Stop:
            pass  # the database or the login is not there yet, or the password is not the stored one
    admin = await _connect(admin_dsn, admin_password)
    created: list[str] = []
    try:
        exists = await admin.fetchval("SELECT 1 FROM pg_roles WHERE rolname = $1", user)
        password = stored or secrets.token_urlsafe(32)
        literal = await admin.fetchval("SELECT quote_literal($1)", password)
        if not exists:
            await admin.execute(f'CREATE ROLE "{user}" LOGIN PASSWORD {literal}')
            created.append("login")
        else:
            await admin.execute(f'ALTER ROLE "{user}" LOGIN PASSWORD {literal}')
        if not await admin.fetchval("SELECT 1 FROM pg_database WHERE datname = $1", name):
            await admin.execute(
                f'CREATE DATABASE "{name}" OWNER "{user}" ENCODING \'UTF8\' TEMPLATE template0'
            )
            created.append("database")
        # The SQL explorer's reader role and its own login (the api's migration 0030); the login's password
        # goes to the secrets file like the pod's own.
        await localdb.ensure_explorer_roles(admin, name, localdb.explorer_password(cfg))
    except Stop:
        raise
    except Exception as exc:  # asyncpg raises many classes; the name is enough and holds no value
        raise Stop(5, "admin_refused", error=type(exc).__name__) from None
    finally:
        await admin.close()
    # A database made earlier by someone else may leave `public` closed to the login (PostgreSQL 15+).
    inside = await _connect(_with_database(admin_dsn, name), admin_password)
    try:
        await inside.execute(f'GRANT CREATE, USAGE ON SCHEMA public TO "{user}"')
    finally:
        await inside.close()
    if password != stored:
        keys.set_secret(cfg, "ONVIZIT_DATABASE_PASSWORD", password)
    return {"created": created, "password": "stored" if password != stored else "kept"}


def db_owner(cfg: Any) -> dict[str, Any]:
    """After the migrations: our login owns every pre-visit table (owner decision 67). The same check as
    ``onvizitctl health`` (``database.owner``), so the installer and the health report cannot disagree."""
    from onvizit_ctl import health

    check = health.check_table_owner(cfg, _password(cfg), 10.0)
    doc = {k: v for k, v in check["detail"].items() if k in ("tables", "not_owned")}
    if check["status"] == "fail":
        raise Stop(7, "not_table_owner", **doc)
    if check["code"] == "unreachable":
        raise Stop(4, "unreachable")
    if check["status"] == "skipped":
        raise Stop(1, check["code"])
    return doc


async def db_revision(cfg: Any) -> dict[str, Any]:
    connection = await _connect(cfg.dsn, _password(cfg))
    try:
        revision = await _revision(connection)
    finally:
        await connection.close()
    return {"revision": revision or ""}


def tls(cfg: Any, hosts: list[str]) -> dict[str, Any]:
    """A pair issued by the kit CA for every address the panels are reached on (the interfaces, the
    listen address, the public host and the outside addresses). A pair made here that lacks one of
    them is issued again by the same CA (kiosks that trust ``ca.crt`` need nothing); a supplied pair
    is never replaced."""
    from onvizit_gateway.tls import TlsError, ensure_certificate

    if cfg.scheme != "https":
        return {"tls": "plain_http"}
    outside = [
        urlsplit(url).hostname or ""
        for url in (getattr(cfg, "public_booth_url", ""), getattr(cfg, "public_admin_url", ""))
        if url
    ]
    bind = getattr(cfg, "bind", "")
    bound = [bind] if bind and bind not in ("0.0.0.0", "::") else []  # noqa: S104
    names = [
        h for h in dict.fromkeys([*hosts, *bound, cfg.public_host, *outside, "localhost", "127.0.0.1"]) if h
    ]
    try:
        made = ensure_certificate(cfg.tls_cert, cfg.tls_key, hosts=names, valid_days=825, add_names=True)
    except TlsError:
        raise Stop(2, "tls_pair_unusable") from None
    return {"tls": made, "names": len(names)}


_ENDPOINTS = {
    "endpoint.model": "model",
    "endpoint.stt": "speech to text",
    "endpoint.tts": "text to speech",
    "endpoint.appointments": "appointment service",
}
#: What the booth does while each outside service does not answer (docs/runbooks/chaos-drill.md,
#: docs/contracts/onprem-v1.md 5.4, docs/ops/install.md).
_MEANWHILE = {
    "endpoint.model": "visits go on; the booth asks its questions in the fixed order without the model",
    "endpoint.stt": "visits go on; the booth offers typing instead of speech",
    "endpoint.tts": "visits go on; recorded clips still play (and the second voice address when one is "
    "set), other lines are shown as text",
    "endpoint.appointments": "the booth cannot find the day's appointment; staff start the visit instead",
}
#: Codes that mean "not handed over yet" rather than "does not answer" (owner decision 86.2).
_NOT_SET = ("not_configured", "stand_in")


def _gate(report: dict[str, Any], require_external: bool) -> dict[str, Any]:
    from onvizit_ctl.health import ready_gate

    return ready_gate(report, require_external=require_external)


def health_ready(report: dict[str, Any], *, require_external: bool = False) -> bool:
    """The installer's ready gate: our own processes and data (``process.*``, ``secrets``, ``database``,
    ``database.owner``, ``keys``, ``content``, ``knowledge``). Outside endpoints never block it unless
    ``require_external``."""
    return bool(_gate(report, require_external)["ready"])


def health_why(report: dict[str, Any], *, require_external: bool = False) -> str:
    """One line for the installer's messages: what keeps the gate shut, named plainly."""
    gate = _gate(report, require_external)

    def listed(entries: list[dict[str, str]]) -> str:
        return ", ".join(f"{e['name']} {e['code']}" for e in entries)

    if gate["blocked_by"] == "own":
        return "own: " + listed(gate["own_failing"])
    if gate["blocked_by"] == "external":
        return "external: " + listed([e for e in gate["external_down"] if e["status"] == "fail"])
    return "none"


def health_summary(report: dict[str, Any]) -> list[str]:
    """What the operator reads after the install: the overall state, and what is still to be set in the
    admin panel (the endpoints are left to the panel on purpose: owner decision 86.2). An outside service
    that is set but does not answer is not listed here: ``health_external`` gives it its own block."""
    lines = [f"    health: {report['status']} ({report['phase']})"]
    if report["status"] == "fail" and health_ready(report):
        lines[0] += "; our own processes and data are ready"
        if health_external(report):
            lines[0] += ", see the WARNING below"
    for check in report["checks"]:
        name, status, code = check["name"], check["status"], check["code"]
        if name in _ENDPOINTS:
            if status != "ok" and code in _NOT_SET:
                lines.append(
                    f"    not configured yet: {_ENDPOINTS[name]} ({code}); set it in the admin panel"
                )
        elif status == "fail" and check.get("required", True):
            lines.append(f"    FAILED: {name} ({code})")
    return lines


def _now() -> str:
    import datetime as dt

    return dt.datetime.now(dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def track_outages(report: dict[str, Any], path: str) -> dict[str, dict[str, str]]:
    """When each outside service was first seen not answering by the installer (kept in ``path`` across
    runs; an endpoint that answers again is dropped). Names, codes and times only: never an address."""
    from pathlib import Path

    file = Path(path)
    try:
        seen = json.loads(file.read_text(encoding="utf-8")) if file.exists() else {}
        if not isinstance(seen, dict):
            seen = {}
    except (OSError, ValueError):
        seen = {}
    down = {
        c["name"]: c["code"]
        for c in report.get("checks", [])
        if c.get("name") in _ENDPOINTS and c.get("status") != "ok" and c.get("code") not in _NOT_SET
    }
    now = str(report.get("generated_at") or _now())
    kept: dict[str, dict[str, str]] = {}
    for name, code in down.items():
        before = seen.get(name)
        since = before.get("since") if isinstance(before, dict) else None
        kept[name] = {"since": str(since or now), "code": str(code)}
    if kept != seen:
        try:
            tmp = file.with_name(file.name + ".new")
            tmp.write_text(json.dumps(kept, sort_keys=True) + "\n", encoding="utf-8")
            tmp.replace(file)
        except OSError:
            pass  # the times are a courtesy; the gate does not depend on them
    return kept


def health_external(report: dict[str, Any], outages: dict[str, dict[str, str]] | None = None) -> list[str]:
    """The WARN block printed at the end of an install, an upgrade or a rollback: each outside service
    that is set but does not answer, since when, and what the booth does meanwhile. It never blocked the
    switch. Empty when every outside service answers (or is simply not set yet)."""
    outages = outages or {}
    down = [
        c
        for c in report.get("checks", [])
        if c.get("name") in _ENDPOINTS and c.get("status") != "ok" and c.get("code") not in _NOT_SET
    ]
    if not down:
        return []
    lines = [
        "",
        "WARNING: outside services that do not answer. The hospital's other teams run them; the switch",
        "went ahead without them and they never cause a rollback (--require-external waits on them).",
    ]
    for check in down:
        name = check["name"]
        since = (outages.get(name) or {}).get("since") or str(report.get("generated_at") or _now())
        since = since.replace("T", " ").replace("Z", " UTC")
        lines.append(f"  - {_ENDPOINTS[name]} ({name} {check['code']}), not answering since at least {since}")
        lines.append(f"    meanwhile: {_MEANWHILE[name]}")
    lines.append(
        "  Ask that service's team; the admin panel's Bağlantılar page shows its calls and errors, and"
    )
    lines.append("  `onvizitctl health` turns ok by itself once it answers again. Nothing to re-install.")
    return lines


def health_degraded(report: dict[str, Any]) -> list[str]:
    """Owner decision 2026-12-26 (option B): the api starts without its consent texts, so a fresh install
    (or a rollback) goes ahead degraded (an upgrade to such a kit is refused before anything stops); this
    WARNING, printed before the outside services' block, makes the degraded pod impossible to miss."""
    found = [
        c for c in report.get("checks", []) if c.get("name") == "consent_texts" and c.get("status") != "ok"
    ]
    if not found:
        return []
    problem = str(found[0].get("code", "")).removeprefix("degraded_") or "unreadable"
    return [
        "",
        "WARNING: this pod runs DEGRADED. The consent texts (knowledge/content/consent/text_sha256.json)",
        f"are {problem}: no consent can be taken, and every patient who reaches the consent step is sent to",
        "staff («Lütfen görevliye başvurun.»); the staff screens work. Install a complete kit (built with",
        "content/consent/) with --upgrade; `onvizitctl health` shows it as check consent_texts.",
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="install_helper")
    parser.add_argument(
        "command",
        choices=[
            "db-check", "db-create", "db-owner", "db-revision", "tls",
            "health-ready", "health-why", "health-summary", "health-external", "health-degraded",
        ],
    )  # fmt: skip
    parser.add_argument("--config", default="")
    parser.add_argument("--admin-dsn", default="")
    parser.add_argument("--db-name", default="onvizit")
    parser.add_argument("--db-user", default="onvizit")
    parser.add_argument("--host", action="append", default=[])
    parser.add_argument("--require-external", action="store_true")
    parser.add_argument("--outages", default="")
    args = parser.parse_args(argv)
    if args.command.startswith("health-"):
        try:
            report = json.load(sys.stdin)
            if not isinstance(report, dict) or not isinstance(report.get("checks"), list):
                raise ValueError("not a health report")
        except ValueError:
            if args.command == "health-why":
                sys.stdout.write("own: onvizitctl health gave no report (it did not start or crashed)\n")
            return 2
        if args.command == "health-ready":
            if args.outages:
                track_outages(report, args.outages)
            return 0 if health_ready(report, require_external=args.require_external) else 1
        if args.command == "health-why":
            sys.stdout.write(health_why(report, require_external=args.require_external) + "\n")
            return 0
        if args.command == "health-degraded":
            lines = health_degraded(report)
            if lines:
                sys.stdout.write("\n".join(lines) + "\n")
            return 0
        if args.command == "health-external":
            outages = track_outages(report, args.outages) if args.outages else None
            lines = health_external(report, outages)
            if lines:
                sys.stdout.write("\n".join(lines) + "\n")
            return 0
        sys.stdout.write("\n".join(health_summary(report)) + "\n")
        return 0
    if not args.config:
        parser.error("--config is required")
    try:
        cfg = _load(args.config)
        if args.command == "db-check":
            doc = asyncio.run(db_check(cfg))
        elif args.command == "db-create":
            if not args.admin_dsn:
                raise Stop(2, "admin_dsn", message="db-create needs --admin-dsn")
            admin_password = sys.stdin.readline().rstrip("\r\n") if not sys.stdin.isatty() else ""
            doc = asyncio.run(db_create(cfg, args.admin_dsn, admin_password, args.db_name, args.db_user))
        elif args.command == "db-owner":
            doc = db_owner(cfg)
        elif args.command == "db-revision":
            doc = asyncio.run(db_revision(cfg))
        else:
            doc = tls(cfg, args.host)
    except Stop as stop:
        _say({"status": "fail", "code": stop.reason, **stop.detail})
        return stop.code
    except Exception as exc:  # no traceback: the class name is enough and carries no value
        _say({"status": "fail", "code": "unexpected", "error": type(exc).__name__})
        return 1
    _say({"status": "ok", **doc})
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
