"""``/admin/v1/auth``: login for the admin panel in the on-prem profile, and kiosk enrolment.

Mounted only when the profile has local accounts. The rest of ``/admin/v1`` (settings, health, lists)
is built on :func:`onvizit_api.deps.admin_principal`.
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Request, Response
from onvizit_obs import SafeError
from pydantic import BaseModel, Field

from onvizit_api import local_auth
from onvizit_api.canonical import iso
from onvizit_api.config import Settings
from onvizit_api.deps import (
    admin_cookie_name,
    admin_session,
    check_origin,
    clear_admin_cookie,
    services,
    set_admin_cookie,
    set_device_cookie,
    source_address,
    tx,
)

router = APIRouter(prefix="/admin/v1", tags=["admin"])
device_router = APIRouter(prefix="/api/v1/booth/device", tags=["booth"])

PLAIN_HTTP_WARNING = {
    "code": "plain_http",
    "message_tr": (
        "Bu panel şifrelenmemiş bağlantı (HTTP) üzerinden açık: şifreniz ve tek kullanımlık kodunuz ağ "
        "üzerinden açık olarak iletilir. Yalnızca güvenilen hastane ağında kullanın; kalıcı çözüm HTTPS'tir."
    ),
}
#: One counter for every wrong device token from a source address.
DEVICE_THROTTLE_NAME = "\x00device-enrol"


class LoginBody(BaseModel):
    username: str = Field(min_length=1, max_length=128)
    password: str = Field(min_length=1, max_length=1024)
    code: str | None = Field(default=None, max_length=16)


class FirstLoginBody(BaseModel):
    new_password: str = Field(min_length=1, max_length=1024)
    code: str = Field(min_length=1, max_length=16)


class DeviceBody(BaseModel):
    token: str = Field(min_length=1, max_length=128)


def warnings(settings: Settings) -> list[dict[str, str]]:
    """Standing warnings the panel shows on every page, the login page included."""
    return [PLAIN_HTTP_WARNING] if settings.access_scheme == "http" else []


def _auth(request: Request) -> local_auth.LocalAuth:
    auth = services(request).local_auth
    assert auth is not None  # noqa: S101 - the router is mounted only with local accounts
    return auth


def _opened(response: Response, settings: Settings, opened: local_auth.Opened) -> dict[str, Any]:
    set_admin_cookie(response, settings, opened.token)
    response.headers["Cache-Control"] = "no-store"
    status = "ok" if opened.scope == "full" else "password_change_required"
    return {"status": status, "csrf_token": local_auth.csrf_for(opened.token)}


@router.get("/auth/info")
async def auth_info(request: Request) -> dict[str, Any]:
    """What the login page needs before anyone has signed in: the transport and its warnings."""
    settings = services(request).settings
    return {"scheme": settings.access_scheme, "warnings": warnings(settings)}


@router.post("/auth/login")
async def login(body: LoginBody, request: Request, response: Response) -> dict[str, Any]:
    check_origin(request)
    opened = await _auth(request).login(source_address(request), body.username, body.password, body.code)
    return _opened(response, services(request).settings, opened)


@router.post("/auth/first-login/begin")
async def first_login_begin(request: Request, response: Response) -> dict[str, str]:
    session = await admin_session(request, "enrol")
    response.headers["Cache-Control"] = "no-store"
    return await _auth(request).begin_first_login(session)


@router.post("/auth/first-login/complete")
async def first_login_complete(body: FirstLoginBody, request: Request, response: Response) -> dict[str, Any]:
    session = await admin_session(request, "enrol")
    opened = await _auth(request).complete_first_login(session, body.new_password, body.code)
    return _opened(response, services(request).settings, opened)


@router.get("/auth/session")
async def session_info(request: Request, response: Response) -> dict[str, Any]:
    settings = services(request).settings
    session = await admin_session(request, None)
    token = request.cookies[admin_cookie_name(settings)]
    response.headers["Cache-Control"] = "no-store"
    return {
        "sub": str(session.user_id),
        "username": session.username,
        "roles": sorted(session.roles),
        "status": "ok" if session.scope == "full" else "password_change_required",
        "csrf_token": local_auth.csrf_for(token),
        "idle_expires_at": iso(session.last_seen_at + timedelta(minutes=settings.admin_idle_minutes)),
        "expires_at": iso(session.created_at + timedelta(hours=settings.admin_session_hours)),
        "two_person_approval": settings.two_person_required,
        "scheme": settings.access_scheme,
        "warnings": warnings(settings),
    }


@router.post("/auth/logout", status_code=204)
async def logout(request: Request) -> Response:
    settings = services(request).settings
    await admin_session(request, None)
    await _auth(request).logout(request.cookies[admin_cookie_name(settings)])
    response = Response(status_code=204)
    clear_admin_cookie(response, settings)
    return response


@device_router.post("/enrol", status_code=204)
async def enrol_device(body: DeviceBody, request: Request) -> Response:
    """The kiosk hands in the token from ``onvizit-admin device-add`` once and keeps it as a cookie."""
    svc = services(request)
    auth, source = _auth(request), source_address(request)
    wait = auth.throttle.retry_after(source, DEVICE_THROTTLE_NAME)
    if wait:
        raise SafeError(
            "too_many_attempts",
            "Çok fazla deneme yapıldı. Lütfen biraz sonra yeniden deneyin.",
            status_code=429,
            retryable=True,
            headers={"Retry-After": str(wait)},
        )
    async with tx(request) as db:
        device = await local_auth.device_for(db, body.token)
    if device is None:
        auth.throttle.failed(source, DEVICE_THROTTLE_NAME)
        raise SafeError("device_not_enrolled", "Bu cihaz kayıtlı değil.", status_code=401)
    response = Response(status_code=204)
    set_device_cookie(response, svc.settings, body.token)
    return response
