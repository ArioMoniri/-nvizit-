from __future__ import annotations

import asyncio
import base64
import os
import uuid
from collections.abc import AsyncIterator, Iterator
from pathlib import Path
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

try:
    from onvizit_protocols import registry as _protocol_registry
except ImportError:  # the API's own tests run without the protocols package too
    _protocol_registry = None

# RB-22 follow prompts (owner decision 111) ship signed and on: after a bare story the booth asks prompt 1,
# then prompt 2 after the red flags. Almost every API test drives a story and expects the questions next;
# they test other behaviour, so every PackRegistry.load here (module-level registries included) loads the
# follow prompts off. Tests of the follow prompts take the shipped file with
# ``@pytest.mark.follow_prompts_on`` (the fixture below restores the real loader for them).
_REAL_LOAD_FOLLOW_PROMPTS = None
if _protocol_registry is not None:
    _REAL_LOAD_FOLLOW_PROMPTS = _protocol_registry.load_follow_prompts
    _protocol_registry.load_follow_prompts = lambda _path: None
    # RB-58/59/60 localisation ships signed and on (decision 123), in the cloud and on the pod: the place
    # question would come between the questions of every suite. They test other behaviour, so it loads off
    # here too; the localisation tests take the shipped file (``pod_factory(..., localise=True)``).
    _protocol_registry.load_localisation = lambda _path: None


@pytest.fixture(autouse=True)
def _follow_prompts_switch(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """``@pytest.mark.follow_prompts_on``: PackRegistry.load reads the shipped, signed follow prompts."""
    if _protocol_registry is not None and request.node.get_closest_marker("follow_prompts_on"):
        monkeypatch.setattr(_protocol_registry, "load_follow_prompts", _REAL_LOAD_FOLLOW_PROMPTS)


@pytest.fixture(autouse=True)
def _consent_texts_switch(request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch) -> None:
    """The suites consent with stand-in hashes ("a" * 64) to test other behaviour; the check that a consent
    hash is a text the booth shows (``consent_texts.unknown``) runs for ``@pytest.mark.consent_texts_on``."""
    if not request.node.get_closest_marker("consent_texts_on"):
        from onvizit_api import consent_texts

        monkeypatch.setattr(consent_texts, "unknown", lambda *_args, **_kw: [])


@pytest.fixture(autouse=True)
def _fresh_settings() -> Iterator[None]:
    """``get_settings()`` is cached per process (a CLI run is one process); a test reads it from its own
    environment, never from one an earlier test's command cached (the erase command then built that
    test's storage)."""
    from onvizit_api.config import get_settings

    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


#: What the test resolver answers for a host name (onvizit_obs.onnet): no test ever asks real DNS.
TEST_NAMES = {
    "stt.pod.test": ["10.20.30.40"],
    "appointments.pod.test": ["192.168.10.5", "fd00::5"],
    "model.pod.test": ["127.0.0.1"],
    "public.pod.test": ["203.0.113.7"],
    "moved.pod.test": ["10.0.0.9", "198.51.100.4"],
    "meta.pod.test": ["169.254.169.254"],
}


def test_resolver(host: str) -> list[str]:
    if host not in TEST_NAMES:
        raise OSError("not a test name")
    return list(TEST_NAMES[host])


@pytest.fixture(autouse=True)
def _test_names():
    """Endpoint host names resolve through :data:`TEST_NAMES`; the guard starts empty in every test."""
    from onvizit_obs import onnet

    resolver = onnet.GUARD.resolver
    onnet.GUARD.configure(allowed_hosts=[], resolver=test_resolver)
    onnet.GUARD.forget()
    yield
    onnet.GUARD.configure(allowed_hosts=[], resolver=resolver)
    onnet.GUARD.forget()


ADMIN_DSN = os.environ.get("ONVIZIT_TEST_PG", "postgresql://postgres:onvizit_test@127.0.0.1:55433/postgres")
TEMPLATE = f"onvizit_tmpl_{os.getpid()}"
KEK = base64.b64encode(b"k" * 32).decode()
SIGNING_SEED = base64.b64encode(b"s" * 32).decode()
METRICS_TOKEN = "metrics-test-token"
INFERENCE_TOKEN = "inference-test-token"
WEB_TOKEN = "patient-web-test-token"
INTERNAL_TOKENS = f"metrics={METRICS_TOKEN},inference={INFERENCE_TOKEN},patient-web={WEB_TOKEN}"
INTERNAL_TOKEN = METRICS_TOKEN  # ops role: what services/metrics presents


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
        internal_tokens=INTERNAL_TOKENS,
        inference_url="http://inference.test",
        inference_token="inf",
        oidc_booth_issuer=f"{ISSUER_BASE}/booth",
        oidc_ops_issuer=f"{ISSUER_BASE}/ops",
        oidc_staff_issuer=f"{ISSUER_BASE}/staff",
        keycloak_admin_client_id="onvizit-api-admin",
        keycloak_admin_client_secret="kc-secret",  # noqa: S106
        keycloak_admin_url=ISSUER_BASE.rsplit("/realms", 1)[0],
        phrases_dir=str(Path(__file__).resolve().parents[3] / "content" / "phrases"),
        decision_model=True,
        med_clarify=True,
        ai_status_cache_s=0.0,
        ai_warm_interval_s=0.0,
        audit_checkpoint_interval_s=0.0,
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
        app.state.test_inference = inference
        created.append((app, net))
        return app

    yield factory
    for app, net in created:
        await app.state.services.reply_extractions.close()
        await app.state.services.streamed_turns.close()
        await app.state.services.prefetch.close()
        await app.state.services.db_engine.dispose()
        await net.aclose()


@pytest_asyncio.fixture
async def app(app_factory):
    return app_factory()


@pytest_asyncio.fixture
async def pod_factory(db_url: str, raw_dsn: str, tmp_path: Any, issuer: IssuerDouble):
    """The API in the on-prem profile with the real engine and packs (tests/pod.py)."""
    from tests.pod import pods

    async for make in pods(db_url, raw_dsn, tmp_path, issuer):
        yield make


class DrainingTransport(httpx.ASGITransport):
    """Before each test request, deliver MEDLOG records the inference double queued (the real
    inference service posts them to /internal/medlog right after each lane call), and let the replies'
    model readings that run after their answer was stored (sim review r31 F1), and the story turns' read
    while the booth went on (``ONVIZIT_NARRATIVE_EXTRACTION=streamed``), be applied, as they are on the pod
    while the patient reads the next question. ``drain_replies = False``: a test of that wait."""

    def __init__(self, app: Any, inference: InferenceDouble | None) -> None:
        super().__init__(app=app)
        self.inference = inference
        self.drain_replies = True

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        replies = getattr(getattr(self.app, "state", None), "services", None)
        if self.drain_replies and replies is not None:
            await replies.reply_extractions.drain()
            await replies.streamed_turns.drain()  # booth latency: a story turn's reading, likewise
        if self.inference is not None and self.inference.pending_medlog:
            await self.inference.drain(self._post_medlog)
        return await super().handle_async_request(request)

    async def _post_medlog(self, record: dict[str, Any]) -> None:
        req = httpx.Request(
            "POST",
            "https://testserver/internal/medlog",
            json=record,
            headers={"Authorization": f"Bearer {INFERENCE_TOKEN}"},
        )
        resp = await super().handle_async_request(req)
        await resp.aread()
        assert resp.status_code == 201, resp.status_code


def client_for(app: Any) -> httpx.AsyncClient:
    transport = DrainingTransport(app, getattr(app.state, "test_inference", None))
    return httpx.AsyncClient(transport=transport, base_url="https://testserver")


@pytest_asyncio.fixture
async def client(app) -> AsyncIterator[httpx.AsyncClient]:
    async with client_for(app) as c:
        yield c


@pytest.fixture
def staff_headers(issuer: IssuerDouble) -> dict[str, str]:
    return {"Authorization": f"Bearer {issuer.token('staff', 'staff-1', ['booth_staff'])}"}


def ops_headers(
    issuer: IssuerDouble, sub: str, roles: list[str], cred: str | None = "cred-a"
) -> dict[str, str]:
    """Ops user after a WebAuthn login. Stock Keycloak tokens carry no credential id: the API resolves
    ``cred`` from the (recorded) Keycloak admin API by the token's sid."""
    sid = issuer.login(sub, cred)
    token = issuer.token("ops", sub, roles, acr="webauthn", amr=["pwd", "hwk"], sid=sid)
    return {"Authorization": f"Bearer {token}", "X-Internal-Token": INTERNAL_TOKEN}


INTERNAL = {"X-Internal-Token": INTERNAL_TOKEN}
INFERENCE = {"X-Internal-Token": INFERENCE_TOKEN}
