"""Admin accounts from the admin panel (on-prem profile): list, add, reset, close and reopen, roles,
ending sessions, own password and own one-time code, and the optional two-person approval.

Accounts are work aliases made up for the tests ("yonetici-a"); no real account is created anywhere.
"""

from __future__ import annotations

import logging
import re
from contextlib import aclosing
from typing import Any

import httpx
import pytest

from onvizit_api import local_auth
from tests.conftest import client_for
from tests.test_local_auth import (
    NEW_PASSWORD,
    ORIGIN,
    USER,
    Clock,
    _code,
    _enrol,
    _error,
    _login,
    _onprem_app,
    _rows,
    _session,
)

pytestmark = pytest.mark.integration
OTHER = "yonetici-b"
AUDITOR = "denetci-a"
NEXT_PASSWORD = "baska-bir-parola-2027-kasa"


@pytest.fixture
def pod(app_factory):
    return _onprem_app(app_factory)


@pytest.fixture
def strict_pod(app_factory):
    return _onprem_app(app_factory, two_person_approval=True)


async def _operator(app, clock: Clock, username: str = USER) -> tuple[httpx.AsyncClient, dict[str, str], str]:
    """A signed-in platform operator: the client, the headers of a state change and the code secret."""
    secret = await _enrol(app, clock, username)
    c, csrf = await _session(app, clock, secret, username)
    return c, {"Origin": ORIGIN, "X-CSRF": csrf}, secret


async def _first_login(app, clock: Clock, username: str, one_time: str) -> str:
    """What the new account holder does with the one-time password. Returns the code secret."""
    async with client_for(app) as c:
        r = await _login(c, username, one_time)
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "password_change_required"
        h = {"Origin": ORIGIN, "X-CSRF": r.json()["csrf_token"]}
        secret = (await c.post("/admin/v1/auth/first-login/begin", headers=h)).json()["totp_secret"]
        done = await c.post(
            "/admin/v1/auth/first-login/complete",
            json={"new_password": NEW_PASSWORD, "code": _code(secret, clock)},
            headers=h,
        )
        assert done.status_code == 200, done.text
    clock.forward(seconds=30)
    return secret


async def _add(c: httpx.AsyncClient, h: dict[str, str], username: str, *roles: str) -> httpx.Response:
    return await c.post("/admin/v1/accounts", json={"username": username, "roles": list(roles)}, headers=h)


async def _accounts(c: httpx.AsyncClient) -> dict[str, dict[str, Any]]:
    r = await c.get("/admin/v1/accounts")
    assert r.status_code == 200, r.text
    return {a["username"]: a for a in r.json()["accounts"]}


async def _audit(raw_dsn: str) -> list[tuple[str, str, str]]:
    rows = await _rows(
        raw_dsn,
        "SELECT action, actor_realm, actor_sub FROM audit_log WHERE stream = 'admin_audit.v1' ORDER BY id",
    )
    return [(r["action"], r["actor_realm"], r["actor_sub"]) for r in rows]


# --- list and add ------------------------------------------------------------------------------------


async def test_operator_adds_an_account_and_the_holder_completes_first_login(pod, raw_dsn):
    app, clock = pod
    c, h, _ = await _operator(app, clock)
    async with aclosing(c):
        r = await _add(c, h, AUDITOR, "auditor")
        assert r.status_code == 201, r.text
        assert r.headers["cache-control"] == "no-store"
        body = r.json()
        assert body["status"] == "applied"
        one_time = body["one_time_password"]
        assert len(one_time) >= 20 and body["one_time_password_expires_at"]
        assert body["account"]["status"] == "first_login"
        assert body["account"]["roles"] == ["auditor"]
        listed = await _accounts(c)
        assert set(listed) == {USER, AUDITOR}
        # Two sessions: this one, and the browser of the first login, closed without signing out.
        assert listed[USER]["status"] == "active" and listed[USER]["open_sessions"] == 2
        assert listed[USER]["code_enrolled"] is True
        assert listed[AUDITOR]["code_enrolled"] is False
        me = (await c.get("/admin/v1/auth/session")).json()["sub"]
    await _first_login(app, clock, AUDITOR, one_time)
    # The one-time password is stored as a hash, and the audit row names the acting account by id.
    for row in await _rows(raw_dsn, "SELECT password_hash FROM admin_users"):
        assert one_time not in row["password_hash"]
    audit = await _audit(raw_dsn)
    assert ("admin.user_created", "ops", me) in audit
    text = str(
        await _rows(raw_dsn, "SELECT details::text AS d FROM audit_log WHERE stream = 'admin_audit.v1'")
    )
    assert AUDITOR not in text and USER not in text and one_time not in text


@pytest.mark.parametrize(
    ("username", "roles", "want"),
    [
        ("A", ["auditor"], (422, "invalid_username")),
        ("iki kelime", ["auditor"], (422, "invalid_username")),
        ("denetci-b", ["root"], (422, "invalid_role")),
        (USER, ["auditor"], (409, "username_taken")),
    ],
)
async def test_bad_account_requests_are_refused(pod, username, roles, want):
    app, clock = pod
    c, h, _ = await _operator(app, clock)
    async with aclosing(c):
        r = await c.post("/admin/v1/accounts", json={"username": username, "roles": roles}, headers=h)
        assert (r.status_code, r.json()["error"]["code"]) == want
        assert set(await _accounts(c)) == {USER}


async def test_an_auditor_reads_the_list_and_changes_nothing(pod):
    app, clock = pod
    c, h, _ = await _operator(app, clock)
    async with aclosing(c):
        one_time = (await _add(c, h, AUDITOR, "auditor")).json()["one_time_password"]
        content = (await _add(c, h, "icerik-a", "content_author")).json()["one_time_password"]
        target = (await _accounts(c))[USER]["id"]
    secret = await _first_login(app, clock, AUDITOR, one_time)
    a, csrf = await _session(app, clock, secret, AUDITOR)
    ah = {"Origin": ORIGIN, "X-CSRF": csrf}
    async with aclosing(a):
        assert set(await _accounts(a)) == {USER, AUDITOR, "icerik-a"}
        for r in (
            await _add(a, ah, "denetci-b", "auditor"),
            await a.post(f"/admin/v1/accounts/{target}/reset", headers=ah),
            await a.post(f"/admin/v1/accounts/{target}/lock", headers=ah),
            await a.post(f"/admin/v1/accounts/{target}/unlock", headers=ah),
            await a.put(f"/admin/v1/accounts/{target}/roles", json={"roles": ["auditor"]}, headers=ah),
            await a.post(f"/admin/v1/accounts/{target}/sessions/revoke", headers=ah),
        ):
            assert (r.status_code, _error(r)) == (403, {"error": "forbidden"})
    # A role without a part in account management does not see the list at all.
    secret = await _first_login(app, clock, "icerik-a", content)
    w, _ = await _session(app, clock, secret, "icerik-a")
    async with aclosing(w):
        r = await w.get("/admin/v1/accounts")
        assert (r.status_code, _error(r)) == (403, {"error": "forbidden"})


async def test_account_routes_need_a_session_the_origin_and_the_csrf_header(pod):
    app, clock = pod
    async with client_for(app) as anon:
        assert (await anon.get("/admin/v1/accounts")).status_code == 401
        r = await anon.post(
            "/admin/v1/accounts", json={"username": OTHER, "roles": ["auditor"]}, headers={"Origin": ORIGIN}
        )
        assert r.status_code == 401
    c, h, _ = await _operator(app, clock)
    async with aclosing(c):
        body = {"username": OTHER, "roles": ["auditor"]}
        r = await c.post("/admin/v1/accounts", json=body, headers={"Origin": ORIGIN})
        assert (r.status_code, _error(r)) == (403, {"error": "csrf_failed"})
        r = await c.post(
            "/admin/v1/accounts", json=body, headers={**h, "Origin": "https://baska-site.example"}
        )
        assert (r.status_code, _error(r)) == (403, {"error": "origin_mismatch"})
        assert set(await _accounts(c)) == {USER}


@pytest.mark.parametrize("scheme", ["https", "http"])
async def test_sign_in_through_the_gateway_by_address_and_port(app_factory, scheme):
    """The panel is opened as ``<scheme>://<address>:<port>``. The gateway (a loopback peer) passes the
    address on in ``X-Forwarded-Host``; the browser's ``Origin`` has to be exactly that address."""
    app, clock = _onprem_app(app_factory, access_scheme=scheme)
    secret = await _enrol_at(app, clock, scheme)
    address = "192.0.2.10:8444"
    via = {"X-Forwarded-Host": address, "X-Forwarded-Proto": scheme, "X-Forwarded-For": "192.0.2.77"}
    body = {"username": USER, "password": NEW_PASSWORD, "code": _code(secret, clock)}
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=f"{scheme}://127.0.0.1:8000"
    ) as c:
        other = "http" if scheme == "https" else "https"
        for origin in (f"{other}://{address}", f"{scheme}://192.0.2.10:8443", f"{scheme}://127.0.0.1:8000"):
            r = await c.post("/admin/v1/auth/login", json=body, headers={**via, "Origin": origin})
            assert (r.status_code, _error(r)) == (403, {"error": "origin_mismatch"}), origin
        r = await c.post(
            "/admin/v1/auth/login", json=body, headers={**via, "Origin": f"{scheme}://{address}"}
        )
        assert r.status_code == 200, r.text
        cookie = r.headers["set-cookie"]
        name = "__Host-onvizit_admin" if scheme == "https" else "onvizit_admin"
        assert cookie.startswith(f"{name}=")
        parts = {p.strip().lower() for p in cookie.split(";")[1:]}
        assert {"httponly", "samesite=strict", "path=/"} <= parts
        assert ("secure" in parts) is (scheme == "https")
        assert not any(p.startswith("domain") for p in parts)
        h = {**via, "Origin": f"{scheme}://{address}", "X-CSRF": r.json()["csrf_token"]}
        assert (await c.post("/t/whoami", headers=h)).status_code == 200
        assert (await c.post("/admin/v1/auth/logout", headers=h)).status_code == 204
        assert (await c.get("/t/whoami")).status_code == 401


async def _enrol_at(app, clock: Clock, scheme: str) -> str:
    """First login to the end on an app served over ``scheme`` (the helper of test_local_auth is HTTPS)."""
    svc = app.state.services
    async with svc.sessionmaker() as db, db.begin():
        _, one_time = await svc.local_auth.create_user(db, USER, ("platform_operator",))
    origin = f"{scheme}://testserver"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url=origin) as c:
        r = await c.post(
            "/admin/v1/auth/login", json={"username": USER, "password": one_time}, headers={"Origin": origin}
        )
        h = {"Origin": origin, "X-CSRF": r.json()["csrf_token"]}
        secret = (await c.post("/admin/v1/auth/first-login/begin", headers=h)).json()["totp_secret"]
        done = await c.post(
            "/admin/v1/auth/first-login/complete",
            json={"new_password": NEW_PASSWORD, "code": _code(secret, clock)},
            headers=h,
        )
        assert done.status_code == 200, done.text
    clock.forward(seconds=30)
    return secret


# --- reset, close, reopen, roles, sessions --------------------------------------------------------------


async def test_reset_gives_a_new_one_time_password_and_ends_the_sessions(pod, raw_dsn):
    app, clock = pod
    c, h, _ = await _operator(app, clock)
    async with aclosing(c):
        one_time = (await _add(c, h, OTHER, "platform_operator")).json()["one_time_password"]
        secret = await _first_login(app, clock, OTHER, one_time)
        o, _ = await _session(app, clock, secret, OTHER)
        async with aclosing(o):
            other = (await _accounts(c))[OTHER]
            assert other["status"] == "active" and other["open_sessions"] == 2
            r = await c.post(f"/admin/v1/accounts/{other['id']}/reset", headers=h)
            assert r.status_code == 200, r.text
            fresh = r.json()["one_time_password"]
            assert fresh != one_time and r.json()["account"]["status"] == "first_login"
            assert (await o.get("/t/whoami")).status_code == 401
        clock.forward(seconds=30)
        async with client_for(app) as again:
            # The old password and the old code secret are gone; the new one-time password opens first login.
            r = await _login(again, OTHER, NEW_PASSWORD, _code(secret, clock))
            assert (r.status_code, _error(r)) == (401, {"error": "invalid_credentials"})
            r = await _login(again, OTHER, fresh)
            assert r.json()["status"] == "password_change_required"
        r = await c.post("/admin/v1/accounts/00000000-0000-0000-0000-000000000000/reset", headers=h)
        assert (r.status_code, _error(r)) == (404, {"error": "account_not_found"})
        r = await c.post("/admin/v1/accounts/not-an-id/reset", headers=h)
        assert (r.status_code, _error(r)) == (404, {"error": "account_not_found"})
    assert "admin.user_reset" in [a for a, realm, _ in await _audit(raw_dsn) if realm == "ops"]


async def test_close_and_reopen_an_account(pod, raw_dsn):
    app, clock = pod
    c, h, _ = await _operator(app, clock)
    async with aclosing(c):
        one_time = (await _add(c, h, OTHER, "platform_operator")).json()["one_time_password"]
        secret = await _first_login(app, clock, OTHER, one_time)
        other_id = (await _accounts(c))[OTHER]["id"]
        o, _ = await _session(app, clock, secret, OTHER)
        async with aclosing(o):
            r = await c.post(f"/admin/v1/accounts/{other_id}/lock", headers=h)
            assert r.status_code == 200 and r.json()["account"]["status"] == "closed"
            assert (await o.get("/t/whoami")).status_code == 401
        clock.forward(seconds=30)
        async with client_for(app) as again:
            # A closed account answers like a wrong password.
            r = await _login(again, OTHER, NEW_PASSWORD, _code(secret, clock))
            assert (r.status_code, _error(r)) == (401, {"error": "invalid_credentials"})
        r = await c.post(f"/admin/v1/accounts/{other_id}/unlock", headers=h)
        assert r.status_code == 200 and r.json()["account"]["status"] == "active"
        clock.forward(seconds=30)
        o, _ = await _session(app, clock, secret, OTHER)
        await o.aclose()
    actions = [a for a, _, _ in await _audit(raw_dsn)]
    assert "admin.user_closed" in actions and "admin.user_reopened" in actions


async def test_reopen_clears_a_lock_set_by_failed_logins(pod):
    app, clock = pod
    c, h, _ = await _operator(app, clock)
    async with aclosing(c):
        one_time = (await _add(c, h, OTHER, "auditor")).json()["one_time_password"]
        secret = await _first_login(app, clock, OTHER, one_time)
        for n in range(local_auth.LOCK_AFTER_FAILURES):
            async with client_for(app) as bad:
                r = await bad.post(
                    "/admin/v1/auth/login",
                    json={"username": OTHER, "password": "yanlis-parola-deneme"},
                    headers={"Origin": ORIGIN, "X-Forwarded-For": f"192.0.2.{n + 1}"},
                )
                assert r.status_code == 401
        other = (await _accounts(c))[OTHER]
        assert other["status"] == "locked" and other["locked_until"]
        r = await c.post(f"/admin/v1/accounts/{other['id']}/unlock", headers=h)
        assert r.json()["account"]["status"] == "active"
        o, _ = await _session(app, clock, secret, OTHER)
        await o.aclose()


async def test_nobody_closes_or_demotes_themselves_or_the_last_operator(pod):
    app, clock = pod
    c, h, _ = await _operator(app, clock)
    async with aclosing(c):
        me = (await _accounts(c))[USER]["id"]
        r = await c.post(f"/admin/v1/accounts/{me}/lock", headers=h)
        assert (r.status_code, _error(r)) == (409, {"error": "self_action_refused"})
        r = await c.put(f"/admin/v1/accounts/{me}/roles", json={"roles": ["auditor"]}, headers=h)
        assert (r.status_code, _error(r)) == (409, {"error": "self_action_refused"})
        one_time = (await _add(c, h, OTHER, "platform_operator")).json()["one_time_password"]
    secret = await _first_login(app, clock, OTHER, one_time)
    o, csrf = await _session(app, clock, secret, OTHER)
    oh = {"Origin": ORIGIN, "X-CSRF": csrf}
    async with aclosing(o):
        other_id = (await _accounts(o))[OTHER]["id"]
        # Two operators: one may demote the other.
        r = await o.put(f"/admin/v1/accounts/{me}/roles", json={"roles": ["auditor"]}, headers=oh)
        assert r.status_code == 200 and r.json()["account"]["roles"] == ["auditor"]
        # Now the caller is the last one. Nobody else can act on it, and it cannot act on itself.
        r = await o.post(f"/admin/v1/accounts/{other_id}/lock", headers=oh)
        assert (r.status_code, _error(r)) == (409, {"error": "self_action_refused"})
        r = await o.put(f"/admin/v1/accounts/{me}/roles", json={"roles": ["nobody"]}, headers=oh)
        assert (r.status_code, _error(r)) == (422, {"error": "invalid_role"})
        assert (await _accounts(o))[OTHER]["roles"] == ["platform_operator"]


async def test_the_last_operator_cannot_be_closed_by_a_race_of_two_operators(pod):
    app, clock = pod
    c, h, _ = await _operator(app, clock)
    async with aclosing(c):
        one_time = (await _add(c, h, OTHER, "platform_operator")).json()["one_time_password"]
        secret = await _first_login(app, clock, OTHER, one_time)
        ids = {name: a["id"] for name, a in (await _accounts(c)).items()}
        o, csrf = await _session(app, clock, secret, OTHER)
        async with aclosing(o):
            r = await c.post(f"/admin/v1/accounts/{ids[OTHER]}/lock", headers=h)
            assert r.status_code == 200
            # The closed operator's session is over, so the second half of the race gets nowhere.
            r = await o.post(
                f"/admin/v1/accounts/{ids[USER]}/lock", headers={"Origin": ORIGIN, "X-CSRF": csrf}
            )
            assert r.status_code == 401
        assert (await _accounts(c))[USER]["status"] == "active"


async def test_role_change_holds_for_open_sessions_at_once(pod):
    app, clock = pod
    c, h, _ = await _operator(app, clock)
    async with aclosing(c):
        one_time = (await _add(c, h, OTHER, "platform_operator")).json()["one_time_password"]
        secret = await _first_login(app, clock, OTHER, one_time)
        other_id = (await _accounts(c))[OTHER]["id"]
        o, _ = await _session(app, clock, secret, OTHER)
        async with aclosing(o):
            assert (await o.get("/t/whoami")).status_code == 200
            r = await c.put(f"/admin/v1/accounts/{other_id}/roles", json={"roles": ["auditor"]}, headers=h)
            assert r.status_code == 200
            assert (await o.get("/t/whoami")).status_code == 403
            assert (await o.get("/admin/v1/auth/session")).json()["roles"] == ["auditor"]


async def test_ending_sessions_keeps_the_callers_own_session(pod, raw_dsn):
    app, clock = pod
    c, h, secret = await _operator(app, clock)
    async with aclosing(c):
        me = (await _accounts(c))[USER]["id"]
        # The session left behind by the first login goes first.
        r = await c.post(f"/admin/v1/accounts/{me}/sessions/revoke", headers=h)
        assert (r.status_code, r.json()) == (200, {"revoked": 1})
        clock.forward(seconds=30)
        second, _ = await _session(app, clock, secret)
        async with aclosing(second):
            assert (await _accounts(c))[USER]["open_sessions"] == 2
            r = await c.post(f"/admin/v1/accounts/{me}/sessions/revoke", headers=h)
            assert (r.status_code, r.json()) == (200, {"revoked": 1})
            assert (await second.get("/t/whoami")).status_code == 401
        assert (await c.get("/t/whoami")).status_code == 200
        assert (await _accounts(c))[USER]["open_sessions"] == 1
    assert "admin.sessions_ended" in [a for a, _, _ in await _audit(raw_dsn)]


async def test_session_answer_gives_its_limits_as_lengths(pod):
    app, clock = pod
    c, _, _ = await _operator(app, clock)
    async with aclosing(c):
        clock.forward(minutes=10)
        info = (await c.get("/admin/v1/auth/session")).json()
        assert info["idle_timeout_s"] == 30 * 60
        assert info["expires_in_s"] == 8 * 3600 - 10 * 60


# --- own password and own one-time code ---------------------------------------------------------------


async def test_change_own_password(pod, raw_dsn):
    app, clock = pod
    c, h, secret = await _operator(app, clock)
    async with aclosing(c):
        clock.forward(seconds=30)
        body = {"current_password": NEW_PASSWORD, "code": _code(secret, clock), "new_password": "kisa"}
        r = await c.post("/admin/v1/auth/password", json=body, headers=h)
        assert (r.status_code, _error(r)) == (422, {"error": "weak_password"})
        clock.forward(seconds=30)
        body = {"current_password": "yanlis-parola-deneme", "code": _code(secret, clock)}
        r = await c.post("/admin/v1/auth/password", json={**body, "new_password": NEXT_PASSWORD}, headers=h)
        # Not a 401: the session is still good, the panel stays on the page.
        assert (r.status_code, _error(r)) == (403, {"error": "reauth_failed"})
        assert (await c.get("/t/whoami")).status_code == 200
        body = {"current_password": NEW_PASSWORD, "code": _code(secret, clock), "new_password": NEXT_PASSWORD}
        r = await c.post("/admin/v1/auth/password", json=body, headers=h)
        assert r.status_code == 200, r.text
        assert r.json()["status"] == "ok" and r.json()["csrf_token"] != h["X-CSRF"]
        assert "onvizit_admin=" in r.headers["set-cookie"]
        # The browser carries on with the new session; the old CSRF value is dead.
        assert (await c.get("/t/whoami")).status_code == 200
        r = await c.post("/t/whoami", headers=h)
        assert (r.status_code, _error(r)) == (403, {"error": "csrf_failed"})
    clock.forward(seconds=30)
    async with client_for(app) as again:
        r = await _login(again, USER, NEW_PASSWORD, _code(secret, clock))
        assert r.status_code == 401
        clock.forward(seconds=30)
        r = await _login(again, USER, NEXT_PASSWORD, _code(secret, clock))
        assert r.status_code == 200
    assert "admin.password_changed" in [a for a, _, _ in await _audit(raw_dsn)]
    for row in await _rows(raw_dsn, "SELECT password_hash FROM admin_users"):
        assert NEXT_PASSWORD not in row["password_hash"]


async def test_wrong_passwords_on_a_stolen_session_lock_the_account(pod):
    app, clock = pod
    c, h, secret = await _operator(app, clock)
    async with aclosing(c):
        for _ in range(local_auth.LOCK_AFTER_FAILURES - 1):
            body = {"current_password": "yanlis-parola-deneme", "code": "000000"}
            r = await c.post("/admin/v1/auth/totp/begin", json=body, headers=h)
            assert (r.status_code, _error(r)) == (403, {"error": "reauth_failed"})
        r = await c.post(
            "/admin/v1/auth/totp/begin",
            json={"current_password": "yanlis-parola-deneme", "code": "000000"},
            headers=h,
        )
        assert r.status_code == 403
        assert (await c.get("/t/whoami")).status_code == 401


async def test_move_the_one_time_code_to_another_authenticator(pod, raw_dsn):
    app, clock = pod
    c, h, secret = await _operator(app, clock)
    async with aclosing(c):
        r = await c.post("/admin/v1/auth/totp/complete", json={"code": "123456"}, headers=h)
        assert (r.status_code, _error(r)) == (409, {"error": "code_change_not_begun"})
        clock.forward(seconds=30)
        r = await c.post(
            "/admin/v1/auth/totp/begin",
            json={"current_password": NEW_PASSWORD, "code": _code(secret, clock)},
            headers=h,
        )
        assert r.status_code == 200, r.text
        assert r.headers["cache-control"] == "no-store"
        fresh = r.json()["totp_secret"]
        assert fresh != secret
        assert r.json()["otpauth_uri"].startswith("otpauth://totp/") and fresh in r.json()["otpauth_uri"]
        # Until a code from the new secret is seen, the old one stays in force.
        r = await c.post("/admin/v1/auth/totp/complete", json={"code": "000000"}, headers=h)
        assert (r.status_code, _error(r)) == (403, {"error": "reauth_failed"})
        r = await c.post("/admin/v1/auth/totp/complete", json={"code": _code(fresh, clock)}, headers=h)
        assert r.status_code == 200, r.text
        assert (await c.get("/t/whoami")).status_code == 200
    clock.forward(seconds=60)
    async with client_for(app) as again:
        r = await _login(again, USER, NEW_PASSWORD, _code(secret, clock))
        assert r.status_code == 401
        r = await _login(again, USER, NEW_PASSWORD, _code(fresh, clock))
        assert r.status_code == 200
    assert "admin.code_changed" in [a for a, _, _ in await _audit(raw_dsn)]
    stored = str(await _rows(raw_dsn, "SELECT totp_secret::text AS s FROM admin_users"))
    assert fresh not in stored and secret not in stored


async def test_one_time_passwords_and_secrets_are_never_logged(pod, caplog):
    app, clock = pod
    caplog.set_level(logging.DEBUG)
    c, h, secret = await _operator(app, clock)
    async with aclosing(c):
        one_time = (await _add(c, h, OTHER, "auditor")).json()["one_time_password"]
        other_id = (await _accounts(c))[OTHER]["id"]
        fresh = (await c.post(f"/admin/v1/accounts/{other_id}/reset", headers=h)).json()["one_time_password"]
    for needle in (one_time, fresh, secret, NEW_PASSWORD, OTHER):
        assert needle not in caplog.text


# --- two-person approval (off by default) --------------------------------------------------------------


async def test_two_person_approval_is_off_by_default(pod):
    app, clock = pod
    c, _, _ = await _operator(app, clock)
    async with aclosing(c):
        body = (await c.get("/admin/v1/accounts")).json()
        assert body["two_person_approval"] is False and body["pending"] == []
        assert body["roles"] == list(local_auth.ROLES)


async def test_with_two_person_approval_a_second_account_applies_the_change(strict_pod, raw_dsn):
    app, clock = strict_pod
    # Two operators exist before the rule can be met; the installer command makes them.
    c, h, _ = await _operator(app, clock)
    o, oh, _ = await _operator(app, clock, OTHER)
    async with aclosing(c), aclosing(o):
        r = await _add(c, h, AUDITOR, "auditor")
        assert r.status_code == 202, r.text
        body = r.json()
        assert body["status"] == "pending_approval" and "one_time_password" not in body
        action = body["action"]
        assert action["kind"] == "account.create" and action["payload"]["roles"] == ["auditor"]
        assert set(await _accounts(c)) == {USER, OTHER}
        listed = (await c.get("/admin/v1/accounts")).json()
        assert listed["two_person_approval"] is True
        assert [a["action_id"] for a in listed["pending"]] == [action["action_id"]]
        # The requester cannot approve their own request.
        url = f"/admin/v1/accounts/approvals/{action['action_id']}"
        r = await c.post(f"{url}/approve", headers=h)
        assert (r.status_code, _error(r)) == (403, {"error": "four_eyes_same_user"})
        r = await o.post(f"{url}/approve", headers=oh)
        assert r.status_code == 200, r.text
        done = r.json()
        assert done["status"] == "applied" and done["action"]["status"] == "executed"
        one_time = done["one_time_password"]
        assert set(await _accounts(c)) == {USER, OTHER, AUDITOR}
        r = await o.post(f"{url}/approve", headers=oh)
        assert (r.status_code, _error(r)) == (409, {"error": "action_not_pending"})
        assert (await c.get("/admin/v1/accounts")).json()["pending"] == []
    await _first_login(app, clock, AUDITOR, one_time)
    actions = [a for a, _, _ in await _audit(raw_dsn)]
    assert actions.count("action.requested") == 1 and actions.count("action.approved") == 1
    stored = str(await _rows(raw_dsn, "SELECT payload::text AS p FROM pending_actions"))
    assert one_time not in stored


async def test_pending_change_can_be_withdrawn_and_expires(strict_pod):
    app, clock = strict_pod
    c, h, _ = await _operator(app, clock)
    o, oh, _ = await _operator(app, clock, OTHER)
    async with aclosing(c), aclosing(o):
        other_id = (await _accounts(c))[OTHER]["id"]
        r = await c.post(f"/admin/v1/accounts/{other_id}/lock", headers=h)
        assert r.status_code == 202
        first = r.json()["action"]["action_id"]
        r = await c.post(f"/admin/v1/accounts/approvals/{first}/reject", headers=h)
        assert r.status_code == 200 and r.json()["status"] == "rejected"
        r = await c.put(f"/admin/v1/accounts/{other_id}/roles", json={"roles": ["auditor"]}, headers=h)
        second = r.json()["action"]["action_id"]
        clock.forward(minutes=20)
        await c.get("/t/whoami")
        await o.get("/t/whoami")
        clock.forward(minutes=20)
        await c.get("/t/whoami")
        await o.get("/t/whoami")
        clock.forward(minutes=25)
        assert (await c.get("/admin/v1/accounts")).json()["pending"] == []
        me = (await _accounts(c))[USER]["id"]
        r = await o.post(f"/admin/v1/accounts/approvals/{second}/approve", headers=oh)
        assert r.status_code == 200 and r.json()["status"] == "expired"
        assert (await _accounts(c))[OTHER]["roles"] == ["platform_operator"]
        # Ending sessions only takes access away, so it is never held back.
        r = await o.post(f"/admin/v1/accounts/{me}/sessions/revoke", headers=oh)
        assert r.status_code == 200 and r.json()["revoked"] >= 1
        assert (await c.get("/t/whoami")).status_code == 401
        r = await o.post("/admin/v1/accounts/approvals/not-an-id/approve", headers=oh)
        assert (r.status_code, _error(r)) == (404, {"error": "action_not_found"})


async def test_the_rules_are_checked_again_when_a_change_is_approved(strict_pod):
    app, clock = strict_pod
    c, h, _ = await _operator(app, clock)
    o, oh, _ = await _operator(app, clock, OTHER)
    async with aclosing(c), aclosing(o):
        first = (await _add(c, h, AUDITOR, "auditor")).json()["action"]["action_id"]
        second = (await _add(c, h, AUDITOR, "auditor")).json()["action"]["action_id"]
        assert (await o.post(f"/admin/v1/accounts/approvals/{first}/approve", headers=oh)).status_code == 200
        r = await o.post(f"/admin/v1/accounts/approvals/{second}/approve", headers=oh)
        assert (r.status_code, _error(r)) == (409, {"error": "username_taken"})
        assert re.fullmatch(r"[0-9a-f-]{36}", second)
