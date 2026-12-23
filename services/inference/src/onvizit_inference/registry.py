"""Model registry: per-lane provider/endpoint/model, read from services/api ``GET /internal/models``.

Short TTL cache; on fetch failure the last good copy is used, then the environment fallback.
Lanes whose provider is ``lambda_managed`` resolve to the GPU controller's endpoint when it is ready.
API keys never travel through the registry: they come from the environment or the GPU controller.
"""

from __future__ import annotations

import os
import time
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any

import httpx

from onvizit_inference.config import Settings
from onvizit_inference.egress import host_of
from onvizit_inference.metrics import Metrics

LLM_LANES = ("ranker", "planner", "extraction", "summary")
MANAGED = "lambda_managed"
OPENAI_COMPATIBLE = "openai_compatible"
# The on-prem request shape: POST …/responses with {model, instructions, input}.
OPENAI_RESPONSES = "openai_responses"
LLM_PROVIDERS = (OPENAI_COMPATIBLE, OPENAI_RESPONSES)


@dataclass(frozen=True)
class LaneConfig:
    lane: str
    provider: str
    endpoint: str
    model: str
    timeout_ms: int
    enabled: bool = True
    voice_id: str | None = None

    def public(self) -> dict[str, Any]:
        """Safe view for /internal/models: host only, no credentials or paths."""
        return {
            "lane": self.lane,
            "provider": self.provider,
            "endpoint_host": host_of(self.endpoint) if "://" in self.endpoint else self.endpoint,
            "model": self.model,
            "timeout_ms": self.timeout_ms,
            "enabled": self.enabled,
            **({"voice_id": self.voice_id} if self.voice_id else {}),
        }


@dataclass(frozen=True)
class ResolvedLane:
    config: LaneConfig
    base_url: str
    api_key: str
    managed: bool
    #: The header the key goes in (``model.auth_header``); a managed GPU always takes a bearer token.
    auth_header: str = "Authorization"


def lane_headers(lane: ResolvedLane) -> dict[str, str]:
    """The key in ``lane.auth_header``: ``Authorization: Bearer <key>`` (a key that already names its scheme
    is sent as it is), any other header with the bare key. No key: no header."""
    if not lane.api_key:
        return {}
    header = lane.auth_header or "Authorization"
    if header.lower() == "authorization":
        return {header: lane.api_key if " " in lane.api_key else f"Bearer {lane.api_key}"}
    return {header: lane.api_key}


def env_lanes(settings: Settings) -> dict[str, LaneConfig]:
    provider = MANAGED if settings.gpu_enabled else settings.llm_provider
    endpoint = "managed:lambda" if settings.gpu_enabled else settings.llm_base_url
    lanes = {
        lane: LaneConfig(
            lane,
            provider,
            endpoint,
            settings.llm_model,
            settings.llm_timeout_ms,
            enabled=settings.ranker_enabled or lane != "ranker",
        )
        for lane in LLM_LANES
    }
    lanes["tts"] = LaneConfig(
        "tts",
        "elevenlabs",
        settings.elevenlabs_base_url,
        settings.tts_model_id,
        10000,
        voice_id=settings.tts_voice_id,
    )
    lanes["stt"] = LaneConfig("stt", "elevenlabs", settings.elevenlabs_ws_url, settings.stt_model_id, 30000)
    return lanes


def _parse_registry(payload: Any) -> dict[str, dict[str, Any]]:
    if isinstance(payload, dict) and isinstance(payload.get("data"), (dict, list)):
        payload = payload["data"]
    if isinstance(payload, dict) and isinstance(payload.get("lanes"), (dict, list)):
        payload = payload["lanes"]
    if isinstance(payload, list):
        return {str(item["lane"]): item for item in payload if isinstance(item, dict) and "lane" in item}
    if isinstance(payload, dict):
        return {str(k): v for k, v in payload.items() if isinstance(v, dict)}
    return {}


class ModelRegistry:
    def __init__(
        self,
        settings: Settings,
        client: httpx.AsyncClient,
        metrics: Metrics,
        *,
        managed_endpoint: Callable[[], tuple[str, str] | None] = lambda: None,
        monotonic: Callable[[], float] = time.monotonic,
        remote: bool = True,
        llm_key: Callable[[], str] | None = None,
    ) -> None:
        # The external LLM key, re-read per call (provider_keys: rotated in the ops panel, no redeploy).
        self.llm_key = llm_key or (lambda: settings.llm_api_key)
        self.remote = remote
        self.settings = settings
        self.client = client
        self.metrics = metrics
        self.managed_endpoint = managed_endpoint
        self.monotonic = monotonic
        self._fallback = env_lanes(settings)
        #: ``model.auth_header``, set in the admin panel.
        self.auth_header = "Authorization"
        self._cache: dict[str, LaneConfig] | None = None
        self._fetched_at = -1e18

    def set_endpoint(self, *, base_url: str | None, model: str | None, provider: str | None) -> None:
        """The model endpoint changed in the admin panel (``model.base_url``, ``model.name``,
        ``model.api_style``): every model lane uses it from the next call. A managed GPU keeps its own."""
        if self.settings.gpu_enabled:
            return
        for lane in LLM_LANES:
            cfg = self._fallback[lane]
            self._fallback[lane] = replace(
                cfg,
                endpoint=cfg.endpoint if base_url is None else base_url,
                model=cfg.model if model is None else model,
                provider=cfg.provider if provider is None else provider,
            )
        self._cache = None

    def set_auth_header(self, header: str) -> None:
        """The header the model key goes in (``model.auth_header``); applies to the next call."""
        self.auth_header = header or "Authorization"

    async def lanes(self) -> dict[str, LaneConfig]:
        if not self.remote:
            return dict(self._fallback)
        if self._cache is not None and self.monotonic() - self._fetched_at < self.settings.registry_ttl_s:
            return self._cache
        url = self.settings.api_base_url.rstrip("/") + "/internal/models"
        headers = (
            {"Authorization": f"Bearer {self.settings.internal_token}"}
            if self.settings.internal_token
            else {}
        )
        try:
            resp = await self.client.get(url, headers=headers, timeout=2.0)
            resp.raise_for_status()
            remote = _parse_registry(resp.json())
        except (httpx.HTTPError, ValueError):
            self.metrics.registry_failures.inc()
            return self._cache or dict(self._fallback)
        merged = dict(self._fallback)
        for lane, raw in remote.items():
            base = merged.get(lane) or LaneConfig(lane, OPENAI_COMPATIBLE, "", self.settings.llm_model, 10000)
            merged[lane] = replace(
                base,
                provider=str(raw.get("provider", base.provider)),
                endpoint=str(raw.get("endpoint", base.endpoint)),
                model=str(raw.get("model", base.model)),
                timeout_ms=int(raw.get("timeout_ms", base.timeout_ms)),
                enabled=bool(raw.get("enabled", base.enabled)),
                voice_id=str(raw["voice_id"]) if raw.get("voice_id") else base.voice_id,
            )
        self._cache = merged
        self._fetched_at = self.monotonic()
        return merged

    def known(self, name: str) -> LaneConfig:
        """The lane as last read (the cached registry, else the start values and the panel's); no fetch."""
        return (self._cache or self._fallback).get(name) or self._fallback[name]

    async def lane(self, name: str) -> LaneConfig:
        lanes = await self.lanes()
        return lanes.get(name) or self._fallback[name]

    async def resolve(self, name: str) -> ResolvedLane | None:
        """Endpoint + key for an LLM lane; None when the lane is managed and the GPU is not ready."""
        cfg = await self.lane(name)
        if cfg.provider == MANAGED or cfg.endpoint.startswith("managed:"):
            ep = self.managed_endpoint()
            if ep is None:
                return None
            return ResolvedLane(cfg, ep[0], ep[1], managed=True)
        key = os.environ.get(f"ONVIZIT_LLM_API_KEY_{name.upper()}", "") or self.llm_key()
        return ResolvedLane(cfg, cfg.endpoint.rstrip("/"), key, managed=False, auth_header=self.auth_header)
