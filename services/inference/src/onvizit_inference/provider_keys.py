"""Provider API keys, re-read from OpenBao at runtime so a key changed in the ops panel reaches the
running service without a redeploy.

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

    @property
    def enabled(self) -> bool:
        return bool(self._client is not None and self._addr and self._token_file)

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
        token = self._token()
        if not token:
            log.warning("openbao token file unreadable; keeping current provider keys")
            return set()
        assert self._client is not None  # noqa: S101 - enabled checked above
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
