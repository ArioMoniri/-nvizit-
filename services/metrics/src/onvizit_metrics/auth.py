"""Keycloak `ops` realm JWT validation with WebAuthn enforcement and role checks."""

from __future__ import annotations

import time
from collections.abc import Iterable
from dataclasses import dataclass

import httpx
import jwt

from .config import Settings

OPS_ROLES = frozenset({"platform_operator", "content_author", "content_reviewer", "auditor"})
ALLOWED_ALGS = ["RS256", "ES256", "PS256"]


class AuthError(Exception):
    def __init__(self, status: int, code: str, message_tr: str) -> None:
        super().__init__(code)
        self.status = status
        self.code = code
        self.message_tr = message_tr


@dataclass(frozen=True)
class Principal:
    sub: str
    roles: frozenset[str]
    authenticator: str | None
    token: str

    def has_any(self, roles: Iterable[str]) -> bool:
        return bool(self.roles & set(roles))


class JwksCache:
    def __init__(self, client: httpx.AsyncClient, url: str, ttl_s: float = 300.0) -> None:
        self._client = client
        self._url = url
        self._ttl = ttl_s
        self._keys: dict[str, jwt.PyJWK] = {}
        self._fetched = 0.0

    async def _refresh(self) -> None:
        try:
            r = await self._client.get(self._url)
            r.raise_for_status()
            body = r.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise AuthError(503, "jwks_unavailable", "Kimlik doğrulama anahtarlarına ulaşılamadı.") from exc
        keys = {}
        for k in body.get("keys", []):
            if k.get("use", "sig") != "sig" or "kid" not in k:
                continue
            try:
                keys[k["kid"]] = jwt.PyJWK(k)
            except jwt.PyJWTError:
                continue
        self._keys = keys
        self._fetched = time.monotonic()

    async def key(self, kid: str) -> jwt.PyJWK:
        if kid not in self._keys or time.monotonic() - self._fetched > self._ttl:
            await self._refresh()
        if kid not in self._keys:
            raise AuthError(401, "unknown_key", "Oturum anahtarı tanınmadı.")
        return self._keys[kid]


def _webauthn_ok(claims: dict, settings: Settings) -> bool:
    amr = claims.get("amr") or []
    if isinstance(amr, str):
        amr = [amr]
    acr = claims.get("acr")
    return bool(settings.webauthn_amr & set(amr)) or (acr in settings.webauthn_acr)


async def authenticate(token: str, jwks: JwksCache, settings: Settings) -> Principal:
    try:
        header = jwt.get_unverified_header(token)
    except jwt.PyJWTError as exc:
        raise AuthError(401, "invalid_token", "Oturum geçersiz.") from exc
    if header.get("alg") not in ALLOWED_ALGS or not header.get("kid"):
        raise AuthError(401, "invalid_token", "Oturum geçersiz.")
    key = await jwks.key(header["kid"])
    try:
        claims = jwt.decode(
            token,
            key.key,
            algorithms=ALLOWED_ALGS,
            audience=settings.oidc_audience,
            issuer=settings.oidc_issuer,
            options={"require": ["exp", "iat", "iss", "sub"]},
        )
    except jwt.ExpiredSignatureError as exc:
        raise AuthError(401, "token_expired", "Oturum süresi doldu.") from exc
    except jwt.PyJWTError as exc:
        raise AuthError(401, "invalid_token", "Oturum geçersiz.") from exc
    if not _webauthn_ok(claims, settings):
        raise AuthError(403, "webauthn_required", "Bu konsol yalnızca güvenlik anahtarı ile girişe açıktır.")
    roles = frozenset(claims.get("realm_access", {}).get("roles", [])) & OPS_ROLES
    if not roles:
        raise AuthError(403, "no_ops_role", "Hesabınızın izleme merkezi rolü yok.")
    authenticator = claims.get(settings.authenticator_claim)
    return Principal(sub=claims["sub"], roles=roles, authenticator=authenticator, token=token)
