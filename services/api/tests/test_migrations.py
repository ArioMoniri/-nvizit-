"""Alembic migrations round-trip on PostgreSQL 16."""

from __future__ import annotations

import asyncio

import asyncpg
import pytest
from alembic import command

from onvizit_api import migrate
from onvizit_api.db import alembic_config

pytestmark = pytest.mark.integration


async def _tables(dsn: str) -> set[str]:
    conn = await asyncpg.connect(dsn)
    try:
        rows = await conn.fetch("SELECT tablename FROM pg_tables WHERE schemaname='public'")
    finally:
        await conn.close()
    return {r["tablename"] for r in rows}


def test_downgrade_and_upgrade(db_url, raw_dsn, monkeypatch):
    cfg = alembic_config(db_url)
    command.downgrade(cfg, "base")
    assert asyncio.run(_tables(raw_dsn)) == {"alembic_version"}
    monkeypatch.setenv("ONVIZIT_DATABASE_URL", db_url)
    from onvizit_api.config import get_settings

    get_settings.cache_clear()
    try:
        assert migrate.main() == 0
    finally:
        get_settings.cache_clear()
    tables = asyncio.run(_tables(raw_dsn))
    assert {"events", "audit_log", "consent_ledger", "intake_recordings", "research_records"} <= tables
    assert "export_grants" not in tables
    command.downgrade(cfg, "0002")
    assert "export_grants" in asyncio.run(_tables(raw_dsn))
    command.upgrade(cfg, "head")


async def _language_columns(dsn: str) -> set[str]:
    conn = await asyncpg.connect(dsn)
    try:
        rows = await conn.fetch(
            "SELECT table_name FROM information_schema.columns"
            " WHERE table_schema='public' AND column_name='language'"
        )
    finally:
        await conn.close()
    return {r["table_name"] for r in rows}


def test_0004_session_language_round_trip(db_url, raw_dsn):
    cfg = alembic_config(db_url)
    wanted = {"session_projection", "intake_recordings", "research_records"}
    assert wanted <= asyncio.run(_language_columns(raw_dsn))
    command.downgrade(cfg, "0003")
    assert not wanted & asyncio.run(_language_columns(raw_dsn))
    command.upgrade(cfg, "head")
    assert wanted <= asyncio.run(_language_columns(raw_dsn))


async def _scope_check(dsn: str) -> str:
    conn = await asyncpg.connect(dsn)
    try:
        return await conn.fetchval(
            "SELECT pg_get_constraintdef(oid) FROM pg_constraint WHERE conname = 'consent_ledger_scope_check'"
        )
    finally:
        await conn.close()


def test_0005_research_passage_scope_round_trip(db_url, raw_dsn):
    cfg = alembic_config(db_url)
    assert "research_passage" in asyncio.run(_scope_check(raw_dsn))
    command.downgrade(cfg, "0004")
    assert "research_passage" not in asyncio.run(_scope_check(raw_dsn))
    command.upgrade(cfg, "head")
    assert "research_passage" in asyncio.run(_scope_check(raw_dsn))


#: Tables that are write-once at the database (WORM): triggers refuse UPDATE, DELETE and TRUNCATE, and the
#: owner (the role the api and the migrations run as) holds no UPDATE, DELETE or TRUNCATE privilege.
WORM_TABLES = (
    "events",
    "consent_ledger",
    "medlog",
    "audit_log",
    "pii_vault",
    "signed_documents",
    "pack_promotions",
    "recordings",
    "stats_reset",
    "gpu_usage",
    "audit_checkpoints",
    "audit_checkpoint_timestamps",
)


async def _worm_state(dsn: str) -> dict[str, tuple[set[str], set[str]]]:
    """table → (its trigger names, privileges its owner holds)."""
    conn = await asyncpg.connect(dsn)
    try:
        out: dict[str, tuple[set[str], set[str]]] = {}
        for table in WORM_TABLES:
            triggers = await conn.fetch(
                "SELECT tgname FROM pg_trigger WHERE tgrelid = $1::regclass AND NOT tgisinternal", table
            )
            privs = await conn.fetch(
                "SELECT a.privilege_type FROM pg_class c,"
                " aclexplode(coalesce(c.relacl, acldefault('r', c.relowner))) a"
                " WHERE c.oid = $1::regclass AND a.grantee = c.relowner",
                table,
            )
            out[table] = ({r["tgname"] for r in triggers}, {r["privilege_type"] for r in privs})
    finally:
        await conn.close()
    return out


#: Migration 0035 (test-data purge) gives the owner DELETE back on these, once, as a visible step: their
#: append-only trigger refuses every delete but a test-data purge's of a test visit's rows
#: (tests/test_test_data.py, and below as the owning application role).
TEST_PURGE_DELETE = frozenset({"events", "consent_ledger", "pii_vault"})


def test_0007_worm_round_trip(db_url, raw_dsn):
    state = asyncio.run(_worm_state(raw_dsn))
    for table, (triggers, privs) in state.items():
        assert {f"{table}_append_only", f"{table}_no_truncate"} <= triggers, table
        forbidden = {"UPDATE", "TRUNCATE"} | (set() if table in TEST_PURGE_DELETE else {"DELETE"})
        assert not forbidden & privs, table
        assert {"SELECT", "INSERT"} <= privs, table
    cfg = alembic_config(db_url)
    command.downgrade(cfg, "0006")
    tables = asyncio.run(_tables(raw_dsn))
    assert not {"audit_checkpoints", "audit_checkpoint_timestamps"} & tables
    assert "code_hash_scheme" not in asyncio.run(_column_names(raw_dsn, "research_records"))
    command.upgrade(cfg, "head")
    assert "code_hash_scheme" in asyncio.run(_column_names(raw_dsn, "research_records"))


async def _column_names(dsn: str, table: str) -> set[str]:
    conn = await asyncpg.connect(dsn)
    try:
        rows = await conn.fetch(
            "SELECT column_name FROM information_schema.columns"
            " WHERE table_schema='public' AND table_name=$1",
            table,
        )
    finally:
        await conn.close()
    return {r["column_name"] for r in rows}


async def _as_app_role() -> None:
    """Production shape: a non-superuser role owns the database and runs the migrations and the api.
    Even that role cannot change a write-once row: no privilege, and the trigger behind it."""
    import uuid

    from onvizit_api.db import upgrade_head
    from tests.conftest import ADMIN_DSN, _admin

    suffix = uuid.uuid4().hex[:10]
    role, db, pw = f"onvizit_worm_{suffix}", f"onvizit_worm_{suffix}", f"pw{suffix}"
    await _admin(f"CREATE ROLE {role} LOGIN PASSWORD '{pw}'")
    await _admin(f"CREATE DATABASE {db} OWNER {role}")
    host = ADMIN_DSN.split("@", 1)[1].rsplit("/", 1)[0]
    dsn = f"postgresql://{role}:{pw}@{host}/{db}"
    try:
        await asyncio.to_thread(upgrade_head, dsn.replace("postgresql://", "postgresql+asyncpg://", 1))
        conn = await asyncpg.connect(dsn)
        try:
            await conn.execute(
                "INSERT INTO audit_log (stream, actor_sub, actor_realm, action, target_type, target_id,"
                " details, at, prev_hash, hash) VALUES ('admin_audit.v1', 'a', 'ops', 'x.y', 't', '1', '{}',"
                " now(), repeat('0', 64), repeat('1', 64))"
            )
            for sql in ("UPDATE audit_log SET action='z'", "DELETE FROM audit_log", "TRUNCATE audit_log"):
                with pytest.raises(asyncpg.InsufficientPrivilegeError, match="permission denied"):
                    await conn.execute(sql)
            # the owner could grant itself the privilege back: the trigger still refuses
            await conn.execute(f"GRANT UPDATE, DELETE ON audit_log TO {role}")
            with pytest.raises(asyncpg.InsufficientPrivilegeError, match="append-only table audit_log"):
                await conn.execute("UPDATE audit_log SET action='z'")
            assert await conn.fetchval("SELECT count(*) FROM audit_log WHERE action='x.y'") == 1
            # Migration 0035: DELETE on events is the owner's again, but its trigger lets through only a
            # test-data purge of a test visit. A real session's event is refused, the purge setting on or not.
            await conn.execute(
                "INSERT INTO events (session_id, seq, type, payload, at, prev_hash, hash) VALUES"
                " (gen_random_uuid(), 1, 'session_started', '{\"flow\": 2}', now(), repeat('0', 64),"
                " repeat('1', 64))"
            )
            for setting in ("off", "on"):
                async with conn.transaction():
                    await conn.execute("SELECT set_config('onvizit.purge_test_data', $1, true)", setting)
                    with pytest.raises(asyncpg.InsufficientPrivilegeError, match="append-only table events"):
                        await conn.execute("DELETE FROM events")
            assert await conn.fetchval("SELECT count(*) FROM events") == 1
        finally:
            await conn.close()
    finally:
        await _admin(f"DROP DATABASE IF EXISTS {db} WITH (FORCE)")
        await _admin(f"DROP ROLE IF EXISTS {role}")


def test_worm_holds_for_the_owning_application_role():
    asyncio.run(_as_app_role())


async def _seed_levels(dsn: str) -> dict[str, str]:
    """Three projected sessions of before 0027: two of the pod (flow 2, RED and YELLOW), one staff-started."""
    import json
    import uuid

    ids = {"pod_red": str(uuid.uuid4()), "pod_yellow": str(uuid.uuid4()), "cloud": str(uuid.uuid4())}
    conn = await asyncpg.connect(dsn)
    try:
        for name, sid in ids.items():
            payload = {"language": "tr", **({"flow": 2} if name.startswith("pod") else {})}
            await conn.execute(
                "INSERT INTO events (session_id, seq, type, payload, at, prev_hash, hash)"
                " VALUES ($1, 1, 'session_started', $2::jsonb, now(), $3, $4)",
                uuid.UUID(sid), json.dumps(payload), "0" * 64, f"{len(name):064d}",
            )  # fmt: skip
            level = {"pod_red": "RED", "pod_yellow": "YELLOW", "cloud": "YELLOW"}[name]
            await conn.execute(
                "INSERT INTO session_projection (session_id, status, screen, triage_level, red, answered,"
                " estimated_total, progress_fraction, finish_early, furthest_screen, started_at,"
                " last_event_at, resume_until, last_seq, language)"
                " VALUES ($1, 'completed', 'done', $2, false, 3, 3, 1.0, false, 'done', now(), now(),"
                " now(), 1, 'tr')",
                uuid.UUID(sid), level,
            )  # fmt: skip
    finally:
        await conn.close()
    return ids


async def _levels(dsn: str) -> dict[str, tuple[str | None, str]]:
    conn = await asyncpg.connect(dsn)
    try:
        rows = await conn.fetch("SELECT session_id, triage_level, clinical_severity FROM session_projection")
    finally:
        await conn.close()
    return {str(r["session_id"]): (r["triage_level"], r["clinical_severity"]) for r in rows}


def test_0027a_backfills_the_pods_severity_and_clears_its_levels(db_url, raw_dsn):
    """Owner decision 145: the pod's sessions projected before 0027 (GREEN 20 / YELLOW 3 / RED 2 on the
    hospital server) get ``clinical_severity`` from their level and no level; the cloud's keep theirs."""
    cfg = alembic_config(db_url)
    command.downgrade(cfg, "0027_clinical_severity")
    ids = asyncio.run(_seed_levels(raw_dsn))
    command.upgrade(cfg, "head")
    found = asyncio.run(_levels(raw_dsn))
    assert found[ids["pod_red"]] == (None, "red")
    assert found[ids["pod_yellow"]] == (None, "non_red")
    assert found[ids["cloud"]] == ("YELLOW", "non_red")
    pod = [found[ids["pod_red"]], found[ids["pod_yellow"]]]
    assert not any(level in ("GREEN", "YELLOW") for level, _ in pod)


async def _stamp_only(dsn: str, revision: str) -> None:
    """The pod's ``alembic_version``: one row, the kit line's last revision."""
    conn = await asyncpg.connect(dsn)
    try:
        await conn.execute("DELETE FROM alembic_version")
        await conn.execute("INSERT INTO alembic_version (version_num) VALUES ($1)", revision)
    finally:
        await conn.close()


async def _versions(dsn: str) -> set[str]:
    conn = await asyncpg.connect(dsn)
    try:
        return {r["version_num"] for r in await conn.fetch("SELECT version_num FROM alembic_version")}
    finally:
        await conn.close()


async def _severity_checks(dsn: str) -> dict[str, int]:
    conn = await asyncpg.connect(dsn)
    try:
        rows = await conn.fetch(
            "SELECT conrelid::regclass::text AS t, count(*) AS n FROM pg_constraint"
            " WHERE contype = 'c' AND pg_get_constraintdef(oid) LIKE '%clinical_severity%' GROUP BY 1"
        )
    finally:
        await conn.close()
    return {r["t"]: r["n"] for r in rows}


async def _red_not_latched(dsn: str) -> int:
    """Rows with ``red`` whose ``clinical_severity`` is not ``red``, on both tables (must be none)."""
    conn = await asyncpg.connect(dsn)
    try:
        return await conn.fetchval(
            "SELECT (SELECT count(*) FROM previsit_record WHERE red AND clinical_severity <> 'red')"
            " + (SELECT count(*) FROM session_projection WHERE red AND clinical_severity <> 'red')"
        )
    finally:
        await conn.close()


@pytest.mark.parametrize("kit_head", ["0035_test_data_purge", "0035a_is_test_fixed"])
def test_a_kit_line_pod_upgrades_to_head(db_url, raw_dsn, kit_head):
    """The hospital pod runs the kit-3f line: 0026 -> 0027 -> 0027a -> 0034 -> 0035 -> 0035a, stamped with
    one row. The train has 0034 and 0035 after 0026, so from that row alembic runs 0027, 0027a and 0034
    again: the upgrade to head must pass, add nothing twice and leave the pod's rows as they were."""
    from alembic.script import ScriptDirectory

    cfg = alembic_config(db_url)
    command.downgrade(cfg, "0026_department_services")
    ids = asyncio.run(_seed_levels(raw_dsn))
    # The kit line's order, each step on the schema the previous one left.
    command.upgrade(cfg, "0027a_backfill_severity")
    command.upgrade(cfg, "0034_kiosk_errors")
    command.upgrade(cfg, kit_head)
    asyncio.run(_stamp_only(raw_dsn, kit_head))
    before = asyncio.run(_levels(raw_dsn))
    assert before[ids["pod_red"]] == (None, "red")
    assert before[ids["pod_yellow"]] == (None, "non_red")

    command.upgrade(cfg, "head")

    assert asyncio.run(_versions(raw_dsn)) == {ScriptDirectory.from_config(cfg).get_current_head()}
    assert asyncio.run(_levels(raw_dsn)) == before
    assert {"kiosk_error", "purged_event", "purged_revision"} <= asyncio.run(_tables(raw_dsn))
    assert asyncio.run(_severity_checks(raw_dsn)) == {"previsit_record": 1, "session_projection": 1}
    assert asyncio.run(_red_not_latched(raw_dsn)) == 0
