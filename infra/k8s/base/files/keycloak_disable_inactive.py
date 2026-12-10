#!/usr/bin/env python3
"""Disable ops-realm accounts with no successful login in the last N days (default 60).

Keycloak has no built-in inactivity lock, so this job enforces the policy described in
infra/keycloak/README.md. It runs daily (k8s CronJob `keycloak-inactivity`, or the systemd timer
installed by infra/aws/pod-userdata.sh).

Evidence of activity is the stored LOGIN event (the ops realm keeps events for 90 days). Accounts
created less than N days ago are left alone so new operators can enrol. Disabling is logged with
the user id only; usernames and e-mail addresses are not printed.

Environment:
  KEYCLOAK_URL            e.g. http://keycloak:8080
  KEYCLOAK_ADMIN_USER     admin in the master realm
  KEYCLOAK_ADMIN_PASSWORD
  INACTIVITY_REALM        default "ops"
  INACTIVITY_DAYS         default 60
  INACTIVITY_DRY_RUN      "1" to report without disabling
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.parse
import urllib.request

DAY_MS = 86_400_000


def _request(
    method: str, url: str, token: str | None = None, body: dict | None = None, form: dict | None = None
) -> object:
    headers = {"Accept": "application/json"}
    data = None
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if form is not None:
        data = urllib.parse.urlencode(form).encode()
        headers["Content-Type"] = "application/x-www-form-urlencoded"
    elif body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)  # noqa: S310
    with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310
        raw = resp.read()
    return json.loads(raw) if raw else None


def admin_token(base: str, user: str, password: str) -> str:
    resp = _request(
        "POST",
        f"{base}/realms/master/protocol/openid-connect/token",
        form={
            "grant_type": "password",
            "client_id": "admin-cli",
            "username": user,
            "password": password,
        },
    )
    assert isinstance(resp, dict)
    return str(resp["access_token"])


def users(base: str, realm: str, token: str) -> list[dict]:
    out: list[dict] = []
    first = 0
    while True:
        page = _request(
            "GET", f"{base}/admin/realms/{realm}/users?first={first}&max=100&briefRepresentation=false", token
        )
        assert isinstance(page, list)
        out.extend(page)
        if len(page) < 100:
            return out
        first += 100


def last_login_ms(base: str, realm: str, token: str, user_id: str) -> int | None:
    q = urllib.parse.urlencode({"user": user_id, "type": "LOGIN", "first": 0, "max": 1})
    events = _request("GET", f"{base}/admin/realms/{realm}/events?{q}", token)
    if isinstance(events, list) and events:
        return int(events[0]["time"])
    return None


def main() -> int:
    base = os.environ["KEYCLOAK_URL"].rstrip("/")
    realm = os.environ.get("INACTIVITY_REALM", "ops")
    days = int(os.environ.get("INACTIVITY_DAYS", "60"))
    dry = os.environ.get("INACTIVITY_DRY_RUN") == "1"
    token = admin_token(base, os.environ["KEYCLOAK_ADMIN_USER"], os.environ["KEYCLOAK_ADMIN_PASSWORD"])
    now = int(time.time() * 1000)
    cutoff = now - days * DAY_MS
    disabled = 0
    for u in users(base, realm, token):
        if not u.get("enabled") or u.get("serviceAccountClientId"):
            continue
        if int(u.get("createdTimestamp", now)) > cutoff:
            continue
        seen = last_login_ms(base, realm, token, u["id"])
        if seen is not None and seen > cutoff:
            continue
        print(f"inactivity: disabling user_id={u['id']} realm={realm} dry_run={dry}")
        if not dry:
            _request("PUT", f"{base}/admin/realms/{realm}/users/{u['id']}", token, body={"enabled": False})
        disabled += 1
    print(f"inactivity: realm={realm} days={days} disabled={disabled}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
