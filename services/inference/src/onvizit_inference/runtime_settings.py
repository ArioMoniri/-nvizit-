"""Runtime settings pulled from services/api (``GET /internal/settings``) and applied with no restart.

The admin panel edits the settings; this service pulls them every ``runtime_settings_interval_s`` (15 s)
and hands the keys it owns to the parts that use them: the endpoints (model address, name and API style,
speech addresses, the video generator and the cloud video model), the model pool (parallelism, reserve,
queue timeouts, breaker, retries), speech (voice, format, timeouts, silence commit, live deadline) and the
ICD suggestion lane (on or off, seats, quorum, how many suggestions). The panel's secrets and the active
prompt versions are pulled in the same loop.

* Only keys **set from the panel** are applied (``changed`` in the answer). A key nobody has changed keeps
  the value this process was started with.
* A value outside its bounds is passed over and the value in use stays (the key is logged, never the
  value). A failed pull keeps every last good value.

The bounds here are the contract's (``docs/contracts/onprem-v1.md`` section 8); services/api checks them
on save, and they are checked again here so a bad row can never reach the pool.
"""

from __future__ import annotations

import asyncio
import dataclasses
import logging
import re
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any

import httpx

from onvizit_inference.config import Settings
from onvizit_inference.mascot.higgsfield import SYNC_MODES
from onvizit_inference.model import guard as mg
from onvizit_inference.voice.adapters.shapes import BOOTH_LANGUAGES
from onvizit_inference.voice.hearing import HearingThresholds

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Key:
    """An integer in ``low..high``, one of ``options``, a boolean (``flag``), an address (``url``: empty or
    ``http(s)://``, ≤ 2048 chars; services/api has checked that it is on the pod network), or (none of these
    given) a string of ``min_len..max_len`` chars."""

    low: int | None = None
    high: int | None = None
    options: tuple[str, ...] = ()
    flag: bool = False
    url: bool = False
    min_len: int = 1
    max_len: int = 64
    #: A string must also match this pattern.
    pattern: str = ""
    #: A JSON object of ≤ 16 entries: string values only (``strings``) or strings, numbers and booleans.
    obj: bool = False
    strings: bool = False
    #: An object's keys must be among ``names`` (when given) and its string values match ``pattern``.
    names: tuple[str, ...] = ()
    #: A number (whole or not) in ``span``.
    span: tuple[float, float] | None = None
    #: Or: a check of its own (the model guard's lists and objects, model/guard.py).
    custom: Callable[[Any], bool] | None = None

    def fits(self, value: Any) -> bool:
        if self.custom is not None:
            return self.custom(value)
        if self.flag:
            return type(value) is bool
        if self.span is not None:
            return (
                type(value) in (int, float)
                and value == value  # not NaN
                and self.span[0] <= value <= self.span[1]
            )
        if self.obj:
            return (
                isinstance(value, dict)
                and len(value) <= 16
                and all(isinstance(k, str) and self._scalar(v) for k, v in value.items())
                and (not self.names or set(value) <= set(self.names))
                and (
                    not self.pattern
                    or all(isinstance(v, str) and re.fullmatch(self.pattern, v) for v in value.values())
                )
            )
        if self.url:
            return (
                isinstance(value, str)
                and len(value) <= 2048
                and (value == "" or value.startswith(("http://", "https://")))
            )
        if self.options:
            return isinstance(value, str) and value in self.options
        if self.low is not None and self.high is not None:
            return type(value) is int and self.low <= value <= self.high
        return (
            isinstance(value, str)
            and self.min_len <= len(value) <= self.max_len
            and (not self.pattern or re.fullmatch(self.pattern, value) is not None)
        )

    def _scalar(self, value: Any) -> bool:
        if self.strings:
            return isinstance(value, str) and len(value) <= 256
        return isinstance(value, str | int | float) and (not isinstance(value, str) or len(value) <= 256)


_HEADER = r"[A-Za-z0-9-]{1,64}"
_MIME = r"|[a-z]+/[A-Za-z0-9.+-]+"
#: Paths match ``voice/adapters/shapes.PATH_PATTERN``; a folder is absolute.
_PATH = r"|[A-Za-z0-9_]+(\[\])?(\.[A-Za-z0-9_]+(\[\])?)*"
_FOLDER = r"|/[^\r\n\x00]*"
_FIELD = r"[A-Za-z_][A-Za-z0-9_.-]{0,63}"
_INPUT = r"[a-z][a-z0-9_]{0,63}"  # an input name of the cloud video model (mascot/higgsfield.py)
_NAME = r"[^\s{}<>]*"  # a model or format name, sent as it is
_LANGUAGE = r"|[a-z]{2,3}(-[A-Za-z0-9]{2,8})?"
_PIN = r"|[0-9a-f]{64}"
_CODE = r"[a-z]{2,3}(-[A-Za-z0-9]{2,8})?"
_VOICE = r"[^\s{}<>]{1,64}"


#: The keys this service applies. Every other key in the answer belongs to another process.
KEYS: dict[str, Key] = {
    "model.max_parallel": Key(1, 256),
    "model.background_reserve": Key(0, 64),
    "model.queue_timeout_ms.interactive": Key(100, 60000),
    "model.queue_timeout_ms.background": Key(100, 60000),
    "model.breaker.failures": Key(1, 50),
    "model.breaker.open_s": Key(1, 300),
    "model.retries.interactive": Key(0, 3),
    "model.retries.background": Key(0, 3),
    "stt.timeout_ms": Key(500, 30000),
    "stt.silence_commit_ms": Key(300, 2000),
    # The gate of a request/response endpoint follows the room (voice/stt.py SilenceGate, mic fix 24 Dec).
    "stt.gate_margin_db": Key(span=(3.0, 30.0)),
    # The hearing service of the STT lane (voice/hearing.py): the thresholds of its verdict, and the
    # interim transcripts of a request/response endpoint (0 = off).
    "hearing.quiet_dbfs": Key(span=(-70.0, -20.0)),
    "hearing.loud_dbfs": Key(span=(-20.0, 0.0)),
    "hearing.min_snr_db": Key(span=(0.0, 40.0)),
    "hearing.max_clipping_pct": Key(span=(0.0, 20.0)),
    "hearing.min_speech_ratio": Key(span=(0.0, 1.0)),
    "hearing.min_confidence": Key(span=(0.0, 1.0)),
    "hearing.interim_ms": Key(0, 10000),
    "tts.voice": Key(),
    # Owner decision 164: each character's voice (voice/characters.py), by the character's sex.
    "voices.viva.cloud_voice_id": Key(min_len=0, pattern=r"[A-Za-z0-9]*"),
    "voices.vida.cloud_voice_id": Key(min_len=0, pattern=r"[A-Za-z0-9]*"),
    "voices.vela.on_prem_voice": Key(min_len=0, pattern=_NAME),
    "voices.on_prem_sexes": Key(obj=True, strings=True),
    "voices.viva.on_prem_voice": Key(min_len=0, pattern=_NAME),
    # Owner decision 202: Vida's male voice of the pod's text-to-speech; empty = the service's default male.
    "voices.vida.on_prem_voice": Key(min_len=0, pattern=_NAME),
    "tts.format": Key(options=("mp3", "wav")),
    "tts.timeout_ms": Key(500, 30000),
    "tts.live_deadline_ms": Key(300, 10000),
    "model.base_url": Key(url=True),
    # Empty = no model call at all (no built-in name); else it must be on model.allowed_names to be called.
    "model.name": Key(min_len=0, max_len=128),
    "model.api_style": Key(options=("responses", "chat_completions")),
    "stt.adapter": Key(options=("fake", "http")),
    "tts.adapter": Key(options=("fake", "http")),
    "stt.url": Key(url=True),
    "tts.url": Key(url=True),
    "tts.secondary_url": Key(url=True),
    "stt.wire": Key(options=("contract", "multipart", "raw")),
    "stt.file_field": Key(pattern=_FIELD),
    "stt.form_fields": Key(obj=True, strings=True),
    "stt.content_type": Key(min_len=0, max_len=128, pattern=_MIME),
    "stt.audio_format": Key(options=("wav16k", "wav44k", "flac", "mp3", "ogg")),
    "stt.auth_header": Key(pattern=_HEADER),
    "stt.text_path": Key(min_len=0, max_len=128, pattern=_PATH),
    "tts.wire": Key(options=("contract", "audio_speech", "template")),
    "tts.strict_fields": Key(flag=True),
    "tts.body_template": Key(obj=True),
    "tts.response": Key(options=("auto", "audio", "base64", "url", "file")),
    "tts.audio_path": Key(min_len=0, max_len=128, pattern=_PATH),
    "tts.file_root": Key(min_len=0, max_len=512, pattern=_FOLDER),
    "tts.auth_header": Key(pattern=_HEADER),
    "tts.secondary_body_template": Key(obj=True),
    "tts.secondary_audio_path": Key(min_len=0, max_len=128, pattern=_PATH),
    "mascot.generator_url": Key(url=True),
    "media.video.cloud_model": Key(min_len=0, max_len=128),
    "media.video.cloud_video_input": Key(min_len=1, max_len=64, pattern=_INPUT),
    "media.video.cloud_audio_input": Key(min_len=1, max_len=64, pattern=_INPUT),
    "media.video.cloud_sync_mode": Key(options=SYNC_MODES),
    "icd.enabled": Key(flag=True),
    "icd.seats": Key(3, 9),
    "icd.quorum": Key(2, 9),
    "icd.max_suggestions": Key(1, 3),
    # RB-67: the rest of each endpoint's request, the model's key header and the model call timeouts.
    "model.auth_header": Key(pattern=_HEADER),
    "model.timeout_ms.interactive": Key(500, 60000),
    "model.timeout_ms.background": Key(1000, 120000),
    # Per-lane model call timeouts and how a chat_completions endpoint is asked for JSON (llm.py).
    "model.timeout_ms.planner": Key(1000, 120000),
    "model.timeout_ms.extraction": Key(1000, 120000),
    "model.timeout_ms.summary": Key(1000, 120000),
    "model.json_mode": Key(options=("json_schema", "json_object", "off")),
    # Sim review r31: output token budgets per lane and whether the doctor's note asks the model.
    "model.max_output.extraction": Key(64, 4096),
    "model.max_output.summary": Key(64, 4096),
    "model.note.model_text": Key(options=("on", "off", "auto")),
    "stt.model": Key(min_len=0, max_len=128, pattern=_NAME),
    "stt.language": Key(min_len=0, max_len=12, pattern=_LANGUAGE),
    "stt.response_format": Key(min_len=0, max_len=32, pattern=_NAME),
    "tts.model": Key(min_len=0, max_len=128, pattern=_NAME),
    "tts.language": Key(min_len=0, max_len=12, pattern=_LANGUAGE),
    # The code and the voice per booth language (shapes.visit_language, LiveSpeech.voice_for).
    "stt.languages": Key(obj=True, strings=True, names=BOOTH_LANGUAGES, pattern=_CODE),
    "tts.languages": Key(obj=True, strings=True, names=BOOTH_LANGUAGES, pattern=_CODE),
    "tts.voices": Key(obj=True, strings=True, names=BOOTH_LANGUAGES, pattern=_VOICE),
    # 0 = not sent; services/api refuses 0 < speed < 0.25.
    "tts.speed": Key(span=(0.0, 4.0)),
    # The key an endpoint may keep using past its certificate's expiry (onvizit_obs.tlspin).
    "model.tls_pin_sha256": Key(min_len=0, max_len=64, pattern=_PIN),
    "stt.tls_pin_sha256": Key(min_len=0, max_len=64, pattern=_PIN),
    "tts.tls_pin_sha256": Key(min_len=0, max_len=64, pattern=_PIN),
    # Site P0 2026-12-23 (model/guard.py): which names may be called, thinking, extra fields, output budgets.
    "model.allowed_names": Key(custom=mg.valid_names),
    "model.thinking": Key(options=mg.THINKING),
    "model.thinking_lanes": Key(custom=lambda v: mg.valid_thinking_lanes(v, mg.GUARD_JOBS)),
    "model.extra_body": Key(custom=mg.valid_extra_body),
    "model.max_output": Key(custom=lambda v: mg.valid_max_tokens(v, mg.GUARD_JOBS)),
}
#: The model guard's keys and the argument of ``ModelGateway.set_guard`` each one is.
GUARD_KEYS = {
    "model.allowed_names": "allowed",
    "model.thinking": "thinking",
    "model.thinking_lanes": "thinking_lanes",
    "model.extra_body": "extra_body",
    "model.max_output": "max_tokens",
}
ICD_KEYS = tuple(name for name in KEYS if name.startswith("icd."))
#: Each ``hearing.*`` threshold and the field of ``voice.hearing.HearingThresholds`` it sets.
HEARING_FIELDS = {
    "hearing.quiet_dbfs": "quiet_dbfs",
    "hearing.loud_dbfs": "loud_dbfs",
    "hearing.min_snr_db": "min_snr_db",
    "hearing.max_clipping_pct": "max_clipping_pct",
    "hearing.min_speech_ratio": "min_speech_ratio",
    "hearing.min_confidence": "min_confidence",
}
#: The keys :class:`Endpoints` applies (addresses, the model, the cloud video model).
ENDPOINT_KEYS = (
    "stt.adapter",
    "tts.adapter",
    "model.base_url",
    "model.name",
    "model.api_style",
    "stt.url",
    "tts.url",
    "tts.secondary_url",
    "mascot.generator_url",
    "media.video.cloud_model",
    "media.video.cloud_video_input",
    "media.video.cloud_audio_input",
    "media.video.cloud_sync_mode",
    # Request and answer shapes of the speech endpoints (voice/adapters/http_stt.py, http_tts.py).
    "stt.wire",
    "stt.file_field",
    "stt.form_fields",
    "stt.content_type",
    "stt.audio_format",
    "stt.auth_header",
    "stt.text_path",
    "tts.wire",
    "tts.strict_fields",
    "tts.body_template",
    "tts.response",
    "tts.audio_path",
    "tts.file_root",
    "tts.auth_header",
    "tts.secondary_body_template",
    "tts.secondary_audio_path",
    "stt.model",
    "stt.language",
    "stt.response_format",
    "tts.model",
    "tts.language",
    "stt.languages",
    "tts.languages",
    "tts.speed",
    "model.auth_header",
    "model.tls_pin_sha256",
    "stt.tls_pin_sha256",
    "tts.tls_pin_sha256",
)


def parse(values: Mapping[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """(the keys of ours that fit their bounds, the names of ours that do not)."""
    good: dict[str, Any] = {}
    bad: list[str] = []
    for name, key in KEYS.items():
        if name not in values:
            continue
        if key.fits(values[name]):
            good[name] = values[name]
        else:
            bad.append(name)
    return good, bad


def apply_settings(
    values: Mapping[str, Any],
    *,
    gateway: Any,
    relay: Any,
    live: Any,
    icd: Any = None,
    endpoints: Callable[[Mapping[str, Any]], None] | None = None,
    characters: Any = None,
) -> None:
    """Hand ``values`` (checked, set from the panel) to the model pool, the speech parts and the ICD lane.

    ``gateway`` is the :class:`~onvizit_inference.model.gateway.ModelGateway`, ``relay`` the speech-to-text
    relay, ``live`` the live speech store and ``icd`` the lane's
    :class:`~onvizit_inference.lanes.icd.IcdRuntime`; ``characters`` each character's voice
    (:class:`~onvizit_inference.voice.characters.CharacterVoices`). A key that is absent changes nothing."""
    get = values.get
    if characters is not None:
        characters.apply(values)
    if endpoints is not None:
        endpoints({k: values[k] for k in ENDPOINT_KEYS if k in values})
    if icd is not None:
        icd.live = {name: values[name] for name in ICD_KEYS if name in values}
    if (limit := get("model.max_parallel")) is not None:
        gateway.set_max_parallel(limit)
    if (reserve := get("model.background_reserve")) is not None:
        gateway.set_background_reserve(reserve)
    gateway.set_queue_timeouts(
        interactive_ms=get("model.queue_timeout_ms.interactive"),
        background_ms=get("model.queue_timeout_ms.background"),
    )
    set_call_timeouts = getattr(gateway, "set_call_timeouts", None)
    if set_call_timeouts is not None:
        set_call_timeouts(
            interactive_ms=get("model.timeout_ms.interactive"),
            background_ms=get("model.timeout_ms.background"),
        )
    set_lane_timeouts = getattr(gateway, "set_lane_timeouts", None)
    if set_lane_timeouts is not None:
        set_lane_timeouts(
            planner_ms=get("model.timeout_ms.planner"),
            extraction_ms=get("model.timeout_ms.extraction"),
            summary_ms=get("model.timeout_ms.summary"),
        )
    if (mode := get("model.json_mode")) is not None and hasattr(gateway, "set_json_mode"):
        gateway.set_json_mode(mode)
    if hasattr(gateway, "set_lane_tokens"):
        gateway.set_lane_tokens(
            extraction=get("model.max_output.extraction"), summary=get("model.max_output.summary")
        )
    if (note_text := get("model.note.model_text")) is not None and hasattr(gateway, "note_text"):
        gateway.note_text.set_mode(note_text)
    guard = {arg: values[key] for key, arg in GUARD_KEYS.items() if key in values}
    if guard and hasattr(gateway, "set_guard"):
        gateway.set_guard(**guard)
    failures, open_s = get("model.breaker.failures"), get("model.breaker.open_s")
    if failures is not None or open_s is not None:
        breaker = gateway.breaker_limits
        gateway.set_breaker(
            failures=breaker[0] if failures is None else failures,
            open_s=breaker[1] if open_s is None else open_s,
        )
    retries, background = get("model.retries.interactive"), get("model.retries.background")
    if retries is not None or background is not None:
        gateway.set_retries(gateway.responses.retries if retries is None else retries, background=background)
    if (silence := get("stt.silence_commit_ms")) is not None:
        relay.silence_commit_ms = silence
    if (margin := get("stt.gate_margin_db")) is not None:
        relay.gate_margin_db = float(margin)
    if any(k in values for k in HEARING_FIELDS):
        current = getattr(relay, "hearing", None) or HearingThresholds()
        changes = {f: float(values[k]) for k, f in HEARING_FIELDS.items() if k in values}
        relay.hearing = dataclasses.replace(current, **changes)
    if (interim := get("hearing.interim_ms")) is not None:
        relay.interim_ms = interim
    if (voice := get("tts.voice")) is not None:
        live.voice = voice
    if (viva := get("voices.viva.on_prem_voice")) is not None:
        live.viva_voice = viva
    if (voices := get("tts.voices")) is not None:
        live.voices = dict(voices)
    if (vida := get("voices.vida.on_prem_voice")) is not None and getattr(live, "vida", None) is not None:
        live.vida.set(vida)
    if (fmt := get("tts.format")) is not None:
        live.fmt = fmt
    if (deadline := get("tts.live_deadline_ms")) is not None:
        live.deadline_ms = deadline
    # Only the endpoint adapters have a timeout of their own to set.
    for part, name in ((relay, "stt.timeout_ms"), (live, "tts.timeout_ms")):
        set_timeout = getattr(getattr(part, "adapter", None), "set_timeout", None)
        if set_timeout is not None and (timeout_ms := get(name)) is not None:
            set_timeout(timeout_ms / 1000)


class RuntimeSettings:
    def __init__(
        self,
        settings: Settings,
        client: httpx.AsyncClient,
        apply: Callable[[dict[str, Any]], None],
        *,
        interval_s: float = 15.0,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        also: tuple[Callable[[], Awaitable[Any]], ...] = (),
    ) -> None:
        #: Pulled with the settings, each on its own (the panel's secrets, the active prompts).
        self.also = also
        self.client = client
        self.apply = apply
        self.interval_s = interval_s
        self.sleep = sleep
        self._url = settings.api_base_url.rstrip("/") + "/internal/settings"
        self._headers = (
            {"Authorization": f"Bearer {settings.internal_token}"} if settings.internal_token else {}
        )
        #: The last good value of every key of ours that was set from the panel.
        self.values: dict[str, Any] = {}
        self.version: int | None = None

    async def pull(self) -> bool:
        """One pull. False when the answer could not be used; the settings in use then stay."""
        try:
            resp = await self.client.get(self._url, headers=self._headers, timeout=2.0)
            resp.raise_for_status()
            body = resp.json()
            values, changed, version = body["values"], body["changed"], body["version"]
            if not isinstance(values, dict) or not isinstance(changed, list) or type(version) is not int:
                raise ValueError("shape")
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as exc:
            log.warning("runtime_settings_pull_failed", extra={"error": type(exc).__name__})
            return False
        good, bad = parse({k: values[k] for k in changed if isinstance(k, str) and k in values})
        if bad:
            log.warning("runtime_settings_out_of_bounds", extra={"keys": bad})
        merged = {**self.values, **good}
        if merged != self.values or self.version is None:
            try:
                self.apply(dict(merged))
            except Exception as exc:  # a bad applier must not end the loop
                log.warning("runtime_settings_apply_failed", extra={"error": type(exc).__name__})
                return False
            if merged != self.values:
                log.info("runtime_settings_applied", extra={"keys": sorted(good), "version": version})
        self.values, self.version = merged, version
        return True

    async def run(self) -> None:
        while True:
            await self.pull()
            for pull in self.also:
                try:
                    await pull()
                except Exception as exc:  # one failed pull must not stop the others or the loop
                    log.warning("runtime_pull_failed", extra={"error": type(exc).__name__})
            await self.sleep(self.interval_s)
