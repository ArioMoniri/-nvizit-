#!/usr/bin/env python3
"""Point the patient-web (staff realm) and ops-web (ops realm) clients at the current public origins.

Realm import runs only once, so when the pod's quick-tunnel hostnames change (every boot) the clients'
redirect URIs, web origins and post-logout URIs are updated here through the admin REST API. The same
goes for realm settings added after a realm was first imported: each named realm also gets REALM_SETTINGS
(Önvizit login theme, Turkish-only UI). Both steps are idempotent; unchanged realms are not written.

    KEYCLOAK_URL=http://127.0.0.1:8081 KEYCLOAK_ADMIN_USER=... KEYCLOAK_ADMIN_PASSWORD=... \
    keycloak_set_origins.py staff:patient-web=https://a.trycloudflare.com ops:ops-web=https://b.trycloudflare.com
"""

from __future__ import annotations

import json
import os
import sys
import urllib.parse
import urllib.request

# Must match redirectUri() in apps/{patient,ops}-web/src/server/oidc.ts and the realm files.
CALLBACK_PATH = "/bff/auth/callback"

# Must match infra/keycloak/{staff,ops}-realm.json; the theme is mounted by infra/compose/core.yml.
REALM_SETTINGS = {
    "loginTheme": "onvizit",
    "internationalizationEnabled": True,
    "supportedLocales": ["tr"],
    "defaultLocale": "tr",
}


def call(method: str, url: str, token: str | None = None, body: object = None, form: dict | None = None):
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


def sync_realm_settings(base: str, token: str, realm: str) -> None:
    current = call("GET", f"{base}/admin/realms/{realm}", token)
    changed = {k: v for k, v in REALM_SETTINGS.items() if current.get(k) != v}
    if not changed:
        print(f"keycloak_set_origins: {realm} realm settings already current")
        return
    # The admin API merges a partial representation, so only the drifted keys are sent.
    call("PUT", f"{base}/admin/realms/{realm}", token, body=changed)
    print(f"keycloak_set_origins: {realm} realm settings -> {sorted(changed)}")


def main(args: list[str]) -> int:
    base = os.environ["KEYCLOAK_URL"].rstrip("/")
    tok = call(
        "POST",
        f"{base}/realms/master/protocol/openid-connect/token",
        form={
            "grant_type": "password",
            "client_id": "admin-cli",
            "username": os.environ["KEYCLOAK_ADMIN_USER"],
            "password": os.environ["KEYCLOAK_ADMIN_PASSWORD"],
        },
    )["access_token"]
    realms_done: set[str] = set()
    for spec in args:
        target, origin = spec.split("=", 1)
        realm, client_id = target.split(":", 1)
        if realm not in realms_done:
            sync_realm_settings(base, tok, realm)
            realms_done.add(realm)
        origin = origin.rstrip("/")
        clients = call(
            "GET", f"{base}/admin/realms/{realm}/clients?clientId={urllib.parse.quote(client_id)}", tok
        )
        if not clients:
            print(f"keycloak_set_origins: {realm}/{client_id} not found", file=sys.stderr)
            return 1
        c = clients[0]
        c["rootUrl"] = origin
        c["redirectUris"] = [f"{origin}{CALLBACK_PATH}"]
        c["webOrigins"] = [origin]
        c.setdefault("attributes", {})["post.logout.redirect.uris"] = f"{origin}/*"
        call("PUT", f"{base}/admin/realms/{realm}/clients/{c['id']}", tok, body=c)
        print(f"keycloak_set_origins: {realm}/{client_id} -> {origin}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
