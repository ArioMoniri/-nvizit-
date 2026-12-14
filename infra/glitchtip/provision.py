"""Idempotent GlitchTip provisioning for Önvizit. Runs inside the GlitchTip image on every deploy.

    printf '%s\\n' "$OPENBAO_TOKEN" | docker compose ... run --rm --no-deps -T \\
        -v "$PWD/infra/glitchtip:/provision:ro" glitchtip-web python /provision/provision.py

(infra/aws/glitchtip-provision.sh, called by infra/aws/pod-userdata.sh after the stack is up.)

Creates, when missing (and re-asserts the safety-relevant fields every run):

- a service identity that cannot log in (unusable password, not staff, not superuser, no alert mail).
  It is not a person's account; it only owns the organisation and the read-only API token;
- the organisation ``onvizit`` with that identity as its only member;
- one project per reporting service: api, metrics, inference, patient-web, ops-web;
- one API token with read scopes only (``project:read``, ``event:read``, ``org:read``) for the ops
  "Hatalar" screen (services/metrics). GlitchTip checks these scopes on its issue/event/project API.

Outputs: one line ``ONVIZIT_GLITCHTIP_PROVISIONED=<json>`` with the server-side DSNs (internal host
``http://glitchtip-web:8000``) and the organisation slug, for the stack env. The token is never printed
or logged: it is written straight to OpenBao at ``secret/onvizit/glitchtip#api_token``, using the
OpenBao token read from stdin. A token already stored there that GlitchTip still accepts (for example one
rotated from the ops panel) is kept.

Verified against the GlitchTip v5.1 source (apps/users, apps/organizations_ext, apps/projects,
apps/api_tokens, glitchtip/api/permissions.py).
"""

from __future__ import annotations

import json
import os
import re
import sys
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any, Protocol

ORG_SLUG = "onvizit"
# Not a person: a reserved .invalid address that can never receive mail or a password reset.
SERVICE_EMAIL = "errors-reader@onvizit.invalid"
TOKEN_LABEL = "onvizit-ops-hatalar-readonly"  # noqa: S105 - a label, not a secret
READ_SCOPES = ("project:read", "event:read", "org:read")
INTERNAL_BASE = "glitchtip-web:8000"
# project name -> (GlitchTip platform, stack env variable holding its DSN)
PROJECTS: dict[str, tuple[str, str]] = {
    "api": ("python", "GLITCHTIP_DSN_API"),
    "metrics": ("python", "GLITCHTIP_DSN_METRICS"),
    "inference": ("python", "GLITCHTIP_DSN_INFERENCE"),
    "patient-web": ("node", "GLITCHTIP_DSN_PATIENT_WEB"),
    "ops-web": ("node", "GLITCHTIP_DSN_OPS_WEB"),
}
KV_PATH = "/v1/secret/data/onvizit/glitchtip"
RESULT_PREFIX = "ONVIZIT_GLITCHTIP_PROVISIONED="
DSN = re.compile(r"http://[0-9a-f]{32}@glitchtip-web:8000/[1-9][0-9]{0,9}")


class Store(Protocol):
    def ensure_service_user(self, email: str) -> Any: ...
    def ensure_org(self, slug: str, user: Any) -> Any: ...
    def ensure_project(self, org: Any, name: str, platform: str) -> tuple[int, str]: ...
    def ensure_token(self, user: Any, label: str, scopes: tuple[str, ...]) -> str: ...
    def token_is_valid(self, value: str) -> bool: ...


class Vault(Protocol):
    def read(self) -> dict | None: ...
    def write(self, data: dict) -> None: ...


def dsn_for(public_key_hex: str, project_id: int) -> str:
    dsn = f"http://{public_key_hex}@{INTERNAL_BASE}/{project_id}"
    if not DSN.fullmatch(dsn):
        raise ValueError("unexpected project key or id")
    return dsn


def provision(store: Store, vault: Vault) -> dict:
    user = store.ensure_service_user(SERVICE_EMAIL)
    org = store.ensure_org(ORG_SLUG, user)
    env = {"GLITCHTIP_ORG": ORG_SLUG}
    for name, (platform, var) in PROJECTS.items():
        project_id, key = store.ensure_project(org, name, platform)
        env[var] = dsn_for(key, project_id)
    token = store.ensure_token(user, TOKEN_LABEL, READ_SCOPES)
    current = vault.read() or {}
    stored = current.get("api_token")
    written = False
    if not (isinstance(stored, str) and stored and store.token_is_valid(stored)):
        vault.write({**current, "api_token": token})
        written = True
    return {"env": env, "token_written": written}


class OpenBao:
    """KV v2 read/write of ``secret/onvizit/glitchtip``; the token travels in a header only."""

    def __init__(self, addr: str, token: str, opener: Callable[..., Any] = urllib.request.urlopen) -> None:
        if not addr.startswith(("http://", "https://")):
            raise ValueError("OpenBao address must be http(s)")
        self._url = addr.rstrip("/") + KV_PATH
        self._token = token
        self._open = opener

    def _request(self, method: str, body: dict | None = None) -> urllib.request.Request:
        data = None if body is None else json.dumps(body).encode()
        req = urllib.request.Request(self._url, data=data, method=method)  # noqa: S310 - http(s) checked
        req.add_header("X-Vault-Token", self._token)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        return req

    def read(self) -> dict | None:
        try:
            with self._open(self._request("GET"), timeout=10) as resp:
                payload = json.loads(resp.read() or b"{}")
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return None
            raise
        data = (payload.get("data") or {}).get("data")
        return dict(data) if isinstance(data, dict) else None

    def write(self, data: dict) -> None:
        with self._open(self._request("POST", {"data": data}), timeout=10) as resp:
            resp.read()


class DjangoStore:
    """The GlitchTip ORM (only importable inside the GlitchTip image, workdir /code)."""

    def __init__(self) -> None:
        sys.path.insert(0, "/code")
        os.environ.setdefault("DJANGO_SETTINGS_MODULE", "glitchtip.settings")
        import django

        django.setup()
        from apps.api_tokens.models import APIToken
        from apps.organizations_ext.models import Organization
        from apps.projects.models import Project, ProjectKey
        from django.contrib.auth import get_user_model

        self.User = get_user_model()
        self.Organization = Organization
        self.Project = Project
        self.ProjectKey = ProjectKey
        self.APIToken = APIToken

    def ensure_service_user(self, email: str) -> Any:
        user = self.User.objects.filter(email=email).first()
        if user is None:
            user = self.User(email=email)
        user.set_unusable_password()
        user.is_staff = False
        user.is_superuser = False
        user.is_active = True  # GlitchTip only accepts tokens of active users
        user.subscribe_by_default = False
        user.save()
        return user

    def ensure_org(self, slug: str, user: Any) -> Any:
        org = self.Organization.objects.filter(slug=slug).first()
        if org is None:
            org = self.Organization.objects.create(name=slug)  # the slug is derived from the name
        if not org.users.filter(pk=user.pk).exists():
            org.add_user(user)
        return org

    def ensure_project(self, org: Any, name: str, platform: str) -> tuple[int, str]:
        project = self.Project.objects.filter(organization=org, name=name).order_by("id").first()
        if project is None:
            project = self.Project.objects.create(organization=org, name=name, platform=platform)
        elif project.is_deleted:
            project.is_deleted = False
            project.save(update_fields=["is_deleted"])
        key = self.ProjectKey.objects.filter(project=project, is_active=True).order_by("created").first()
        if key is None:
            key = self.ProjectKey.objects.create(project=project)
        return project.id, key.public_key.hex

    def ensure_token(self, user: Any, label: str, scopes: tuple[str, ...]) -> str:
        token = self.APIToken.objects.filter(user=user, label=label).order_by("id").first()
        if token is None:
            token = self.APIToken(user=user, label=label, scopes=0)
        for flag in self.APIToken._meta.get_field("scopes").flags:
            setattr(token.scopes, flag, flag in scopes)
        token.save()
        return token.token

    def token_is_valid(self, value: str) -> bool:
        token = self.APIToken.objects.filter(token=value, user__is_active=True).first()
        return token is not None and "event:read" in token.get_scopes()


def main(
    store_factory: Callable[[], Store] = DjangoStore,
    vault_factory: Callable[[str, str], Vault] = OpenBao,
) -> int:
    bao_token = sys.stdin.readline().strip()
    if not bao_token:
        print("glitchtip-provision: no OpenBao token on stdin", file=sys.stderr)
        return 2
    try:
        vault = vault_factory(os.environ.get("BAO_ADDR", "http://openbao:8200"), bao_token)
        result = provision(store_factory(), vault)
    except Exception as exc:  # noqa: BLE001 - report the type only: messages may carry values
        print(f"glitchtip-provision: failed ({type(exc).__name__})", file=sys.stderr)
        return 1
    print(RESULT_PREFIX + json.dumps(result, sort_keys=True))
    return 0


if __name__ == "__main__":
    sys.exit(main())
