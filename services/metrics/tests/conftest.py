from __future__ import annotations

import time
from datetime import UTC, datetime
from zoneinfo import ZoneInfo

import jwt
import pytest
import respx
from cryptography.hazmat.primitives.asymmetric import rsa
from doubles import API, BUILD_INFO, INFERENCE, ISSUER, JWKS, LOKI, PROM, TEMPO, Upstreams
from fastapi.testclient import TestClient

from onvizit_metrics.app import create_app
from onvizit_metrics.config import Settings

NOW = datetime(2026, 12, 9, 11, 20, 5, tzinfo=UTC)
KID = "ops-test-key"


@pytest.fixture(scope="session")
def signing_key():
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture(scope="session")
def jwks(signing_key):
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(signing_key.public_key(), as_dict=True)
    return {"keys": [{**jwk, "kid": KID, "use": "sig", "alg": "RS256"}]}


@pytest.fixture
def settings() -> Settings:
    return Settings(
        prometheus_url=PROM,
        loki_url=LOKI,
        tempo_url=TEMPO,
        api_url=API,
        inference_url=INFERENCE,
        internal_token="internal-test-token",  # noqa: S106
        build_info_url=BUILD_INFO,
        oidc_issuer=ISSUER,
        oidc_audience="ops-console",
        jwks_url=JWKS,
        webauthn_amr=frozenset({"webauthn", "hwk"}),
        webauthn_acr=frozenset({"webauthn"}),
        authenticator_claim="authenticator_id",
        timezone=ZoneInfo("Europe/Istanbul"),
    )


@pytest.fixture
def make_token(signing_key):
    def _make(
        roles=("platform_operator",), sub="u-ops-2", amr=("webauthn",), authenticator="cred-B", **extra
    ):
        now = int(NOW.timestamp()) if extra.pop("frozen", False) else int(time.time())
        claims = {
            "iss": ISSUER,
            "aud": "ops-console",
            "sub": sub,
            "iat": now,
            "exp": now + 600,
            "amr": list(amr),
            "realm_access": {"roles": list(roles)},
            "authenticator_id": authenticator,
        }
        claims.update(extra)
        claims = {k: v for k, v in claims.items() if v is not None}
        return jwt.encode(claims, signing_key, algorithm="RS256", headers={"kid": extra.get("kid", KID)})

    return _make


@pytest.fixture
def upstreams(jwks):
    with respx.mock(assert_all_called=False) as router:
        yield Upstreams(router, jwks)


@pytest.fixture
def client(settings, upstreams):
    app = create_app(settings, clock=lambda: NOW, telemetry=False)
    with TestClient(app) as c:
        yield c


@pytest.fixture
def auth(make_token):
    def _auth(**kw):
        return {"Authorization": f"Bearer {make_token(**kw)}"}

    return _auth
