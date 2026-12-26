"""The admin panel's read-only SQL explorer: the schema of the masked views, one query at a time, the query
history and saved queries (``/admin/v1/sql``, :mod:`onvizit_api.routes_admin_sql`).

Who: ``platform_operator`` and ``auditor`` only. The content roles have no use for it, and the records viewer
reads the pre-visit rows in their own page, where the full identity of one row is shown on request
(:func:`onvizit_api.admin_previsit.reveal`). Nothing here ever unmasks: there is no reveal in the explorer.

A query is held to three layers, each enough on its own for the guarantee it gives:

1. :mod:`onvizit_api.sql_gate`: one SELECT/WITH/VALUES/TABLE statement, no word that writes or locks, only
   functions from a closed list of pure built-ins;
2. the database: the explorer's own login ``onvizit_explorer_login`` on its own pool (NOINHERIT, a member of
   ``onvizit_readonly`` and of nothing else, not a superuser), so no statement can step back to the main
   login: ``SET ROLE``, ``set_config('role', ...)``, ``RESET ROLE`` and ``SET SESSION AUTHORIZATION`` reach
   at most that login, which can read nothing. Each query runs in a READ ONLY transaction as
   ``onvizit_readonly`` (SELECT on the explorer views and nothing else), with ``statement_timeout``,
   ``search_path = explorer`` and the extended protocol, which takes one statement only;
3. the views (:mod:`onvizit_api.sql_explorer_views`): no raw TC number, phone, name or patient text.

At most ``sql_explorer_row_limit`` rows come back (the statement is wrapped in ``LIMIT n + 1``, so the
database stops early and the answer says when there were more). Every query, run, refused or failed, is one
``data_access.v1`` audit row with the account, its roles, the SQL text, the outcome, the row count and the
duration; the rows are never returned when that audit row cannot be written. The SQL text and the rows are
never logged or counted in a metric.
"""

from __future__ import annotations

import datetime as dt
import decimal
import ipaddress
import json
import time
import uuid
from dataclasses import dataclass
from typing import Any

import asyncpg
from onvizit_obs import SafeError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession

from onvizit_api import audit, sql_gate
from onvizit_api.auth import Principal
from onvizit_api.canonical import iso, sha256_hex, utcnow
from onvizit_api.models import AuditRecord, ExplorerSavedQuery
from onvizit_api.sql_explorer_views import READONLY_ROLE, SCHEMA

#: Who may open the explorer. Not the content roles, not the records viewer.
READERS = ("platform_operator", "auditor")
ACTION = "sql.query"
HISTORY_MAX = 100
SAVED_MAX = 200
NAME_MAX = 120
#: The longest text one cell carries back; longer values are cut and say so.
CELL_MAX_CHARS = 2000

#: Turkish messages for the gate's reasons.
REASONS = {
    "empty": "Sorgu boş.",
    "too_long": f"Sorgu en çok {sql_gate.MAX_SQL_CHARS} karakter olabilir.",
    "multiple_statements": "Tek seferde yalnızca bir sorgu çalışır.",
    "not_a_query": "Yalnızca okuma sorgusu çalışır: SELECT, WITH, VALUES veya TABLE ile başlamalı.",
    "forbidden_word": "Bu sözcük yazan, kilitleyen ya da tablo oluşturan bir komuttur; gezgin yalnızca okur.",
    "function_not_allowed": "Bu işlev gezginin izin listesinde yok.",
    "unbalanced_parentheses": "Ayraçlar eşleşmiyor.",
    "unterminated_string": "Kapanmamış metin.",
    "unterminated_comment": "Kapanmamış açıklama.",
    "unterminated_identifier": "Kapanmamış tırnaklı ad.",
    "empty_identifier": "Boş tırnaklı ad.",
    "unicode_escape": "U& kaçışları desteklenmiyor.",
    "parameter": "Sorguda parametre ($1) kullanılamaz.",
    "backslash": "Ters bölü (\\) metin dışında kullanılamaz.",
    "unreadable": "Sorgu okunamadı.",
}


def unavailable() -> SafeError:
    return SafeError(
        "sql_explorer_unavailable",
        "SQL gezgini hazır değil: gezginin veritabanı girişi (onvizit_explorer_login) ya da okuma rolü "
        "(onvizit_readonly) yok. Kurulum bunları kendisi yapar; elle kurulan veritabanında yönetici "
        "scripts/sql/explorer_role.sql betiğini çalıştırmalı.",
        status_code=503,
    )


def _engine(engine: AsyncEngine | None) -> AsyncEngine:
    """The explorer's own pool; never the main one."""
    if engine is None:
        raise unavailable()
    return engine


def _not_found() -> SafeError:
    return SafeError("not_found", "Kayıtlı sorgu bulunamadı.", status_code=404)


@dataclass(frozen=True)
class Outcome:
    """What one query did. ``error`` is the database's own message, shown to the admin who wrote the query;
    it may quote that admin's text and the masked values, never more. It is not audited or logged."""

    status: str  # ok, rejected, error, timeout
    columns: list[dict[str, str]]
    rows: list[list[Any]]
    truncated: bool
    duration_ms: int
    code: str = ""
    word: str = ""
    sqlstate: str = ""
    error: str = ""
    position: int | None = None

    def body(self, row_limit: int) -> dict[str, Any]:
        out: dict[str, Any] = {
            "status": self.status,
            "columns": self.columns,
            "rows": self.rows,
            "row_count": len(self.rows),
            "truncated": self.truncated,
            "row_limit": row_limit,
            "duration_ms": self.duration_ms,
        }
        if self.status != "ok":
            out["error"] = {
                "code": self.code,
                "message_tr": _message(self),
                "word": self.word or None,
                "sqlstate": self.sqlstate or None,
                "detail": self.error or None,
                "position": self.position,
            }
        return out


def _message(o: Outcome) -> str:
    if o.status == "rejected":
        return REASONS.get(o.code, "Sorgu reddedildi.")
    if o.status == "timeout":
        return "Sorgu süre sınırını aştı ve durduruldu."
    if o.code == "permission_denied":
        return "Bu nesne okunamaz: gezgin yalnızca explorer şemasındaki maskeli görünümleri okur."
    if o.code == "read_only":
        return "Gezgin salt okunur bir işlemde çalışır; yazma reddedildi."
    return "Veritabanı sorguyu çalıştıramadı."


# --- values ---------------------------------------------------------------------------------------------


def _cell(value: Any) -> Any:
    """A JSON value for one cell: numbers and booleans as they are, everything else as text."""
    if value is None or isinstance(value, bool | int):
        return value
    if isinstance(value, float):
        return value if value == value and value not in (float("inf"), float("-inf")) else str(value)
    if isinstance(value, decimal.Decimal):
        return str(value)
    if isinstance(value, dt.datetime | dt.date | dt.time):
        return value.isoformat()
    if isinstance(value, bytes | bytearray | memoryview):
        raw = bytes(value)
        return _cut("\\x" + raw[: CELL_MAX_CHARS // 2].hex())
    if isinstance(value, uuid.UUID | dt.timedelta | ipaddress.IPv4Network | ipaddress.IPv6Network):
        return str(value)
    if isinstance(value, dict | list | tuple):
        return _cut(json.dumps(value, ensure_ascii=False, default=str, separators=(",", ":")))
    return _cut(str(value))


def _cut(text: str) -> str:
    return text if len(text) <= CELL_MAX_CHARS else text[:CELL_MAX_CHARS] + "…"


def _classify(exc: asyncpg.PostgresError) -> tuple[str, str]:
    """(status, code) of a database error."""
    state = getattr(exc, "sqlstate", "") or ""
    if isinstance(exc, asyncpg.QueryCanceledError) or state == "57014":
        return "timeout", "statement_timeout"
    if state == "42501":
        return "error", "permission_denied"
    if state == "25006":
        return "error", "read_only"
    if state.startswith("42"):
        return "error", "invalid_query"
    return "error", "query_failed"


# --- the schema -----------------------------------------------------------------------------------------

SCHEMA_SQL = """
SELECT c.relname AS view, obj_description(c.oid, 'pg_class') AS view_note,
       a.attname AS column, format_type(a.atttypid, a.atttypmod) AS type,
       col_description(c.oid, a.attnum) AS note
FROM pg_class c
JOIN pg_namespace n ON n.oid = c.relnamespace
JOIN pg_attribute a ON a.attrelid = c.oid AND a.attnum > 0 AND NOT a.attisdropped
WHERE n.nspname = $1 AND c.relkind = 'v' AND has_table_privilege(c.oid, 'SELECT')
ORDER BY c.relname, a.attnum
"""


async def _readonly(pg: asyncpg.Connection, timeout_s: float) -> None:
    """Inside the open transaction: the reader role, its search path and the time limit."""
    await pg.execute(
        f"SET LOCAL statement_timeout = {int(timeout_s * 1000)};"
        " SET LOCAL lock_timeout = 2000;"
        " SET LOCAL idle_in_transaction_session_timeout = 60000;"
        f" SET LOCAL search_path = {SCHEMA};"
        f" SET LOCAL ROLE {READONLY_ROLE}"
    )


async def _driver(conn: Any) -> asyncpg.Connection:
    raw = await conn.get_raw_connection()
    return raw.driver_connection


async def schema(engine: AsyncEngine | None, timeout_s: float) -> dict[str, Any]:
    """The views the reader role may read, with their columns, types and masking notes."""
    async with _engine(engine).connect() as conn:
        pg = await _driver(conn)
        tr = pg.transaction(readonly=True)
        await tr.start()
        try:
            try:
                await _readonly(pg, timeout_s)
            except asyncpg.PostgresError:
                raise unavailable() from None
            rows = await pg.fetch(SCHEMA_SQL, SCHEMA)
        finally:
            await tr.rollback()
    views: dict[str, dict[str, Any]] = {}
    for r in rows:
        view = views.setdefault(
            r["view"], {"name": r["view"], "schema": SCHEMA, "note": r["view_note"], "columns": []}
        )
        view["columns"].append(
            {"name": r["column"], "type": r["type"], "masked": r["note"] is not None, "note": r["note"]}
        )
    return {"schema": SCHEMA, "views": list(views.values())}


async def available(engine: AsyncEngine | None) -> bool:
    if engine is None:
        return False
    async with engine.connect() as conn:
        pg = await _driver(conn)
        tr = pg.transaction(readonly=True)
        await tr.start()
        try:
            await pg.execute(f"SET LOCAL ROLE {READONLY_ROLE}")
            return True
        except asyncpg.PostgresError:
            return False
        finally:
            await tr.rollback()


# --- one query ------------------------------------------------------------------------------------------


async def execute(engine: AsyncEngine | None, sql: str, *, limit: int, timeout_s: float) -> Outcome:
    """Runs ``sql`` under the three layers. Never raises for the query itself: a refusal, a database error
    and a timeout are outcomes (they are audited like a result). Raises :func:`unavailable` when the reader
    role cannot be taken."""
    started = time.monotonic()

    def took() -> int:
        return int((time.monotonic() - started) * 1000)

    try:
        statement = sql_gate.check(sql)
    except sql_gate.SqlRejected as exc:
        return Outcome("rejected", [], [], False, took(), code=exc.reason, word=exc.word[:64])
    # On its own lines, so a trailing line comment in the text cannot reach the wrapper.
    # The text is the admin's own query, passed by the gate; the database's role decides what it may read.
    wrapped = f"SELECT * FROM (\n{statement}\n) AS explorer_query LIMIT {int(limit) + 1}"  # noqa: S608
    async with _engine(engine).connect() as conn:
        pg = await _driver(conn)
        tr = pg.transaction(readonly=True)
        await tr.start()
        try:
            try:
                await _readonly(pg, timeout_s)
            except asyncpg.PostgresError:
                raise unavailable() from None
            try:
                prepared = await pg.prepare(wrapped)
                records = await prepared.fetch()
                attributes = prepared.get_attributes()
            except asyncpg.PostgresError as exc:
                status, code = _classify(exc)
                position = getattr(exc, "position", None)
                return Outcome(
                    status,
                    [],
                    [],
                    False,
                    took(),
                    code=code,
                    sqlstate=getattr(exc, "sqlstate", "") or "",
                    error=str(getattr(exc, "message", "") or exc)[:500],
                    # The wrapper adds one line before the text.
                    position=(int(position) - len("SELECT * FROM (\n")) if position else None,
                )
        finally:
            await tr.rollback()
    columns = [{"name": a.name, "type": a.type.name} for a in attributes]
    rows = [[_cell(v) for v in r.values()] for r in records[:limit]]
    return Outcome("ok", columns, rows, len(records) > limit, took())


async def record(db: AsyncSession, who: Principal, sql: str, outcome: Outcome, limit: int) -> AuditRecord:
    """The audit row of one query: who, with which roles, the text, what happened, how many rows, how long."""
    return await audit.write(
        db,
        audit.DATA_ACCESS,
        actor_sub=who.sub,
        actor_realm=who.realm,
        action=ACTION,
        target_type="sql",
        target_id=sha256_hex(sql.encode())[:32],
        details={
            "roles": sorted(who.roles),
            "sql": sql,
            "sql_sha256": sha256_hex(sql.encode()),
            "status": outcome.status,
            "code": outcome.code or None,
            "sqlstate": outcome.sqlstate or None,
            "rows": len(outcome.rows),
            "truncated": outcome.truncated,
            "row_limit": limit,
            "duration_ms": outcome.duration_ms,
        },
    )


async def history(db: AsyncSession, who: Principal, limit: int = 50) -> list[dict[str, Any]]:
    """This account's latest queries, newest first, from the audit stream."""
    rows = (
        await db.execute(
            select(AuditRecord)
            .where(
                AuditRecord.stream == audit.DATA_ACCESS,
                AuditRecord.action == ACTION,
                AuditRecord.actor_sub == who.sub,
            )
            .order_by(AuditRecord.id.desc())
            .limit(max(1, min(limit, HISTORY_MAX)))
        )
    ).scalars()
    return [
        {
            "id": r.id,
            "at": iso(r.at),
            "sql": r.details.get("sql", ""),
            "status": r.details.get("status"),
            "rows": r.details.get("rows"),
            "duration_ms": r.details.get("duration_ms"),
        }
        for r in rows
    ]


# --- saved queries --------------------------------------------------------------------------------------


def _saved(row: ExplorerSavedQuery) -> dict[str, Any]:
    return {
        "id": str(row.id),
        "name": row.name,
        "sql": row.sql,
        "created_at": iso(row.created_at),
        "updated_at": iso(row.updated_at),
    }


def _clean_name(name: str) -> str:
    cleaned = " ".join(name.split())
    if not cleaned or len(cleaned) > NAME_MAX:
        raise SafeError("invalid_name", f"Ad 1-{NAME_MAX} karakter olmalı.", status_code=422)
    return cleaned


def _clean_sql(sql: str) -> str:
    if not sql.strip() or len(sql) > sql_gate.MAX_SQL_CHARS:
        raise SafeError(
            "invalid_sql", REASONS["too_long"] if sql.strip() else REASONS["empty"], status_code=422
        )
    return sql


async def saved_list(db: AsyncSession, who: Principal) -> list[dict[str, Any]]:
    rows = (
        await db.execute(
            select(ExplorerSavedQuery)
            .where(ExplorerSavedQuery.owner_sub == who.sub)
            .order_by(ExplorerSavedQuery.name)
        )
    ).scalars()
    return [_saved(r) for r in rows]


async def _audit_saved(db: AsyncSession, who: Principal, action: str, row: ExplorerSavedQuery) -> None:
    await audit.write(
        db,
        audit.ADMIN,
        actor_sub=who.sub,
        actor_realm=who.realm,
        action=action,
        target_type="sql_saved_query",
        target_id=str(row.id),
        details={"roles": sorted(who.roles), "name": row.name, "sql_sha256": sha256_hex(row.sql.encode())},
    )


async def _name_free(db: AsyncSession, who: Principal, name: str, keep: uuid.UUID | None = None) -> None:
    clash = (
        await db.execute(
            select(ExplorerSavedQuery.id).where(
                ExplorerSavedQuery.owner_sub == who.sub, ExplorerSavedQuery.name == name
            )
        )
    ).scalar_one_or_none()
    if clash is not None and clash != keep:
        raise SafeError("name_taken", "Bu adla kayıtlı bir sorgunuz var.", status_code=409)


async def saved_create(db: AsyncSession, who: Principal, name: str, sql: str) -> dict[str, Any]:
    name, sql = _clean_name(name), _clean_sql(sql)
    await _name_free(db, who, name)
    count = len(
        (await db.execute(select(ExplorerSavedQuery.id).where(ExplorerSavedQuery.owner_sub == who.sub))).all()
    )
    if count >= SAVED_MAX:
        raise SafeError("too_many_saved", f"En çok {SAVED_MAX} sorgu kaydedilebilir.", status_code=409)
    now = utcnow()
    row = ExplorerSavedQuery(
        id=uuid.uuid4(), owner_sub=who.sub, name=name, sql=sql, created_at=now, updated_at=now
    )
    db.add(row)
    await db.flush()
    await _audit_saved(db, who, "sql.saved_query.created", row)
    return _saved(row)


async def _own(db: AsyncSession, who: Principal, saved_id: str) -> ExplorerSavedQuery:
    try:
        key = uuid.UUID(saved_id)
    except ValueError:
        raise _not_found() from None
    row = await db.get(ExplorerSavedQuery, key)
    if row is None or row.owner_sub != who.sub:
        raise _not_found()
    return row


async def saved_update(
    db: AsyncSession, who: Principal, saved_id: str, name: str, sql: str
) -> dict[str, Any]:
    row = await _own(db, who, saved_id)
    name, sql = _clean_name(name), _clean_sql(sql)
    await _name_free(db, who, name, keep=row.id)
    row.name, row.sql, row.updated_at = name, sql, utcnow()
    await db.flush()
    await _audit_saved(db, who, "sql.saved_query.updated", row)
    return _saved(row)


async def saved_delete(db: AsyncSession, who: Principal, saved_id: str) -> None:
    row = await _own(db, who, saved_id)
    await _audit_saved(db, who, "sql.saved_query.deleted", row)
    await db.delete(row)
    await db.flush()
