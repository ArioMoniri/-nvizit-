"""Local admin accounts and sessions for the on-prem profile (no identity server), and booth devices.

Login is a password (scrypt) plus a time-based one-time code (RFC 6238). The browser holds an opaque
session cookie; the server keeps only its SHA-256. A session yields the same :class:`Principal` the
identity-server tokens yield, so role checks and the two-person approval code do not change.

What an attacker on the network can learn from the answers is kept small: a wrong password, a wrong or
reused code, an unknown account, a closed account and a locked account all get the same 401, and an
unknown account still costs one password hash. Attempts are held back per source address and username
(never per username alone, so nobody can shut an administrator out from another desk); an account also
locks for a while after repeated failures from anywhere.

Nothing here logs or audits a username, a password, a code or a token: log lines carry a reason, audit
rows carry the account's id.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import logging
import re
import secrets
import struct
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import quote

from onvizit_obs import SafeError
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from onvizit_api import audit
from onvizit_api.auth import Principal
from onvizit_api.canonical import sha256_hex, utcnow
from onvizit_api.config import Settings
from onvizit_api.crypto import KeyProvider, Sealed, open_sealed, seal
from onvizit_api.metrics import AUTH_FAILURES
from onvizit_api.models import AdminSession, AdminUser, BoothDevice

logger = logging.getLogger("onvizit.local_auth")

#: ``records_viewer`` may open the pre-visit rows in the admin panel (admin_previsit); nothing else.
#: ``clinical_approver`` approves and rolls back wording changed in the question catalogue.
ROLES = (
    "platform_operator",
    "content_author",
    "content_reviewer",
    "auditor",
    "records_viewer",
    "clinical_approver",
)
# A work alias: lower-case letters, digits, dot, dash, underscore. No spaces, so not a person's name.
USERNAME = re.compile(r"[a-z0-9][a-z0-9._-]{2,63}")
LABEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9 ._-]{0,63}")
MIN_PASSWORD = 14
MAX_PASSWORD = 256
ONE_TIME_PASSWORD_HOURS = 72

# scrypt cost: about 32 MiB and a tenth of a second per hash on the pod's class of machine.
SCRYPT_N, SCRYPT_R, SCRYPT_P, SCRYPT_LEN = 2**15, 8, 1, 32

TOTP_STEP_S = 30
TOTP_DIGITS = 6
TOTP_SECRET_BYTES = 20
#: Steps of clock difference accepted on either side (the pod has no time server).
TOTP_SKEW_STEPS = 1
#: How far the failure log looks for the step a wrong code belongs to (an hour each way). Only for the
#: log line: a code outside the window is never accepted.
TOTP_DIAGNOSE_STEPS = 120
#: The largest clock offset root may set for one-time codes (``auth.totp_clock_offset_s``).
TOTP_MAX_CLOCK_OFFSET_S = 3600

THROTTLE_FAILURES = 5
THROTTLE_SOURCE_FAILURES = 30
THROTTLE_WINDOW_S = 15 * 60
LOCK_AFTER_FAILURES = 10
LOCK_MINUTES = 15

ACR = "local-2fa"
AMR = ("pwd", "otp")
REALM = "ops"
CLI_REALM = "local-cli"
DEVICE_TOUCH = timedelta(minutes=5)


class AccountError(ValueError):
    """A refused account or device command; ``code`` is safe to print."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


# --- passwords ----------------------------------------------------------------------------------------


def _scrypt(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(
        password.encode(), salt=salt, n=n, r=r, p=p, dklen=SCRYPT_LEN, maxmem=256 * n * r + 2**20
    )


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = _scrypt(password, salt, SCRYPT_N, SCRYPT_R, SCRYPT_P)
    b64 = base64.b64encode
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${b64(salt).decode()}${b64(digest).decode()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt, digest = stored.split("$")
        if scheme != "scrypt":
            return False
        got = _scrypt(password, base64.b64decode(salt), int(n), int(r), int(p))
        return hmac.compare_digest(got, base64.b64decode(digest))
    except (ValueError, TypeError):
        return False


_unknown_account_hash: str | None = None


def unknown_account_hash() -> str:
    """Hash of a password nobody has: an unknown username costs the same work as a known one."""
    global _unknown_account_hash  # noqa: PLW0603 - computed once per process
    if _unknown_account_hash is None:
        _unknown_account_hash = hash_password(secrets.token_urlsafe(32))
    return _unknown_account_hash


def weak_password(password: str, username: str) -> bool:
    return (
        not MIN_PASSWORD <= len(password) <= MAX_PASSWORD
        or username in password.lower()
        or len(set(password)) < 6
    )


# --- one-time codes (RFC 6238, HMAC-SHA-1, 30 s, six digits) ------------------------------------------


def totp_code(secret: bytes, step: int) -> str:
    mac = hmac.new(secret, struct.pack(">Q", step), hashlib.sha1).digest()
    offset = mac[-1] & 0x0F
    number = struct.unpack(">I", mac[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(number % 10**TOTP_DIGITS).zfill(TOTP_DIGITS)


def verify_totp(secret: bytes, code: str | None, now: datetime, last_step: int | None) -> int | None:
    """The time step ``code`` belongs to, or None. A step at or before ``last_step`` is spent."""
    if not isinstance(code, str) or not re.fullmatch(rf"\d{{{TOTP_DIGITS}}}", code):
        return None
    current = int(now.timestamp()) // TOTP_STEP_S
    found: int | None = None
    for step in range(current - TOTP_SKEW_STEPS, current + TOTP_SKEW_STEPS + 1):
        if hmac.compare_digest(totp_code(secret, step), code) and (last_step is None or step > last_step):
            found = step if found is None else found
    return found


def totp_rejection(
    secret: bytes, code: str | None, now: datetime, last_step: int | None
) -> tuple[str, int | None]:
    """Why ``verify_totp`` refused ``code``, for the log only: ``bad_format``, ``reused`` (a spent step in
    the window) or ``no_match``, and the nearest step within :data:`TOTP_DIAGNOSE_STEPS` the code belongs
    to, counted from now (``-21``: the code is from 21 steps, about ten minutes, behind this clock; the
    phone's clock is behind, or this server's is ahead). The code itself is never returned or logged."""
    if not isinstance(code, str) or not re.fullmatch(rf"\d{{{TOTP_DIGITS}}}", code):
        return "bad_format", None
    current = int(now.timestamp()) // TOTP_STEP_S
    for drift in sorted(range(-TOTP_DIAGNOSE_STEPS, TOTP_DIAGNOSE_STEPS + 1), key=lambda d: (abs(d), d)):
        if hmac.compare_digest(totp_code(secret, current + drift), code):
            spent = abs(drift) <= TOTP_SKEW_STEPS and last_step is not None and current + drift <= last_step
            return ("reused" if spent else "no_match"), drift
    return "no_match", None


def otpauth_uri(username: str, secret_b32: str) -> str:
    label = quote(f"Önvizit:{username}")
    return (
        f"otpauth://totp/{label}?secret={secret_b32}&issuer={quote('Önvizit')}"
        f"&algorithm=SHA1&digits={TOTP_DIGITS}&period={TOTP_STEP_S}"
    )


def csrf_for(token: str) -> str:
    """The CSRF value of a session: derived from the cookie, which page scripts cannot read."""
    return sha256_hex(b"onvizit-csrf:" + token.encode())


# --- throttle -----------------------------------------------------------------------------------------


class LoginThrottle:
    """Failed attempts per (source address, username) and per source address, in memory.

    The key is a hash, so whatever was typed into the username field is not kept. The counters live in
    the one api process and start again with it; the account lock in the database does not.
    """

    def __init__(
        self,
        clock: Callable[[], datetime] = utcnow,
        *,
        max_failures: int = THROTTLE_FAILURES,
        max_source_failures: int = THROTTLE_SOURCE_FAILURES,
        window_s: int = THROTTLE_WINDOW_S,
        max_keys: int = 50_000,
    ) -> None:
        self.clock = clock
        self.max_failures = max_failures
        self.max_source_failures = max_source_failures
        self.window_s = window_s
        self.max_keys = max_keys
        self._seen: dict[str, tuple[int, float]] = {}

    @staticmethod
    def _keys(source: str, username: str) -> tuple[str, str]:
        return (
            sha256_hex(f"pair\n{source}\n{username}".encode()),
            sha256_hex(f"source\n{source}".encode()),
        )

    def _left(self, key: str, limit: int, now: float) -> int:
        count, since = self._seen.get(key, (0, now))
        if now - since >= self.window_s:
            self._seen.pop(key, None)
            return 0
        return int(self.window_s - (now - since)) + 1 if count >= limit else 0

    def retry_after(self, source: str, username: str) -> int:
        """Seconds this source must wait before the next attempt for this username; 0 when free."""
        now = self.clock().timestamp()
        pair, src = self._keys(source, username)
        return max(self._left(pair, self.max_failures, now), self._left(src, self.max_source_failures, now))

    def failed(self, source: str, username: str) -> None:
        now = self.clock().timestamp()
        if len(self._seen) >= self.max_keys:
            self._seen = {k: v for k, v in self._seen.items() if now - v[1] < self.window_s}
            if len(self._seen) >= self.max_keys:  # under a flood: forget the oldest half
                keep = sorted(self._seen.items(), key=lambda kv: kv[1][1])[self.max_keys // 2 :]
                self._seen = dict(keep)
        for key in self._keys(source, username):
            count, since = self._seen.get(key, (0, now))
            if now - since >= self.window_s:
                count, since = 0, now
            self._seen[key] = (count + 1, since)

    def cleared(self, source: str, username: str) -> None:
        self._seen.pop(self._keys(source, username)[0], None)


# --- accounts and devices (also used by the installer command) ----------------------------------------


def normalise_username(username: str) -> str:
    return username.strip().lower()


def _one_time_password() -> str:
    return secrets.token_urlsafe(18)


async def _cli_audit(db: AsyncSession, action: str, target_type: str, target_id: str, **details: Any) -> None:
    await account_audit(db, None, action, target_type, target_id, **details)


async def account_audit(
    db: AsyncSession, actor: Principal | None, action: str, target_type: str, target_id: str, **details: Any
) -> None:
    """One admin audit row for an account or device change. ``actor`` is the signed-in admin; None is
    the installer command on the pod. Never a username, a password or a code: ids only."""
    await audit.write(
        db,
        audit.ADMIN,
        actor_sub=actor.sub if actor else "installer",
        actor_realm=actor.realm if actor else CLI_REALM,
        action=action,
        target_type=target_type,
        target_id=target_id,
        details=details,
    )


async def count_users(db: AsyncSession) -> int:
    return len((await db.execute(select(AdminUser.id))).scalars().all())


async def create_user(
    db: AsyncSession,
    username: str,
    roles: Sequence[str],
    *,
    now: datetime | None = None,
    valid_hours: int = ONE_TIME_PASSWORD_HOURS,
    actor: Principal | None = None,
) -> tuple[AdminUser, str]:
    """A new account with a one-time password (returned once, stored hashed). The holder must set their
    own password and enrol a one-time-code secret at first login, within ``valid_hours``."""
    now = now or utcnow()
    username = normalise_username(username)
    if not USERNAME.fullmatch(username):
        raise AccountError("invalid_username")
    if not roles or any(r not in ROLES for r in roles):
        raise AccountError("invalid_role")
    taken = await db.execute(select(AdminUser.id).where(AdminUser.username == username))
    if taken.scalar_one_or_none() is not None:
        raise AccountError("username_taken")
    password = _one_time_password()
    user = AdminUser(
        id=uuid.uuid4(),
        username=username,
        roles=sorted(set(roles)),
        password_hash=await asyncio.to_thread(hash_password, password),
        must_change_password=True,
        password_expires_at=now + timedelta(hours=valid_hours),
        totp_version=0,
        failed_count=0,
        created_at=now,
    )
    db.add(user)
    await db.flush()
    await account_audit(db, actor, "admin.user_created", "admin_user", str(user.id), roles=user.roles)
    return user, password


async def reset_user(
    db: AsyncSession,
    username: str,
    *,
    now: datetime | None = None,
    valid_hours: int = ONE_TIME_PASSWORD_HOURS,
) -> tuple[AdminUser, str]:
    """A lost password or authenticator: new one-time password, the code secret and every session dropped."""
    user = (
        await db.execute(
            select(AdminUser).where(AdminUser.username == normalise_username(username)).with_for_update()
        )
    ).scalar_one_or_none()
    if user is None:
        raise AccountError("unknown_account")
    return user, await reset_account(db, user, now=now, valid_hours=valid_hours)


async def disable_user(db: AsyncSession, username: str, *, now: datetime | None = None) -> int:
    """Close an account from the pod's terminal (as the panel's lock does): it signs in no more and its
    open sessions end. Returns how many sessions were open."""
    now = now or utcnow()
    user = (
        await db.execute(
            select(AdminUser).where(AdminUser.username == normalise_username(username)).with_for_update()
        )
    ).scalar_one_or_none()
    if user is None:
        raise AccountError("unknown_account")
    if user.disabled_at is None:
        user.disabled_at = now
    ended = await end_sessions(db, user.id, now)
    await account_audit(db, None, "admin.user_closed", "admin_user", str(user.id), sessions_ended=ended)
    return ended


async def reset_account(
    db: AsyncSession,
    user: AdminUser,
    *,
    now: datetime | None = None,
    valid_hours: int = ONE_TIME_PASSWORD_HOURS,
    actor: Principal | None = None,
) -> str:
    """Reset an account row the caller holds locked: a new one-time password (returned once), the code
    secret dropped and every open session ended."""
    now = now or utcnow()
    password = _one_time_password()
    user.password_hash = await asyncio.to_thread(hash_password, password)
    user.must_change_password = True
    user.password_expires_at = now + timedelta(hours=valid_hours)
    user.totp_secret = None
    user.totp_pending = None
    user.totp_last_step = None
    user.totp_version += 1
    user.failed_count = 0
    user.locked_until = None
    await end_sessions(db, user.id, now)
    await account_audit(db, actor, "admin.user_reset", "admin_user", str(user.id))
    return password


async def end_sessions(
    db: AsyncSession, user_id: uuid.UUID, now: datetime, *, keep_token_hash: str | None = None
) -> int:
    """End the open sessions of an account (all but ``keep_token_hash``). Returns how many were open."""
    query = update(AdminSession).where(AdminSession.user_id == user_id, AdminSession.destroyed_at.is_(None))
    if keep_token_hash is not None:
        query = query.where(AdminSession.token_hash != keep_token_hash)
    result = await db.execute(query.values(destroyed_at=now))
    return int(getattr(result, "rowcount", 0) or 0)


async def add_device(
    db: AsyncSession, label: str, *, enrolled_by: str = "installer", now: datetime | None = None
) -> tuple[BoothDevice, str]:
    """A kiosk and its token (returned once, stored hashed)."""
    if not LABEL.fullmatch(label):
        raise AccountError("invalid_label")
    token = secrets.token_urlsafe(32)
    device = BoothDevice(
        id=uuid.uuid4(),
        label=label,
        token_hash=sha256_hex(token.encode()),
        enrolled_at=now or utcnow(),
        enrolled_by=enrolled_by,
    )
    db.add(device)
    await db.flush()
    await _cli_audit(db, "booth.device_added", "booth_device", str(device.id))
    return device, token


async def revoke_device(db: AsyncSession, device_id: str, *, now: datetime | None = None) -> bool:
    try:
        key = uuid.UUID(str(device_id))
    except ValueError:
        return False
    device = (
        await db.execute(select(BoothDevice).where(BoothDevice.id == key).with_for_update())
    ).scalar_one_or_none()
    if device is None or device.revoked_at is not None:
        return False
    device.revoked_at = now or utcnow()
    await _cli_audit(db, "booth.device_revoked", "booth_device", str(device.id))
    return True


async def device_for(db: AsyncSession, token: str, now: datetime | None = None) -> BoothDevice | None:
    """The enrolled, unrevoked device this token belongs to."""
    if not token or len(token) > 128:
        return None
    device = (
        await db.execute(select(BoothDevice).where(BoothDevice.token_hash == sha256_hex(token.encode())))
    ).scalar_one_or_none()
    if device is None or device.revoked_at is not None:
        return None
    now = now or utcnow()
    if device.last_seen_at is None or now - device.last_seen_at > DEVICE_TOUCH:
        device.last_seen_at = now
    return device


# --- login and sessions -------------------------------------------------------------------------------


@dataclass(frozen=True)
class SessionInfo:
    token_hash: str
    user_id: uuid.UUID
    username: str
    roles: tuple[str, ...]
    scope: str
    totp_version: int
    created_at: datetime
    last_seen_at: datetime

    def principal(self) -> Principal:
        return Principal(
            sub=str(self.user_id),
            realm=REALM,
            roles=frozenset(self.roles),
            amr=AMR,
            acr=ACR,
            # One authenticator per account and secret version: two accounts never share one.
            credential_id=f"totp:{self.user_id}:{self.totp_version}",
            claims={"iat": int(self.created_at.timestamp()), "jti": self.token_hash[:16]},
        )


@dataclass(frozen=True)
class Opened:
    token: str
    scope: str


def invalid_credentials() -> SafeError:
    return SafeError("invalid_credentials", "Kullanıcı adı, şifre veya kod hatalı.", status_code=401)


def reauth_failed() -> SafeError:
    """The signed-in admin gave a wrong password or code for a sensitive step. Not a 401: the session
    is still good, so the panel must not send the admin back to the login page."""
    return SafeError("reauth_failed", "Şifre veya kod hatalı.", status_code=403)


def weak_password_error() -> SafeError:
    return SafeError(
        "weak_password",
        f"Yeni şifre en az {MIN_PASSWORD} karakter olmalı, kullanıcı adını içermemeli ve "
        "önceki şifreden farklı olmalı.",
        status_code=422,
    )


def _signed_out(code: str = "unauthorized") -> SafeError:
    return SafeError(code, "Oturum açmanız gerekiyor.", status_code=401)


def _sealed_doc(sealed: Sealed) -> dict[str, str]:
    b64 = base64.b64encode
    return {
        "ct": b64(sealed.ciphertext).decode(),
        "nonce": b64(sealed.nonce).decode(),
        "wk": sealed.wrapped_key,
        "kid": sealed.key_id,
    }


#: Login refusals with their own log line (the reason words the operator searches the log for).
_STEP_FAILURES = {
    "password": "password_rejected",
    "password_expired": "otp_expired",
    "locked": "account_locked",
    "disabled": "account_disabled",
    "unknown": "unknown_account",
}


class LocalAuth:
    def __init__(
        self, settings: Settings, sessionmaker: async_sessionmaker[AsyncSession], keys: KeyProvider
    ) -> None:
        self.settings = settings
        self.sessionmaker = sessionmaker
        self.keys = keys
        self.clock: Callable[[], datetime] = utcnow
        self.throttle = LoginThrottle(lambda: self.clock())
        #: Seconds added to the clock for one-time codes only (``auth.totp_clock_offset_s``, set by root).
        self.clock_offset_s = max(
            -TOTP_MAX_CLOCK_OFFSET_S, min(TOTP_MAX_CLOCK_OFFSET_S, settings.admin_totp_clock_offset_s)
        )

    # -- helpers --

    @staticmethod
    def _aad(user_id: uuid.UUID) -> bytes:
        return b"admin-totp:" + user_id.bytes

    async def _seal(self, user_id: uuid.UUID, secret: bytes) -> dict[str, str]:
        return _sealed_doc(await seal(self.keys, secret, self._aad(user_id)))

    async def _open(self, user_id: uuid.UUID, doc: dict[str, Any]) -> bytes:
        sealed = Sealed(base64.b64decode(doc["ct"]), base64.b64decode(doc["nonce"]), doc["wk"], doc["kid"])
        return await open_sealed(self.keys, sealed, self._aad(user_id))

    async def _open_session(self, db: AsyncSession, user: AdminUser, scope: str, now: datetime) -> str:
        token = secrets.token_urlsafe(32)
        db.add(
            AdminSession(
                token_hash=sha256_hex(token.encode()),
                user_id=user.id,
                scope=scope,
                totp_version=user.totp_version,
                created_at=now,
                last_seen_at=now,
            )
        )
        await db.flush()
        return token

    @staticmethod
    def _count_failure(user: AdminUser, now: datetime) -> bool:
        """Returns True when this failure locks the account."""
        user.failed_count += 1
        if user.failed_count < LOCK_AFTER_FAILURES:
            return False
        user.failed_count = 0
        user.locked_until = now + timedelta(minutes=LOCK_MINUTES)
        return True

    def _verify_code(
        self, secret: bytes, code: str | None, now: datetime, last_step: int | None, where: str
    ) -> int | None:
        """``verify_totp`` at this machine's time plus the clock offset root set; a refusal is logged with
        its reason and the nearest drift in steps, never with the code."""
        at = now + timedelta(seconds=self.clock_offset_s)
        step = verify_totp(secret, code, at, last_step)
        if step is None:
            reason, drift = totp_rejection(secret, code, at, last_step)
            logger.info(
                "totp_rejected step=%s reason=%s nearest_drift_steps=%s offset_s=%d",
                where,
                reason,
                "none" if drift is None else drift,
                self.clock_offset_s,
            )
        return step

    async def _audit(self, db: AsyncSession, user: AdminUser, action: str, **details: Any) -> None:
        details.setdefault("offset_s", self.clock_offset_s)
        await audit.write(
            db,
            audit.ADMIN,
            actor_sub=str(user.id),
            actor_realm=REALM,
            action=action,
            target_type="admin_user",
            target_id=str(user.id),
            details=details,
        )

    async def create_user(
        self, db: AsyncSession, username: str, roles: Sequence[str]
    ) -> tuple[AdminUser, str]:
        return await create_user(db, username, roles, now=self.clock())

    # -- login --

    async def login(self, source: str, username: str, password: str, code: str | None) -> Opened:
        username = normalise_username(username)
        wait = self.throttle.retry_after(source, username)
        if wait:
            AUTH_FAILURES.labels(realm=REALM, reason="throttled").inc()
            logger.info("admin_login_refused reason=throttled")
            raise SafeError(
                "too_many_attempts",
                "Çok fazla deneme yapıldı. Lütfen biraz sonra yeniden deneyin.",
                status_code=429,
                retryable=True,
                headers={"Retry-After": str(wait)},
            )
        now = self.clock()
        opened: Opened | None = None
        async with self.sessionmaker() as db, db.begin():
            user = (
                await db.execute(select(AdminUser).where(AdminUser.username == username).with_for_update())
            ).scalar_one_or_none()
            # The hash is always computed, so an unknown or closed account answers no faster.
            stored = user.password_hash if user is not None else unknown_account_hash()
            password_ok = await asyncio.to_thread(verify_password, password[:MAX_PASSWORD], stored)
            reason = self._refusal(user, password_ok, now)
            scope, step = "full", None
            if reason is None and user is not None:
                if user.must_change_password or user.totp_secret is None:
                    scope = "enrol"
                else:
                    secret = await self._open(user.id, user.totp_secret)
                    step = self._verify_code(secret, code, now, user.totp_last_step, "login")
                    reason = None if step is not None else "code"
            if user is not None and reason is None:
                user.failed_count = 0
                user.last_login_at = now
                if step is not None:
                    user.totp_last_step = step
                opened = Opened(await self._open_session(db, user, scope, now), scope)
                await self._audit(db, user, "admin.login", scope=scope)
            elif user is not None and reason in ("password", "code", "password_expired"):
                if self._count_failure(user, now):
                    await self._audit(db, user, "admin.locked", minutes=LOCK_MINUTES)
        if opened is None:
            self.throttle.failed(source, username)
            AUTH_FAILURES.labels(realm=REALM, reason=reason or "unknown").inc()
            logger.info("admin_login_refused reason=%s", reason)
            if reason in _STEP_FAILURES:
                logger.info("%s step=login offset_s=%d", _STEP_FAILURES[reason], self.clock_offset_s)
            raise invalid_credentials()
        self.throttle.cleared(source, username)
        logger.info("admin_login_ok scope=%s", opened.scope)
        if opened.scope == "enrol":
            logger.info("enrol_pending step=login: the account still has to set its password and code")
        return opened

    @staticmethod
    def _refusal(user: AdminUser | None, password_ok: bool, now: datetime) -> str | None:
        if user is None:
            return "unknown"
        if user.disabled_at is not None:
            return "disabled"
        if user.locked_until is not None and user.locked_until > now:
            return "locked"
        if not password_ok:
            return "password"
        if user.password_expires_at is not None and user.password_expires_at <= now:
            return "password_expired"
        return None

    # -- sessions --

    async def session(self, token: str) -> SessionInfo:
        """The live session behind a cookie value, with its idle window moved. Raises 401 otherwise."""
        now = self.clock()
        info: SessionInfo | None = None
        code = "unauthorized"
        async with self.sessionmaker() as db, db.begin():
            row = (
                await db.execute(
                    select(AdminSession)
                    .where(AdminSession.token_hash == sha256_hex(token.encode()))
                    .with_for_update()
                )
            ).scalar_one_or_none()
            if row is not None and row.destroyed_at is None:
                user = (
                    await db.execute(select(AdminUser).where(AdminUser.id == row.user_id))
                ).scalar_one_or_none()
                idle = timedelta(minutes=self.settings.admin_idle_minutes)
                life = timedelta(hours=self.settings.admin_session_hours)
                if now - row.last_seen_at > idle or now - row.created_at > life:
                    row.destroyed_at, code = now, "session_expired"
                elif user is None or user.disabled_at is not None or user.totp_version != row.totp_version:
                    row.destroyed_at = now
                else:
                    row.last_seen_at = max(row.last_seen_at, now)
                    info = SessionInfo(
                        token_hash=row.token_hash,
                        user_id=user.id,
                        username=user.username,
                        roles=tuple(user.roles),
                        scope=row.scope,
                        totp_version=row.totp_version,
                        created_at=row.created_at,
                        last_seen_at=row.last_seen_at,
                    )
        if info is None:
            raise _signed_out(code)
        return info

    async def logout(self, token: str) -> None:
        async with self.sessionmaker() as db, db.begin():
            await db.execute(
                update(AdminSession)
                .where(
                    AdminSession.token_hash == sha256_hex(token.encode()), AdminSession.destroyed_at.is_(None)
                )
                .values(destroyed_at=self.clock())
            )

    # -- first login: new password and a one-time-code secret, both or neither --

    async def _pending_secret(self, db: AsyncSession, user: AdminUser, *, fresh: bool) -> bytes:
        """The account's pending one-time-code secret: the one already shown (a reload, a second tab or a
        remount shows the same QR code again, so the one scanned keeps working), or a new one when asked
        for (``fresh``) or when there is none yet."""
        if user.totp_pending is not None and not fresh:
            return await self._open(user.id, user.totp_pending)
        secret = secrets.token_bytes(TOTP_SECRET_BYTES)
        user.totp_pending = await self._seal(user.id, secret)
        logger.info("enrol_secret_made fresh=%s", "yes" if fresh else "first")
        return secret

    async def begin_first_login(self, session: SessionInfo, *, fresh: bool = False) -> dict[str, str]:
        """The account's pending one-time-code secret, made once and shown again on every call until
        ``fresh`` asks for a new one; it counts only after :meth:`complete_first_login` has seen a code
        made from it."""
        async with self.sessionmaker() as db, db.begin():
            user = (
                await db.execute(select(AdminUser).where(AdminUser.id == session.user_id).with_for_update())
            ).scalar_one()
            secret = await self._pending_secret(db, user, fresh=fresh)
        b32 = base64.b32encode(secret).decode()
        return {"totp_secret": b32, "otpauth_uri": otpauth_uri(session.username, b32)}

    async def begin_terminal_enrolment(self, username: str, *, fresh: bool = False) -> dict[str, str]:
        """``onvizitctl admin enrol``: the pending secret of an account that has not finished enrolment."""
        async with self.sessionmaker() as db, db.begin():
            user = (
                await db.execute(
                    select(AdminUser)
                    .where(AdminUser.username == normalise_username(username))
                    .with_for_update()
                )
            ).scalar_one_or_none()
            if user is None or user.disabled_at is not None:
                raise AccountError("unknown_account")
            if not user.must_change_password and user.totp_secret is not None:
                raise AccountError("already_enrolled")
            secret = await self._pending_secret(db, user, fresh=fresh)
        b32 = base64.b32encode(secret).decode()
        return {"totp_secret": b32, "otpauth_uri": otpauth_uri(user.username, b32)}

    async def complete_terminal_enrolment(self, username: str, new_password: str, code: str) -> None:
        """Finish an enrolment at the pod's terminal (root): the same checks as the panel's first sign-in
        (new password rules, the code at this clock plus the offset, the lock after repeated failures),
        audited as ``admin.first_login`` with ``via: terminal``. Every session of the account ends."""
        now = self.clock()
        error: str | None = None
        async with self.sessionmaker() as db, db.begin():
            user = (
                await db.execute(
                    select(AdminUser)
                    .where(AdminUser.username == normalise_username(username))
                    .with_for_update()
                )
            ).scalar_one_or_none()
            if user is None or user.disabled_at is not None:
                raise AccountError("unknown_account")
            if user.totp_pending is None:
                logger.info("enrol_pending step=terminal reason=not_begun")
                raise AccountError("first_login_not_begun")
            if weak_password(new_password, user.username) or await asyncio.to_thread(
                verify_password, new_password, user.password_hash
            ):
                logger.info("password_rejected step=terminal reason=weak_password")
                raise AccountError("weak_password")
            step = self._verify_code(
                await self._open(user.id, user.totp_pending), code, now, None, "terminal"
            )
            if step is None:
                error = "code_rejected"
                if self._count_failure(user, now):
                    await end_sessions(db, user.id, now)
                    await self._audit(db, user, "admin.locked", minutes=LOCK_MINUTES)
            else:
                user.password_hash = await asyncio.to_thread(hash_password, new_password)
                user.must_change_password = False
                user.password_expires_at = None
                user.totp_secret, user.totp_pending = user.totp_pending, None
                user.totp_version += 1
                user.totp_last_step = step
                user.failed_count = 0
                user.locked_until = None
                await end_sessions(db, user.id, now)
                await self._audit(db, user, "admin.first_login", via="terminal")
        if error is not None:
            raise AccountError(error)
        logger.info("admin_first_login_ok via=terminal")

    async def complete_first_login(self, session: SessionInfo, new_password: str, code: str) -> Opened:
        now = self.clock()
        opened: Opened | None = None
        error: SafeError | None = None
        async with self.sessionmaker() as db, db.begin():
            user = (
                await db.execute(select(AdminUser).where(AdminUser.id == session.user_id).with_for_update())
            ).scalar_one()
            if user.totp_pending is None:
                error = SafeError("first_login_not_begun", "Önce doğrulama kodu kurulmalı.", status_code=409)
            elif weak_password(new_password, user.username) or await asyncio.to_thread(
                verify_password, new_password, user.password_hash
            ):
                error = SafeError(
                    "weak_password",
                    f"Yeni şifre en az {MIN_PASSWORD} karakter olmalı, kullanıcı adını içermemeli ve "
                    "tek kullanımlık şifreden farklı olmalı.",
                    status_code=422,
                )
            else:
                step = self._verify_code(
                    await self._open(user.id, user.totp_pending), code, now, None, "first_login"
                )
                if step is None:
                    error = invalid_credentials()
                    if self._count_failure(user, now):
                        await end_sessions(db, user.id, now)
                        await self._audit(db, user, "admin.locked", minutes=LOCK_MINUTES)
                else:
                    user.password_hash = await asyncio.to_thread(hash_password, new_password)
                    user.must_change_password = False
                    user.password_expires_at = None
                    user.totp_secret, user.totp_pending = user.totp_pending, None
                    user.totp_version += 1
                    user.totp_last_step = step
                    user.failed_count = 0
                    user.last_login_at = now
                    await end_sessions(db, user.id, now)  # the one-time-password session included
                    opened = Opened(await self._open_session(db, user, "full", now), "full")
                    await self._audit(db, user, "admin.first_login")
        if opened is None:
            logger.info("admin_first_login_refused code=%s", error.code if error else "unknown")
            if error is not None and error.code == "first_login_not_begun":
                logger.info("enrol_pending step=first_login reason=not_begun")
            elif error is not None and error.code == "weak_password":
                logger.info("password_rejected step=first_login reason=weak_password")
            raise error or invalid_credentials()
        logger.info("admin_first_login_ok")
        return opened

    # -- the signed-in account: own password, own one-time-code secret --

    async def _reauth(
        self, db: AsyncSession, session: SessionInfo, password: str, code: str | None, now: datetime
    ) -> tuple[AdminUser, int | None, SafeError | None]:
        """The account behind ``session``, locked, after its password and a fresh code were checked again.
        A wrong one counts like a failed login, so a taken-over browser cannot try passwords for long:
        the account locks and its sessions end."""
        user = (
            await db.execute(select(AdminUser).where(AdminUser.id == session.user_id).with_for_update())
        ).scalar_one()
        password_ok = await asyncio.to_thread(verify_password, password[:MAX_PASSWORD], user.password_hash)
        step = None
        if not password_ok:
            logger.info("password_rejected step=reauth")
        elif user.totp_secret is None:
            logger.info("enrol_pending step=reauth")
        else:
            secret = await self._open(user.id, user.totp_secret)
            step = self._verify_code(secret, code, now, user.totp_last_step, "reauth")
        if step is None:
            if self._count_failure(user, now):
                await end_sessions(db, user.id, now)
                await self._audit(db, user, "admin.locked", minutes=LOCK_MINUTES)
            return user, None, reauth_failed()
        user.failed_count = 0
        user.totp_last_step = step
        return user, step, None

    async def change_password(
        self, session: SessionInfo, current_password: str, code: str, new_password: str
    ) -> Opened:
        """A new password for the signed-in account. Every session of the account ends and a new one is
        opened for this browser."""
        now = self.clock()
        opened: Opened | None = None
        error: SafeError | None = None
        async with self.sessionmaker() as db, db.begin():
            user, _, error = await self._reauth(db, session, current_password, code, now)
            if error is None:
                if weak_password(new_password, user.username) or new_password == current_password:
                    error = weak_password_error()
                else:
                    user.password_hash = await asyncio.to_thread(hash_password, new_password)
                    await end_sessions(db, user.id, now)
                    opened = Opened(await self._open_session(db, user, "full", now), "full")
                    await self._audit(db, user, "admin.password_changed")
        if opened is None:
            logger.info("admin_password_change_refused code=%s", error.code if error else "unknown")
            raise error or reauth_failed()
        return opened

    async def begin_totp_change(
        self, session: SessionInfo, current_password: str, code: str
    ) -> dict[str, str]:
        """A fresh one-time-code secret for the signed-in account, shown once. The old one keeps working
        until :meth:`complete_totp_change` has seen a code made from the new one."""
        now = self.clock()
        secret = secrets.token_bytes(TOTP_SECRET_BYTES)
        error: SafeError | None = None
        async with self.sessionmaker() as db, db.begin():
            user, _, error = await self._reauth(db, session, current_password, code, now)
            if error is None:
                user.totp_pending = await self._seal(user.id, secret)
        if error is not None:
            logger.info("admin_code_change_refused code=%s", error.code)
            raise error
        b32 = base64.b32encode(secret).decode()
        return {"totp_secret": b32, "otpauth_uri": otpauth_uri(session.username, b32)}

    async def complete_totp_change(self, session: SessionInfo, code: str) -> Opened:
        now = self.clock()
        opened: Opened | None = None
        error: SafeError | None = None
        async with self.sessionmaker() as db, db.begin():
            user = (
                await db.execute(select(AdminUser).where(AdminUser.id == session.user_id).with_for_update())
            ).scalar_one()
            if user.totp_pending is None:
                error = SafeError(
                    "code_change_not_begun", "Önce yeni doğrulama kodu kurulmalı.", status_code=409
                )
            else:
                step = self._verify_code(
                    await self._open(user.id, user.totp_pending), code, now, None, "code_change"
                )
                if step is None:
                    error = reauth_failed()
                    if self._count_failure(user, now):
                        await end_sessions(db, user.id, now)
                        await self._audit(db, user, "admin.locked", minutes=LOCK_MINUTES)
                else:
                    user.totp_secret, user.totp_pending = user.totp_pending, None
                    user.totp_version += 1
                    user.totp_last_step = step
                    user.failed_count = 0
                    await end_sessions(db, user.id, now)
                    opened = Opened(await self._open_session(db, user, "full", now), "full")
                    await self._audit(db, user, "admin.code_changed")
        if opened is None:
            logger.info("admin_code_change_refused code=%s", error.code if error else "unknown")
            raise error or reauth_failed()
        return opened
