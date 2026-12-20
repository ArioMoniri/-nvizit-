"""Provider API keys, re-read at runtime so a key changed in the panel reaches the running service
without a redeploy: from OpenBao (cloud ops panel) or, on the pod, from the admin panel's secrets store
(``GET /internal/secrets`` of services/api, :data:`PANEL_NAMES`).

At start the container shim (infra/openbao/exec_with_secrets.py) puts the keys in the environment;
those are the fallback. With ``ONVIZIT_OPENBAO_ADDR`` and ``ONVIZIT_OPENBAO_TOKEN_FILE`` set, the KV v2
paths below are read again at most every ``ttl_s`` seconds (short cache). The token file is re-read on
each refresh, so a re-issued service token is picked up too.

Never logged, never returned: logs carry the provider name and an HTTP status at most.
"""

from __future__ import annotations

import logging
import time
from collections.abc import Callable
from pathlib import Path

import httpx

log = logging.getLogger(__name__)

#: name -> (KV v2 path under the mount, field). Same paths as infra/openbao/init.sh and the ops
#: panel's write-only key store (services/api onvizit_api.vault.PROVIDER_KEYS).
KV_REFS: dict[str, tuple[str, str]] = {
    "elevenlabs": ("onvizit/elevenlabs", "api_key"),
    "llm": ("onvizit/llm", "api_key"),
    "lambda": ("onvizit/lambda", "api_key"),
}

#: Secret name in the admin panel (contract section 9) -> name here.
PANEL_NAMES: dict[str, str] = {
    "elevenlabs.api_key": "elevenlabs",
    "model.api_key": "llm",
    "stt.api_key": "stt",
    "tts.api_key": "tts",
    "mascot.generator_key": "mascot_generator",
    "higgsfield.api_key": "higgsfield",
}

KeyRef = str | Callable[[], str]


def key_value(key: KeyRef) -> str:
    """The current key: a fixed string, or the value a :class:`SecretSource` getter returns now."""
    return key() if callable(key) else key


class SecretSource:
    def __init__(
        self,
        client: httpx.AsyncClient | None,
        env: dict[str, str],
        *,
        addr: str = "",
        token_file: str = "",
        mount: str = "secret",
        ttl_s: float = 60.0,
        monotonic: Callable[[], float] = time.monotonic,
        panel_url: str = "",
        panel_token: str = "",
    ) -> None:
        self._client = client
        self._env = {k: v for k, v in env.items() if v}
        self._addr = addr.rstrip("/")
        self._token_file = token_file
        self._mount = mount
        self._ttl = ttl_s
        self._monotonic = monotonic
        self._values: dict[str, str] = {}
        self._fetched_at: float | None = None
        self._panel_url = panel_url.rstrip("/")
        self._panel_token = panel_token

    @property
    def enabled(self) -> bool:
        return bool(self._client is not None and ((self._addr and self._token_file) or self._panel_url))

    def get(self, name: str) -> str:
        return self._values.get(name) or self._env.get(name, "")

    def getter(self, name: str) -> Callable[[], str]:
        return lambda: self.get(name)

    def _token(self) -> str:
        try:
            return Path(self._token_file).read_text(encoding="ascii").strip()
        except OSError:
            return ""

    async def refresh(self, *, force: bool = False) -> set[str]:
        """Re-read every key whose cache expired. Returns the names whose value changed."""
        if not self.enabled:
            return set()
        now = self._monotonic()
        if not force and self._fetched_at is not None and now - self._fetched_at < self._ttl:
            return set()
        self._fetched_at = now
        if self._panel_url:
            return await self._refresh_from_panel()
        token = self._token()
        if not token:
            log.warning("openbao token file unreadable; keeping current provider keys")
            return set()
        assert self._client is not None  # enabled checked above
        changed: set[str] = set()
        for name, (path, field) in KV_REFS.items():
            try:
                resp = await self._client.get(
                    f"{self._addr}/v1/{self._mount}/data/{path}",
                    headers={"X-Vault-Token": token},
                    timeout=5.0,
                )
            except httpx.HTTPError as exc:
                log.warning(
                    "provider key refresh failed", extra={"provider": name, "error_type": type(exc).__name__}
                )
                continue
            if resp.status_code != 200:
                if resp.status_code not in (403, 404):
                    log.warning(
                        "provider key refresh failed", extra={"provider": name, "status": resp.status_code}
                    )
                continue
            try:
                value = str(((resp.json().get("data") or {}).get("data") or {}).get(field) or "")
            except (ValueError, AttributeError):
                continue
            if value and value != self.get(name):
                changed.add(name)
            if value:
                self._values[name] = value
        if changed:
            log.info("provider keys refreshed", extra={"providers": sorted(changed)})
        return changed

    async def _refresh_from_panel(self) -> set[str]:
        """The pod: every key the admin panel holds for this service; a key deleted there falls back to the
        start-up value. A failed read keeps the keys in use."""
        assert self._client is not None  # enabled checked by the caller
        try:
            resp = await self._client.get(
                f"{self._panel_url}/internal/secrets",
                headers={"Authorization": f"Bearer {self._panel_token}"},
                timeout=5.0,
            )
            body = resp.json() if resp.status_code == 200 else None
        except (httpx.HTTPError, ValueError):
            body = None
        values = body.get("values") if isinstance(body, dict) else None
        if not isinstance(values, dict):
            log.warning("panel secrets read failed; keeping current provider keys")
            return set()
        fresh = {
            PANEL_NAMES[name]: value
            for name, value in values.items()
            if name in PANEL_NAMES and isinstance(value, str) and value
        }
        changed = {n for n in set(fresh) | set(self._values) if fresh.get(n) != self._values.get(n)}
        self._values = fresh
        if changed:
            log.info("provider keys refreshed", extra={"providers": sorted(changed)})
        return changed
