"""RB-10: local admin accounts and sessions for the on-prem profile, optional booth device tokens.

Accounts here are work aliases made up for the tests ("yonetici-a"); no real account is created anywhere.
"""

from __future__ import annotations

import asyncio
import base64
import logging
import re
from contextlib import aclosing
from datetime import UTC, datetime, timedelta
from typing import Any

import asyncpg
import httpx
import pytest
from alembic import command
from fastapi import Request

from onvizit_api import cli, deps, local_auth
from onvizit_api.config import Settings
from onvizit_api.db import alembic_config
from tests.conftest import client_for, make_settings
from tests.test_config_onprem import onprem

ORIGIN = "https://testserver"
USER = "yonetici-a"
NEW_PASSWORD = "uzun-bir-parola-2026-kasa"
START = datetime(2026, 12, 19, 9, 0, 0, tzinfo=UTC)
BAD = {"error": "invalid_credentials"}


class Clock:
    def __init__(self) -> None:
        self.now = START

    def __call__(self) -> datetime:
        return self.now

    def forward(self, **delta: float) -> None:
        self.now += timedelta(**delta)


# --- pure functions ---------------------------------------------------------------------------------


def test_password_hash_is_salted_scrypt_and_verifies():
    one, two = local_auth.hash_password("parola-bir-iki-uc"), local_auth.hash_password("parola-bir-iki-uc")
    assert one.startswith("scrypt$") and one != two
    assert "parola" not in one
    assert local_auth.verify_password("parola-bir-iki-uc", one)
    assert not local_auth.verify_password("parola-bir-iki-ux", one)
    assert not local_auth.verify_password("parola-bir-iki-uc", "scrypt$broken")


def test_one_time_code_matches_rfc_6238_vector():
    # RFC 6238 appendix B, SHA-1, T = 59 s: 94287082 with eight digits, so 287082 with six.
    assert local_auth.totp_code(b"12345678901234567890", 59 // 30) == "287082"


def test_one_time_code_accepts_one_step_of_skew_and_never_a_used_step():
    secret = b"s" * 20
    now = START
    step = int(now.timestamp()) // 30

    def check(offset: int, last_step: int | None) -> int | None:
        return local_auth.verify_totp(secret, local_auth.totp_code(secret, step + offset), now, last_step)

    for off in (-1, 0, 1):
        assert check(off, None) == step + off
    for off in (-2, 2):
        assert check(off, None) is None
    # A code is good once: the step it matched, and every earlier one, is closed afterwards.
    assert check(0, step) is None
    assert check(-1, step) is None
    assert check(1, step) == step + 1
    for junk in ("", "12345", "1234567", "abcdef", None):
        assert local_auth.verify_totp(secret, junk, now, None) is None


def test_throttle_counts_per_source_and_username():
    clock = Clock()
    t = local_auth.LoginThrottle(clock, max_failures=3, window_s=60)
    for _ in range(3):
        assert t.retry_after("192.0.2.1", "a") == 0
        t.failed("192.0.2.1", "a")
    assert t.retry_after("192.0.2.1", "a") > 0
    assert t.retry_after("192.0.2.2", "a") == 0  # another address is not held back
    assert t.retry_after("192.0.2.1", "b") == 0  # nor another username from the same address
    clock.forward(seconds=61)
    assert t.retry_after("192.0.2.1", "a") == 0


def test_onprem_profile_uses_local_factors_and_single_person_approval(tmp_path):
    s = onprem(tmp_path)
    assert (s.ops_required_acr, s.ops_required_amr) == ("local-2fa", "otp")
    assert s.two_person_required is False
    assert s.booth_require_device_token is False
    assert onprem(tmp_path, two_person_approval=True).two_person_required is True


def test_cloud_profile_keeps_two_person_approval_and_hardware_key(tmp_path):
    s = make_settings("postgresql+asyncpg://u:p@127.0.0.1/x", tmp_path)
    assert (s.ops_required_acr, s.ops_required_amr) == ("webauthn", "hwk")
    assert s.two_person_required is True
    # The switch belongs to the on-prem profile: it cannot turn the rule off in today's deployment.
    off = make_settings("postgresql+asyncpg://u:p@127.0.0.1/x", tmp_path, two_person_approval=False)
    assert off.two_person_required is True


# --- helpers ----------------------------------------------------------------------------------------

pytest_integration = pytest.mark.integration


def _onprem_app(app_factory, **overrides: Any):
    app = app_factory(deployment="onprem", keycloak_admin_client_id="", **overrides)
    clock = Clock()
    auth = app.state.services.local_auth
    auth.clock = clock
    auth.throttle.clock = clock

    async def whoami(request: Request) -> dict[str, Any]:
        p = await deps.admin_principal(request, "platform_operator")
        return {"sub": p.sub, "realm": p.realm, "roles": sorted(p.roles), "assertion": p.assertion()}

    app.add_api_route("/t/whoami", whoami, methods=["GET", "POST"])
    return app, clock


@pytest.fixture
def pod(app_factory):
    return _onprem_app(app_factory)


def _code(secret_b32: str, clock: Clock, offset: int = 0) -> str:
    secret = base64.b32decode(secret_b32)
    return local_auth.totp_code(secret, int(clock.now.timestamp()) // 30 + offset)


async def _provision(app, username: str = USER, roles: tuple[str, ...] = ("platform_operator",)) -> str:
    """What the installer does: an account with a one-time password. Returns that password."""
    svc = app.state.services
    async with svc.sessionmaker() as db, db.begin():
        _, password = await svc.local_auth.create_user(db, username, roles)
    return password


async def _login(c: httpx.AsyncClient, username: str, password: str, code: str | None = None, **headers: str):
    body = {"username": username, "password": password}
    if code is not None:
        body["code"] = code
    return await c.post("/admin/v1/auth/login", json=body, headers={"Origin": ORIGIN, **headers})


async def _enrol(app, clock: Clock, username: str = USER, new_password: str = NEW_PASSWORD) -> str:
    """First login to the end: one-time password, new password, one-time-code secret. Returns the secret."""
    one_time = await _provision(app, username)
    async with client_for(app) as c:
        r = await _login(c, username, one_time)
        assert r.status_code == 200, r.text
        csrf = r.json()["csrf_token"]
        h = {"Origin": ORIGIN, "X-CSRF": csrf}
        begun = await c.post("/admin/v1/auth/first-login/begin", headers=h)
        assert begun.status_code == 200, begun.text
        secret = begun.json()["totp_secret"]
        done = await c.post(
            "/admin/v1/auth/first-login/complete",
            json={"new_password": new_password, "code": _code(secret, clock)},
            headers=h,
        )
        assert done.status_code == 200, done.text
    clock.forward(seconds=30)  # the code used for enrolment is spent
    return secret


async def _session(app, clock: Clock, secret: str, username: str = USER) -> tuple[httpx.AsyncClient, str]:
    c = client_for(app)
    r = await _login(c, username, NEW_PASSWORD, _code(secret, clock))
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "ok"
    return c, r.json()["csrf_token"]


def _error(r: httpx.Response) -> dict[str, Any]:
    return {"error": r.json()["error"]["code"]}


async def _rows(dsn: str, sql: str, *args: Any) -> list[asyncpg.Record]:
    conn = await asyncpg.connect(dsn)
    try:
        return await conn.fetch(sql, *args)
    finally:
        await conn.close()


# --- first login ------------------------------------------------------------------------------------


@pytest_integration
async def test_first_login_forces_a_new_password_and_a_one_time_code(pod, raw_dsn):
    app, clock = pod
    one_time = await _provision(app)
    async with client_for(app) as c:
        r = await _login(c, USER, one_time)
        assert r.status_code == 200
        assert r.json()["status"] == "password_change_required"
        h = {"Origin": ORIGIN, "X-CSRF": r.json()["csrf_token"]}
        # Until the password is changed the session opens nothing but the first-login steps.
        refused = await c.get("/t/whoami")
        assert (refused.status_code, _error(refused)) == (403, {"error": "password_change_required"})

        secret = (await c.post("/admin/v1/auth/first-login/begin", headers=h)).json()["totp_secret"]
        for weak in ("kisa", one_time, f"{USER}-{USER}-123"):
            r = await c.post(
                "/admin/v1/auth/first-login/complete",
                json={"new_password": weak, "code": _code(secret, clock)},
                headers=h,
            )
            assert (r.status_code, _error(r)) == (422, {"error": "weak_password"}), weak
        r = await c.post(
            "/admin/v1/auth/first-login/complete",
            json={"new_password": NEW_PASSWORD, "code": "000000"},
            headers=h,
        )
        assert (r.status_code, _error(r)) == (401, BAD)
        r = await c.post(
            "/admin/v1/auth/first-login/complete",
            json={"new_password": NEW_PASSWORD, "code": _code(secret, clock)},
            headers=h,
        )
        assert r.status_code == 200 and r.json()["status"] == "ok"
        who = (await c.get("/t/whoami")).json()
    assert who["realm"] == "ops" and who["roles"] == ["platform_operator"]
    a = who["assertion"]
    assert (a["acr"], a["amr"]) == ("local-2fa", ["pwd", "otp"])
    assert a["credential_id"] == f"totp:{who['sub']}:1"

    # The one-time password is dead, and the stored row holds neither password nor secret in the clear.
    async with client_for(app) as c:
        clock.forward(seconds=30)
        assert (await _login(c, USER, one_time, _code(secret, clock))).status_code == 401
        assert (await _login(c, USER, one_time)).status_code == 401
    row = (await _rows(raw_dsn, "SELECT * FROM admin_users"))[0]
    stored = " ".join(str(v) for v in row.values())
    for clear in (one_time, NEW_PASSWORD, secret, base64.b32decode(secret).hex()):
        assert clear not in stored
    assert row["must_change_password"] is False


@pytest_integration
async def test_one_time_password_expires(pod):
    app, clock = pod
    one_time = await _provision(app)
    clock.forward(hours=local_auth.ONE_TIME_PASSWORD_HOURS, minutes=1)
    async with client_for(app) as c:
        r = await _login(c, USER, one_time)
        assert (r.status_code, _error(r)) == (401, BAD)


# --- login failures all look the same ---------------------------------------------------------------


@pytest_integration
async def test_wrong_password_wrong_code_unknown_user_and_locked_account_answer_alike(pod):
    app, clock = pod
    secret = await _enrol(app, clock)
    async with client_for(app) as c:
        wrong_password = await _login(c, USER, "yanlis-parola-yanlis", _code(secret, clock))
        wrong_code = await _login(c, USER, NEW_PASSWORD, "000000")
        no_code = await _login(c, USER, NEW_PASSWORD)
        unknown = await _login(c, "kimse-yok", NEW_PASSWORD, _code(secret, clock))
        answers = [wrong_password, wrong_code, no_code, unknown]
        # Lock the account from many addresses (the per-address throttle never trips), then try the
        # right credentials from a fresh address.
        for i in range(local_auth.LOCK_AFTER_FAILURES):
            via = {"X-Forwarded-For": f"198.51.100.{i}"}
            r = await _login(c, USER, "yanlis-parola-yanlis", "000000", **via)
            assert r.status_code == 401
        clock.forward(seconds=30)
        fresh = {"X-Forwarded-For": "203.0.113.1"}
        locked = await _login(c, USER, NEW_PASSWORD, _code(secret, clock), **fresh)
        answers.append(locked)
        for r in answers:
            assert r.status_code == 401
            assert r.json() == wrong_password.json()
            assert _error(r) == BAD
            assert "set-cookie" not in r.headers
        clock.forward(minutes=local_auth.LOCK_MINUTES, seconds=30)
        ok = await _login(c, USER, NEW_PASSWORD, _code(secret, clock), **{"X-Forwarded-For": "203.0.113.1"})
        assert ok.status_code == 200


@pytest_integration
async def test_a_code_cannot_be_used_twice(pod):
    app, clock = pod
    secret = await _enrol(app, clock)
    code = _code(secret, clock)
    async with client_for(app) as c:
        assert (await _login(c, USER, NEW_PASSWORD, code)).status_code == 200
    async with client_for(app) as c:
        again = await _login(c, USER, NEW_PASSWORD, code)
        assert (again.status_code, _error(again)) == (401, BAD)


@pytest_integration
async def test_one_step_of_clock_skew_is_accepted_two_are_not(pod):
    app, clock = pod
    secret = await _enrol(app, clock)
    clock.forward(minutes=2)  # well past the step the enrolment code used
    async with client_for(app) as c:
        assert (await _login(c, USER, NEW_PASSWORD, _code(secret, clock, -2))).status_code == 401
        assert (await _login(c, USER, NEW_PASSWORD, _code(secret, clock, 2))).status_code == 401
        assert (await _login(c, USER, NEW_PASSWORD, _code(secret, clock, -1))).status_code == 200
        assert (await _login(c, USER, NEW_PASSWORD, _code(secret, clock, 1))).status_code == 200
        # The step in between is older than the last one used.
        assert (await _login(c, USER, NEW_PASSWORD, _code(secret, clock, 0))).status_code == 401


@pytest_integration
async def test_throttle_by_source_address_and_username(pod):
    app, clock = pod
    secret = await _enrol(app, clock)
    a, b = {"X-Forwarded-For": "192.0.2.7"}, {"X-Forwarded-For": "192.0.2.8"}
    async with client_for(app) as c:
        for _ in range(local_auth.THROTTLE_FAILURES):
            assert (await _login(c, USER, "yanlis-parola-yanlis", "000000", **a)).status_code == 401
        held = await _login(c, USER, NEW_PASSWORD, _code(secret, clock), **a)
        assert (held.status_code, _error(held)) == (429, {"error": "too_many_attempts"})
        assert int(held.headers["retry-after"]) > 0
        # An unknown username is held back the same way, so the answer says nothing about the account.
        for _ in range(local_auth.THROTTLE_FAILURES):
            assert (await _login(c, "kimse-yok", "yanlis-parola-yanlis", **a)).status_code == 401
        assert (await _login(c, "kimse-yok", "yanlis-parola-yanlis", **a)).status_code == 429
        # Another address is not held back: nobody can shut the administrator out from their own desk.
        assert (await _login(c, USER, NEW_PASSWORD, _code(secret, clock), **b)).status_code == 200
        clock.forward(seconds=local_auth.THROTTLE_WINDOW_S + 1)
        assert (await _login(c, USER, NEW_PASSWORD, _code(secret, clock), **a)).status_code == 200


# --- sessions ---------------------------------------------------------------------------------------


@pytest_integration
async def test_idle_session_expires(pod):
    app, clock = pod
    secret = await _enrol(app, clock)
    c, _ = await _session(app, clock, secret)
    async with aclosing(c):
        clock.forward(minutes=29)
        assert (await c.get("/t/whoami")).status_code == 200
        clock.forward(minutes=29)
        assert (await c.get("/t/whoami")).status_code == 200  # the last request moved the window
        clock.forward(minutes=31)
        r = await c.get("/t/whoami")
        assert (r.status_code, _error(r)) == (401, {"error": "session_expired"})
        clock.forward(seconds=-60 * 31)  # and it stays closed even if the clock is put back
        assert (await c.get("/t/whoami")).status_code == 401


@pytest_integration
async def test_session_ends_after_the_absolute_limit_even_when_in_use(pod):
    app, clock = pod
    secret = await _enrol(app, clock)
    c, _ = await _session(app, clock, secret)
    async with aclosing(c):
        for _ in range(8 * 3 - 1):  # 7 h 40 min of steady use
            clock.forward(minutes=20)
            assert (await c.get("/t/whoami")).status_code == 200
        clock.forward(minutes=21)
        r = await c.get("/t/whoami")
        assert (r.status_code, _error(r)) == (401, {"error": "session_expired"})


@pytest_integration
async def test_logout_and_account_closing_end_the_session(pod, raw_dsn):
    app, clock = pod
    secret = await _enrol(app, clock)
    c, csrf = await _session(app, clock, secret)
    async with aclosing(c):
        r = await c.post("/admin/v1/auth/logout", headers={"Origin": ORIGIN, "X-CSRF": csrf})
        assert r.status_code == 204
        assert (await c.get("/t/whoami")).status_code == 401
    clock.forward(seconds=30)
    c, _ = await _session(app, clock, secret)
    async with aclosing(c):
        assert (await c.get("/t/whoami")).status_code == 200
        conn = await asyncpg.connect(raw_dsn)
        try:
            await conn.execute("UPDATE admin_users SET disabled_at = now()")
        finally:
            await conn.close()
        assert (await c.get("/t/whoami")).status_code == 401
    # Only the hash of a session token is stored.
    for row in await _rows(raw_dsn, "SELECT token_hash FROM admin_sessions"):
        assert re.fullmatch(r"[0-9a-f]{64}", row["token_hash"])


@pytest_integration
async def test_state_changes_need_the_csrf_header_and_the_panel_origin(pod):
    app, clock = pod
    secret = await _enrol(app, clock)
    # A login form posted from another site is refused before the password is looked at.
    async with client_for(app) as other:
        r = await other.post(
            "/admin/v1/auth/login",
            json={"username": USER, "password": NEW_PASSWORD, "code": _code(secret, clock)},
            headers={"Origin": "https://baska-site.example"},
        )
        assert (r.status_code, _error(r)) == (403, {"error": "origin_mismatch"})
        r = await other.post("/admin/v1/auth/login", json={"username": USER, "password": NEW_PASSWORD})
        assert (r.status_code, _error(r)) == (403, {"error": "origin_mismatch"})
    c, csrf = await _session(app, clock, secret)
    async with aclosing(c):
        r = await c.post("/t/whoami", headers={"Origin": ORIGIN})
        assert (r.status_code, _error(r)) == (403, {"error": "csrf_failed"})
        r = await c.post("/t/whoami", headers={"Origin": ORIGIN, "X-CSRF": "x" * 64})
        assert (r.status_code, _error(r)) == (403, {"error": "csrf_failed"})
        r = await c.post("/t/whoami", headers={"Origin": "https://baska-site.example", "X-CSRF": csrf})
        assert (r.status_code, _error(r)) == (403, {"error": "origin_mismatch"})
        assert (await c.post("/t/whoami", headers={"Origin": ORIGIN, "X-CSRF": csrf})).status_code == 200
        # The page can read its CSRF value again after a reload; the cookie itself is not readable.
        info = (await c.get("/admin/v1/auth/session")).json()
        assert info["csrf_token"] == csrf
        assert info["two_person_approval"] is False
        assert info["roles"] == ["platform_operator"]


@pytest_integration
async def test_roles_are_checked(pod):
    app, clock = pod
    one_time = await _provision(app, "denetci-a", ("auditor",))
    async with client_for(app) as c:
        r = await _login(c, "denetci-a", one_time)
        h = {"Origin": ORIGIN, "X-CSRF": r.json()["csrf_token"]}
        secret = (await c.post("/admin/v1/auth/first-login/begin", headers=h)).json()["totp_secret"]
        r = await c.post(
            "/admin/v1/auth/first-login/complete",
            json={"new_password": NEW_PASSWORD, "code": _code(secret, clock)},
            headers=h,
        )
        assert r.status_code == 200
        r = await c.get("/t/whoami")  # needs platform_operator
        assert (r.status_code, _error(r)) == (403, {"error": "forbidden"})


# --- cookie and transport ---------------------------------------------------------------------------


def _cookie(r: httpx.Response) -> str:
    return r.headers["set-cookie"]


@pytest_integration
async def test_cookie_is_host_prefixed_and_secure_over_https(pod):
    app, clock = pod
    secret = await _enrol(app, clock)
    async with client_for(app) as c:
        info = (await c.get("/admin/v1/auth/info")).json()
        assert info == {
            "scheme": "https",
            "warnings": [],
            "server_time": "2026-12-19T09:00:30.000Z",
            "totp_clock_offset_s": 0,
            "clock_offset_source": "none",
            "ntp_status": "off",
            "ntp_checked_at": None,
        }
        r = await _login(c, USER, NEW_PASSWORD, _code(secret, clock))
        cookie = _cookie(r)
        assert cookie.startswith("__Host-onvizit_admin=")
        parts = {p.strip().lower() for p in cookie.split(";")[1:]}
        assert {"secure", "httponly", "samesite=strict", "path=/"} <= parts
        assert not any(p.startswith("domain") for p in parts)
        token = cookie.split(";")[0].split("=", 1)[1]
        assert token not in r.text  # the body never repeats the session token


@pytest_integration
async def test_plain_http_cookie_cannot_be_secure_and_the_panel_is_warned(app_factory):
    app, clock = _onprem_app(app_factory, access_scheme="http")
    one_time = await _provision(app)
    origin = "http://testserver"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=origin) as c:
        info = (await c.get("/admin/v1/auth/info")).json()
        assert info["scheme"] == "http"
        assert [w["code"] for w in info["warnings"]] == ["plain_http"]
        assert "şifre" in info["warnings"][0]["message_tr"].lower()
        r = await c.post(
            "/admin/v1/auth/login", json={"username": USER, "password": one_time}, headers={"Origin": origin}
        )
        assert r.status_code == 200
        cookie = _cookie(r)
        assert cookie.startswith("onvizit_admin=")  # a __Host- cookie is dropped by browsers without Secure
        parts = {p.strip().lower() for p in cookie.split(";")[1:]}
        assert "secure" not in parts
        assert {"httponly", "samesite=strict", "path=/"} <= parts
        h = {"Origin": origin, "X-CSRF": r.json()["csrf_token"]}
        begun = await c.post("/admin/v1/auth/first-login/begin", headers=h)
        secret = begun.json()["totp_secret"]
        r = await c.post(
            "/admin/v1/auth/first-login/complete",
            json={"new_password": NEW_PASSWORD, "code": _code(secret, clock)},
            headers=h,
        )
        assert r.status_code == 200
        # The warning stands on every signed-in page too.
        session = (await c.get("/admin/v1/auth/session")).json()
        assert [w["code"] for w in session["warnings"]] == ["plain_http"]


# --- privacy ----------------------------------------------------------------------------------------


@pytest_integration
async def test_username_password_and_codes_are_never_logged_or_audited(pod, raw_dsn, caplog):
    app, clock = pod
    caplog.set_level(logging.DEBUG)
    secret = await _enrol(app, clock)
    code = _code(secret, clock)
    async with client_for(app) as c:
        await _login(c, USER, "yanlis-parola-yanlis", "000000")
        await _login(c, "kimse-yok", "yanlis-parola-yanlis", "000000")
        r = await _login(c, USER, NEW_PASSWORD, code)
        await c.post("/admin/v1/auth/logout", headers={"Origin": ORIGIN, "X-CSRF": r.json()["csrf_token"]})
    assert "admin_login" in caplog.text  # the attempts are logged, without who
    audit = await _rows(raw_dsn, "SELECT actor_sub, action, target_id, details::text AS d FROM audit_log")
    assert {"admin.login", "admin.first_login"} <= {a["action"] for a in audit}
    seen = caplog.text + " ".join(" ".join(str(v) for v in a.values()) for a in audit)
    for private in (USER, "kimse-yok", NEW_PASSWORD, "yanlis-parola-yanlis", secret, code):
        assert private not in seen


# --- today's deployment is untouched ----------------------------------------------------------------


@pytest_integration
async def test_cloud_profile_has_no_local_login(app_factory):
    app = app_factory()
    assert app.state.services.local_auth is None
    async with client_for(app) as c:
        r = await c.post(
            "/admin/v1/auth/login", json={"username": USER, "password": "x"}, headers={"Origin": ORIGIN}
        )
        assert r.status_code == 404
        assert (await c.get("/admin/v1/auth/info")).status_code == 404
        assert (await c.post("/api/v1/booth/device/enrol", json={"token": "x" * 43})).status_code == 404
        assert (await c.get("/api/v1/booth/departments")).status_code == 200


# --- booth device tokens ----------------------------------------------------------------------------


async def _add_device(app, label: str = "kiosk-1") -> tuple[str, str]:
    svc = app.state.services
    async with svc.sessionmaker() as db, db.begin():
        device, token = await local_auth.add_device(db, label)
    return str(device.id), token


@pytest_integration
async def test_booth_opens_without_a_device_token_by_default(pod):
    app, _ = pod
    seen: dict[str, str] = {}

    async def kiosk(request: Request) -> dict[str, str]:
        return {"kiosk": deps.kiosk_id(request)}

    app.add_api_route("/api/v1/booth/t-kiosk", kiosk, methods=["GET"])
    async with client_for(app) as c:
        assert (await c.get("/api/v1/booth/departments")).status_code == 200
        # Without a token the kiosk is known by its source address (for rate limits).
        seen = (await c.get("/api/v1/booth/t-kiosk", headers={"X-Forwarded-For": "192.0.2.21"})).json()
    assert seen == {"kiosk": "addr:192.0.2.21"}


@pytest_integration
async def test_unenrolled_device_cannot_call_booth_routes_when_tokens_are_required(app_factory, raw_dsn):
    app, _ = _onprem_app(app_factory, booth_require_device_token=True)
    device_id, token = await _add_device(app)
    async with client_for(app) as c:
        for path in ("/api/v1/booth/departments", "/api/v1/booth/languages"):
            r = await c.get(path)
            assert (r.status_code, _error(r)) == (401, {"error": "device_not_enrolled"})
        r = await c.post("/api/v1/booth/sessions", json={})
        assert (r.status_code, _error(r)) == (401, {"error": "device_not_enrolled"})
        r = await c.get("/api/v1/booth/departments", headers={"X-Onvizit-Device": "y" * 43})
        assert r.status_code == 401
        r = await c.post("/api/v1/booth/device/enrol", json={"token": "y" * 43})
        assert (r.status_code, _error(r)) == (401, {"error": "device_not_enrolled"})

        r = await c.post("/api/v1/booth/device/enrol", json={"token": token})
        assert r.status_code == 204
        cookie = _cookie(r)
        assert cookie.startswith("__Host-onvizit_device=")
        parts = {p.strip().lower() for p in cookie.split(";")[1:]}
        assert {"secure", "httponly", "samesite=strict", "path=/"} <= parts
        assert (await c.get("/api/v1/booth/departments")).status_code == 200

        async with app.state.services.sessionmaker() as db, db.begin():
            assert await local_auth.revoke_device(db, device_id) is True
        r = await c.get("/api/v1/booth/departments")
        assert (r.status_code, _error(r)) == (401, {"error": "device_not_enrolled"})
    row = (await _rows(raw_dsn, "SELECT * FROM booth_devices"))[0]
    assert token not in " ".join(str(v) for v in row.values())
    # The health routes stay open: the supervisor has no device token.
    async with client_for(app) as c:
        assert (await c.get("/healthz")).status_code == 200


@pytest_integration
async def test_enrolled_device_names_the_kiosk(app_factory):
    app, _ = _onprem_app(app_factory, booth_require_device_token=True)
    device_id, token = await _add_device(app)

    async def kiosk(request: Request) -> dict[str, str]:
        await deps.booth_device_guard(request)
        return {"kiosk": deps.kiosk_id(request)}

    app.add_api_route("/t/kiosk", kiosk, methods=["GET"])
    async with client_for(app) as c:
        r = await c.get("/t/kiosk", headers={"X-Onvizit-Device": token})
        assert r.json() == {"kiosk": f"device:{device_id}"}


# --- installer command ------------------------------------------------------------------------------


def _cli(db_url: str, *args: str) -> int:
    return cli.admin_main([*args, "--database-url", db_url])


@pytest_integration
def test_first_admin_command_prints_a_one_time_password_once(db_url, raw_dsn, capsys):
    assert _cli(db_url, "create-first-admin", "--username", USER) == 0
    out = capsys.readouterr().out
    password = re.search(r"^one-time password: (\S+)$", out, re.M).group(1)
    assert len(password) >= 20
    rows = asyncio.run(_rows(raw_dsn, "SELECT * FROM admin_users"))
    assert len(rows) == 1
    row = rows[0]
    assert row["must_change_password"] is True and row["password_expires_at"] is not None
    assert row["totp_secret"] is None
    assert password not in " ".join(str(v) for v in row.values())
    assert local_auth.verify_password(password, row["password_hash"])
    # A second "first admin" is refused, and nothing is printed that looks like a password.
    assert _cli(db_url, "create-first-admin", "--username", "yonetici-b") == 2
    captured = capsys.readouterr()
    assert "one-time password" not in captured.out + captured.err
    assert len(asyncio.run(_rows(raw_dsn, "SELECT 1 FROM admin_users"))) == 1
    audit = asyncio.run(_rows(raw_dsn, "SELECT actor_realm, action, details::text AS d FROM audit_log"))
    assert [(a["actor_realm"], a["action"]) for a in audit] == [("local-cli", "admin.user_created")]
    assert USER not in audit[0]["d"] and password not in audit[0]["d"]


@pytest_integration
def test_admin_commands_add_reset_and_refuse_bad_names(db_url, raw_dsn, capsys):
    assert _cli(db_url, "create-admin", "--username", "Ad Soyad") == 2  # an alias, not a person's name
    assert _cli(db_url, "create-admin", "--username", USER, "--role", "sihirbaz") == 2
    assert _cli(db_url, "create-admin", "--username", USER, "--role", "auditor") == 0
    first = re.search(r"^one-time password: (\S+)$", capsys.readouterr().out, re.M).group(1)
    assert _cli(db_url, "create-admin", "--username", USER) == 2  # taken
    capsys.readouterr()
    assert _cli(db_url, "reset-admin", "--username", USER) == 0
    second = re.search(r"^one-time password: (\S+)$", capsys.readouterr().out, re.M).group(1)
    row = asyncio.run(_rows(raw_dsn, "SELECT * FROM admin_users"))[0]
    assert first != second
    assert local_auth.verify_password(second, row["password_hash"])
    assert not local_auth.verify_password(first, row["password_hash"])
    assert row["must_change_password"] is True and row["totp_secret"] is None
    assert _cli(db_url, "reset-admin", "--username", "kimse-yok") == 2


@pytest_integration
def test_device_commands(db_url, raw_dsn, capsys):
    assert _cli(db_url, "device-add", "--label", "kiosk-1") == 0
    out = capsys.readouterr().out
    token = re.search(r"^device token: (\S+)$", out, re.M).group(1)
    device_id = re.search(r"^device id: (\S+)$", out, re.M).group(1)
    row = asyncio.run(_rows(raw_dsn, "SELECT * FROM booth_devices"))[0]
    assert str(row["id"]) == device_id and row["revoked_at"] is None
    assert token not in " ".join(str(v) for v in row.values())
    assert _cli(db_url, "device-revoke", "--id", device_id) == 0
    assert asyncio.run(_rows(raw_dsn, "SELECT revoked_at FROM booth_devices"))[0]["revoked_at"] is not None
    assert _cli(db_url, "device-revoke", "--id", device_id) == 2


# --- migration --------------------------------------------------------------------------------------


@pytest_integration
def test_0009_round_trip_leaves_the_other_tables_alone(db_url, raw_dsn):
    new = {"admin_users", "admin_sessions", "booth_devices"}

    def tables() -> set[str]:
        rows = asyncio.run(_rows(raw_dsn, "SELECT tablename FROM pg_tables WHERE schemaname='public'"))
        return {r["tablename"] for r in rows}

    head = tables()
    cfg = alembic_config(db_url)
    # Later revisions (0011 on) add tables of their own; this test is about 0009 alone.
    command.downgrade(cfg, "0010")
    before = tables()
    assert new <= before
    command.downgrade(cfg, "0008")  # the parent of 0009; 0010 adds no tables
    assert tables() == before - new
    command.upgrade(cfg, "head")
    assert tables() == head


def test_settings_reject_an_unknown_scheme(tmp_path):
    with pytest.raises(ValueError):
        Settings(env="test", access_scheme="ftp")


# --- a server whose clock is behind: root's clock offset for one-time codes --------------------------


def test_the_failure_log_finds_the_drift_without_widening_the_window():
    secret = b"s" * 20
    step = int(START.timestamp()) // 30

    def why(offset: int, last_step: int | None = None) -> tuple[str, int | None]:
        return local_auth.totp_rejection(
            secret, local_auth.totp_code(secret, step + offset), START, last_step
        )

    assert why(21) == ("no_match", 21)  # the phone is 21 steps (10.5 min) ahead of this clock
    assert why(-120) == ("no_match", -120)
    assert why(121) == ("no_match", None)  # past the diagnosis range: no drift claimed
    assert why(0, last_step=step) == ("reused", 0)
    assert local_auth.totp_rejection(secret, "12a456", START, None) == ("bad_format", None)
    # The diagnosis never accepts: verify_totp still allows one step either side only.
    assert local_auth.TOTP_SKEW_STEPS == 1
    assert local_auth.verify_totp(secret, local_auth.totp_code(secret, step + 21), START, None) is None


def test_the_clock_offset_is_bounded(tmp_path):
    from pydantic import ValidationError

    for bad in (3601, -3601):
        with pytest.raises(ValidationError):
            make_settings("postgresql+asyncpg://u:p@127.0.0.1/x", tmp_path, admin_totp_clock_offset_s=bad)
    for good in (3600, -3600, 0):
        assert (
            make_settings(
                "postgresql+asyncpg://u:p@127.0.0.1/x", tmp_path, admin_totp_clock_offset_s=good
            ).admin_totp_clock_offset_s
            == good
        )


async def _enrol_at(app, clock: Clock, phone_ahead_s: int) -> str:
    """First login with codes from a phone whose clock is ``phone_ahead_s`` ahead of the server's."""
    one_time = await _provision(app)
    async with client_for(app) as c:
        r = await _login(c, USER, one_time)
        assert r.status_code == 200, r.text
        h = {"Origin": ORIGIN, "X-CSRF": r.json()["csrf_token"]}
        secret = (await c.post("/admin/v1/auth/first-login/begin", headers=h)).json()["totp_secret"]
        done = await c.post(
            "/admin/v1/auth/first-login/complete",
            json={"new_password": NEW_PASSWORD, "code": _code(secret, clock, phone_ahead_s // 30)},
            headers=h,
        )
        assert done.status_code == 200, done.text
    clock.forward(seconds=30)
    return secret


@pytest_integration
async def test_without_the_offset_every_code_is_refused_and_the_log_says_why(app_factory, caplog):
    """The hospital's case: the server's clock is 10.5 minutes behind the phone's. With no offset the code
    is refused, and the log names the drift (never the code)."""
    caplog.set_level(logging.INFO, logger="onvizit.local_auth")
    app, clock = _onprem_app(app_factory)
    one_time = await _provision(app)
    async with client_for(app) as c:
        r = await _login(c, USER, one_time)
        h = {"Origin": ORIGIN, "X-CSRF": r.json()["csrf_token"]}
        secret = (await c.post("/admin/v1/auth/first-login/begin", headers=h)).json()["totp_secret"]
        code = _code(secret, clock, 21)
        done = await c.post(
            "/admin/v1/auth/first-login/complete",
            json={"new_password": NEW_PASSWORD, "code": code},
            headers=h,
        )
        assert done.status_code == 401
        wrong = await _login(c, USER, "not-the-password-at-all")
        assert wrong.status_code == 401
    text = caplog.text
    assert "totp_rejected step=first_login reason=no_match nearest_drift_steps=21 offset_s=0" in text
    assert "password_rejected step=login" in text
    assert "enrol_pending step=login" in text
    assert code not in text and secret not in text and one_time not in text


@pytest_integration
async def test_with_the_offset_the_code_is_accepted_and_the_window_stays_one_step(
    app_factory, raw_dsn, caplog
):
    caplog.set_level(logging.INFO, logger="onvizit.local_auth")
    app, clock = _onprem_app(app_factory, admin_totp_clock_offset_s=630)
    assert app.state.services.local_auth.clock_offset_s == 630
    secret = await _enrol_at(app, clock, 630)
    async with client_for(app) as c:
        ok = await _login(c, USER, NEW_PASSWORD, _code(secret, clock, 21))  # the phone's code, 630 s ahead
        assert ok.status_code == 200, ok.text
    clock.forward(seconds=30)
    async with client_for(app) as c:
        # The window is still one step either side of the corrected time: two steps off is refused.
        assert (await _login(c, USER, NEW_PASSWORD, _code(secret, clock, 23))).status_code == 401
        assert (await _login(c, USER, NEW_PASSWORD, _code(secret, clock, 0))).status_code == 401
        assert (await _login(c, USER, NEW_PASSWORD, _code(secret, clock, 22))).status_code == 200
    assert "nearest_drift_steps=2 offset_s=630" in caplog.text
    audit = await _rows(raw_dsn, "SELECT action, details FROM audit_log WHERE action LIKE 'admin.%login'")
    assert audit and all('"offset_s": 630' in a["details"] for a in audit), audit


@pytest_integration
async def test_the_browser_clock_probe_takes_one_report_with_its_token(app_factory, tmp_path):
    import hashlib
    import json as jsonlib

    probe = tmp_path / "clock-probe.json"
    app, clock = _onprem_app(app_factory, admin_clock_probe_file=str(probe))
    token = "t" * 24  # test-only, fixed length
    expires = int(clock.now.timestamp()) + 600
    probe.write_text(
        jsonlib.dumps({"token_sha256": hashlib.sha256(token.encode()).hexdigest(), "expires_at": expires})
    )
    browser_ms = int(clock.now.timestamp() * 1000) + 630_000
    async with client_for(app) as c:
        url = "/admin/v1/auth/clock-probe"
        assert (await c.post(url, json={"token": token, "browser_time_ms": browser_ms})).status_code == 403
        wrong = await c.post(
            url, json={"token": "x" * 24, "browser_time_ms": browser_ms}, headers={"Origin": ORIGIN}
        )
        assert wrong.status_code == 404
        r = await c.post(
            url, json={"token": token, "browser_time_ms": browser_ms}, headers={"Origin": ORIGIN}
        )
        assert r.status_code == 204, r.text
        again = await c.post(url, json={"token": token, "browser_time_ms": 1}, headers={"Origin": ORIGIN})
        assert again.status_code == 404, "used once"
    seen = jsonlib.loads(probe.read_text())
    assert seen["browser_time_ms"] - seen["server_time_ms"] == 630_000
    assert token not in probe.read_text()
    # An expired token is refused.
    probe.write_text(
        jsonlib.dumps({"token_sha256": hashlib.sha256(token.encode()).hexdigest(), "expires_at": expires})
    )
    clock.forward(seconds=601)
    async with client_for(app) as c:
        late = await c.post(url, json={"token": token, "browser_time_ms": 1}, headers={"Origin": ORIGIN})
        assert late.status_code == 404


@pytest_integration
async def test_the_offset_from_the_pod_environment_reaches_every_code_check(
    app_factory, monkeypatch, raw_dsn
):
    """The pod runner passes the offset as ONVIZIT_ADMIN_TOTP_CLOCK_OFFSET_S (not as a setting given in
    code): first-login begin -> complete and a later login take a code at now + offset, refuse one at the
    raw clock, /auth/info says the offset this process uses, and a second begin shows the same secret."""
    monkeypatch.setenv("ONVIZIT_ADMIN_TOTP_CLOCK_OFFSET_S", "633")
    app, clock = _onprem_app(app_factory)
    assert app.state.services.settings.admin_totp_clock_offset_s == 633
    assert app.state.services.local_auth.clock_offset_s == 633
    ahead = 633 // 30  # the phone's step, 21 steps (633 s) ahead of this clock
    one_time = await _provision(app)
    async with client_for(app) as c:
        info = (await c.get("/admin/v1/auth/info")).json()
        assert info["totp_clock_offset_s"] == 633
        r = await _login(c, USER, one_time)
        h = {"Origin": ORIGIN, "X-CSRF": r.json()["csrf_token"]}
        first = (await c.post("/admin/v1/auth/first-login/begin", headers=h)).json()["totp_secret"]
        # A reload, a second tab or a remount begins again: the same secret, so the QR scanned still works.
        again = (await c.post("/admin/v1/auth/first-login/begin", headers=h)).json()["totp_secret"]
        assert again == first
        raw = await c.post(
            "/admin/v1/auth/first-login/complete",
            json={"new_password": NEW_PASSWORD, "code": _code(first, clock)},
            headers=h,
        )
        assert raw.status_code == 401, "a code at the raw clock is refused while the offset is set"
        done = await c.post(
            "/admin/v1/auth/first-login/complete",
            json={"new_password": NEW_PASSWORD, "code": _code(first, clock, ahead)},
            headers=h,
        )
        assert done.status_code == 200, done.text
    clock.forward(seconds=30)
    async with client_for(app) as c:
        assert (await _login(c, USER, NEW_PASSWORD, _code(first, clock))).status_code == 401
        assert (await _login(c, USER, NEW_PASSWORD, _code(first, clock, ahead))).status_code == 200


@pytest_integration
async def test_a_new_code_is_made_only_when_asked_for(pod):
    app, clock = pod
    one_time = await _provision(app)
    async with client_for(app) as c:
        r = await _login(c, USER, one_time)
        h = {"Origin": ORIGIN, "X-CSRF": r.json()["csrf_token"]}
        first = (await c.post("/admin/v1/auth/first-login/begin", headers=h)).json()["totp_secret"]
        fresh = (await c.post("/admin/v1/auth/first-login/begin", json={"new": True}, headers=h)).json()
        assert fresh["totp_secret"] != first
        assert (await c.post("/admin/v1/auth/first-login/begin", headers=h)).json()["totp_secret"] == fresh[
            "totp_secret"
        ]
        old = await c.post(
            "/admin/v1/auth/first-login/complete",
            json={"new_password": NEW_PASSWORD, "code": _code(first, clock)},
            headers=h,
        )
        assert old.status_code == 401
        ok = await c.post(
            "/admin/v1/auth/first-login/complete",
            json={"new_password": NEW_PASSWORD, "code": _code(fresh["totp_secret"], clock)},
            headers=h,
        )
        assert ok.status_code == 200, ok.text


@pytest_integration
def test_terminal_enrolment_uses_the_same_checks_and_the_offset(
    db_url, raw_dsn, tmp_path, monkeypatch, capsys
):
    """`onvizitctl admin enrol`: the pending secret (the panel's QR code), a hidden new password twice,
    one code at this clock plus the offset; audited like the panel path; `admin disable` closes it."""
    import io

    monkeypatch.setenv("ONVIZIT_ADMIN_TOTP_CLOCK_OFFSET_S", "633")
    settings = make_settings(db_url, tmp_path, deployment="onprem", keycloak_admin_client_id="")
    monkeypatch.setattr("onvizit_api.config.get_settings", lambda: settings)
    assert _cli(db_url, "create-first-admin", "--username", USER) == 0
    capsys.readouterr()
    answers = iter([NEW_PASSWORD, NEW_PASSWORD])
    monkeypatch.setattr("getpass.getpass", lambda prompt="": next(answers))

    secret_box: dict[str, str] = {}
    real_begin = local_auth.LocalAuth.begin_terminal_enrolment

    async def begin(self, username, *, fresh=False):
        out = await real_begin(self, username, fresh=fresh)
        secret_box["b32"] = out["totp_secret"]
        return out

    monkeypatch.setattr(local_auth.LocalAuth, "begin_terminal_enrolment", begin)

    class Codes(io.StringIO):
        """The phone: first a code at the raw clock (refused), then one at now + 633 s."""

        def __init__(self) -> None:
            super().__init__()
            self.n = 0

        def readline(self, *_a) -> str:
            self.n += 1
            now = datetime.now(UTC) + timedelta(seconds=0 if self.n == 1 else 633)
            return (
                local_auth.totp_code(base64.b32decode(secret_box["b32"]), int(now.timestamp()) // 30) + "\n"
            )

    monkeypatch.setattr("sys.stdin", Codes())
    assert _cli(db_url, "enrol-admin", "--username", USER) == 0
    out = capsys.readouterr()
    assert "enrolment complete" in out.out and "not accepted" in out.err
    assert NEW_PASSWORD not in out.out + out.err
    row = (asyncio.run(_rows(raw_dsn, "SELECT * FROM admin_users")))[0]
    assert (
        row["must_change_password"] is False
        and row["totp_pending"] in (None, "null")
        and row["totp_secret"] is not None
    )
    assert local_auth.verify_password(NEW_PASSWORD, row["password_hash"])
    sql = "SELECT action, details::text AS d FROM audit_log WHERE action = 'admin.first_login'"
    audit = asyncio.run(_rows(raw_dsn, sql))
    assert len(audit) == 1 and '"via": "terminal"' in audit[0]["d"] and '"offset_s": 633' in audit[0]["d"]
    # Done once: a second enrolment is refused; `admin disable` closes the account.
    assert _cli(db_url, "enrol-admin", "--username", USER) == 2
    assert "already_enrolled" in capsys.readouterr().err
    assert _cli(db_url, "disable-admin", "--username", USER) == 0
    assert (asyncio.run(_rows(raw_dsn, "SELECT disabled_at FROM admin_users")))[0]["disabled_at"] is not None
    assert _cli(db_url, "disable-admin", "--username", "kimse-yok") == 2


def test_the_application_loggers_write_at_info(monkeypatch):
    from onvizit_api import logs

    assert logs.parse("onvizit=INFO, onvizit.local_auth=debug") == {
        "onvizit": "INFO",
        "onvizit.local_auth": "DEBUG",
    }
    for bad in ("uvicorn=INFO", "onvizit=LOUD", "onvizit"):
        with pytest.raises(ValueError):
            logs.parse(bad)
    names = ("onvizit", "onvizit.local_auth")
    before = {n: logging.getLogger(n).level for n in names}
    try:
        # With handlers there already (a test run, the PHI canary's capture) nothing changes ...
        logs.configure("onvizit.local_auth=WARNING")
        assert logging.getLogger("onvizit.local_auth").level == before["onvizit.local_auth"]
        # ... unless forced, as in a server process whose root has no handler.
        logs.configure("onvizit.local_auth=WARNING", force=True)
        assert logging.getLogger("onvizit").level == logging.INFO
        assert logging.getLogger("onvizit.local_auth").level == logging.WARNING
    finally:
        for name, level in before.items():
            logging.getLogger(name).setLevel(level)


def test_the_server_handler_redacts_a_copy_and_leaves_the_record_to_other_handlers(capsys):
    """api.log gets the redacted line; a capture next to it (the PHI canary gate) still sees the record as
    written, so a planted leak is never hidden from the gate."""
    from onvizit_api import logs

    seen: list[str] = []

    class Capture(logging.Handler):
        def emit(self, record: logging.LogRecord) -> None:
            seen.append(record.getMessage())

    logger = logging.getLogger("onvizit.test_server_handler")
    logger.propagate = False
    server, capture = logs.RedactingHandler(), Capture()
    for handler in (server, capture):  # the server handler first: it must not change the shared record
        logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    try:
        logger.info("lookup_failed tc=%s", "10000000146")
    finally:
        for handler in (server, capture):
            logger.removeHandler(handler)
    assert seen == ["lookup_failed tc=10000000146"]
    assert "10000000146" not in capsys.readouterr().err
