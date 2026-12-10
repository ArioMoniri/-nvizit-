#!/usr/bin/env python3
"""Every OIDC redirect URI Keycloak allows must be the callback the apps actually send.

A mismatch fails at login only ("Invalid parameter: redirect_uri"), so it is checked here: the realm
files, the pod's origin sync script, and redirectUri() in both apps must agree on one path.
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APPS = {
    "staff-realm.json": ("patient-web", ROOT / "apps/patient-web/src/server/oidc.ts"),
    "ops-realm.json": ("ops-web", ROOT / "apps/ops-web/src/server/oidc.ts"),
}


def app_callback(path: Path) -> str:
    m = re.search(r"redirectUri = \(\) => `\$\{env\.publicOrigin\(\)\}(/[^`]+)`", path.read_text())
    if not m:
        sys.exit(f"{path}: redirectUri() not found")
    return m.group(1)


def api_issuer_errors() -> list[str]:
    """The api checks `iss` against one issuer per realm; an unset one falls back to the internal
    address, which never matches the public issuer Keycloak stamps (every token then 401s)."""
    config = (ROOT / "services/api/src/onvizit_api/config.py").read_text()
    realms = re.findall(r"^    oidc_(\w+)_issuer: str", config, re.M)
    targets = [ROOT / "infra/compose/apps.yml", *sorted((ROOT / "infra/k8s/overlays").glob("*/app.env"))]
    errors = []
    for target in targets:
        text = target.read_text()
        for realm in realms:
            if f"ONVIZIT_OIDC_{realm.upper()}_ISSUER" not in text:
                errors.append(f"{target.relative_to(ROOT)}: ONVIZIT_OIDC_{realm.upper()}_ISSUER not set")
    return errors


def main() -> int:
    errors: list[str] = []
    paths = set()
    for realm_file, (client_id, oidc_ts) in APPS.items():
        want = app_callback(oidc_ts)
        paths.add(want)
        realm = json.loads((ROOT / "infra/keycloak" / realm_file).read_text())
        client = next((c for c in realm["clients"] if c["clientId"] == client_id), None)
        if client is None:
            errors.append(f"{realm_file}: client {client_id} missing")
            continue
        got = [re.sub(r"^\$\{[^}]+\}://\$\{[^}]+\}", "", u) for u in client["redirectUris"]]
        if got != [want]:
            errors.append(f"{realm_file} {client_id}: redirectUris paths {got}, app sends {want}")
    sync = (ROOT / "infra/aws/keycloak_set_origins.py").read_text()
    m = re.search(r'^CALLBACK_PATH = "([^"]+)"', sync, re.M)
    if not m or {m.group(1)} != paths:
        found = m.group(1) if m else None
        errors.append(f"keycloak_set_origins.py CALLBACK_PATH {found}, apps send {sorted(paths)}")
    errors += api_issuer_errors()
    for e in errors:
        print(f"check_oidc_callbacks: {e}", file=sys.stderr)
    if not errors:
        print(f"check_oidc_callbacks: ok ({', '.join(sorted(paths))})")
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
