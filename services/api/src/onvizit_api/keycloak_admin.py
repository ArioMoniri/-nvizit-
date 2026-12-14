"""Server-side resolution of an ops user's WebAuthn credential id through the Keycloak admin API.

Stock Keycloak does not put the WebAuthn credential id in tokens, so the four-eyes rule "different
authenticator" is checked against the credential Keycloak itself recorded:

1. the latest ``LOGIN`` event for the user whose ``sessionId`` equals the token's ``sid`` and which
   carries ``details.public_key_credential_id`` (``GET /admin/realms/{realm}/events``);
2. otherwise the user's only WebAuthn credential (``GET /admin/realms/{realm}/users/{id}/credentials``,
   ``credentialData.credentialId``). Several credentials and no matching login event → unresolved.

A confidential service-account client (roles view-users, view-events) authenticates with
client_credentials. Only the credential id is kept; event details such as username or IP address
are never stored or logged.

The realm comes from the issuer, but the token and ``/admin`` calls go to ``admin_base``
(``ONVIZIT_KEYCLOAK_ADMIN_URL``, the Keycloak service on the internal network): the public issuer host
is behind Caddy, which deliberately does not route ``/admin`` (pod finding 2026-12-14). A failing admin
call is a configuration or reachability problem, not a rejected credential: it is counted in
``onvizit_api_keycloak_admin_errors_total{reason}``, never in ``onvizit_api_auth_failures_total``.
"""

from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote

import httpx

from onvizit_api.metrics import KEYCLOAK_ADMIN_ERRORS

logger = logging.getLogger("onvizit.keycloak")

WEBAUTHN_TYPES = frozenset({"webauthn", "webauthn-passwordless"})
EVENT_DETAIL = "public_key_credential_id"


class CredentialLookupError(Exception):
    """The admin API could not be reached or answered unexpectedly.

    ``reason`` is a short code safe to return and to use as a metric label: ``http_<status>``,
    ``token_http_<status>``, ``unreachable`` or ``bad_response``.
    """

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


@dataclass(frozen=True)
class ResolvedCredential:
    credential_id: str
    source: str  # login_event | only_credential


def split_issuer(issuer: str) -> tuple[str, str]:
    """``<base>/realms/ops`` → (``<base>``, ``ops``)."""
    base, sep, realm = issuer.rstrip("/").rpartition("/realms/")
    if not sep or not realm:
        raise ValueError("issuer must look like <base>/realms/<realm>")
    return base, realm


class KeycloakCredentialResolver:
    def __init__(
        self,
        issuer: str,
        client_id: str,
        client_secret: str,
        client: httpx.AsyncClient,
        *,
        admin_base: str = "",
        event_lookback: int = 20,
        timeout_s: float = 3.0,
    ) -> None:
        issuer_base, self.realm = split_issuer(issuer)
        # Empty admin_base (tests, single-host dev) falls back to the issuer's own base.
        self.base = (admin_base or issuer_base).rstrip("/")
        self.client_id = client_id
        self.client_secret = client_secret
        self._client = client
        self.event_lookback = event_lookback
        self.timeout_s = timeout_s
        self._token: str | None = None
        self._token_exp = 0.0

    @property
    def configured(self) -> bool:
        return bool(self.client_id and self.client_secret)

    async def _admin_token(self) -> str:
        if self._token and time.monotonic() < self._token_exp:
            return self._token
        resp = await self._client.post(
            f"{self.base}/realms/{self.realm}/protocol/openid-connect/token",
            data={
                "grant_type": "client_credentials",
                "client_id": self.client_id,
                "client_secret": self.client_secret,
            },
            timeout=self.timeout_s,
        )
        if resp.status_code != 200:
            raise CredentialLookupError(f"token_http_{resp.status_code}")
        body = resp.json()
        self._token = str(body["access_token"])
        self._token_exp = time.monotonic() + max(0, int(body.get("expires_in", 60)) - 30)
        return self._token

    async def _get(self, path: str, params: dict[str, Any] | None = None) -> Any:
        for attempt in (0, 1):
            token = await self._admin_token()
            resp = await self._client.get(
                f"{self.base}/admin/realms/{self.realm}{path}",
                params=params,
                headers={"Authorization": f"Bearer {token}"},
                timeout=self.timeout_s,
            )
            if resp.status_code == 401 and attempt == 0:
                self._token = None
                continue
            if resp.status_code != 200:
                raise CredentialLookupError(f"http_{resp.status_code}")
            return resp.json()
        raise CredentialLookupError("http_401")

    async def _guarded(self, call: Any) -> Any:
        """Runs one admin read; every failure becomes a counted CredentialLookupError."""
        try:
            return await call
        except CredentialLookupError as exc:
            KEYCLOAK_ADMIN_ERRORS.labels(reason=exc.reason).inc()
            raise
        except httpx.HTTPError as exc:
            KEYCLOAK_ADMIN_ERRORS.labels(reason="unreachable").inc()
            raise CredentialLookupError("unreachable") from exc
        except (ValueError, KeyError, TypeError) as exc:
            KEYCLOAK_ADMIN_ERRORS.labels(reason="bad_response").inc()
            raise CredentialLookupError("bad_response") from exc

    async def resolve(self, sub: str, session_id: str | None) -> ResolvedCredential | None:
        return await self._guarded(self._resolve(sub, session_id))

    async def _resolve(self, sub: str, session_id: str | None) -> ResolvedCredential | None:
        if session_id:
            events = await self._get(
                "/events",
                {"user": sub, "type": "LOGIN", "max": self.event_lookback},
            )
            for event in events if isinstance(events, list) else []:
                details = event.get("details") or {}
                cred = details.get(EVENT_DETAIL)
                if event.get("sessionId") == session_id and event.get("userId") == sub and cred:
                    return ResolvedCredential(str(cred), "login_event")
        creds = await self._get(f"/users/{quote(sub, safe='')}/credentials")
        ids = []
        for c in creds if isinstance(creds, list) else []:
            if c.get("type") not in WEBAUTHN_TYPES:
                continue
            try:
                data = json.loads(c.get("credentialData") or "{}")
            except ValueError:
                continue
            if data.get("credentialId"):
                ids.append(str(data["credentialId"]))
        if len(ids) == 1:
            return ResolvedCredential(ids[0], "only_credential")
        return None

    async def accounts(self, inactivity_days: int, limit: int = 500) -> list[dict[str, Any]]:
        """Access-review rows: account id, username, realm roles, last LOGIN and the date the
        inactivity job disables the account. Username is staff identity, never patient data."""
        return await self._guarded(self._accounts(inactivity_days, limit))

    async def _accounts(self, inactivity_days: int, limit: int) -> list[dict[str, Any]]:
        users = await self._get("/users", {"max": limit, "briefRepresentation": "true"})
        out = []
        for u in users if isinstance(users, list) else []:
            uid = str(u["id"])
            mappings = await self._get(f"/users/{quote(uid, safe='')}/role-mappings/realm")
            roles = sorted(
                str(r["name"])
                for r in (mappings if isinstance(mappings, list) else [])
                if r.get("name") in OPS_REALM_ROLES
            )
            logins = await self._get("/events", {"user": uid, "type": "LOGIN", "max": 1})
            last = logins[0].get("time") if isinstance(logins, list) and logins else None
            basis = last or u.get("createdTimestamp")
            out.append(
                {
                    "account_id": uid,
                    "username": u.get("username"),
                    "roles": roles,
                    "last_login_at": _ms_iso(last),
                    "disabled": not u.get("enabled", True),
                    "inactivity_disable_at": _ms_iso(basis + inactivity_days * 86_400_000)
                    if isinstance(basis, int)
                    else None,
                }
            )
        return sorted(out, key=lambda a: a["account_id"])


OPS_REALM_ROLES = frozenset({"platform_operator", "content_author", "content_reviewer", "auditor"})


def _ms_iso(ms: Any) -> str | None:
    if not isinstance(ms, int):
        return None
    return datetime.fromtimestamp(ms / 1000, tz=UTC).isoformat().replace("+00:00", "Z")
