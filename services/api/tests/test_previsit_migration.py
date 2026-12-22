"""Migration 0008: the plain pre-visit row, its revision history, the lookup ticket and the optional roles.

Contract: docs/contracts/onprem-v1.md section 3. Every identity here is synthetic (onvizit_devtools).
"""

from __future__ import annotations

import asyncio
import datetime as dt
import json
import logging
import re
import uuid
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any

import asyncpg
import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from onvizit_devtools.identities import IdentityGenerator, SyntheticCase
from sqlalchemy.ext.asyncio import create_async_engine

from onvizit_api.db import alembic_config, upgrade_head
from onvizit_api.models import Base, LookupTicket, PrevisitRecord, PrevisitRevision
from onvizit_api.tc import InvalidTc, validate
from tests.conftest import ADMIN_DSN, _admin

pytestmark = pytest.mark.integration

NEW_TABLES = {"previsit_record", "previsit_revision", "lookup_ticket"}
NEW_FUNCTIONS = {"onvizit_previsit_record_guard", "onvizit_sweep_lookup_tickets"}
ROLES_SQL = Path(__file__).resolve().parents[3] / "scripts" / "sql" / "previsit_roles.sql"
DAY = dt.date(2026, 12, 19)


def _case(seed: int = 17, scenario: str = "single") -> SyntheticCase:
    return IdentityGenerator(seed).case(scenario, on=DAY)


def _run(dsn: str, work: Callable[[asyncpg.Connection], Awaitable[Any]]) -> Any:
    async def go() -> Any:
        conn = await asyncpg.connect(dsn)
        try:
            return await work(conn)
        finally:
            await conn.close()

    return asyncio.run(go())


async def _empty_row(conn: asyncpg.Connection, case: SyntheticCase, appointment: int = 0) -> uuid.UUID:
    return await conn.fetchval(
        "INSERT INTO previsit_record (tc, appointment_id, visit_date) VALUES ($1, $2, $3) RETURNING id",
        case.person.tc,
        case.appointments[appointment].appointment_id,
        DAY,
    )


async def _revision(conn: asyncpg.Connection, previsit_id: uuid.UUID, revision: int = 1) -> None:
    await conn.execute(
        "INSERT INTO previsit_revision (previsit_id, revision, session_id, change_kind, content_json, html,"
        " red, content_sha256, written_on, written_at)"
        " VALUES ($1, $2, $3, 'initial', '{}'::jsonb, '<html></html>', false, repeat('0', 64), $4, now())",
        previsit_id,
        revision,
        uuid.uuid4(),
        DAY,
    )


# ---------------------------------------------------------------------------------------------------------
# additive: nothing that existed at 0007 changes
# ---------------------------------------------------------------------------------------------------------

_SNAPSHOT = {
    "columns": "SELECT table_name, column_name, data_type, udt_name, character_maximum_length, is_nullable,"
    " column_default, ordinal_position FROM information_schema.columns WHERE table_schema = 'public'"
    " AND table_name <> ALL($1::text[]) ORDER BY 1, 2",
    "constraints": "SELECT c.conrelid::regclass::text, c.conname, pg_get_constraintdef(c.oid)"
    " FROM pg_constraint c JOIN pg_namespace n ON n.oid = c.connamespace WHERE n.nspname = 'public'"
    " AND c.conrelid::regclass::text <> ALL($1::text[]) ORDER BY 1, 2",
    "indexes": "SELECT tablename, indexname, indexdef FROM pg_indexes WHERE schemaname = 'public'"
    " AND tablename <> ALL($1::text[]) ORDER BY 1, 2",
    "triggers": "SELECT t.tgrelid::regclass::text, t.tgname, pg_get_triggerdef(t.oid) FROM pg_trigger t"
    " WHERE NOT t.tgisinternal AND t.tgrelid::regclass::text <> ALL($1::text[]) ORDER BY 1, 2",
    "privileges": "SELECT c.relname, c.relkind::text, c.relacl::text FROM pg_class c"
    " JOIN pg_namespace n ON n.oid = c.relnamespace WHERE n.nspname = 'public' AND c.relkind IN ('r', 'S')"
    " AND c.relname <> ALL($1::text[]) ORDER BY 1",
    "functions": "SELECT p.proname, pg_get_functiondef(p.oid) FROM pg_proc p"
    " JOIN pg_namespace n ON n.oid = p.pronamespace WHERE n.nspname = 'public' AND p.prokind = 'f'"
    " AND p.proname <> ALL($1::text[]) ORDER BY 1",
}


async def _snapshot(conn: asyncpg.Connection) -> dict[str, list[tuple[Any, ...]]]:
    out: dict[str, list[tuple[Any, ...]]] = {}
    for name, sql in _SNAPSHOT.items():
        skip = NEW_FUNCTIONS if name == "functions" else NEW_TABLES
        out[name] = [tuple(r.values()) for r in await conn.fetch(sql, sorted(skip))]
    # the migration bookkeeping row is the one thing that must differ
    out["columns"] = [row for row in out["columns"] if row[0] != "alembic_version"]
    return out


async def _names(conn: asyncpg.Connection) -> tuple[set[str], set[str]]:
    tables = await conn.fetch("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
    functions = await conn.fetch(
        "SELECT p.proname FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace"
        " WHERE n.nspname = 'public'"
    )
    return {r["tablename"] for r in tables}, {r["proname"] for r in functions}


def test_0008_is_additive_and_round_trips(db_url, raw_dsn):
    cfg = alembic_config(db_url)
    # Later revisions sit on top of 0008; this test is about 0008 alone.
    command.downgrade(cfg, "0008")
    head_tables, head_functions = _run(raw_dsn, _names)
    assert NEW_TABLES <= head_tables
    assert NEW_FUNCTIONS <= head_functions

    command.downgrade(cfg, "0007")
    old_tables, old_functions = _run(raw_dsn, _names)
    assert old_tables == head_tables - NEW_TABLES
    assert old_functions == head_functions - NEW_FUNCTIONS
    before = _run(raw_dsn, _snapshot)
    assert before["columns"], "the snapshot must see the existing tables"

    command.upgrade(cfg, "0008")
    after = _run(raw_dsn, _snapshot)
    for part in _SNAPSHOT:
        assert after[part] == before[part], part
    assert _run(raw_dsn, _names) == (head_tables, head_functions)


def test_0008_upgrade_keeps_existing_rows(db_url, raw_dsn):
    cfg = alembic_config(db_url)
    command.downgrade(cfg, "0007")
    session = uuid.uuid4()

    async def write(conn: asyncpg.Connection) -> None:
        await conn.execute(
            "INSERT INTO events (session_id, seq, type, payload, at, prev_hash, hash)"
            " VALUES ($1, 1, 'session.started', '{}'::jsonb, now(), repeat('0', 64), repeat('1', 64))",
            session,
        )

    _run(raw_dsn, write)
    command.upgrade(cfg, "head")
    count = _run(raw_dsn, lambda c: c.fetchval("SELECT count(*) FROM events WHERE session_id = $1", session))
    assert count == 1


def test_models_match_the_migration(db_url):
    """Autogenerate finds nothing to add or change for the three new tables."""

    def only_new(obj: Any, name: str | None, type_: str, reflected: bool, compare_to: Any) -> bool:
        table = name if type_ == "table" else getattr(getattr(obj, "table", None), "name", None)
        return table in NEW_TABLES

    async def diff() -> list[Any]:
        engine = create_async_engine(db_url)
        try:
            async with engine.connect() as conn:
                return await conn.run_sync(
                    lambda c: compare_metadata(
                        MigrationContext.configure(
                            c, opts={"include_object": only_new, "compare_server_default": True}
                        ),
                        Base.metadata,
                    )
                )
        finally:
            await engine.dispose()

    assert asyncio.run(diff()) == []
    for model in (PrevisitRecord, PrevisitRevision, LookupTicket):
        assert model.__tablename__ in NEW_TABLES


async def _column_types(conn: asyncpg.Connection) -> dict[str, str]:
    rows = await conn.fetch(
        "SELECT column_name, udt_name FROM information_schema.columns"
        " WHERE table_schema = 'public' AND table_name = 'previsit_record'"
    )
    return {r["column_name"]: r["udt_name"] for r in rows}


def test_the_row_has_plain_readable_columns(raw_dsn):
    """Owner decision 8: plain TEXT / JSONB columns, no sealed bytes, no blind index, no wrapped key."""
    types = _run(raw_dsn, _column_types)
    assert types == {
        "id": "uuid",
        "tc": "text",
        "appointment_id": "text",
        "identifiers": "jsonb",
        "visit_date": "date",
        "appointment_time": "time",
        "department": "text",
        "department_code": "text",
        "doctor": "text",
        "previous_context": "jsonb",
        "previous_context_at": "timestamptz",
        "status": "text",
        "revision": "int4",
        "session_id": "uuid",
        "content_json": "jsonb",
        "html": "text",
        "patient_story": "text",
        "patient_story_approved_at": "timestamptz",
        "red": "bool",
        "red_at": "timestamptz",
        # Migration 0027 (owner, site retest 2026-12-22): red / non_red.
        "clinical_severity": "text",
        "research_refs": "jsonb",
        # Migration 0017 (owner decision 99): an acceptance test patient's row.
        "is_test": "bool",
        "created_at": "timestamptz",
        "updated_at": "timestamptz",
        "written_on": "date",
        "written_at": "timestamptz",
        # Migration 0022 (RB-63): complete / incomplete, and where a stopped pre-visit ended.
        "completion": "text",
        "stopped_at": "jsonb",
        # Migration 0028 (the query API): the appointment's identity, and a cancelled appointment.
        "patient_number": "text",
        "doctor_code": "text",
        "branch_code": "text",
        "link_cancelled_at": "timestamptz",
    }


# ---------------------------------------------------------------------------------------------------------
# the row
# ---------------------------------------------------------------------------------------------------------


def test_defaults_of_a_new_row(raw_dsn):
    case = _case()

    async def work(conn: asyncpg.Connection) -> asyncpg.Record:
        row_id = await _empty_row(conn, case)
        return await conn.fetchrow("SELECT * FROM previsit_record WHERE id = $1", row_id)

    row = _run(raw_dsn, work)
    assert row["status"] == "empty"
    assert row["revision"] == 0
    assert row["red"] is False
    assert row["red_at"] is None
    assert json.loads(row["identifiers"]) == {}
    assert row["content_json"] is None and row["html"] is None and row["previous_context"] is None
    assert row["created_at"] is not None and row["updated_at"] is not None


def test_one_row_per_person_and_appointment(raw_dsn):
    case = _case(scenario="multiple")

    async def work(conn: asyncpg.Connection) -> int:
        await _empty_row(conn, case, 0)
        await _empty_row(conn, case, 1)  # another appointment on the same day is another row
        with pytest.raises(asyncpg.UniqueViolationError, match="previsit_one_per_appointment"):
            await _empty_row(conn, case, 0)
        return await conn.fetchval("SELECT count(*) FROM previsit_record WHERE tc = $1", case.person.tc)

    assert _run(raw_dsn, work) == 2


def test_row_checks(raw_dsn):
    case = _case()
    appointment = case.appointments[0].appointment_id

    async def work(conn: asyncpg.Connection) -> None:
        insert = (
            "INSERT INTO previsit_record (tc, appointment_id, visit_date, status) VALUES ($1, $2, $3, $4)"
        )
        for bad_tc in (case.person.tc[:10], case.person.tc + "1", "abcdefghijk", ""):
            with pytest.raises(asyncpg.CheckViolationError):
                await conn.execute(insert, bad_tc, appointment, DAY, "empty")
        with pytest.raises(asyncpg.CheckViolationError):
            await conn.execute(insert, case.person.tc, "", DAY, "empty")
        with pytest.raises(asyncpg.CheckViolationError):
            await conn.execute(insert, case.person.tc, appointment, DAY, "shredded")
        with pytest.raises(asyncpg.CheckViolationError, match="previsit_filled_has_content"):
            await conn.execute(insert, case.person.tc, appointment, DAY, "filled")
        with pytest.raises(asyncpg.CheckViolationError, match="previsit_red_has_time"):
            await conn.execute(
                "INSERT INTO previsit_record (tc, appointment_id, visit_date, red) VALUES ($1, $2, $3, true)",
                case.person.tc,
                appointment,
                DAY,
            )
        assert await conn.fetchval("SELECT count(*) FROM previsit_record") == 0

    _run(raw_dsn, work)


def test_red_is_latched_and_red_at_is_kept(raw_dsn):
    case = _case()

    async def work(conn: asyncpg.Connection) -> None:
        row_id = await _empty_row(conn, case)
        first = dt.datetime(2026, 12, 19, 9, 0, tzinfo=dt.UTC)
        await conn.execute("UPDATE previsit_record SET red = true, red_at = $2 WHERE id = $1", row_id, first)
        with pytest.raises(asyncpg.PostgresError, match="red is latched"):
            await conn.execute("UPDATE previsit_record SET red = false WHERE id = $1", row_id)
        with pytest.raises(asyncpg.PostgresError, match="red is latched"):
            await conn.execute("UPDATE previsit_record SET red = false, red_at = NULL WHERE id = $1", row_id)
        with pytest.raises(asyncpg.PostgresError, match="red is latched"):
            await conn.execute("UPDATE previsit_record SET red = NULL WHERE id = $1", row_id)
        # a later write (an edit, a restart) can neither move nor clear the first time
        later = first + dt.timedelta(hours=2)
        await conn.execute("UPDATE previsit_record SET red = true, red_at = $2 WHERE id = $1", row_id, later)
        await conn.execute(
            "UPDATE previsit_record SET red_at = NULL, status = 'in_progress' WHERE id = $1", row_id
        )
        row = await conn.fetchrow("SELECT red, red_at, status FROM previsit_record WHERE id = $1", row_id)
        assert (row["red"], row["red_at"], row["status"]) == (True, first, "in_progress")

    _run(raw_dsn, work)


def test_clinical_severity_has_two_values_follows_red_and_is_latched(raw_dsn):
    """Migration 0027: ``non_red`` by default, ``red`` with ``red``, never back to ``non_red``; nothing but
    the two values (no green, no yellow)."""
    case = _case()

    async def work(conn: asyncpg.Connection) -> None:
        row_id = await _empty_row(conn, case)
        sev = "SELECT clinical_severity FROM previsit_record WHERE id = $1"
        assert await conn.fetchval(sev, row_id) == "non_red"
        for level in ("YELLOW", "GREEN", "yellow", ""):
            with pytest.raises(asyncpg.PostgresError):
                await conn.execute(
                    "UPDATE previsit_record SET clinical_severity = $2 WHERE id = $1", row_id, level
                )
        first = dt.datetime(2026, 12, 19, 9, 0, tzinfo=dt.UTC)
        await conn.execute("UPDATE previsit_record SET red = true, red_at = $2 WHERE id = $1", row_id, first)
        assert await conn.fetchval(sev, row_id) == "red"
        with pytest.raises(asyncpg.PostgresError, match="clinical_severity is latched"):
            await conn.execute(
                "UPDATE previsit_record SET clinical_severity = 'non_red' WHERE id = $1", row_id
            )
        other = await _empty_row(conn, _case(seed=18))
        await conn.execute("UPDATE previsit_record SET clinical_severity = 'red' WHERE id = $1", other)
        with pytest.raises(asyncpg.PostgresError, match="clinical_severity is latched"):
            await conn.execute(
                "UPDATE previsit_record SET clinical_severity = 'non_red' WHERE id = $1", other
            )
        projection = await conn.fetchval(
            "SELECT data_type FROM information_schema.columns"
            " WHERE table_name = 'session_projection' AND column_name = 'clinical_severity'"
        )
        assert projection == "text"

    _run(raw_dsn, work)


def test_red_may_stay_false_and_updated_at_moves(raw_dsn):
    case = _case()

    async def work(conn: asyncpg.Connection) -> None:
        row_id = await _empty_row(conn, case)
        old = dt.datetime(2020, 1, 1, tzinfo=dt.UTC)
        # even a write that names updated_at gets the time of the write
        await conn.execute(
            "UPDATE previsit_record SET red = false, updated_at = $2, status = 'in_progress', session_id = $3"
            " WHERE id = $1",
            row_id,
            old,
            uuid.uuid4(),
        )
        row = await conn.fetchrow(
            "SELECT red, created_at, updated_at FROM previsit_record WHERE id = $1", row_id
        )
        assert row["red"] is False
        assert row["updated_at"] >= row["created_at"] > old

    _run(raw_dsn, work)


def test_a_filled_row_carries_the_content(raw_dsn):
    case = _case()
    appointment = case.appointments[0]
    identifiers = {"schema": "onvizit.identifiers/1", "appointment_id": appointment.appointment_id}

    async def work(conn: asyncpg.Connection) -> asyncpg.Record:
        row_id = await _empty_row(conn, case)
        await conn.execute(
            "UPDATE previsit_record SET status = 'filled', revision = 1, identifiers = $2::jsonb,"
            " appointment_time = $3, department = $4, department_code = $5, doctor = $6,"
            " content_json = $7::jsonb, html = $8, patient_story = $9, written_on = $10, written_at = now()"
            " WHERE id = $1",
            row_id,
            json.dumps(identifiers),
            dt.time(9, 30),
            appointment.department_name,
            appointment.department_code,
            appointment.doctor_name,
            json.dumps({"frmnewcomplaint": {"complaintdefination": "sentetik"}}),
            "<!doctype html><html><body>sentetik</body></html>",
            "sentetik öykü",
            DAY,
        )
        # the owner's service reads it with plain SQL (contract section 3.5)
        return await conn.fetchrow(
            "SELECT tc, appointment_id, identifiers ->> 'appointment_id' AS from_identifiers, red,"
            " content_json -> 'frmnewcomplaint' ->> 'complaintdefination' AS yakinma, html, written_on"
            " FROM previsit_record WHERE tc = $1 AND visit_date = $2",
            case.person.tc,
            DAY,
        )

    row = _run(raw_dsn, work)
    assert row["tc"] == case.person.tc
    assert row["from_identifiers"] == appointment.appointment_id == row["appointment_id"]
    assert (row["yakinma"], row["red"], row["written_on"]) == ("sentetik", False, DAY)
    assert row["html"].startswith("<!doctype html>")


# ---------------------------------------------------------------------------------------------------------
# revision history
# ---------------------------------------------------------------------------------------------------------


def test_revision_history_is_append_only(raw_dsn):
    case = _case()

    async def work(conn: asyncpg.Connection) -> None:
        row_id = await _empty_row(conn, case)
        await _revision(conn, row_id, 1)
        await _revision(conn, row_id, 2)
        with pytest.raises(asyncpg.UniqueViolationError):
            await _revision(conn, row_id, 2)
        for sql in (
            "UPDATE previsit_revision SET html = ''",
            "UPDATE previsit_revision SET red = true WHERE revision = 1",
            "DELETE FROM previsit_revision",
            "DELETE FROM previsit_revision WHERE revision = 2",
            "TRUNCATE previsit_revision",
            "TRUNCATE previsit_record CASCADE",
        ):
            with pytest.raises(
                asyncpg.InsufficientPrivilegeError, match="append-only table previsit_revision"
            ):
                await conn.execute(sql)
        # the head row cannot be removed from under its history either
        with pytest.raises(asyncpg.ForeignKeyViolationError):
            await conn.execute("DELETE FROM previsit_record WHERE id = $1", row_id)
        assert (
            await conn.fetchval("SELECT count(*) FROM previsit_revision WHERE previsit_id = $1", row_id) == 2
        )

    _run(raw_dsn, work)


def test_revision_checks(raw_dsn):
    case = _case()

    async def work(conn: asyncpg.Connection) -> None:
        row_id = await _empty_row(conn, case)
        with pytest.raises(asyncpg.CheckViolationError):
            await _revision(conn, row_id, 0)
        with pytest.raises(asyncpg.ForeignKeyViolationError):
            await _revision(conn, uuid.uuid4(), 1)
        with pytest.raises(asyncpg.CheckViolationError):
            await conn.execute(
                "INSERT INTO previsit_revision (previsit_id, revision, session_id, change_kind, content_json,"
                " html, red, content_sha256, written_on, written_at)"
                " VALUES ($1, 1, $2, 'other', '{}'::jsonb, '', false, repeat('0', 64), $3, now())",
                row_id,
                uuid.uuid4(),
                DAY,
            )
        await _revision(conn, row_id, 1)
        parts = await conn.fetchval(
            "SELECT changed_parts FROM previsit_revision WHERE previsit_id = $1", row_id
        )
        assert parts == []

    _run(raw_dsn, work)


# ---------------------------------------------------------------------------------------------------------
# lookup ticket
# ---------------------------------------------------------------------------------------------------------


def test_lookup_ticket_sweep_removes_only_expired_tickets(raw_dsn):
    case = _case()

    async def work(conn: asyncpg.Connection) -> None:
        live, expired = uuid.uuid4(), uuid.uuid4()
        insert = (
            "INSERT INTO lookup_ticket (id, kiosk_id, tc, result, expires_at)"
            " VALUES ($1, 'kiosk-1', $2, $3, $4)"
        )
        now = dt.datetime.now(dt.UTC)
        await conn.execute(insert, live, case.person.tc, "{}", now + dt.timedelta(minutes=5))
        await conn.execute(insert, expired, case.person.tc, "{}", now - dt.timedelta(seconds=1))
        row_id = await _empty_row(conn, case)
        assert await conn.fetchval("SELECT onvizit_sweep_lookup_tickets()") == 1
        assert await conn.fetchval("SELECT onvizit_sweep_lookup_tickets()") == 0
        assert [r["id"] for r in await conn.fetch("SELECT id FROM lookup_ticket")] == [live]
        # the sweep is for tickets only: the pre-visit row is kept
        assert await conn.fetchval("SELECT count(*) FROM previsit_record WHERE id = $1", row_id) == 1
        index = await conn.fetchval(
            "SELECT indexdef FROM pg_indexes WHERE indexname = 'lookup_ticket_expiry'"
        )
        assert "(expires_at)" in index

    _run(raw_dsn, work)


def test_nothing_in_the_database_cleans_the_row_automatically(raw_dsn):
    """Owner decision: the row is kept. No function or trigger of this migration deletes from it."""

    async def work(conn: asyncpg.Connection) -> list[str]:
        rows = await conn.fetch(
            "SELECT pg_get_functiondef(p.oid) AS src FROM pg_proc p"
            " JOIN pg_namespace n ON n.oid = p.pronamespace"
            " WHERE n.nspname = 'public' AND p.prokind = 'f'"
        )
        return [r["src"] for r in rows]

    for source in _run(raw_dsn, work):
        assert not re.search(r"(DELETE\s+FROM|TRUNCATE)\s+(ONLY\s+)?previsit_", source, re.IGNORECASE)


# ---------------------------------------------------------------------------------------------------------
# optional roles for the owner's service (scripts/sql/previsit_roles.sql)
# ---------------------------------------------------------------------------------------------------------


def _roles_sql(suffix: str) -> tuple[str, str, str]:
    """The script with test-only role names: roles are cluster-wide and this PostgreSQL is shared."""
    reader, writer = f"onvizit_previsit_reader_{suffix}", f"onvizit_context_writer_{suffix}"
    sql = ROLES_SQL.read_text(encoding="utf-8")
    assert "onvizit_previsit_reader" in sql and "onvizit_context_writer" in sql
    sql = sql.replace("onvizit_previsit_reader", reader).replace("onvizit_context_writer", writer)
    return sql, reader, writer


async def _drop_roles(*roles: str) -> None:
    for role in roles:
        await _admin(f"DROP ROLE IF EXISTS {role}")


CONTEXT_UPSERT = """
INSERT INTO previsit_record (tc, appointment_id, visit_date, previous_context, previous_context_at)
VALUES ($1, $2, $3, $4::jsonb, now())
ON CONFLICT (tc, appointment_id) DO UPDATE
SET previous_context = EXCLUDED.previous_context,
    previous_context_at = EXCLUDED.previous_context_at
"""


def test_roles_script_is_plain_sql_without_secrets():
    sql = ROLES_SQL.read_text(encoding="utf-8")
    assert "NOLOGIN" in sql
    assert not re.search(r"^\s*\\", sql, re.MULTILINE), "no psql meta-commands: any SQL client can run it"
    assert not re.search(r"PASSWORD\s+'", sql, re.IGNORECASE)
    assert not re.search(r"\b\d{1,3}(\.\d{1,3}){3}\b", sql)


def test_owner_service_roles(db_name, raw_dsn):
    suffix = uuid.uuid4().hex[:10]
    sql, reader, writer = _roles_sql(suffix)
    case = _case(scenario="multiple")
    first, second = (a.appointment_id for a in case.appointments[:2])
    context = json.dumps({"schema": "onvizit.prev-context/1", "free_text": "sentetik bağlam"})
    denied = pytest.raises(asyncpg.InsufficientPrivilegeError, match="permission denied")

    async def work(conn: asyncpg.Connection) -> None:
        await conn.execute(sql)
        await conn.execute(sql)  # running it again changes nothing and does not fail
        booth_row = await conn.fetchval(
            "INSERT INTO previsit_record (tc, appointment_id, visit_date, status, session_id)"
            " VALUES ($1, $2, $3, 'in_progress', $4) RETURNING id",
            case.person.tc,
            first,
            DAY,
            uuid.uuid4(),
        )
        await _revision(conn, booth_row, 1)
        login = await conn.fetch(
            "SELECT rolname FROM pg_roles WHERE rolname = ANY($1) AND rolcanlogin", [reader, writer]
        )
        assert login == []

        # --- the context writer ---
        await conn.execute(f"SET ROLE {writer}")
        await conn.execute(CONTEXT_UPSERT, case.person.tc, first, DAY, context)  # existing row: context only
        await conn.execute(CONTEXT_UPSERT, case.person.tc, second, DAY, context)  # new row: created empty
        await conn.execute(
            "UPDATE previsit_record SET previous_context = $2::jsonb, previous_context_at = now()"
            " WHERE tc = $1",
            case.person.tc,
            context,
        )
        seen = await conn.fetch(
            "SELECT appointment_id, status, previous_context FROM previsit_record WHERE tc = $1",
            case.person.tc,
        )
        assert {r["appointment_id"]: r["status"] for r in seen} == {first: "in_progress", second: "empty"}
        for statement in (
            "UPDATE previsit_record SET content_json = '{}'::jsonb",
            "UPDATE previsit_record SET red = true, red_at = now()",
            "UPDATE previsit_record SET red = false",
            "UPDATE previsit_record SET html = 'x'",
            "UPDATE previsit_record SET status = 'filled'",
            "UPDATE previsit_record SET tc = tc",
            "UPDATE previsit_record SET identifiers = '{}'::jsonb",
            "UPDATE previsit_record SET patient_story = 'x'",
            "DELETE FROM previsit_record",
            "TRUNCATE previsit_record CASCADE",
            "SELECT content_json FROM previsit_record",
            "SELECT html FROM previsit_record",
            "SELECT * FROM previsit_record",
            "SELECT * FROM previsit_revision",
            "SELECT * FROM lookup_ticket",
            "SELECT count(*) FROM events",
            "SELECT onvizit_sweep_lookup_tickets()",
        ):
            with denied:
                await conn.execute(statement)
        for column in ("status", "red", "content_json", "html", "revision", "identifiers"):
            value = {"status": "'filled'", "red": "false", "revision": "1"}.get(column, "'{}'")
            with denied:
                await conn.execute(
                    f"INSERT INTO previsit_record (tc, appointment_id, visit_date, {column})"  # noqa: S608
                    f" VALUES ($1, 'RX', $2, {value})",
                    case.person.tc,
                    DAY,
                )
        await conn.execute("RESET ROLE")

        # the booth's own columns are as they were
        row = await conn.fetchrow("SELECT * FROM previsit_record WHERE id = $1", booth_row)
        assert (row["status"], row["red"], row["content_json"], row["html"]) == (
            "in_progress",
            False,
            None,
            None,
        )
        assert json.loads(row["previous_context"]) == json.loads(context)
        assert row["previous_context_at"] is not None

        # --- the reader ---
        await conn.execute(f"SET ROLE {reader}")
        assert await conn.fetchval("SELECT count(*) FROM previsit_record WHERE tc = $1", case.person.tc) == 2
        history = await conn.fetch(
            "SELECT r.revision, r.change_kind FROM previsit_revision r JOIN previsit_record p"
            " ON p.id = r.previsit_id WHERE p.tc = $1 AND p.appointment_id = $2 ORDER BY r.revision",
            case.person.tc,
            first,
        )
        assert [(r["revision"], r["change_kind"]) for r in history] == [(1, "initial")]
        for statement in (
            "UPDATE previsit_record SET previous_context = '{}'::jsonb",
            "UPDATE previsit_record SET red = true, red_at = now()",
            "DELETE FROM previsit_record",
            "TRUNCATE previsit_record CASCADE",
            "UPDATE previsit_revision SET html = ''",
            "DELETE FROM previsit_revision",
            "SELECT * FROM lookup_ticket",
            "SELECT count(*) FROM events",
            "SELECT count(*) FROM pii_vault",
            "SELECT onvizit_sweep_lookup_tickets()",
        ):
            with denied:
                await conn.execute(statement)
        with denied:
            await conn.execute(CONTEXT_UPSERT, case.person.tc, "RY", DAY, context)
        with denied:
            await _revision(conn, booth_row, 2)
        await conn.execute("RESET ROLE")

    try:
        _run(raw_dsn, work)
    finally:
        # the grants live in this test's database: drop it first, then the two roles this test created
        asyncio.run(_admin(f"DROP DATABASE IF EXISTS {db_name} WITH (FORCE)"))
        asyncio.run(_drop_roles(reader, writer))


def test_roles_script_skips_when_the_user_may_not_create_roles():
    suffix = uuid.uuid4().hex[:10]
    sql, reader, writer = _roles_sql(suffix)
    role, db, pw = f"onvizit_rb17_{suffix}", f"onvizit_rb17_{suffix}", f"pw{suffix}"
    host = ADMIN_DSN.split("@", 1)[1].rsplit("/", 1)[0]
    dsn = f"postgresql://{role}:{pw}@{host}/{db}"
    notices: list[str] = []

    async def work() -> list[str]:
        await _admin(f"CREATE ROLE {role} LOGIN PASSWORD '{pw}'")
        await _admin(f"CREATE DATABASE {db} OWNER {role}")
        # the pod's shape: the provided, unprivileged user owns the database and runs the migrations
        await asyncio.to_thread(upgrade_head, dsn.replace("postgresql://", "postgresql+asyncpg://", 1))
        conn = await asyncpg.connect(dsn)
        try:
            conn.add_log_listener(
                lambda _c, message: notices.append(f"{message.severity}: {message.message}")
            )
            await conn.execute(sql)  # must not raise
            rows = await conn.fetch("SELECT rolname FROM pg_roles WHERE rolname = ANY($1)", [reader, writer])
            return [r["rolname"] for r in rows]
        finally:
            await conn.close()

    try:
        assert asyncio.run(work()) == []
    finally:
        asyncio.run(_admin(f"DROP DATABASE IF EXISTS {db} WITH (FORCE)"))
        asyncio.run(_drop_roles(reader, writer, role))
    text = "\n".join(notices)
    assert "skipped" in text and "CREATEROLE" in text, text


def test_roles_script_says_so_when_the_migration_has_not_run(db_url, raw_dsn):
    suffix = uuid.uuid4().hex[:10]
    sql, reader, writer = _roles_sql(suffix)
    command.downgrade(alembic_config(db_url), "0007")
    notices: list[str] = []

    async def work(conn: asyncpg.Connection) -> list[str]:
        conn.add_log_listener(lambda _c, message: notices.append(message.message))
        await conn.execute(sql)
        rows = await conn.fetch("SELECT rolname FROM pg_roles WHERE rolname = ANY($1)", [reader, writer])
        return [r["rolname"] for r in rows]

    try:
        assert _run(raw_dsn, work) == []
    finally:
        asyncio.run(_drop_roles(reader, writer))
    assert "skipped" in "\n".join(notices) and "0008" in "\n".join(notices)


# ---------------------------------------------------------------------------------------------------------
# privacy: nothing identifying reaches the logs
# ---------------------------------------------------------------------------------------------------------


def test_logs_hold_neither_the_number_nor_the_test_name(db_url, raw_dsn, caplog):
    caplog.set_level(logging.DEBUG)
    case = _case(seed=99)
    person = case.person
    cfg = alembic_config(db_url)

    async def work(conn: asyncpg.Connection) -> None:
        row_id = await _empty_row(conn, case)
        await conn.execute(
            "UPDATE previsit_record SET identifiers = $2::jsonb, red = true, red_at = now() WHERE id = $1",
            row_id,
            json.dumps({"patient": {"first_name": person.first_name, "last_name": person.last_name}}),
        )
        await _revision(conn, row_id)
        await conn.execute(
            "INSERT INTO lookup_ticket (id, kiosk_id, tc, result, expires_at)"
            " VALUES ($1, 'k', $2, '{}', now())",
            uuid.uuid4(),
            person.tc,
        )
        with pytest.raises(asyncpg.UniqueViolationError):
            await _empty_row(conn, case)
        with pytest.raises(asyncpg.PostgresError) as latched:
            await conn.execute("UPDATE previsit_record SET red = false WHERE id = $1", row_id)
        with pytest.raises(asyncpg.PostgresError) as frozen:
            await conn.execute("UPDATE previsit_revision SET html = 'x' WHERE previsit_id = $1", row_id)
        # what the two triggers say names no person and no value of the row
        for error in (latched.value, frozen.value):
            said = " ".join(str(v) for v in error.as_dict().values())
            assert person.tc not in said and person.last_name not in said
        await conn.execute("SELECT onvizit_sweep_lookup_tickets()")

    _run(raw_dsn, work)
    with pytest.raises(InvalidTc):
        validate(person.tc[:10] + str((int(person.tc[10]) + 1) % 10))
    # the revision cannot be downgraded away while it holds history: the history is removed with the table
    command.downgrade(cfg, "0007")
    command.upgrade(cfg, "head")
    logged = caplog.text
    assert person.tc not in logged
    assert person.last_name not in logged and person.first_name not in logged
    assert person.tc[:9] not in logged
