"""Keycloak OIDC bearer-token validation with a per-realm JWKS cache, and role checks."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Any

import httpx
import jwt
from jwt import PyJWK
from onvizit_obs import SafeError

from onvizit_api.metrics import AUTH_FAILURES

ALGORITHMS = ["RS256", "RS384", "RS512", "ES256", "ES384", "PS256"]


@dataclass(frozen=True)
class Principal:
    sub: str
    realm: str
    roles: frozenset[str]
    amr: tuple[str, ...] = ()
    acr: str | None = None
    credential_id: str | None = None
    claims: dict[str, Any] = field(default_factory=dict, compare=False, repr=False)

    def assertion(self) -> dict[str, Any]:
        """Identity-and-authenticator assertion written to admin_audit (no names)."""
        return {
            "sub": self.sub,
            "realm": self.realm,
            "amr": list(self.amr),
            "acr": self.acr,
            "credential_id": self.credential_id,
            "iat": self.claims.get("iat"),
            "jti": self.claims.get("jti"),
        }


def unauthorized(code: str = "unauthorized") -> SafeError:
    return SafeError(
        code, "Oturum açmanız gerekiyor.", status_code=401, headers={"WWW-Authenticate": "Bearer"}
    )


def forbidden(code: str = "forbidden") -> SafeError:
    return SafeError(code, "Bu işlem için yetkiniz yok.", status_code=403)


class JwksCache:
    """Fetches ``<issuer>/.well-known/openid-configuration`` → ``jwks_uri`` and caches keys by kid."""

    def __init__(
        self, issuer: str, client: httpx.AsyncClient, ttl_s: int = 300, min_refresh_s: int = 10
    ) -> None:
        self.issuer = issuer.rstrip("/")
        self._client = client
        self._ttl = ttl_s
        self._min_refresh = min_refresh_s
        self._keys: dict[str, PyJWK] = {}
        self._fetched_at = 0.0
        self._lock = asyncio.Lock()

    async def _refresh(self) -> None:
        conf = await self._client.get(f"{self.issuer}/.well-known/openid-configuration", timeout=5.0)
        conf.raise_for_status()
        jwks = await self._client.get(conf.json()["jwks_uri"], timeout=5.0)
        jwks.raise_for_status()
        keys: dict[str, PyJWK] = {}
        for k in jwks.json().get("keys", []):
            if k.get("use", "sig") != "sig" or "kid" not in k:
                continue
            try:
                keys[k["kid"]] = PyJWK(k)
            except jwt.PyJWTError:
                continue
        self._keys = keys
        self._fetched_at = time.monotonic()

    async def get(self, kid: str) -> PyJWK | None:
        async with self._lock:
            age = time.monotonic() - self._fetched_at
            stale = age > self._ttl
            unknown = kid not in self._keys and age > self._min_refresh
            if stale or unknown:
                await self._refresh()
            return self._keys.get(kid)


class TokenValidator:
    def __init__(
        self,
        issuers: dict[str, str],
        client: httpx.AsyncClient,
        *,
        audience: str | None = None,
        credential_claim: str = "cred_id",
        ttl_s: int = 300,
    ) -> None:
        self.caches = {realm: JwksCache(iss, client, ttl_s) for realm, iss in issuers.items()}
        self.audience = audience
        self.credential_claim = credential_claim

    async def validate(self, token: str, realm: str) -> Principal:
        cache = self.caches.get(realm)
        if cache is None:
            raise unauthorized()
        try:
            header = jwt.get_unverified_header(token)
        except jwt.PyJWTError as exc:
            AUTH_FAILURES.labels(realm=realm, reason="malformed").inc()
            raise unauthorized() from exc
        if header.get("alg") not in ALGORITHMS or "kid" not in header:
            AUTH_FAILURES.labels(realm=realm, reason="alg").inc()
            raise unauthorized()
        try:
            key = await cache.get(header["kid"])
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            AUTH_FAILURES.labels(realm=realm, reason="jwks_unavailable").inc()
            raise SafeError(
                "auth_unavailable", "Kimlik doğrulama şu an yapılamıyor.", status_code=503, retryable=True
            ) from exc
        if key is None:
            AUTH_FAILURES.labels(realm=realm, reason="unknown_kid").inc()
            raise unauthorized()
        try:
            claims = jwt.decode(
                token,
                key=key,
                algorithms=[header["alg"]],
                issuer=cache.issuer,
                audience=self.audience,
                options={"require": ["exp", "iat", "sub"], "verify_aud": self.audience is not None},
                leeway=30,
            )
        except jwt.PyJWTError as exc:
            AUTH_FAILURES.labels(realm=realm, reason="invalid").inc()
            raise unauthorized() from exc
        roles = set(claims.get("realm_access", {}).get("roles", []))
        for client_roles in claims.get("resource_access", {}).values():
            roles.update(client_roles.get("roles", []))
        amr = claims.get("amr") or []
        return Principal(
            sub=str(claims["sub"]),
            realm=realm,
            roles=frozenset(roles),
            amr=tuple(amr) if isinstance(amr, list) else (str(amr),),
            acr=claims.get("acr"),
            credential_id=claims.get(self.credential_claim),
            claims=claims,
        )


def bearer_token(authorization: str | None) -> str:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise unauthorized()
    return authorization.split(" ", 1)[1].strip()
