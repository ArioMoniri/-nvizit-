"""Lifecycle of the api's OpenBao service token: renew-self, re-read after re-issue, readiness.

infra/openbao/init.sh issues the api an orphan *periodic* token (period 72 h): it stays valid only while
it is renewed at least once per period. Without renewal it expires and every transit call (patient
identifier encryption, document signing) fails with 403 (incident 2026-12-13).

``OpenBaoToken``
  - renews the token (``auth/token/renew-self``) at start and then every ``renew_interval_s`` (12 h,
    +/-10 % jitter), retrying after ``retry_interval_s`` (5 min) on failure;
  - re-reads the token file (written by openbao-init / openbao-unsealer) when OpenBao answers 403, so
    a re-issued token reaches the running process without a restart;
  - answers readiness with ``auth/token/lookup-self``, cached ``check_cache_s`` (60 s).

Logs carry an event name and the HTTP status only: never the token, its accessor or its policies.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import random
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, TypeVar

from onvizit_api.metrics import OPENBAO_TOKEN_RENEWALS, OPENBAO_TOKEN_TTL

logger = logging.getLogger("onvizit.openbao")

T = TypeVar("T")

TOKEN_PERIOD_S = 72 * 3600  # -period=72h in infra/openbao/init.sh
JITTER = 0.1


def _status(exc: BaseException) -> str:
    """HTTP status of an hvac error ('unreachable' for transport errors). Never the message text."""
    import hvac.exceptions as hx

    for cls, code in (
        (hx.InvalidRequest, "400"),
        (hx.Unauthorized, "401"),
        (hx.Forbidden, "403"),
        (hx.InvalidPath, "404"),
        (hx.RateLimitExceeded, "429"),
        (hx.InternalServerError, "500"),
        (hx.VaultNotInitialized, "501"),
        (hx.BadGateway, "502"),
        (hx.VaultDown, "503"),
    ):
        if isinstance(exc, cls):
            return code
    if isinstance(exc, hx.VaultError):
        return "other"
    return "unreachable"


def _is_forbidden(exc: BaseException) -> bool:
    import hvac.exceptions as hx

    return isinstance(exc, hx.Forbidden)


class OpenBaoToken:
    def __init__(
        self,
        client: Any,
        token_file: str = "",
        *,
        renew_interval_s: float = 12 * 3600,
        retry_interval_s: float = 300,
        check_cache_s: float = 60,
        clock: Callable[[], float] = time.monotonic,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        if renew_interval_s * (1 + JITTER) >= TOKEN_PERIOD_S / 2:
            raise ValueError("renew interval must leave at least one retry window inside the token period")
        self.client = client
        self._file = token_file
        self._renew_s = renew_interval_s
        self._retry_s = retry_interval_s
        self._cache_s = check_cache_s
        self._clock = clock
        self._sleep = sleep
        self._checked_at: float | None = None
        self._check_ok = False
        self._task: asyncio.Task[None] | None = None
        self._lock = asyncio.Lock()
        if not getattr(client, "token", ""):
            self.reload_from_file()

    # ------------------------------------------------------------------ token file

    def reload_from_file(self) -> bool:
        """Load the token file into the client. True when it held a different token."""
        if not self._file:
            return False
        try:
            fresh = Path(self._file).read_text(encoding="ascii").strip()
        except OSError as exc:
            logger.warning("openbao_token_file_unreadable errno=%s", exc.errno)
            return False
        if not fresh or fresh == self.client.token:
            return False
        self.client.token = fresh
        self._checked_at = None
        logger.info("openbao_token_reloaded")
        return True

    async def call(self, fn: Callable[..., T], /, *args: Any, **kwargs: Any) -> T:
        """Run a blocking hvac call off the loop; on 403 re-read the token file and retry once."""
        try:
            return await asyncio.to_thread(fn, *args, **kwargs)
        except Exception as exc:
            if not _is_forbidden(exc) or not self.reload_from_file():
                raise
        return await asyncio.to_thread(fn, *args, **kwargs)

    # ------------------------------------------------------------------ renewal

    async def renew_once(self) -> bool:
        try:
            resp = await self.call(self.client.auth.token.renew_self)
        except Exception as exc:  # noqa: BLE001 - reported as a metric and a status code
            OPENBAO_TOKEN_RENEWALS.labels(outcome="failed").inc()
            logger.warning("openbao_token_renew_failed status=%s", _status(exc))
            return False
        OPENBAO_TOKEN_RENEWALS.labels(outcome="renewed").inc()
        lease = ((resp or {}).get("auth") or {}).get("lease_duration")
        if isinstance(lease, int | float):
            OPENBAO_TOKEN_TTL.set(lease)
        logger.info("openbao_token_renewed")
        return True

    def next_delay(self, *, ok: bool) -> float:
        base = self._renew_s if ok else self._retry_s
        return base * random.uniform(1 - JITTER, 1 + JITTER)  # noqa: S311 - scheduling jitter

    async def run_renewal_loop(self) -> None:
        while True:
            ok = await self.renew_once()
            await self._sleep(self.next_delay(ok=ok))

    def start(self) -> None:
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self.run_renewal_loop(), name="openbao-token-renewal")

    async def stop(self) -> None:
        task, self._task = self._task, None
        if task is None:
            return
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task

    # ------------------------------------------------------------------ readiness

    async def check(self) -> bool:
        """True while the token is valid (lookup-self). Cached; never raises."""
        now = self._clock()
        if self._checked_at is not None and now - self._checked_at < self._cache_s:
            return self._check_ok
        async with self._lock:
            if self._checked_at is not None and self._clock() - self._checked_at < self._cache_s:
                return self._check_ok
            try:
                resp = await self.call(self.client.auth.token.lookup_self)
                ttl = ((resp or {}).get("data") or {}).get("ttl")
                if isinstance(ttl, int | float):
                    OPENBAO_TOKEN_TTL.set(ttl)
                ok = True
            except Exception as exc:  # noqa: BLE001 - readiness reports, never raises
                logger.warning("openbao_token_check_failed status=%s", _status(exc))
                ok = False
            self._check_ok, self._checked_at = ok, self._clock()
            return ok
