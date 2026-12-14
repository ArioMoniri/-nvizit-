"""ElevenLabs subscription and character usage for the ops panel ("Ses (ElevenLabs)" card).

Read-only: ``GET /v1/user/subscription`` with the server's key (re-read from OpenBao, never returned).
The answer is reduced to counts, the tier and the reset date; cached briefly so panel polling does not
hammer the API. Our own synthesised-character counts per day live in services/api (usage_event).
"""

from __future__ import annotations

import time
from collections.abc import Callable
from datetime import UTC, datetime
from typing import Any

import httpx

from onvizit_inference.provider_keys import KeyRef, key_value


class AccountError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _int(v: Any) -> int | None:
    return int(v) if isinstance(v, int | float) and not isinstance(v, bool) else None


def summarise(raw: dict[str, Any]) -> dict[str, Any]:
    reset = _int(raw.get("next_character_count_reset_unix"))
    return {
        "tier": str(raw["tier"]) if raw.get("tier") else None,
        "status": str(raw["status"]) if raw.get("status") else None,
        "character_count": _int(raw.get("character_count")),
        "character_limit": _int(raw.get("character_limit")),
        "next_reset_at": datetime.fromtimestamp(reset, UTC).isoformat() if reset else None,
    }


class ElevenLabsAccount:
    def __init__(
        self,
        client: httpx.AsyncClient,
        base_url: str,
        api_key: KeyRef,
        *,
        cache_s: float = 60.0,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self._client = client
        self._base = base_url.rstrip("/")
        self._key = api_key
        self._cache_s = cache_s
        self._monotonic = monotonic
        self._cached: tuple[float, str, dict[str, Any]] | None = None

    async def subscription(self) -> dict[str, Any]:
        key = key_value(self._key)
        if not key:
            raise AccountError("no_api_key")
        now = self._monotonic()
        # The cache is per key: a rotated key is read fresh at once (the key itself is not stored here).
        marker = str(hash(key))
        if self._cached and self._cached[1] == marker and now - self._cached[0] < self._cache_s:
            return self._cached[2]
        try:
            resp = await self._client.get(
                f"{self._base}/v1/user/subscription", headers={"xi-api-key": key}, timeout=10.0
            )
        except httpx.HTTPError as exc:
            raise AccountError("unreachable") from exc
        if resp.status_code != 200:
            raise AccountError(f"http_{resp.status_code}")
        try:
            body = resp.json()
        except ValueError as exc:
            raise AccountError("bad_response") from exc
        if not isinstance(body, dict):
            raise AccountError("bad_response")
        out = summarise(body)
        self._cached = (now, marker, out)
        return out
