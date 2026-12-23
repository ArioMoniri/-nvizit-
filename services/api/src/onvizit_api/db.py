"""Async engine/session factory and migration helper."""

from __future__ import annotations

from alembic import command
from alembic.config import Config
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool


def make_engine(url: str, pool: str = "queue") -> AsyncEngine:
    if pool == "null":
        return create_async_engine(url, poolclass=NullPool)
    return create_async_engine(url, pool_pre_ping=True, pool_size=10, max_overflow=10)


def make_explorer_engine(url: str) -> AsyncEngine:
    """The SQL explorer's pool: its own login, a few connections, nothing shared with the main pool."""
    return create_async_engine(url, pool_pre_ping=True, pool_size=2, max_overflow=2, pool_timeout=10)


def make_sessionmaker(engine: AsyncEngine) -> async_sessionmaker[AsyncSession]:
    return async_sessionmaker(engine, expire_on_commit=False)


def set_alembic_url(cfg: Config, url: str) -> None:
    """Store ``url`` as given. The config store reads '%' as interpolation, and an escaped password
    (``%40`` for '@') is full of them, so each is doubled on the way in and comes back single."""
    cfg.set_main_option("sqlalchemy.url", url.replace("%", "%%"))


def alembic_config(url: str) -> Config:
    cfg = Config()
    cfg.set_main_option("script_location", "onvizit_api:migrations")
    set_alembic_url(cfg, url)
    return cfg


def upgrade_head(url: str) -> None:
    command.upgrade(alembic_config(url), "head")


async def ping(engine: AsyncEngine) -> bool:
    async with engine.connect() as conn:
        await conn.execute(text("SELECT 1"))
    return True
