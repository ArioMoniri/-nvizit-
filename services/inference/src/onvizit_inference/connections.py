"""The connections of this service as the admin panel sees them (RB-38): which endpoint a host is, the
addresses changed in the panel applied with no restart, the "test connection" probe of each endpoint,
and the active prompt versions pulled from services/api.

A probe sends a fixed request with no patient-like text and answers ``{ok, code, latency_ms}`` with a
closed code (contract 6.3); a paid call is never made to probe (the cloud voice provider is asked for
its subscription, the cloud video provider for the status of a request that does not exist).
"""

from __future__ import annotations

import io
import logging
import time
import wave
from collections.abc import Mapping
from typing import Any

import httpx

from onvizit_inference import prompts
from onvizit_inference.config import Settings
from onvizit_inference.egress import EgressPolicy, host_of
from onvizit_inference.registry import LLM_LANES, OPENAI_COMPATIBLE, OPENAI_RESPONSES

log = logging.getLogger(__name__)

#: ``model.api_style`` -> the provider name of a model lane.
API_STYLES = {"responses": OPENAI_RESPONSES, "chat_completions": OPENAI_COMPATIBLE}
TARGETS = ("model", "stt", "tts", "elevenlabs", "higgsfield", "mascot_generator")
CODES = frozenset(
    {
        "unreachable",
        "timeout",
        "http_4xx",
        "http_5xx",
        "bad_response",
        "not_audio",
        "language_unavailable",
        "quota",
        "unauthorized",
        "not_configured",
    }
)


def endpoint_names(settings: Settings) -> dict[str, str]:
    """Host -> endpoint name for every fixed address of this service. The table is updated when an address
    changes in the panel; a host it does not name is ``other``."""
    pairs = [
        (settings.llm_base_url, "model"),
        (settings.stt_url, "stt"),
        (settings.tts_url, "tts"),
        (settings.elevenlabs_base_url, "elevenlabs"),
        (settings.elevenlabs_ws_url, "elevenlabs"),
        (settings.higgsfield_base_url, "higgsfield"),
        (settings.mascot_generator_url, "mascot_generator"),
        (settings.lambda_base_url, "lambda"),
        (settings.openbao_addr, "openbao"),
        (settings.s3_endpoint_url, "object_store"),
        (settings.api_base_url, "api"),
    ]
    names = {host_of(url): name for url, name in pairs if url}
    names.pop("", None)
    return names


class Endpoints:
    """Applies the address keys set in the admin panel to the parts that use them."""

    def __init__(
        self,
        names: dict[str, str],
        policy: EgressPolicy,
        registry: Any,
        relay: Any,
        live: Any,
        media: Any,
        cloud_model: list[str],
    ) -> None:
        self.names, self.policy, self.registry = names, policy, registry
        self.relay, self.live, self.media, self.cloud_model = relay, live, media, cloud_model
        self._applied: dict[str, Any] = {}

    def _admit(self, url: str, name: str) -> None:
        host = host_of(url)
        if host:
            self.policy.allow_dynamic(host)
            self.names[host] = name

    def apply(self, values: Mapping[str, Any]) -> None:
        changed = {k: v for k, v in values.items() if self._applied.get(k) != v}
        if not changed:
            return
        self._applied.update(changed)
        if "media.video.cloud_model" in changed:
            self.cloud_model[0] = changed["media.video.cloud_model"]
        if {"model.base_url", "model.name", "model.api_style"} & set(changed):
            base = changed.get("model.base_url")
            if base:
                self._admit(base, "model")
            style = changed.get("model.api_style")
            self.registry.set_endpoint(
                base_url=None if base is None else (base.rstrip("/") + "/v1" if base else ""),
                model=changed.get("model.name"),
                provider=None if style is None else API_STYLES[style],
            )
        targets = {
            "stt.url": ("stt", [getattr(self.relay, "adapter", None)]),
            "tts.url": ("tts", [getattr(self.live, "adapter", None), self._voice_on_prem()]),
            "mascot.generator_url": ("mascot_generator", [self._video_on_prem()]),
        }
        for key, (name, parts) in targets.items():
            if key not in changed:
                continue
            self._admit(changed[key], name)
            for part in parts:
                if part is not None and hasattr(part, "set_url"):
                    part.set_url(changed[key])
        log.info("endpoints_applied", extra={"keys": sorted(changed)})

    def _voice_on_prem(self) -> Any:
        provider = self.media.voice.get("on_prem") if self.media is not None else None
        return provider.adapter if provider is not None else None

    def _video_on_prem(self) -> Any:
        provider = self.media.video.get("on_prem") if self.media is not None else None
        return provider.generator if provider is not None else None


def _silence_wav(ms: int = 300) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(16000)
        w.writeframes(b"\x00\x00" * (16 * ms))
    return buf.getvalue()


def _answer(ok: bool, code: str | None, started: float) -> dict[str, Any]:
    return {
        "ok": ok,
        "code": None if ok else (code if code in CODES else "bad_response"),
        "latency_ms": max(0, round((time.monotonic() - started) * 1000)),
    }


async def probe(target: str, svc: Any) -> dict[str, Any] | None:
    """The probe of one endpoint; None for a name that is not a target."""
    started = time.monotonic()
    if target == "model":
        lane = await svc.registry.resolve(LLM_LANES[1])
        if lane is None or not lane.base_url:
            return _answer(False, "not_configured", started)
        from onvizit_inference.model.probe import probe_lane

        report = await probe_lane(svc.deps.llm, lane)
        code = {"ok": None, "http_401": "unauthorized", "http_403": "unauthorized"}.get(
            report.code, report.code
        )
        if isinstance(code, str) and code.startswith("http_"):
            code = "http_5xx" if code.startswith("http_5") else "http_4xx"
        return _answer(report.ok, code, started) | {"latency_ms": report.latency_ms}
    if target == "stt":
        adapter = svc.relay.adapter
        if not getattr(adapter, "configured", False) or not hasattr(adapter, "transcribe"):
            return _answer(False, "not_configured", started)
        from onvizit_inference.voice.adapters.base import AdapterError

        try:
            await adapter.transcribe(_silence_wav(), "tr")
        except AdapterError as exc:
            # Silence may come back with no words: the endpoint answered, which is what is probed.
            if exc.code != "bad_response":
                return _answer(False, "unauthorized" if exc.code == "http_401" else exc.code, started)
        return _answer(True, None, started)
    if target == "tts":
        adapter = svc.live.adapter
        if adapter is None or not getattr(adapter, "configured", True):
            return _answer(False, "not_configured", started)
        health = await adapter.health()
        return _answer(health.ok, health.code, started) | {"latency_ms": health.latency_ms}
    if target == "elevenlabs":
        from onvizit_inference.voice.account import AccountError

        try:
            await svc.account.subscription()
        except AccountError as exc:
            code = {"no_api_key": "not_configured", "http_401": "unauthorized", "http_403": "unauthorized"}
            return _answer(
                False,
                code.get(exc.code, "unreachable" if exc.code == "unreachable" else "bad_response"),
                started,
            )
        return _answer(True, None, started)
    if target == "higgsfield":
        provider = svc.media.video.get("cloud") if svc.media is not None else None
        if provider is None:
            return _answer(False, "not_configured", started)
        ok, code = await provider.generator.health()
        return _answer(ok, code, started)
    if target == "mascot_generator":
        provider = svc.media.video.get("on_prem") if svc.media is not None else None
        generator = provider.generator if provider is not None else None
        if generator is None or not generator.configured:
            return _answer(False, "not_configured", started)
        result = await generator.poll("probe")
        # An unknown job id answered "failed" with a status code means the endpoint was reached.
        code = result.error_code
        ok = code in (None, "rejected", "generator_failed")
        return _answer(ok, None if ok else code, started)
    return None


class PromptSync:
    """Pulls the prompt versions active in the admin panel (``GET /internal/prompts/active``)."""

    def __init__(self, settings: Settings, client: httpx.AsyncClient) -> None:
        self.client = client
        self.url = settings.api_base_url.rstrip("/") + "/internal/prompts/active"
        self.headers = (
            {"Authorization": f"Bearer {settings.internal_token}"} if settings.internal_token else {}
        )

    async def pull(self) -> bool:
        try:
            resp = await self.client.get(self.url, headers=self.headers, timeout=5.0)
            resp.raise_for_status()
            body = resp.json()["prompts"]
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            log.warning("prompt_pull_failed", extra={"error": type(exc).__name__})
            return False
        if not isinstance(body, dict):
            return False
        prompts.set_active(
            {
                lane: (item["version"], item["text"])
                for lane, item in body.items()
                if isinstance(item, dict)
                and type(item.get("version")) is int
                and isinstance(item.get("text"), str)
            }
        )
        return True
