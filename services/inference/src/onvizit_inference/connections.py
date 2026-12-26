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
from collections.abc import Callable, Mapping
from typing import Any

import httpx
from onvizit_obs.endpoints import address_of

from onvizit_inference import prompts
from onvizit_inference.config import Settings
from onvizit_inference.egress import EgressPolicy, host_of
from onvizit_inference.registry import LLM_LANES, OPENAI_COMPATIBLE, OPENAI_RESPONSES
from onvizit_inference.voice.adapters.shapes import visit_language

log = logging.getLogger(__name__)

#: ``model.api_style`` -> the provider name of a model lane.
API_STYLES = {"responses": OPENAI_RESPONSES, "chat_completions": OPENAI_COMPATIBLE}
TARGETS = ("model", "stt", "tts", "tts_secondary", "elevenlabs", "higgsfield", "mascot_generator")
#: ``stt.*`` / ``tts.*`` settings that shape a request or the reading of an answer (field of the shape).
STT_SHAPE_KEYS = {
    "stt.wire": "wire",
    "stt.file_field": "file_field",
    "stt.form_fields": "form_fields",
    "stt.content_type": "content_type",
    "stt.audio_format": "audio_format",
    "stt.auth_header": "auth_header",
    "stt.text_path": "text_path",
    "stt.model": "model",
    "stt.language": "language",
    "stt.languages": "languages",
    "stt.response_format": "response_format",
}
TTS_SHAPE_KEYS = {
    "tts.wire": "wire",
    "tts.strict_fields": "strict_fields",
    "tts.body_template": "body_template",
    "tts.response": "response",
    "tts.audio_path": "audio_path",
    "tts.file_root": "file_root",
    "tts.auth_header": "auth_header",
    "tts.model": "model",
    "tts.language": "language",
    "tts.languages": "languages",
    "tts.speed": "speed",
}
#: Endpoint name -> the settings prefix of its certificate pin (the second voice endpoint shares the first's).
PIN_OF = {"model": "model", "stt": "stt", "tts": "tts", "tts_secondary": "tts"}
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
        "model_unknown",  # the cloud video key works; its lip-sync model path is not set yet
        "model_not_allowed",  # the model name is not on model.allowed_names: nothing was sent
    }
)


def endpoint_names(settings: Settings) -> dict[str, str]:
    """``host:port`` (or host, without a port) -> endpoint name for every fixed address of this service, so
    services on one machine stay apart. The table is updated when an address changes in the panel; an
    address it does not name is ``other``."""
    pairs = [
        (settings.llm_base_url, "model"),
        (settings.stt_url, "stt"),
        (settings.tts_url, "tts"),
        (settings.tts_secondary_url, "tts_secondary"),
        (settings.elevenlabs_base_url, "elevenlabs"),
        (settings.elevenlabs_ws_url, "elevenlabs"),
        (settings.higgsfield_base_url, "higgsfield"),
        (settings.mascot_generator_url, "mascot_generator"),
        (settings.lambda_base_url, "lambda"),
        (settings.openbao_addr, "openbao"),
        (settings.s3_endpoint_url, "object_store"),
        (settings.api_base_url, "api"),
    ]
    names = {address_of(url): name for url, name in pairs if url}
    names.pop("", None)
    return names


#: The settings prefix of an endpoint key -> the telemetry rows whose calls it changes.
CHANGE_MARKS: dict[str, tuple[str, ...]] = {
    "tts": ("tts", "tts_secondary"),
    "stt": ("stt",),
    "model": ("model",),
    "mascot": ("mascot_generator",),
    "media": ("higgsfield",),
}


def _prefix(key: str) -> str:
    return key.split(".", 1)[0]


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
        cloud_video: dict[str, str],
        make_adapter: Callable[[str, str], Any] | None = None,
        make_voice: Callable[[], Any] | None = None,
        clips: Any = None,
        telemetry: Any = None,
    ) -> None:
        self.names, self.policy, self.registry = names, policy, registry
        #: The clip cache (``voice/tts.py``): its adapter follows ``tts.adapter`` with the live speech one.
        self.clips = clips
        #: Endpoint telemetry: a changed endpoint setting starts its "since the change" view.
        self.telemetry = telemetry
        self.relay, self.live, self.media, self.cloud_video = relay, live, media, cloud_video
        #: ``(side, kind)`` -> a new ``stt`` or ``tts`` adapter (``stt.adapter`` / ``tts.adapter`` changed in
        #: the panel); ``make_voice`` -> the on-prem voice provider of the media catalogue.
        self.make_adapter, self.make_voice = make_adapter, make_voice
        self._applied: dict[str, Any] = {}

    @property
    def applied(self) -> Mapping[str, Any]:
        """The keys set in the admin panel as they were last applied."""
        return dict(self._applied)

    def _admit(self, url: str, name: str) -> None:
        host = host_of(url)
        if host:
            # Allowed, and every connection checked to stay on the pod network (a name is resolved then).
            self.policy.allow_on_net(url)
            self.names[address_of(url)] = name

    def apply(self, values: Mapping[str, Any]) -> None:
        changed = {k: v for k, v in values.items() if self._applied.get(k) != v}
        if not changed:
            return
        first = not self._applied
        self._applied.update(changed)
        if not first and self.telemetry is not None:
            for endpoint in sorted({n for key in changed for n in CHANGE_MARKS.get(_prefix(key), ())}):
                self.telemetry.mark_changed(endpoint)
        for side in ("stt", "tts"):
            if f"{side}.adapter" in changed and self._swap(side, changed[f"{side}.adapter"]):
                # A new adapter starts blank: everything set for its side is handed to it again.
                changed |= {k: v for k, v in self._applied.items() if k.startswith(side + ".")}
        # The cloud video provider's model path, input names and sync mode (mascot/higgsfield.py).
        self.cloud_video.update({k: v for k, v in changed.items() if k in self.cloud_video})
        if "model.auth_header" in changed and hasattr(self.registry, "set_auth_header"):
            self.registry.set_auth_header(changed["model.auth_header"])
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
        tts_parts = [getattr(self.live, "adapter", None), self._voice_on_prem()]
        targets = {
            "stt.url": ("stt", [getattr(self.relay, "adapter", None)]),
            "tts.url": ("tts", tts_parts),
            "mascot.generator_url": ("mascot_generator", [self._video_on_prem()]),
        }
        if "tts.secondary_url" in changed:
            self._admit(changed["tts.secondary_url"], "tts_secondary")
            for part in tts_parts:
                if part is not None and hasattr(part, "set_secondary_url"):
                    part.set_secondary_url(changed["tts.secondary_url"])
        self._shapes(changed, [getattr(self.relay, "adapter", None)], tts_parts)
        for key, (name, parts) in targets.items():
            if key not in changed:
                continue
            self._admit(changed[key], name)
            for part in parts:
                if part is not None and hasattr(part, "set_url"):
                    part.set_url(changed[key])
        if any(k.endswith((".tls_pin_sha256", "url")) for k in changed):
            self.policy.set_pins(self.pins())
        log.info("endpoints_applied", extra={"keys": sorted(changed)})

    def pins(self) -> dict[str, str]:
        """``host:port`` -> the pin of the endpoint at that address (``<endpoint>.tls_pin_sha256``)."""
        out: dict[str, str] = {}
        for address, name in self.names.items():
            side = PIN_OF.get(name)
            pin = self._applied.get(f"{side}.tls_pin_sha256", "") if side else ""
            if pin:
                out[address if ":" in address else f"{address}:443"] = pin
        return out

    def _swap(self, side: str, kind: str) -> bool:
        """Puts an adapter of ``kind`` in place for ``side``; False when it is in place already."""
        holder = self.relay if side == "stt" else self.live
        if self.make_adapter is None or getattr(getattr(holder, "adapter", None), "name", None) == kind:
            return False
        holder.adapter = self.make_adapter(side, kind)
        if side == "tts" and self.clips is not None and hasattr(self.clips, "set_adapter"):
            self.clips.set_adapter(holder.adapter)  # the same object: addresses and shapes reach both
        if side == "tts" and kind == "http" and self.media is not None and self.make_voice is not None:
            self.media.voice.setdefault("on_prem", self.make_voice())
        log.info("speech_adapter_swapped", extra={"side": side, "kind": kind})
        return True

    def _shapes(self, changed: Mapping[str, Any], stt_parts: list[Any], tts_parts: list[Any]) -> None:
        """The request and answer shape keys, handed to every adapter that has a shape. A combination the
        shape refuses (it cannot happen past the settings' own checks) keeps the shape in use."""
        for keys, parts in ((STT_SHAPE_KEYS, stt_parts), (TTS_SHAPE_KEYS, tts_parts)):
            fields = {keys[k]: changed[k] for k in keys if k in changed}
            for part in parts:
                if fields and part is not None and hasattr(part, "set_shape"):
                    try:
                        part.set_shape(**fields)
                    except ValueError:
                        log.warning("speech_shape_refused", extra={"keys": sorted(fields)})
        secondary = {k: changed.get(f"tts.secondary_{k}") for k in ("body_template", "audio_path")}
        if any(v is not None for v in secondary.values()):
            for part in tts_parts:
                if part is not None and hasattr(part, "set_secondary_shape"):
                    part.set_secondary_shape(**secondary)

    def _voice_on_prem(self) -> Any:
        provider = self.media.voice.get("on_prem") if self.media is not None else None
        return provider.adapter if provider is not None else None

    def _video_on_prem(self) -> Any:
        provider = self.media.video.get("on_prem") if self.media is not None else None
        return provider.generator if provider is not None else None


#: Paid cloud services: never called on the on-prem profile.
PAID_CLOUD = ("elevenlabs", "higgsfield")


def model_availability(name: str, model_name: str, guard: Any) -> dict[str, str] | None:
    """The model row's mark (#414): ``not_allowed`` ("Model izinli değil") for a name that is not on a set
    ``model.allowed_names``, ``not_configured`` for no name; no model call is made in either case."""
    if name != "model" or guard is None:
        return None
    state = guard.state(model_name)
    if state == "not_allowed":
        return {"mode": "not_allowed", "reason": "model_not_allowed"}
    if state == "not_configured":
        return {"mode": "not_configured", "reason": "model_name_not_set"}
    return None


def availability(
    name: str,
    settings: Settings,
    applied: Mapping[str, Any],
    model_name: str = "",
    guard: Any = None,
) -> dict[str, str] | None:
    """What "Bağlantılar" says of an endpoint besides its calls, with a closed reason the panel turns into
    one line: ``standby`` for the second voice server (a fallback, used only when the first fails:
    "Yedek (kullanılmadı)" until it is); on the on-prem profile ``off_onprem`` for a paid cloud service,
    ``not_configured`` for an address nobody set and ``not_applicable`` for a part of the cloud
    deployment only (the row is left out while it has no call). The model row (#414, ``model_name``: the name
    the model lanes send now; ``guard``: the gateway's :class:`~onvizit_inference.model.guard.ModelGuard`):
    ``not_allowed`` ("Model izinli değil") for a name off a set ``model.allowed_names``, ``not_configured``
    for no name; no model call is made in either case. None: nothing to add."""
    marked = model_availability(name, model_name, guard)
    if marked is not None:
        return marked
    onprem = settings.deployment == "onprem"
    if name == "tts_secondary":
        url = applied.get("tts.secondary_url", settings.tts_secondary_url)
        if url:
            return {"mode": "standby", "reason": "secondary_fallback"}
        return {"mode": "not_configured", "reason": "secondary_not_set"} if onprem else None
    if not onprem:
        return None
    if name in PAID_CLOUD:
        return {"mode": "off_onprem", "reason": "paid_cloud"}
    if name == "mascot_generator" and not applied.get("mascot.generator_url", settings.mascot_generator_url):
        return {"mode": "not_configured", "reason": "video_not_set"}
    if name == "object_store" and not settings.s3_endpoint_url:
        return {"mode": "not_configured", "reason": "store_not_set"}
    if name == "openbao" and not settings.openbao_addr:
        return {"mode": "not_configured", "reason": "vault_not_set"}
    if name == "lambda" and not settings.gpu_enabled:
        return {"mode": "not_applicable", "reason": "managed_gpu_cloud"}
    return None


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


def _detailed(report: dict[str, Any], started: float) -> dict[str, Any]:
    """A speech adapter's probe report as the answer: the closed result and, under ``detail``, the request
    and answer shapes it found (field names, kinds and paths; never a key, an address or patient content)."""
    detail = {
        k: report[k] for k in ("request", "configured", "response", "audio") if report.get(k) is not None
    }
    return _answer(report["ok"], report["code"], started) | {
        "latency_ms": report["latency_ms"],
        "detail": detail,
    }


def voices_of(live: Any) -> dict[str, Any]:
    """The voice and the language code each booth language is spoken with, and a note for each language
    with no voice of its own (``tts.voices``): the probe shows which languages the hospital's speech
    service is set up to speak."""
    shape = getattr(getattr(live, "adapter", None), "shape", None)
    by_code = dict(getattr(shape, "languages", None) or {})
    fixed = str(getattr(shape, "language", "") or "")
    languages = tuple(getattr(live, "languages", ("tr",)))
    return {
        "languages": {
            lang: {
                "voice": live.voice_for(lang),
                "own_voice": bool(live.voices.get(lang)),
                "language": visit_language(lang, by_code, fixed),
            }
            for lang in languages
        },
        "notes": live.voice_notes(),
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
        code = {
            "ok": None,
            "http_401": "unauthorized",
            "http_403": "unauthorized",
            "model_not_configured": "not_configured",
        }.get(report.code, report.code)
        if isinstance(code, str) and code.startswith("http_"):
            code = "http_5xx" if code.startswith("http_5") else "http_4xx"
        return _answer(report.ok, code, started) | {"latency_ms": report.latency_ms}
    if target == "stt":
        adapter = svc.relay.adapter
        if not getattr(adapter, "configured", False) or not hasattr(adapter, "inspect"):
            return _answer(False, "not_configured", started)
        # One second of silence: the endpoint may answer with no words; that it answered is what is probed.
        report = await adapter.inspect(_silence_wav(1000), "tr")
        return _detailed(report, started)
    if target in ("tts", "tts_secondary"):
        adapter = svc.live.adapter
        if adapter is None or not getattr(adapter, "configured", True):
            return _answer(False, "not_configured", started)
        if not hasattr(adapter, "inspect"):
            health = await adapter.health()
            answer = _answer(health.ok, health.code, started) | {"latency_ms": health.latency_ms}
        else:
            report = await adapter.inspect("primary" if target == "tts" else "secondary")
            answer = _detailed(report, started)
        return answer | voices_of(svc.live)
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
