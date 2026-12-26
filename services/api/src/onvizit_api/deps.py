"""Request-scoped helpers: transactions, principals, booth cookie, internal token."""

from __future__ import annotations

import hmac
import ipaddress
import re
import secrets
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import timedelta
from typing import Any

from fastapi import Request, Response, WebSocket
from onvizit_obs import SafeError
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api import local_auth
from onvizit_api.auth import Principal, bearer_token, forbidden, unauthorized
from onvizit_api.canonical import sha256_hex, utcnow
from onvizit_api.config import CALLER_ROLES, Settings
from onvizit_api.container import Services
from onvizit_api.keycloak_admin import CredentialLookupError
from onvizit_api.metrics import BOOTH_COOKIES_EXPIRED
from onvizit_api.models import BoothCookie

COOKIE_NAME = "__Host-onvizit_booth"
#: The booth cookie's name on a plain-HTTP page: a browser refuses a ``__Host-`` cookie without ``Secure``.
PLAIN_COOKIE_NAME = COOKIE_NAME.removeprefix("__Host-")
#: The pod gateway's mark on what reached the booth's plain-HTTP loopback listener: the kiosks' SSH
#: tunnel, where the page is http://localhost (gateway ``proxy.LISTENER_HEADER``).
LISTENER_HEADER = "x-onvizit-listener"
TUNNEL_LISTENER = "loopback-http"
#: The random label the gateway gives each kiosk browser on the tunnel (gateway ``app.KIOSK_COOKIE``).
KIOSK_COOKIE = "onvizit_kiosk"
_KIOSK_LABEL = re.compile(r"^[A-Za-z0-9_-]{16,64}$")


def services(request: Request | WebSocket) -> Services:
    return request.app.state.services


def via_tunnel(conn: Request | WebSocket) -> bool:
    """True for a request the pod's gateway took on its plain-HTTP loopback listener (the kiosk's SSH
    tunnel to http://localhost). Only the gateway on this machine can say so: the mark from any other
    peer, and from a browser (the gateway drops it), counts for nothing."""
    peer = conn.client.host if conn.client else ""
    return _loopback(peer) and conn.headers.get(LISTENER_HEADER) == TUNNEL_LISTENER


def booth_cookie_secure(conn: Request | WebSocket) -> bool:
    """``Secure`` on the booth cookie: as configured, except on the tunnel's http://localhost page, where
    SSH encrypts the way and not every browser keeps a ``Secure`` cookie from an http page."""
    return services(conn).settings.cookie_secure and not via_tunnel(conn)


def booth_cookie_name(secure: bool) -> str:
    return COOKIE_NAME if secure else PLAIN_COOKIE_NAME


def booth_token(conn: Request | WebSocket) -> str | None:
    """The booth cookie this request carries, under the name its page uses."""
    return conn.cookies.get(booth_cookie_name(booth_cookie_secure(conn)))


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
    """``secure`` is :func:`booth_cookie_secure` of the request; it also picks the name."""
    response.set_cookie(
        booth_cookie_name(secure),
        token,
        max_age=max_age_s,
        path="/",
        secure=secure,
        httponly=True,
        samesite="strict",
    )


def clear_booth_cookie(response: Response, secure: bool) -> None:
    response.delete_cookie(
        booth_cookie_name(secure), path="/", secure=secure, httponly=True, samesite="strict"
    )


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


async def end_booth_cookie(db: AsyncSession, token: str | None, reason: str) -> uuid.UUID | None:
    """Destroys every live cookie of the session ``token`` belongs to; the session id, or None when the
    token names no live cookie. Holding the cookie is the right to end it: no other credential is asked."""
    if not token:
        return None
    row = (
        await db.execute(select(BoothCookie).where(BoothCookie.token_hash == sha256_hex(token.encode())))
    ).scalar_one_or_none()
    if row is None or row.destroyed_at is not None:
        return None
    await destroy_cookies(db, row.session_id, reason)
    return row.session_id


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


async def booth_cookie_session(request: Request) -> uuid.UUID:
    """The session of the booth cookie sent, checked as :func:`booth_guard` checks it (live, not idle).
    For the booth's routes that carry no session id (``POST /api/v1/tts``, the clips on the pod)."""
    # C-SIM finding 11: the cookie's name follows the page's scheme (``booth_token``), as every other booth
    # dependency reads it; the ``__Host-`` name alone left a plain-HTTP booth's speech calls at 401.
    token = booth_token(request)
    if not token:
        raise unauthorized("booth_cookie_missing")
    async with services(request).sessionmaker() as db:
        found = (
            await db.execute(
                select(BoothCookie.session_id).where(
                    BoothCookie.token_hash == sha256_hex(token.encode()), BoothCookie.destroyed_at.is_(None)
                )
            )
        ).scalar_one_or_none()
    if found is None:
        raise unauthorized("booth_cookie_invalid")
    await booth_guard(request, found)
    return found


async def booth_guard(request: Request, session_id: uuid.UUID) -> None:
    """The booth cookie must belong to this session, be live and have been used in the last idle window."""
    code = await check_booth_cookie(services(request), session_id, booth_token(request))
    if code == "session_idle":
        secure = booth_cookie_secure(request)
        gone = f"{booth_cookie_name(secure)}=; Max-Age=0; Path=/; {'Secure; ' if secure else ''}HttpOnly"
        raise SafeError(
            "session_idle",
            "Oturum zaman aşımına uğradı.",
            status_code=401,
            headers={"Set-Cookie": f"{gone}; SameSite=Strict"},
        )
    if code is not None:
        raise unauthorized(code)
    # The server's idle window slides with each use (``last_seen_at``); the browser's copy of the cookie
    # must slide with it, or the booth drops the cookie ``idle_minutes`` after the visit began however
    # active the patient is (owner's Chrome visit, 2026-12-24). :class:`BoothCookieSlide` re-sends it, under
    # the name and ``Secure`` flag this page uses (the tunnel's http://localhost page has the plain one).
    token = booth_token(request)
    if token:
        request.state.booth_cookie_refresh = (token, booth_cookie_secure(request))


class BoothCookieSlide:
    """ASGI middleware: a response to a request :func:`booth_guard` accepted carries the booth cookie again
    with a fresh ``Max-Age``, unless the route set or cleared the cookie itself or answered with an error.
    Pure ASGI, so streaming answers (clips) and websockets pass through untouched."""

    def __init__(self, app: Any, *, max_age_s: int) -> None:
        self.app = app
        self.max_age_s = max_age_s

    def _header(self, token: str, secure: bool) -> tuple[bytes, bytes]:
        probe = Response()
        set_booth_cookie(probe, token, secure, self.max_age_s)
        return next((k, v) for k, v in probe.raw_headers if k == b"set-cookie")

    async def __call__(self, scope: Any, receive: Any, send: Any) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        state = scope.setdefault("state", {})
        names = (COOKIE_NAME.encode() + b"=", PLAIN_COOKIE_NAME.encode() + b"=")

        async def send_slid(message: Any) -> None:
            if message["type"] == "http.response.start":
                refresh = state.get("booth_cookie_refresh")
                headers = list(message.get("headers") or [])
                if (
                    refresh
                    and 200 <= message["status"] < 400
                    and not any(k.lower() == b"set-cookie" and v.startswith(names) for k, v in headers)
                ):
                    headers.append(self._header(*refresh))
                    message = {**message, "headers": headers}
            await send(message)

        await self.app(scope, receive, send_slid)


# --- local admin sessions and booth devices (on-prem profile) -----------------------------------------

ADMIN_COOKIE = "__Host-onvizit_admin"
DEVICE_COOKIE = "__Host-onvizit_device"
DEVICE_HEADER = "x-onvizit-device"
CSRF_HEADER = "x-csrf"
SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
DEVICE_COOKIE_MAX_AGE_S = 5 * 365 * 24 * 3600


def _scheme_cookie(
    settings: Settings, name: str, conn: Request | WebSocket | None = None
) -> tuple[str, bool]:
    """Cookie name and ``Secure`` flag for how the panels are served (and, given the request, for the
    page it came from: the kiosk tunnel's http://localhost is plain HTTP). Browsers drop a ``__Host-``
    cookie that is not ``Secure``, so over plain HTTP the bare name is used."""
    if settings.access_scheme == "https" and not (conn is not None and via_tunnel(conn)):
        return name, True
    return name.removeprefix("__Host-"), False


def admin_cookie_name(settings: Settings) -> str:
    return _scheme_cookie(settings, ADMIN_COOKIE)[0]


def set_admin_cookie(response: Response, settings: Settings, token: str) -> None:
    name, secure = _scheme_cookie(settings, ADMIN_COOKIE)
    response.set_cookie(
        name,
        token,
        max_age=settings.admin_session_hours * 3600,
        path="/",
        secure=secure,
        httponly=True,
        samesite="strict",
    )


def clear_admin_cookie(response: Response, settings: Settings) -> None:
    name, secure = _scheme_cookie(settings, ADMIN_COOKIE)
    response.delete_cookie(name, path="/", secure=secure, httponly=True, samesite="strict")


def set_device_cookie(
    response: Response, settings: Settings, token: str, conn: Request | None = None
) -> None:
    name, secure = _scheme_cookie(settings, DEVICE_COOKIE, conn)
    response.set_cookie(
        name,
        token,
        max_age=DEVICE_COOKIE_MAX_AGE_S,
        path="/",
        secure=secure,
        httponly=True,
        samesite="strict",
    )


def _loopback(host: str) -> bool:
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def source_address(request: Request) -> str:
    """The address the request came from. Behind the pod's own gateway (a loopback peer) that is the
    last ``X-Forwarded-For`` entry, the one the gateway wrote; a header from any other peer is ignored."""
    peer = request.client.host if request.client else "unknown"
    if _loopback(peer):
        last = request.headers.get("x-forwarded-for", "").split(",")[-1].strip()
        try:
            return str(ipaddress.ip_address(last))
        except ValueError:
            return peer
    return peer


def check_origin(request: Request) -> None:
    """A state-changing admin request must come from the panel's own pages: ``Origin`` has to be the
    address the request was sent to (the gateway passes ``Host`` on), or one listed in the settings."""
    settings = services(request).settings
    host = request.headers.get("host", "")
    peer = request.client.host if request.client else ""
    if _loopback(peer) and request.headers.get("x-forwarded-host"):
        host = request.headers["x-forwarded-host"].split(",")[-1].strip()
    allowed = {o.strip().rstrip("/").lower() for o in settings.admin_allowed_origins.split(",") if o.strip()}
    if host:
        allowed.add(f"{settings.access_scheme}://{host}".lower())
    if request.headers.get("origin", "").rstrip("/").lower() not in allowed:
        raise SafeError("origin_mismatch", "İstek yönetim panelinden gelmiyor.", status_code=403)


async def admin_session(request: Request, scope: str | None = "full") -> local_auth.SessionInfo:
    """The local admin session of this request. Anything but a read also needs the panel's origin and the
    session's CSRF header. ``scope`` ``full`` refuses a session opened with a one-time password."""
    svc = services(request)
    if svc.local_auth is None:
        raise unauthorized()
    unsafe = request.method not in SAFE_METHODS
    if unsafe:
        check_origin(request)
    token = request.cookies.get(admin_cookie_name(svc.settings))
    if not token:
        raise SafeError("unauthorized", "Oturum açmanız gerekiyor.", status_code=401)
    info = await svc.local_auth.session(token)
    if unsafe:
        given = request.headers.get(CSRF_HEADER, "")
        if not hmac.compare_digest(given.encode(), local_auth.csrf_for(token).encode()):
            raise SafeError("csrf_failed", "İstek doğrulanamadı. Sayfayı yenileyin.", status_code=403)
    if scope is not None and info.scope != scope:
        if scope == "full":
            raise SafeError(
                "password_change_required", "Önce şifrenizi değiştirmeniz gerekiyor.", status_code=403
            )
        raise SafeError("already_enrolled", "İlk giriş adımları tamamlanmış.", status_code=409)
    return info


async def admin_principal(request: Request, *roles: str) -> Principal:
    """The signed-in local admin as the same :class:`Principal` an identity-server token gives (realm
    ``ops``, both factors, one authenticator id per account), so role and approval checks are shared."""
    p = (await admin_session(request)).principal()
    if roles and not (p.roles & set(roles)):
        raise forbidden()
    return p


async def booth_device_guard(request: Request) -> None:
    """With ``booth_require_device_token`` on, a booth route answers only to an enrolled kiosk (its
    cookie, or the ``X-Onvizit-Device`` header). Off, which is the default, every caller passes."""
    svc = services(request)
    if not (svc.settings.local_accounts and svc.settings.booth_require_device_token):
        return
    name = _scheme_cookie(svc.settings, DEVICE_COOKIE, request)[0]
    token = request.headers.get(DEVICE_HEADER) or request.cookies.get(name)
    device = None
    if token:
        async with tx(request) as db:
            device = await local_auth.device_for(db, token)
    if device is None:
        raise SafeError("device_not_enrolled", "Bu cihaz kayıtlı değil.", status_code=401)
    request.state.booth_device_id = str(device.id)


def kiosk_id(request: Request) -> str:
    """What a rate limit counts a kiosk by: the enrolled device, else the source address. Through the SSH
    tunnel every kiosk arrives from this machine's loopback address, so there it is the label the gateway
    gave that kiosk's browser (no label: the one shared address, the strictest count)."""
    device = getattr(request.state, "booth_device_id", None)
    if device:
        return f"device:{device}"
    if via_tunnel(request):
        label = request.cookies.get(KIOSK_COOKIE, "")
        if _KIOSK_LABEL.match(label):
            return f"tunnel:{label}"
    return f"addr:{source_address(request)}"
