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
