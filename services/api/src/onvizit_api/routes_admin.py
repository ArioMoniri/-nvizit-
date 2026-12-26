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

from onvizit_api import (
    admin_accounts,
    admin_previsit,
    clock_probe_store,
    local_auth,
    routes_icd,
    settings_store,
)
from onvizit_api import settings_registry as reg
from onvizit_api.auth import forbidden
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


class PasswordBody(BaseModel):
    current_password: str = Field(min_length=1, max_length=1024)
    code: str = Field(min_length=1, max_length=16)
    new_password: str = Field(min_length=1, max_length=1024)


class ReauthBody(BaseModel):
    current_password: str = Field(min_length=1, max_length=1024)
    code: str = Field(min_length=1, max_length=16)


class CodeBody(BaseModel):
    code: str = Field(min_length=1, max_length=16)


class AccountBody(BaseModel):
    username: str = Field(min_length=1, max_length=128)
    roles: list[str] = Field(min_length=1, max_length=8)


class ReopenBody(BaseModel):
    reason: str = Field(min_length=1, max_length=32)


class RolesBody(BaseModel):
    roles: list[str] = Field(min_length=1, max_length=8)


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
    """What the login page needs before anyone has signed in: the transport, its warnings and this
    server's time (the panel compares it with the browser's: one-time codes need the two to agree)."""
    settings = services(request).settings
    sync = services(request).clock_sync
    now = _auth(request).clock()
    return {
        "scheme": settings.access_scheme,
        "warnings": warnings(settings),
        "server_time": now.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
        # The offset this running process adds for one-time codes (onvizitctl health compares it), where
        # it came from (none, bootstrap, ntp) and how the last time-server check went.
        "totp_clock_offset_s": _auth(request).clock_offset_s,
        **(sync.view() if sync is not None else {"clock_offset_source": "bootstrap", "ntp_status": "off"}),
    }


class ClockProbeBody(BaseModel):
    token: str = Field(min_length=20, max_length=128, pattern=r"^[A-Za-z0-9_-]+$")
    browser_time_ms: int = Field(ge=0, le=10**14)


@router.post("/auth/clock-probe", status_code=204)
async def clock_probe(body: ClockProbeBody, request: Request) -> Response:
    """The browser's clock, reported once by the sign-in page opened from the link of
    ``onvizitctl auth clock-offset --from-browser``. It changes nothing: the time is written beside the
    command's one-time token, and root decides at the terminal whether to apply the measured offset."""
    check_origin(request)
    settings = services(request).settings
    taken = clock_probe_store.record(
        settings.admin_clock_probe_file, body.token, body.browser_time_ms, _auth(request).clock()
    )
    if not taken:
        raise SafeError("probe_unknown", "Bu saat bağlantısı geçersiz ya da kullanılmış.", status_code=404)
    return Response(status_code=204, headers={"Cache-Control": "no-store"})


@router.post("/auth/login")
async def login(body: LoginBody, request: Request, response: Response) -> dict[str, Any]:
    check_origin(request)
    opened = await _auth(request).login(source_address(request), body.username, body.password, body.code)
    return _opened(response, services(request).settings, opened)


class BeginBody(BaseModel):
    new: bool = False  # a new QR code instead of the one already shown


@router.post("/auth/first-login/begin")
async def first_login_begin(
    request: Request, response: Response, body: BeginBody | None = None
) -> dict[str, str]:
    """The account's pending one-time-code secret: the same one on every call (a reload or a second tab
    keeps the QR code that was scanned working) until ``{"new": true}`` asks for a new one."""
    session = await admin_session(request, "enrol")
    response.headers["Cache-Control"] = "no-store"
    return await _auth(request).begin_first_login(session, fresh=bool(body and body.new))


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
        # The same two limits as lengths, so a browser whose clock is off still leaves at the right time.
        "idle_timeout_s": settings.admin_idle_minutes * 60,
        "expires_in_s": max(
            0,
            int(
                (
                    session.created_at
                    + timedelta(hours=settings.admin_session_hours)
                    - _auth(request).clock()
                ).total_seconds()
            ),
        ),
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


# --- the signed-in account ---------------------------------------------------------------------------


@router.post("/auth/password")
async def change_password(body: PasswordBody, request: Request, response: Response) -> dict[str, Any]:
    """A new password for the signed-in account; needs the current password and a fresh code."""
    session = await admin_session(request)
    opened = await _auth(request).change_password(
        session, body.current_password, body.code, body.new_password
    )
    return _opened(response, services(request).settings, opened)


@router.post("/auth/totp/begin")
async def totp_change_begin(body: ReauthBody, request: Request, response: Response) -> dict[str, str]:
    """A new one-time-code secret for the signed-in account (moving to another authenticator)."""
    session = await admin_session(request)
    response.headers["Cache-Control"] = "no-store"
    return await _auth(request).begin_totp_change(session, body.current_password, body.code)


@router.post("/auth/totp/complete")
async def totp_change_complete(body: CodeBody, request: Request, response: Response) -> dict[str, Any]:
    session = await admin_session(request)
    opened = await _auth(request).complete_totp_change(session, body.code)
    return _opened(response, services(request).settings, opened)


# --- accounts ---------------------------------------------------------------------------------------


def _changed(response: Response, result: dict[str, Any], created: bool = False) -> dict[str, Any]:
    response.headers["Cache-Control"] = "no-store"
    if result["status"] == "pending_approval":
        response.status_code = 202
    elif created:
        response.status_code = 201
    return result


async def _account_change(
    request: Request, response: Response, kind: str, account_id: str | None, payload: dict[str, Any]
) -> dict[str, Any]:
    who = await admin_principal(request, *admin_accounts.MANAGERS)
    svc = services(request)
    async with tx(request) as db:
        result = await admin_accounts.change(
            db,
            who,
            kind,
            account_id,
            payload,
            two_person=svc.settings.two_person_required,
            now=_auth(request).clock(),
        )
    return _changed(response, result, created=kind == "account.create")


@router.get("/accounts")
async def accounts_list(request: Request, response: Response) -> dict[str, Any]:
    await admin_principal(request, *admin_accounts.READERS)
    now = _auth(request).clock()
    settings = services(request).settings
    async with tx(request) as db:
        accounts = await admin_accounts.list_accounts(
            db,
            now,
            idle=timedelta(minutes=settings.admin_idle_minutes),
            life=timedelta(hours=settings.admin_session_hours),
        )
        pending = await admin_accounts.pending(db, now)
    response.headers["Cache-Control"] = "no-store"
    return {
        "accounts": accounts,
        "pending": pending,
        "roles": list(local_auth.ROLES),
        "two_person_approval": settings.two_person_required,
    }


@router.post("/accounts")
async def accounts_create(body: AccountBody, request: Request, response: Response) -> dict[str, Any]:
    payload = {"username": body.username, "roles": body.roles}
    return await _account_change(request, response, "account.create", None, payload)


@router.post("/accounts/approvals/{action_id}/approve")
async def accounts_approve(action_id: str, request: Request, response: Response) -> dict[str, Any]:
    who = await admin_principal(request, *admin_accounts.MANAGERS)
    async with tx(request) as db:
        result = await admin_accounts.approve(db, who, action_id, _auth(request).clock())
    response.headers["Cache-Control"] = "no-store"
    return result


@router.post("/accounts/approvals/{action_id}/reject")
async def accounts_reject(action_id: str, request: Request) -> dict[str, Any]:
    who = await admin_principal(request, *admin_accounts.MANAGERS)
    async with tx(request) as db:
        return await admin_accounts.reject(db, who, action_id, _auth(request).clock())


@router.post("/accounts/{account_id}/reset")
async def accounts_reset(account_id: str, request: Request, response: Response) -> dict[str, Any]:
    return await _account_change(request, response, "account.reset", account_id, {})


@router.post("/accounts/{account_id}/lock")
async def accounts_lock(account_id: str, request: Request, response: Response) -> dict[str, Any]:
    return await _account_change(request, response, "account.lock", account_id, {})


@router.post("/accounts/{account_id}/unlock")
async def accounts_unlock(account_id: str, request: Request, response: Response) -> dict[str, Any]:
    return await _account_change(request, response, "account.unlock", account_id, {})


@router.put("/accounts/{account_id}/roles")
async def accounts_roles(
    account_id: str, body: RolesBody, request: Request, response: Response
) -> dict[str, Any]:
    return await _account_change(request, response, "account.roles", account_id, {"roles": body.roles})


@router.post("/accounts/{account_id}/sessions/revoke")
async def accounts_revoke_sessions(account_id: str, request: Request) -> dict[str, Any]:
    """End an account's open sessions. Any signed-in admin may end their own other sessions."""
    session = await admin_session(request)
    who = session.principal()
    if account_id != who.sub and not (who.roles & set(admin_accounts.MANAGERS)):
        raise forbidden()
    async with tx(request) as db:
        return await admin_accounts.revoke_sessions(
            db, who, account_id, keep_token_hash=session.token_hash, now=_auth(request).clock()
        )


# --- pre-visit rows (read-only) ----------------------------------------------------------------------


def _reveals(request: Request) -> admin_previsit.RevealLimiter:
    state = request.app.state
    if not hasattr(state, "previsit_reveals"):
        auth = _auth(request)
        state.previsit_reveals = admin_previsit.RevealLimiter(lambda: auth.clock())
    return state.previsit_reveals


def _flag(raw: str | None) -> bool | None:
    if raw is None or raw == "":
        return None
    if raw not in ("true", "false"):
        raise admin_previsit.bad_filter()
    return raw == "true"


def _number(raw: str | None, default: int) -> int:
    if raw is None or raw == "":
        return default
    if not raw.isascii() or not raw.isdigit() or len(raw) > 7:
        raise admin_previsit.bad_filter()
    return int(raw)


@router.get("/previsit")
async def previsit_list(request: Request, response: Response) -> dict[str, Any]:
    """The pre-visit rows, newest visit first, without content and without identity."""
    who = await admin_principal(request, *admin_previsit.VIEWERS)
    q = request.query_params
    async with tx(request) as db:
        result = await admin_previsit.list_rows(
            db,
            who,
            day=q.get("day"),
            date_from=q.get("from"),
            date_to=q.get("to"),
            department=q.get("department"),
            red=_flag(q.get("red")),
            status=q.get("status"),
            limit=_number(q.get("limit"), admin_previsit.PAGE_DEFAULT),
            offset=_number(q.get("offset"), 0),
            test=_flag(q.get("test")) is True,
        )
    response.headers["Cache-Control"] = "no-store"
    return result


@router.get("/previsit/{record_id}")
async def previsit_open(record_id: str, request: Request, response: Response) -> dict[str, Any]:
    who = await admin_principal(request, *admin_previsit.VIEWERS)
    flow = services(request).previsit
    field_map = flow.forms.by_version if flow is not None else (lambda _v: None)
    async with tx(request) as db:
        if flow is not None:
            await flow.forms.refresh(db)  # a row written with an imported department form names it
        result = await admin_previsit.open_row(db, who, record_id, field_map)
    response.headers["Cache-Control"] = "no-store"
    return result


@router.get("/previsit/{record_id}/revisions/{revision}")
async def previsit_revision(
    record_id: str, revision: int, request: Request, response: Response
) -> dict[str, Any]:
    """One stored revision whole (its form JSON, page and story); read only and audited."""
    who = await admin_principal(request, *admin_previsit.VIEWERS)
    async with tx(request) as db:
        result = await admin_previsit.open_revision(db, who, record_id, revision)
    response.headers["Cache-Control"] = "no-store"
    return result


@router.post("/previsit/{record_id}/reveal")
async def previsit_reveal(record_id: str, request: Request, response: Response) -> dict[str, Any]:
    """Full TC number and name of this one row; counted per account and audited."""
    who = await admin_principal(request, *admin_previsit.VIEWERS)
    wait = _reveals(request).take(who.sub)
    if wait:
        raise SafeError(
            "too_many_reveals",
            "Kısa sürede çok fazla kimlik gösterildi. Lütfen biraz sonra yeniden deneyin.",
            status_code=429,
            retryable=True,
            headers={"Retry-After": str(wait), "Cache-Control": "no-store"},
        )
    async with tx(request) as db:
        result = await admin_previsit.reveal(db, who, record_id)
    response.headers["Cache-Control"] = "no-store"
    return result


@router.post("/previsit/{record_id}/reopen")
async def previsit_reopen(
    record_id: str, body: ReopenBody, request: Request, response: Response
) -> dict[str, Any]:
    """One pre-visit per appointment: a completed one blocks a new one at the booth. This lets the patient
    do it again, once (``platform_operator`` or ``clinical_approver``; audited with who and why)."""
    who = await admin_principal(request, *admin_previsit.REOPENERS)
    async with tx(request) as db:
        result = await admin_previsit.reopen(db, who, record_id, body.reason)
    response.headers["Cache-Control"] = "no-store"
    return result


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
    set_device_cookie(response, svc.settings, body.token, request)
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
    return {**snap.as_dict(), **registry_document()}


def registry_document() -> dict[str, Any]:
    """What the panel builds its fields from: one entry per key, and the limits of ``bounds`` in a form
    an input can use (minimum, maximum, enum, lengths). The pages are generated from this, so a new key
    needs no page code."""
    items = [
        spec.public() | {"editable": key not in reg.RESTART_KEYS, "last_probe": None}
        for key, spec in reg.REGISTRY.items()
    ]
    limits = {
        key: {k: v for k, v in spec.schema.items() if k != "default"} for key, spec in reg.REGISTRY.items()
    }
    return {"items": items, "limits": limits}


@router.put("/settings/{key}")
async def settings_write(key: str, body: SettingBody, request: Request) -> dict[str, Any]:
    who = await admin_principal(request, *SETTINGS_WRITERS)
    expected = _expected_version(request)
    if key == "icd.enabled" and body.value is True:
        await routes_icd.require_can_enable(request)
    async with tx(request) as db:
        profile = services(request).settings
        snap = await settings_store.put(
            db,
            key,
            body.value,
            expected_version=expected,
            actor=who,
            force=body.force,
            deployment=profile.deployment,
            backups_dir=profile.backup_dir,
        )
    # A setting changed: which lanes the speech service has on is read again (a lane off is never called).
    services(request).inference.forget_lanes()
    return {"key": key, "value": snap.values[key], "version": snap.version}


@presentation_router.get("/presentation")
async def booth_presentation(request: Request, response: Response) -> dict[str, Any]:
    """What the booth screen shows and plays by setting: the host's lines, the colleague, the speaking
    rate, mascot clips and the pen sound. No address, limit or model setting is in it.

    ``deployment`` is the profile (ONVIZIT_DEPLOYMENT): it picks the booth's legal texts (what is stored
    where, who sees it, nothing abroad on the pod), so the booth never guesses it and the patient never
    chooses it."""
    async with tx(request) as db:
        snap = await settings_store.snapshot(db)
    response.headers["Cache-Control"] = "no-store"
    deployment = services(request).settings.deployment
    return {"version": snap.version, "deployment": deployment, **reg.presentation(snap.values)}
