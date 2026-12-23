"""RB-07: the api boots in the on-prem profile, in production mode, against PostgreSQL only.

No identity server, no secrets server, no object store and no internet: every socket the process opens
is checked, and the only address allowed is the test database.
"""

from __future__ import annotations

import asyncio
import json
import os
import socket
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
import pytest

from onvizit_api import app as app_module
from onvizit_api.app import create_app
from onvizit_api.config import Settings
from onvizit_api.crypto import open_sealed, seal
from onvizit_api.signing import verify_ed25519
from onvizit_api.storage import EncryptedFilesystemStorage
from tests.conftest import ADMIN_DSN, INTERNAL_TOKENS
from tests.engine_double import ProtocolEngineDouble, RegistryDouble
from tests.test_config_onprem import key_files

pytestmark = pytest.mark.integration


def _refuse(request: httpx.Request) -> httpx.Response:
    raise AssertionError(f"outbound HTTP call in the on-prem profile: {request.url.host}")


@pytest.fixture
def only_postgres(monkeypatch) -> list[Any]:
    """Fail any socket connect that is not the test database; returns the addresses seen."""
    pg = urlsplit(ADMIN_DSN)
    allowed = {(pg.hostname, pg.port or 5432)}
    seen: list[Any] = []
    real = socket.socket.connect

    def connect(self: socket.socket, address: Any) -> Any:
        seen.append(address)
        if not (isinstance(address, tuple) and (address[0], address[1]) in allowed):
            raise AssertionError(f"connection outside PostgreSQL in the on-prem profile: {address!r}")
        return real(self, address)

    monkeypatch.setattr(socket.socket, "connect", connect)
    return seen


@pytest.fixture
def onprem_settings(db_name: str, tmp_path: Path, monkeypatch) -> Settings:
    """Everything from one TOML file plus the database password, as on the pod."""
    key_files(tmp_path)
    pg = urlsplit(ADMIN_DSN)
    config = tmp_path / "onvizit.toml"
    config.write_text(
        f"""
[deployment]
mode = "onprem"
env = "production"
prefix = "{tmp_path}"

[database]
dsn = "postgresql://{pg.username}@{pg.hostname}:{pg.port or 5432}/{db_name}"

[keys]
kek_file = "keys/kek.bin"
signing_key = "keys/signing.pem"

[storage]
objects = "var/objects"

[api]
audit_checkpoint_interval_s = 0
""",
        encoding="utf-8",
    )
    for name in [n for n in os.environ if n.startswith("ONVIZIT_") and n != "ONVIZIT_TEST_PG"]:
        monkeypatch.delenv(name)
    monkeypatch.setenv("ONVIZIT_CONFIG_FILE", str(config))
    monkeypatch.setenv("ONVIZIT_DATABASE_PASSWORD", pg.password or "")
    monkeypatch.setenv("ONVIZIT_INTERNAL_TOKENS", INTERNAL_TOKENS)
    monkeypatch.setenv("ONVIZIT_JOB_STATE_DIR", str(tmp_path / "var" / "run" / "jobs"))

    def no_secrets_server(_: Settings) -> Any:
        raise AssertionError("the on-prem profile must not build a secrets-server client")

    monkeypatch.setattr(app_module, "_openbao_client", no_secrets_server)
    import boto3

    monkeypatch.setattr(boto3, "client", lambda *a, **k: no_secrets_server(None))  # type: ignore[arg-type]
    return Settings()


async def test_api_boots_on_prem_with_only_postgres(onprem_settings, only_postgres, tmp_path):
    s = onprem_settings
    assert (s.env, s.deployment, s.vault_backend, s.storage_backend) == (
        "production",
        "onprem",
        "local",
        "filesystem",
    )
    app = create_app(
        s,
        engine=ProtocolEngineDouble(),
        registry=RegistryDouble(),
        http_client=httpx.AsyncClient(transport=httpx.MockTransport(_refuse)),
        telemetry=False,
    )
    services = app.state.services
    async with app.router.lifespan_context(app):
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://api") as c:
            assert (await c.get("/healthz")).json() == {"status": "ok"}
            ready = await c.get("/readyz")
            assert ready.status_code == 200
            assert ready.json()["checks"] == {"database": True}  # no secrets-server check
            profile = (await c.get("/healthz/profile")).json()
            assert profile["deployment"] == "onprem"
            assert profile["keys"] == "key_files"
            assert profile["storage"] == "encrypted_filesystem"
            assert profile["data_dir_encryption"] in {"encrypted", "not_encrypted", "unknown"}
            assert str(tmp_path) not in str(profile)
            # Routing is in place, and the internal routes stay closed without a token.
            assert (await c.get("/api/v1/booth/departments")).status_code == 200
            assert (await c.get("/internal/ops/funnel")).status_code in {401, 403}
            # No interactive API docs on the pod (issue #401).
            for path in ("/docs", "/redoc", "/openapi.json", "/docs/oauth2-redirect"):
                assert (await c.get(path)).status_code == 404, path
            # The retention rounds leave their last run for `onvizitctl health` (retention.*).
            jobs = tmp_path / "var" / "run" / "jobs"
            for _ in range(100):
                if (jobs / "traces.json").exists() and (jobs / "research.json").exists():
                    break
                await asyncio.sleep(0.1)
            traces_run = json.loads((jobs / "traces.json").read_text())
            assert (traces_run["last_outcome"], traces_run["interval_s"]) == ("ok", 3600), traces_run
            assert traces_run["last_ok_at"] and "last_error" not in traces_run
            assert "scheduled" in json.loads((jobs / "research.json").read_text())

        # Key material from the key files, recordings as sealed files in a plain folder.
        sealed = await seal(services.vault.provider, b"sentetik", b"aad")
        assert await open_sealed(services.vault.provider, sealed, b"aad") == b"sentetik"
        sig, key_id = await services.signer.sign(b"chain-head")
        assert verify_ed25519(await services.signer.public_key(key_id), b"chain-head", sig)
        assert isinstance(services.storage, EncryptedFilesystemStorage)
        await services.storage.put("recordings/s-1/a.webm", b"sentetik-ses", "audio/webm")
        assert await services.storage.get("recordings/s-1/a.webm") == b"sentetik-ses"
        on_disk = (tmp_path / "var" / "objects" / "recordings" / "s-1" / "a.webm").read_bytes()
        assert b"sentetik" not in on_disk

    assert only_postgres, "the database was never reached"


async def test_migrations_run_from_the_same_file(onprem_settings, only_postgres):
    import asyncio

    from onvizit_api.db import upgrade_head

    await asyncio.to_thread(upgrade_head, onprem_settings.database_url)  # already at head: no-op
    assert only_postgres


SPECIAL_PASSWORD = "syn@th%1#/a:b c"  # synthetic; every character here is escaped in a connection string


@pytest.fixture
def special_password_db() -> Any:
    """An empty database owned by a synthetic role whose password needs escaping in a connection string."""
    import asyncio
    import uuid

    from tests.conftest import _admin

    suffix = uuid.uuid4().hex[:12]
    role, name = f"onvizit_r_{suffix}", f"onvizit_p_{suffix}"
    asyncio.run(_admin(f"CREATE ROLE {role} LOGIN PASSWORD '{SPECIAL_PASSWORD}'"))
    asyncio.run(_admin(f"CREATE DATABASE {name} OWNER {role}"))
    yield role, name
    asyncio.run(_admin(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
    asyncio.run(_admin(f"DROP ROLE IF EXISTS {role}"))


def test_migrations_run_with_a_password_that_needs_escaping(special_password_db, monkeypatch):
    """The hospital picks the database password: '@', '%', '#', '/', ':' and a space must all work."""
    import asyncio

    import asyncpg

    from onvizit_api import migrate
    from onvizit_api.config import get_settings
    from onvizit_api.db import make_engine, ping, upgrade_head

    role, name = special_password_db
    pg = urlsplit(ADMIN_DSN)
    for env_name in [n for n in os.environ if n.startswith("ONVIZIT_") and n != "ONVIZIT_TEST_PG"]:
        monkeypatch.delenv(env_name)
    monkeypatch.setenv("ONVIZIT_ENV", "test")
    monkeypatch.setenv("ONVIZIT_DATABASE_URL", f"postgresql://{role}@{pg.hostname}:{pg.port or 5432}/{name}")
    monkeypatch.setenv("ONVIZIT_DATABASE_PASSWORD", SPECIAL_PASSWORD)
    s = Settings()

    async def connects() -> bool:
        engine = make_engine(s.database_url, pool="null")
        try:
            return await ping(engine)
        finally:
            await engine.dispose()

    assert asyncio.run(connects())  # the app's own engine
    upgrade_head(s.database_url)  # an empty database, all the way to head

    async def tables() -> set[str]:
        conn = await asyncpg.connect(
            host=pg.hostname, port=pg.port or 5432, user=role, password=SPECIAL_PASSWORD, database=name
        )
        try:
            rows = await conn.fetch("SELECT tablename FROM pg_tables WHERE schemaname='public'")
        finally:
            await conn.close()
        return {r["tablename"] for r in rows}

    assert {"events", "audit_log", "alembic_version"} <= asyncio.run(tables())

    # `python -m onvizit_api.migrate`, as the pod runs it: settings from the environment.
    get_settings.cache_clear()
    try:
        assert migrate.main() == 0
    finally:
        get_settings.cache_clear()


async def test_the_cloud_and_dev_profiles_keep_the_api_docs(app_factory) -> None:
    """Issue #401: only the on-prem profile turns the interactive docs off; the cloud's contract checks
    (schemathesis on /openapi.json) and development keep them."""
    from tests.conftest import client_for

    app = app_factory()
    assert app.state.services.settings.deployment == "cloud"
    async with client_for(app) as client:
        assert (await client.get("/openapi.json")).json()["info"]["title"] == "Önvizit API"
        assert (await client.get("/docs")).status_code == 200
        assert (await client.get("/redoc")).status_code == 200
