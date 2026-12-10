"""Request-scoped helpers: transactions, principals, booth cookie, internal token."""

from __future__ import annotations

import hmac
import secrets
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import timedelta

from fastapi import Request, Response, WebSocket
from onvizit_obs import SafeError
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api.auth import Principal, bearer_token, forbidden, unauthorized
from onvizit_api.canonical import sha256_hex, utcnow
from onvizit_api.config import CALLER_ROLES
from onvizit_api.container import Services
from onvizit_api.keycloak_admin import CredentialLookupError
from onvizit_api.metrics import BOOTH_COOKIES_EXPIRED
from onvizit_api.models import BoothCookie

COOKIE_NAME = "__Host-onvizit_booth"


def services(request: Request | WebSocket) -> Services:
    return request.app.state.services


@asynccontextmanager
async def tx(request: Request) -> AsyncIterator[AsyncSession]:
    async with services(request).sessionmaker() as db, db.begin():
        yield db


STAFF_HEADER = "x-staff-authorization"


async def principal(request: Request, realm: str, *roles: str, header: str = "authorization") -> Principal:
    token = bearer_token(request.headers.get(header))
    p = await services(request).validator.validate(token, realm)
    if roles and not (p.roles & set(roles)):
        raise forbidden()
    request.state.principal_sub = p.sub
    return p


async def staff_principal(request: Request, *roles: str) -> Principal:
    """Booth staff: ``X-Staff-Authorization`` (sent by the booth BFF) or, failing that, ``Authorization``."""
    header = STAFF_HEADER if request.headers.get(STAFF_HEADER) else "authorization"
    return await principal(request, "staff", *roles, header=header)


async def strong_ops_principal(request: Request, *roles: str) -> Principal:
    """Ops user authenticated with a hardware key (acr=webauthn, "hwk" in amr), with the WebAuthn
    credential id resolved server-side, for four-eyes requests and approvals."""
    p = await principal(request, "ops", *roles)
    settings = services(request).settings
    if p.acr != settings.ops_required_acr or settings.ops_required_amr not in p.amr:
        raise SafeError("authenticator_required", "Güçlü kimlik doğrulaması gerekiyor.", status_code=403)
    if p.credential_id:
        return p
    resolver = services(request).credentials
    if not resolver.configured:
        raise SafeError("authenticator_unresolved", "Doğrulayıcı belirlenemedi.", status_code=403)
    sid = p.claims.get("sid") or p.claims.get("session_state")
    try:
        found = await resolver.resolve(p.sub, str(sid) if sid else None)
    except CredentialLookupError as exc:
        raise SafeError(
            "auth_unavailable", "Kimlik doğrulama şu an yapılamıyor.", status_code=503, retryable=True
        ) from exc
    if found is None:
        raise SafeError("authenticator_unresolved", "Doğrulayıcı belirlenemedi.", status_code=403)
    return replace(p, credential_id=found.credential_id)


def internal_caller(request: Request) -> str | None:
    """Caller bound to the presented internal token (``X-Onvizit-Internal-Token``, ``X-Internal-Token`` or
    ``Authorization: Bearer``), or None. ``"legacy"`` for the test/dev single shared token."""
    settings = services(request).settings
    scheme, _, value = request.headers.get("authorization", "").partition(" ")
    candidates = [
        request.headers.get("x-onvizit-internal-token", ""),
        request.headers.get("x-internal-token", ""),
        value.strip() if scheme.lower() == "bearer" else "",
    ]
    callers = settings.internal_callers
    for given in filter(None, candidates):
        for token, caller in callers.items():
            if hmac.compare_digest(token.encode(), given.encode()):
                return caller
        if not callers and settings.internal_token:
            if hmac.compare_digest(settings.internal_token.encode(), given.encode()):
                return "legacy"
    return None


def require_internal(request: Request, *roles: str) -> str:
    """The role is bound to the token (``CALLER_ROLES``). ``X-Onvizit-Actor-Role`` grants nothing: if sent it
    must name the token's caller or its role."""
    caller = internal_caller(request)
    if caller is None:
        raise SafeError("unauthorized", "Oturum açmanız gerekiyor.", status_code=401)
    if caller == "legacy":
        return caller
    role = CALLER_ROLES[caller]
    asserted = request.headers.get("x-onvizit-actor-role")
    if (asserted is not None and asserted not in {caller, role}) or (roles and role not in roles):
        raise SafeError("forbidden", "Bu işlem için yetkiniz yok.", status_code=403)
    return role


def set_booth_cookie(response: Response, token: str, secure: bool, max_age_s: int) -> None:
    response.set_cookie(
        COOKIE_NAME, token, max_age=max_age_s, path="/", secure=secure, httponly=True, samesite="strict"
    )


def clear_booth_cookie(response: Response, secure: bool) -> None:
    response.delete_cookie(COOKIE_NAME, path="/", secure=secure, httponly=True, samesite="strict")


async def issue_cookie(db: AsyncSession, session_id: uuid.UUID) -> str:
    now = utcnow()
    await db.execute(
        update(BoothCookie)
        .where(BoothCookie.session_id == session_id, BoothCookie.destroyed_at.is_(None))
        .values(destroyed_at=now)
    )
    token = secrets.token_urlsafe(32)
    db.add(
        BoothCookie(
            token_hash=sha256_hex(token.encode()), session_id=session_id, created_at=now, last_seen_at=now
        )
    )
    await db.flush()
    return token


async def destroy_cookies(db: AsyncSession, session_id: uuid.UUID, reason: str) -> None:
    result = await db.execute(
        update(BoothCookie)
        .where(BoothCookie.session_id == session_id, BoothCookie.destroyed_at.is_(None))
        .values(destroyed_at=utcnow())
    )
    if getattr(result, "rowcount", 0):
        BOOTH_COOKIES_EXPIRED.labels(reason=reason).inc()


async def check_booth_cookie(svc: Services, session_id: uuid.UUID, token: str | None) -> str | None:
    """Returns ``None`` when the cookie is valid for this session, else an error code."""
    if not token:
        return "booth_cookie_missing"
    async with svc.sessionmaker() as db, db.begin():
        row = (
            await db.execute(
                select(BoothCookie)
                .where(BoothCookie.token_hash == sha256_hex(token.encode()))
                .with_for_update()
            )
        ).scalar_one_or_none()
        if row is None or row.session_id != session_id or row.destroyed_at is not None:
            return "booth_cookie_invalid"
        now = utcnow()
        if now - row.last_seen_at > timedelta(minutes=svc.settings.idle_minutes):
            row.destroyed_at = now
            BOOTH_COOKIES_EXPIRED.labels(reason="idle").inc()
            return "session_idle"
        row.last_seen_at = now
    return None


async def booth_guard(request: Request, session_id: uuid.UUID) -> None:
    """The booth cookie must belong to this session, be live and have been used in the last idle window."""
    code = await check_booth_cookie(services(request), session_id, request.cookies.get(COOKIE_NAME))
    if code == "session_idle":
        raise SafeError(
            "session_idle",
            "Oturum zaman aşımına uğradı.",
            status_code=401,
            headers={"Set-Cookie": f"{COOKIE_NAME}=; Max-Age=0; Path=/; Secure; HttpOnly; SameSite=Strict"},
        )
    if code is not None:
        raise unauthorized(code)
