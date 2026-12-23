"""Alembic environment (async, asyncpg)."""

from __future__ import annotations

import asyncio
import os

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from onvizit_api import sql_explorer_views
from onvizit_api.db import set_alembic_url
from onvizit_api.models import Base

config = context.config
target_metadata = Base.metadata

url = config.get_main_option("sqlalchemy.url") or os.environ.get("ONVIZIT_DATABASE_URL")
if not url:
    raise RuntimeError("set ONVIZIT_DATABASE_URL or sqlalchemy.url")
set_alembic_url(config, url)


def run_offline() -> None:
    context.configure(url=url, target_metadata=target_metadata, literal_binds=True)
    with context.begin_transaction():
        context.run_migrations()


def _do_run(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        # The SQL explorer's masked views depend on the tables: they are dropped before the migrations, so
        # a migration may change any column, and made again for the tables of the revision reached.
        sql_explorer_views.drop(connection)
        context.run_migrations()
        sql_explorer_views.rebuild(connection)


async def run_online() -> None:
    engine = async_engine_from_config(
        config.get_section(config.config_ini_section, {}), poolclass=pool.NullPool
    )
    async with engine.connect() as connection:
        await connection.run_sync(_do_run)
    await engine.dispose()


if context.is_offline_mode():
    run_offline()
else:
    existing = config.attributes.get("connection")
    if existing is not None:
        _do_run(existing)
    else:
        asyncio.run(run_online())
