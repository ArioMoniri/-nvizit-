from __future__ import annotations

import asyncio
import base64
import os
import uuid
from collections.abc import AsyncIterator, Iterator
from typing import Any

import asyncpg
import httpx
import pytest
import pytest_asyncio

from onvizit_api.app import create_app
from onvizit_api.config import Settings
from onvizit_api.db import upgrade_head
from tests.engine_double import ProtocolEngineDouble, RegistryDouble
from tests.stubs import ISSUER_BASE, InferenceDouble, IssuerDouble, network

ADMIN_DSN = os.environ.get("ONVIZIT_TEST_PG", "postgresql://postgres:onvizit_test@127.0.0.1:55433/postgres")
TEMPLATE = f"onvizit_tmpl_{os.getpid()}"
KEK = base64.b64encode(b"k" * 32).decode()
SIGNING_SEED = base64.b64encode(b"s" * 32).decode()
INTERNAL_TOKEN = "internal-test-token"


def _dsn(db: str) -> str:
    return ADMIN_DSN.rsplit("/", 1)[0] + f"/{db}"


def _sa_url(db: str) -> str:
    return _dsn(db).replace("postgresql://", "postgresql+asyncpg://", 1)


async def _admin(sql: str) -> None:
    conn = await asyncpg.connect(ADMIN_DSN)
    try:
        await conn.execute(sql)
    finally:
        await conn.close()


@pytest.fixture(scope="session")
def template_db() -> Iterator[str]:
    asyncio.run(_admin(f"DROP DATABASE IF EXISTS {TEMPLATE} WITH (FORCE)"))
    asyncio.run(_admin(f"CREATE DATABASE {TEMPLATE}"))
    upgrade_head(_sa_url(TEMPLATE))
    yield TEMPLATE
    asyncio.run(_admin(f"DROP DATABASE IF EXISTS {TEMPLATE} WITH (FORCE)"))


@pytest.fixture
def db_name(template_db: str) -> Iterator[str]:
    name = f"onvizit_t_{uuid.uuid4().hex[:12]}"
    asyncio.run(_admin(f"CREATE DATABASE {name} TEMPLATE {template_db}"))
    yield name
    asyncio.run(_admin(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))


@pytest.fixture
def db_url(db_name: str) -> str:
    return _sa_url(db_name)


@pytest.fixture
def raw_dsn(db_name: str) -> str:
    return _dsn(db_name)


@pytest.fixture
def issuer() -> IssuerDouble:
    return IssuerDouble()


@pytest.fixture
def inference() -> InferenceDouble:
    return InferenceDouble()


def make_settings(db_url: str, tmp_path: Any, **overrides: Any) -> Settings:
    values: dict[str, Any] = dict(
        env="test",
        database_url=db_url,
        vault_backend="local",
        local_kek_b64=KEK,
        local_signing_key_b64=SIGNING_SEED,
        storage_backend="filesystem",
        storage_root=str(tmp_path / "objects"),
        internal_token=INTERNAL_TOKEN,
        inference_url="http://inference.test",
        inference_token="inf",
        oidc_booth_issuer=f"{ISSUER_BASE}/booth",
        oidc_ops_issuer=f"{ISSUER_BASE}/ops",
    )
    values.update(overrides)
    return Settings(**values)


@pytest_asyncio.fixture
async def app_factory(db_url: str, tmp_path: Any, issuer: IssuerDouble, inference: InferenceDouble):
    created: list[Any] = []

    def factory(**overrides: Any):
        net = network(issuer, inference)
        app = create_app(
            make_settings(db_url, tmp_path, **overrides),
            engine=ProtocolEngineDouble(),
            registry=RegistryDouble(),
            http_client=net,
            telemetry=False,
        )
        created.append((app, net))
        return app

    yield factory
    for app, net in created:
        await app.state.services.db_engine.dispose()
        await net.aclose()


@pytest_asyncio.fixture
async def app(app_factory):
    return app_factory()


def client_for(app: Any) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="https://testserver")


@pytest_asyncio.fixture
async def client(app) -> AsyncIterator[httpx.AsyncClient]:
    async with client_for(app) as c:
        yield c


@pytest.fixture
def staff_headers(issuer: IssuerDouble) -> dict[str, str]:
    return {"Authorization": f"Bearer {issuer.token('booth', 'staff-1', ['booth_staff'])}"}


def ops_headers(
    issuer: IssuerDouble, sub: str, roles: list[str], cred: str | None = "cred-a"
) -> dict[str, str]:
    return {
        "Authorization": f"Bearer {issuer.token('ops', sub, roles, cred_id=cred)}",
        "X-Internal-Token": INTERNAL_TOKEN,
    }


INTERNAL = {"X-Internal-Token": INTERNAL_TOKEN}
