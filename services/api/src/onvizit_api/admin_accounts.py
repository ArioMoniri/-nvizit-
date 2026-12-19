"""Admin accounts managed from the admin panel (on-prem profile): list, add, reset, close and reopen,
change roles, end sessions.

The very first account is still made on the pod by ``onvizit-admin create-first-admin``; nothing here
works without a signed-in ``platform_operator``. With two-person approval switched on
(``ONVIZIT_TWO_PERSON_APPROVAL``, off by default on the pod) a change is recorded as a pending action
and a different account with a different authenticator has to approve it before it is applied; ending
sessions is never held back, because it only takes access away.

A one-time password is returned once to the admin who applied the change and is stored only as a hash.
Audit rows carry account ids, never a username.
"""

from __future__ import annotations

import uuid
from collections.abc import Sequence
from datetime import datetime, timedelta
from typing import Any

from onvizit_obs import SafeError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api import local_auth
from onvizit_api.auth import Principal
from onvizit_api.canonical import iso, utcnow
from onvizit_api.ids import uuid7
from onvizit_api.models import AdminSession, AdminUser, PendingAction

#: Who may see the account list, and who may change it.
READERS = ("platform_operator", "auditor")
MANAGERS = ("platform_operator",)
OPERATOR = "platform_operator"

KINDS = ("account.create", "account.reset", "account.lock", "account.unlock", "account.roles")
APPROVAL_MINUTES = 60
CREATE_TARGET = "new"


def not_found() -> SafeError:
    return SafeError("account_not_found", "Hesap bulunamadı.", status_code=404)


def _refused(code: str) -> SafeError:
    messages = {
        "invalid_username": "Kullanıcı adı 3-64 karakter olmalı: küçük harf, rakam, nokta, tire, alt çizgi.",
        "invalid_role": "Geçersiz rol.",
        "username_taken": "Bu kullanıcı adı kullanılıyor.",
        "self_action_refused": "Bu işlem kendi hesabınızda yapılamaz.",
        "last_operator": "Son platform operatörü hesabı kapatılamaz ve rolü kaldırılamaz.",
    }
    status = 422 if code in ("invalid_username", "invalid_role") else 409
    return SafeError(code, messages[code], status_code=status)


def status_of(user: AdminUser, now: datetime) -> str:
    if user.disabled_at is not None:
        return "closed"
    if user.locked_until is not None and user.locked_until > now:
        return "locked"
    if user.must_change_password or user.totp_secret is None:
        expired = user.password_expires_at is not None and user.password_expires_at <= now
        return "first_login_expired" if expired else "first_login"
    return "active"


def view(user: AdminUser, now: datetime, open_sessions: int = 0) -> dict[str, Any]:
    return {
        "id": str(user.id),
        "username": user.username,
        "roles": sorted(user.roles),
        "status": status_of(user, now),
        "code_enrolled": user.totp_secret is not None,
        "locked_until": iso(user.locked_until) if user.locked_until and user.locked_until > now else None,
        "one_time_password_expires_at": (
            iso(user.password_expires_at)
            if user.must_change_password and user.password_expires_at is not None
            else None
        ),
        "last_login_at": iso(user.last_login_at) if user.last_login_at else None,
        "created_at": iso(user.created_at),
        "open_sessions": open_sessions,
    }


async def _open_sessions(
    db: AsyncSession, now: datetime, idle: timedelta, life: timedelta
) -> dict[uuid.UUID, int]:
    """Sessions that would still be accepted now, per account."""
    rows = await db.execute(
        select(AdminSession.user_id, func.count())
        .where(
            AdminSession.destroyed_at.is_(None),
            AdminSession.last_seen_at >= now - idle,
            AdminSession.created_at >= now - life,
        )
        .group_by(AdminSession.user_id)
    )
    return {user_id: int(count) for user_id, count in rows.all()}


async def list_accounts(
    db: AsyncSession, now: datetime, *, idle: timedelta, life: timedelta
) -> list[dict[str, Any]]:
    sessions = await _open_sessions(db, now, idle, life)
    users = (await db.execute(select(AdminUser).order_by(AdminUser.created_at, AdminUser.username))).scalars()
    return [view(u, now, sessions.get(u.id, 0)) for u in users]


def _account_id(raw: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(raw))
    except ValueError:
        raise not_found() from None


async def _locked(db: AsyncSession, account_id: str) -> AdminUser:
    user = (
        await db.execute(select(AdminUser).where(AdminUser.id == _account_id(account_id)).with_for_update())
    ).scalar_one_or_none()
    if user is None:
        raise not_found()
    return user


async def _other_operators(db: AsyncSession, user: AdminUser) -> int:
    """Open accounts with the operator role, this one left out. All rows are locked, so two requests
    cannot each remove "the other" operator."""
    rows = (await db.execute(select(AdminUser).order_by(AdminUser.id).with_for_update())).scalars()
    return sum(1 for u in rows if u.id != user.id and u.disabled_at is None and OPERATOR in u.roles)


def _check_roles(roles: Sequence[str]) -> list[str]:
    if not roles or any(r not in local_auth.ROLES for r in roles):
        raise _refused("invalid_role")
    return sorted(set(roles))


async def _check(db: AsyncSession, who: Principal, kind: str, user: AdminUser | None, payload: dict) -> None:
    """The rules of a change, checked when it is asked for and again when it is applied."""
    if kind == "account.create":
        username = local_auth.normalise_username(str(payload.get("username", "")))
        if not local_auth.USERNAME.fullmatch(username):
            raise _refused("invalid_username")
        _check_roles(payload.get("roles") or [])
        taken = await db.execute(select(AdminUser.id).where(AdminUser.username == username))
        if taken.scalar_one_or_none() is not None:
            raise _refused("username_taken")
        return
    assert user is not None  # noqa: S101 - every other kind names an account
    if kind in ("account.lock", "account.roles") and str(user.id) == who.sub:
        raise _refused("self_action_refused")
    if kind == "account.roles":
        roles = _check_roles(payload.get("roles") or [])
        loses_operator = OPERATOR in user.roles and OPERATOR not in roles
    else:
        loses_operator = kind == "account.lock" and OPERATOR in user.roles
    if loses_operator and user.disabled_at is None and await _other_operators(db, user) == 0:
        raise _refused("last_operator")


async def _apply(
    db: AsyncSession, actor: Principal, kind: str, user: AdminUser | None, payload: dict, now: datetime
) -> dict[str, Any]:
    if kind == "account.create":
        try:
            user, password = await local_auth.create_user(
                db, payload["username"], payload["roles"], now=now, actor=actor
            )
        except local_auth.AccountError as exc:
            raise _refused(exc.code) from None
        return _with_password(user, password, now)
    assert user is not None  # noqa: S101
    if kind == "account.reset":
        password = await local_auth.reset_account(db, user, now=now, actor=actor)
        return _with_password(user, password, now)
    if kind == "account.lock":
        if user.disabled_at is None:
            user.disabled_at = now
        ended = await local_auth.end_sessions(db, user.id, now)
        await local_auth.account_audit(
            db, actor, "admin.user_closed", "admin_user", str(user.id), sessions_ended=ended
        )
    elif kind == "account.unlock":
        user.disabled_at = None
        user.locked_until = None
        user.failed_count = 0
        await local_auth.account_audit(db, actor, "admin.user_reopened", "admin_user", str(user.id))
    elif kind == "account.roles":
        old, user.roles = sorted(user.roles), _check_roles(payload["roles"])
        # Open sessions read the roles of the account on every request, so the change holds at once.
        await local_auth.account_audit(
            db, actor, "admin.user_roles_changed", "admin_user", str(user.id), old=old, new=user.roles
        )
    else:
        raise ValueError(kind)
    await db.flush()
    return {"status": "applied", "account": view(user, now)}


def _with_password(user: AdminUser, password: str, now: datetime) -> dict[str, Any]:
    return {
        "status": "applied",
        "account": view(user, now),
        "one_time_password": password,
        "one_time_password_expires_at": iso(user.password_expires_at) if user.password_expires_at else None,
    }


def action_view(action: PendingAction) -> dict[str, Any]:
    return {
        "action_id": str(action.id),
        "kind": action.kind,
        "account_id": None if action.kind == "account.create" else action.target,
        "payload": action.payload,
        "status": action.status,
        "requested_by": action.requested_by.get("sub"),
        "created_at": iso(action.created_at),
        "expires_at": iso(action.expires_at),
    }


async def change(
    db: AsyncSession,
    who: Principal,
    kind: str,
    account_id: str | None,
    payload: dict[str, Any],
    *,
    two_person: bool,
    now: datetime | None = None,
) -> dict[str, Any]:
    """Apply an account change, or record it for a second account to approve."""
    if kind not in KINDS:
        raise ValueError(kind)
    now = now or utcnow()
    if kind == "account.create":
        payload = {
            "username": local_auth.normalise_username(str(payload.get("username", ""))),
            "roles": list(payload.get("roles") or []),
        }
    user = await _locked(db, account_id) if account_id is not None else None
    await _check(db, who, kind, user, payload)
    if not two_person:
        return await _apply(db, who, kind, user, payload, now)
    if not who.credential_id:
        raise SafeError("authenticator_required", "Güçlü kimlik doğrulaması gerekiyor.", status_code=403)
    action = PendingAction(
        id=uuid7(),
        kind=kind,
        target=str(user.id) if user is not None else CREATE_TARGET,
        payload=payload,
        requested_by=who.assertion(),
        status="pending",
        created_at=now,
        expires_at=now + timedelta(minutes=APPROVAL_MINUTES),
    )
    db.add(action)
    await db.flush()
    await local_auth.account_audit(
        db, who, "action.requested", kind, str(action.id), target=action.target, requester=who.assertion()
    )
    return {"status": "pending_approval", "action": action_view(action)}


async def pending(db: AsyncSession, now: datetime | None = None) -> list[dict[str, Any]]:
    now = now or utcnow()
    rows = (
        await db.execute(
            select(PendingAction)
            .where(
                PendingAction.status == "pending",
                PendingAction.expires_at > now,
                PendingAction.kind.in_(KINDS),
            )
            .order_by(PendingAction.created_at)
        )
    ).scalars()
    return [action_view(a) for a in rows]


async def _pending_action(db: AsyncSession, action_id: str, who: Principal, now: datetime) -> PendingAction:
    try:
        key = uuid.UUID(str(action_id))
    except ValueError:
        raise SafeError("action_not_found", "İşlem bulunamadı.", status_code=404) from None
    action = (
        await db.execute(select(PendingAction).where(PendingAction.id == key).with_for_update())
    ).scalar_one_or_none()
    if action is None or action.kind not in KINDS:
        raise SafeError("action_not_found", "İşlem bulunamadı.", status_code=404)
    if action.status != "pending":
        raise SafeError("action_not_pending", "İşlem beklemede değil.", status_code=409)
    if now > action.expires_at:
        action.status, action.decided_at = "expired", now
        await local_auth.account_audit(db, who, "action.expired", action.kind, str(action.id))
    return action


async def approve(
    db: AsyncSession, who: Principal, action_id: str, now: datetime | None = None
) -> dict[str, Any]:
    """Apply a pending account change. The approver is another account with another authenticator."""
    now = now or utcnow()
    action = await _pending_action(db, action_id, who, now)
    if action.status == "expired":
        return {"status": "expired", "action": action_view(action)}
    if who.sub == action.requested_by.get("sub"):
        raise SafeError("four_eyes_same_user", "Onay farklı bir kullanıcıdan gelmelidir.", status_code=403)
    if not who.credential_id or who.credential_id == action.requested_by.get("credential_id"):
        raise SafeError(
            "four_eyes_same_authenticator", "Onay farklı bir doğrulayıcı ile yapılmalıdır.", status_code=403
        )
    user = None if action.kind == "account.create" else await _locked(db, action.target)
    await _check(db, who, action.kind, user, action.payload)
    await local_auth.account_audit(
        db,
        who,
        "action.approved",
        action.kind,
        str(action.id),
        requester=action.requested_by,
        approver=who.assertion(),
    )
    result = await _apply(db, who, action.kind, user, action.payload, now)
    action.status, action.approved_by, action.decided_at = "executed", who.assertion(), now
    return result | {"action": action_view(action)}


async def reject(
    db: AsyncSession, who: Principal, action_id: str, now: datetime | None = None
) -> dict[str, Any]:
    """Drop a pending account change. The requester may withdraw their own.

    ``pending_actions.status`` knows ``pending``, ``executed`` and ``expired`` only, so a dropped request
    is closed as ``expired``; the audit row (``action.rejected``) says who dropped it."""
    now = now or utcnow()
    action = await _pending_action(db, action_id, who, now)
    if action.status == "expired":
        return {"status": "expired", "action": action_view(action)}
    action.status, action.decided_at = "expired", now
    await local_auth.account_audit(db, who, "action.rejected", action.kind, str(action.id))
    return {"status": "rejected", "action": action_view(action)}


async def revoke_sessions(
    db: AsyncSession,
    who: Principal,
    account_id: str,
    *,
    keep_token_hash: str | None = None,
    now: datetime | None = None,
) -> dict[str, Any]:
    """End the open sessions of an account. For the caller's own account the session in use is kept."""
    now = now or utcnow()
    user = await _locked(db, account_id)
    keep = keep_token_hash if str(user.id) == who.sub else None
    ended = await local_auth.end_sessions(db, user.id, now, keep_token_hash=keep)
    await local_auth.account_audit(
        db, who, "admin.sessions_ended", "admin_user", str(user.id), sessions_ended=ended
    )
    return {"revoked": ended}
