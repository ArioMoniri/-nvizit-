"""Sync with services/api for the ops panel ("İzleme merkezi").

* registers the model lines this service is configured with (provider, endpoint host, model, timeout)
  at startup and again every ``register_every_s``, so the panel's registry reflects the real config;
* sends TTS usage (outcome, characters, latency; no text), model usage when switched on (one row per
  call: job, outcome code, queue and upstream time, tokens; no text) and GPU runtime/cost deltas, so
  the panel's stats live in Postgres and survive a GPU shutdown, a restart or the host stopping;
* reads the panel's GPU policy (schedule, idle minutes, daily cost cap) and approved start/stop
  commands, and hands them to the GPU controller;
* refreshes provider keys from OpenBao (short cache) so a key rotated in the panel applies without a
  redeploy.

Every step is best effort: a failure is retried on the next round and never blocks a lane.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

import httpx

from onvizit_inference.config import Settings
from onvizit_inference.egress import host_of
from onvizit_inference.gpu.controller import GpuController, OpsPolicy
from onvizit_inference.gpu.profiles import LOGICAL_MODEL
from onvizit_inference.provider_keys import SecretSource
from onvizit_inference.registry import MANAGED, LaneConfig, env_lanes

log = logging.getLogger(__name__)

#: Usage records kept while services/api is unreachable (oldest dropped beyond this).
USAGE_BUFFER_MAX = 5000
USAGE_BATCH = 500


def line_payload(cfg: LaneConfig, key_present: bool) -> dict[str, Any] | None:
    """A configured line as services/api stores it (host only), or None when not configured."""
    managed = cfg.provider == MANAGED or cfg.endpoint.startswith("managed:")
    host = cfg.endpoint if managed else host_of(cfg.endpoint)
    model = cfg.model or (LOGICAL_MODEL if managed else "")
    if not host or not model:
        return None
    return {
        "lane": cfg.lane,
        "provider": cfg.provider,
        "endpoint_host": host,
        "model": model,
        "timeout_ms": cfg.timeout_ms,
        "enabled": bool(cfg.enabled and key_present),
    }


class OpsSync:
    def __init__(
        self,
        settings: Settings,
        client: httpx.AsyncClient,
        gpu: GpuController,
        secrets: SecretSource,
        *,
        interval_s: float = 15.0,
        register_every_s: float = 600.0,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        self.settings = settings
        self.client = client
        self.gpu = gpu
        self.secrets = secrets
        self.interval_s = interval_s
        self.register_every_s = register_every_s
        self.clock = clock
        self.sleep = sleep
        self._base = settings.api_base_url.rstrip("/")
        self._headers = (
            {"Authorization": f"Bearer {settings.internal_token}"} if settings.internal_token else {}
        )
        self._usage: list[dict[str, Any]] = []
        self._registered_at: datetime | None = None

    # ------------------------------------------------------------------ inputs

    def record_tts(self, outcome: str, characters: int, latency_ms: int) -> None:
        self._usage.append(
            {
                "line": "tts",
                "outcome": outcome,
                "characters": max(0, characters),
                "latency_ms": max(0, latency_ms),
                "at": self.clock().isoformat(),
            }
        )
        if len(self._usage) > USAGE_BUFFER_MAX:
            del self._usage[: len(self._usage) - USAGE_BUFFER_MAX]

    def record_model(self, row: dict[str, Any]) -> None:
        """One model call, as the model pool measured it (``ModelGateway`` builds the row: closed-set
        words and numbers only)."""
        self._usage.append(row)
        if len(self._usage) > USAGE_BUFFER_MAX:
            del self._usage[: len(self._usage) - USAGE_BUFFER_MAX]

    # ------------------------------------------------------------------ steps

    def lines(self) -> list[dict[str, Any]]:
        has_llm = bool(self.settings.gpu_enabled or self.secrets.get("llm") or self.settings.llm_base_url)
        has_el = bool(self.secrets.get("elevenlabs"))
        out = []
        for cfg in env_lanes(self.settings).values():
            key_present = has_el if cfg.provider == "elevenlabs" else has_llm
            line = line_payload(cfg, key_present)
            if line is not None:
                out.append(line)
        return out

    async def _post(self, path: str, body: dict[str, Any]) -> httpx.Response | None:
        try:
            resp = await self.client.post(
                f"{self._base}{path}", json=body, headers=self._headers, timeout=5.0
            )
        except httpx.HTTPError as exc:
            log.warning("ops sync post failed", extra={"path": path, "error_type": type(exc).__name__})
            return None
        if resp.status_code >= 400:
            log.warning("ops sync post refused", extra={"path": path, "status": resp.status_code})
            return None
        return resp

    async def register_lines(self, *, force: bool = False) -> bool:
        now = self.clock()
        if (
            not force
            and self._registered_at is not None
            and (now - self._registered_at).total_seconds() < self.register_every_s
        ):
            return True
        lines = self.lines()
        if not lines:
            return False
        if await self._post("/internal/models/lines", {"lines": lines}) is None:
            return False
        self._registered_at = now
        return True

    async def flush_usage(self) -> int:
        sent = 0
        while self._usage:
            batch = self._usage[:USAGE_BATCH]
            if await self._post("/internal/usage", {"events": batch}) is None:
                break
            del self._usage[: len(batch)]
            sent += len(batch)
        return sent

    async def flush_gpu_usage(self) -> bool:
        report = self.gpu.usage_report()
        if report is None:
            return True
        if await self._post("/internal/gpu/usage", report) is None:
            return False
        self.gpu.ack_usage_report(report["report_id"])
        return True

    async def sync_policy(self) -> bool:
        try:
            resp = await self.client.get(
                f"{self._base}/internal/gpu/policy", headers=self._headers, timeout=5.0
            )
            resp.raise_for_status()
            body = resp.json()
        except (httpx.HTTPError, ValueError) as exc:
            log.warning("gpu policy read failed", extra={"error_type": type(exc).__name__})
            return False
        if not isinstance(body, dict):
            return False
        self.gpu.apply_ops_policy(OpsPolicy.parse(body))
        command = body.get("command")
        if isinstance(command, dict) and command.get("id"):
            outcome = await self.gpu.apply_command(command)
            # Acknowledge (also an already-applied command whose acknowledgement was lost).
            await self._post(
                f"/internal/gpu/commands/{command['id']}/applied", {"outcome": outcome or "applied"}
            )
        return True

    async def run_once(self) -> None:
        if self.secrets.enabled and await self.secrets.refresh():
            self._registered_at = None  # key presence may have changed: register again
        await self.register_lines()
        await self.flush_usage()
        if self.gpu.enabled:
            await self.flush_gpu_usage()
            await self.sync_policy()

    async def run(self) -> None:
        while True:
            try:
                await self.run_once()
            except Exception as exc:  # noqa: BLE001 - the loop must survive any single failure
                log.warning("ops sync round failed", extra={"error_type": type(exc).__name__})
            await self.sleep(self.interval_s)
