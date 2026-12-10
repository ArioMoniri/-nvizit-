"""Request-scoped helpers: transactions, principals, booth cookie, internal token."""

from __future__ import annotations

import hmac
import secrets
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import timedelta

from fastapi import Request, Response
from onvizit_obs import SafeError
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api.auth import Principal, bearer_token, forbidden, unauthorized
from onvizit_api.canonical import sha256_hex, utcnow
from onvizit_api.container import Services
from onvizit_api.metrics import BOOTH_COOKIES_EXPIRED
from onvizit_api.models import BoothCookie

COOKIE_NAME = "__Host-onvizit_booth"


def services(request: Request) -> Services:
    return request.app.state.services


@asynccontextmanager
async def tx(request: Request) -> AsyncIterator[AsyncSession]:
    async with services(request).sessionmaker() as db, db.begin():
        yield db


async def principal(request: Request, realm: str, *roles: str) -> Principal:
    token = bearer_token(request.headers.get("authorization"))
    p = await services(request).validator.validate(token, realm)
    if roles and not (p.roles & set(roles)):
        raise forbidden()
    request.state.principal_sub = p.sub
    return p


def require_internal(request: Request) -> None:
    expected = services(request).settings.internal_token
    given = request.headers.get("x-internal-token", "")
    if not expected or not hmac.compare_digest(expected.encode(), given.encode()):
        raise SafeError("unauthorized", "Oturum açmanız gerekiyor.", status_code=401)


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


async def booth_guard(request: Request, session_id: uuid.UUID) -> None:
    """The booth cookie must belong to this session, be live and have been used in the last idle window."""
    token = request.cookies.get(COOKIE_NAME)
    if not token:
        raise unauthorized("booth_cookie_missing")
    svc = services(request)
    async with svc.sessionmaker() as db, db.begin():
        row = (
            await db.execute(
                select(BoothCookie)
                .where(BoothCookie.token_hash == sha256_hex(token.encode()))
                .with_for_update()
            )
        ).scalar_one_or_none()
        if row is None or row.session_id != session_id or row.destroyed_at is not None:
            raise unauthorized("booth_cookie_invalid")
        now = utcnow()
        if now - row.last_seen_at > timedelta(minutes=svc.settings.idle_minutes):
            row.destroyed_at = now
            BOOTH_COOKIES_EXPIRED.labels(reason="idle").inc()
            idle = True
        else:
            row.last_seen_at = now
            idle = False
    if idle:
        raise SafeError(
            "session_idle",
            "Oturum zaman aşımına uğradı.",
            status_code=401,
            headers={"Set-Cookie": f"{COOKIE_NAME}=; Max-Age=0; Path=/; Secure; HttpOnly; SameSite=Strict"},
        )
