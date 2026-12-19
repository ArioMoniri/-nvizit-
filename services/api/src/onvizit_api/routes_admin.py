"""``/admin/v1``: login for the admin panel in the on-prem profile, kiosk enrolment and runtime settings.

Mounted only when the profile has local accounts. Everything but the login itself is built on
:func:`onvizit_api.deps.admin_principal`. The settings routes read and change the keys of
:mod:`onvizit_api.settings_registry`; ``/api/v1/booth/presentation`` hands the booth screen the few of
them it shows (host lines, colleague, speaking rate, mascot and pen sound).
"""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Request, Response
from onvizit_obs import SafeError
from pydantic import BaseModel, Field

from onvizit_api import local_auth, routes_icd, settings_store
from onvizit_api import settings_registry as reg
from onvizit_api.canonical import iso
from onvizit_api.config import Settings
from onvizit_api.deps import (
    admin_cookie_name,
    admin_principal,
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
presentation_router = APIRouter(prefix="/api/v1/booth", tags=["booth"])

#: Who may change a setting. Every signed-in admin may read them.
SETTINGS_WRITERS = ("platform_operator",)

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


class SettingBody(BaseModel):
    value: Any
    # Save although the probe failed. Recorded with the change; there is no probe on save yet.
    force: bool = False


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


# --- runtime settings -------------------------------------------------------------------------------


def bootstrap_values(settings: Settings) -> dict[str, Any]:
    """Registry keys this process was started with (bootstrap file). They win over the table."""
    return {"access.scheme": settings.access_scheme}


def _expected_version(request: Request) -> int:
    given = request.headers.get("if-match", "").strip().strip('"')
    if not given.isascii() or not given.isdigit() or len(given) > 18:
        raise SafeError(
            "version_required",
            "Ayarın hangi sürüm üzerinde değiştirildiği belirtilmeli. Sayfayı yenileyin.",
            status_code=428,
        )
    return int(given)


@router.get("/settings")
async def settings_read(request: Request, response: Response) -> dict[str, Any]:
    """Every key with its value, and what the panel needs to build its field (the pages are generated
    from this list, so a new key needs no page code)."""
    await admin_principal(request)
    async with tx(request) as db:
        snap = await settings_store.snapshot(db, bootstrap_values(services(request).settings))
    response.headers["Cache-Control"] = "no-store"
    items = [
        spec.public() | {"editable": key not in reg.RESTART_KEYS, "last_probe": None}
        for key, spec in reg.REGISTRY.items()
    ]
    return {**snap.as_dict(), "items": items}


@router.put("/settings/{key}")
async def settings_write(key: str, body: SettingBody, request: Request) -> dict[str, Any]:
    who = await admin_principal(request, *SETTINGS_WRITERS)
    expected = _expected_version(request)
    if key == "icd.enabled" and body.value is True:
        await routes_icd.require_can_enable(request)
    async with tx(request) as db:
        snap = await settings_store.put(
            db, key, body.value, expected_version=expected, actor=who, force=body.force
        )
    return {"key": key, "value": snap.values[key], "version": snap.version}


@presentation_router.get("/presentation")
async def booth_presentation(request: Request, response: Response) -> dict[str, Any]:
    """What the booth screen shows and plays by setting: the host's lines, the colleague, the speaking
    rate, mascot clips and the pen sound. No address, limit or model setting is in it."""
    async with tx(request) as db:
        snap = await settings_store.snapshot(db)
    response.headers["Cache-Control"] = "no-store"
    return {"version": snap.version, **reg.presentation(snap.values)}
