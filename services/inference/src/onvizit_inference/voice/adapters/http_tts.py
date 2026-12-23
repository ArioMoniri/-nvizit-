"""Text-to-speech over plain HTTP: one POST per line, audio back in whatever form the endpoint gives it.

The request and the reading of the answer follow :class:`TtsShape`, every field a setting of the admin
panel (docs/contracts/onprem-v1.md 7.4); the endpoint address is ``tts.url``, used exactly as configured.
Request bodies (``tts.wire``):

- ``contract`` (default, section 7.1): ``{"text", "language", "voice", "format"}``;
- ``audio_speech``: the ``/v1/audio/speech`` shape. With ``tts.strict_fields`` on (the default) only
  ``{"input", "response_format"}`` and ``model`` when ``tts.model`` is set: such services refuse a field they
  do not know with 400. ``voice`` is sent only when ``tts.voice`` names a voice (not ``default``),
  ``language`` only when ``tts.language`` is set and ``speed`` only when ``tts.speed`` is. With it off, the
  earlier body ``{"input", "language", "voice", "response_format"}`` (the loopback stand-in
  ``onvizit_devtools.tts`` takes either);
- ``template``: ``tts.body_template``, a JSON object whose string values may hold ``{text}``, ``{language}``,
  ``{voice}``, ``{format}`` and ``{model}`` (``{"text": "{text}", "speed": 1.0}``).

Answers (``tts.response``; ``auto`` tries them in this order): audio bytes (an ``audio/*`` or octet-stream
type, or audio magic bytes); JSON with base64 audio (``audio``, ``audio_base64``, ``wav``, ``data``, ``b64``);
JSON with a URL, fetched only from the endpoint's own scheme, host and port; JSON with a file path, read only
under ``tts.file_root``. ``tts.audio_path`` names the JSON field exactly (dotted). Whatever comes back is
returned as ``fmt`` (MP3 or WAV), converted with ffmpeg when it is not already.

``tts.secondary_url`` is a second endpoint, tried when the first fails; it has the same shape except its own
``tts.secondary_body_template`` and ``tts.secondary_audio_path`` when set. No speaking rate is ever sent
unless the administrator sets ``tts.speed`` or writes one into a template;
``tts.model`` and ``tts.language`` are sent only when set. The text is never logged and never part of an
error.
"""

from __future__ import annotations

import asyncio
import dataclasses
import os
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import urljoin, urlsplit

import httpx
from onvizit_obs import verifiers

from onvizit_inference import step_wiring
from onvizit_inference.hashing import sha256_json
from onvizit_inference.provider_keys import KeyRef, key_value
from onvizit_inference.voice.adapters.base import (
    AdapterError,
    AdapterHealth,
    TtsAudio,
    auth_headers,
    status_error,
    transport_code,
)
from onvizit_inference.voice.adapters.shapes import (
    container_of_mime,
    decode_base64,
    duration_ms,
    find_audio,
    keys_of,
    normalise,
    sniff,
    visit_language,
)
from onvizit_inference.voice.vida import parse_voice_list

#: Where a speech service lists its voices (owner decision 202), tried in this order: next to the endpoint,
#: then at its origin.
VOICE_LIST_PATHS = ("voices", "/v1/audio/voices", "/voices")
MAX_LIST_BYTES = 256 * 1024
# Fixed probe line: no patient-like text (contract section 6.3).
PROBE_TEXT = "Merhaba"
RESPONSES = ("auto", "audio", "base64", "url", "file")
#: The voice name that means "the endpoint's own voice" (``tts.voice`` as installed): never sent strictly.
DEFAULT_VOICE = "default"
#: An answer, a fetched URL or a file larger than this is refused.
MAX_AUDIO_BYTES = 50 * 1024 * 1024


@dataclass(frozen=True)
class TtsWire:
    text_field: str
    format_field: str


WIRES = {
    "contract": TtsWire(text_field="text", format_field="format"),
    "audio_speech": TtsWire(text_field="input", format_field="response_format"),
    "template": TtsWire(text_field="", format_field=""),
}


@dataclass(frozen=True)
class TtsShape:
    """How a request is built and its answer read; each field is the ``tts.*`` setting of the same name."""

    wire: str = "contract"
    body_template: Mapping[str, Any] = field(default_factory=lambda: {"text": "{text}"})
    response: str = "auto"
    audio_path: str = ""
    file_root: str = ""
    auth_header: str = "Authorization"
    #: ``contract`` and ``audio_speech``: sent as ``model`` when set and ``speed`` when not 0 (a template says
    #: its own, ``{model}`` included). ``language`` is a regional code for lines in its own language
    #: (``tr-TR``); ``languages`` (``tts.languages``) the code per line language (``{"en": "en-GB"}``);
    #: a line is always sent in its own language (``shapes.visit_language``).
    model: str = ""
    speed: float = 0.0
    language: str = ""
    #: ``audio_speech`` only: send no field that was not set (``tts.strict_fields``).
    strict_fields: bool = True
    languages: Mapping[str, str] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.wire not in WIRES or self.response not in RESPONSES:
            raise ValueError("unknown text-to-speech wire or response kind")
        if not 0.0 <= self.speed <= 4.0:
            raise ValueError("text-to-speech speed out of bounds")

    def facts(self) -> dict[str, Any]:
        """What of the shape changes the sound of a line, beyond wire, voice and format (fingerprint)."""
        found = (
            ("model", self.model),
            ("speed", self.speed),
            ("language", self.language),
            ("languages", dict(sorted(self.languages.items()))),
        )
        facts = {k: v for k, v in found if v}
        if self.strict():  # no voice or language sent: another sound than the earlier body's
            facts["strict"] = True
        return facts

    def strict(self) -> bool:
        return self.wire == "audio_speech" and self.strict_fields

    def wire_extra(self) -> tuple[str, ...]:
        """Fields the wire's contract does not name that these settings add on purpose (the field check)."""
        if self.wire == "template":
            return tuple(self.body_template)
        return tuple(k for k, v in (("model", self.model), ("speed", self.speed)) if v)

    def body(self, text: str, language: str, voice: str, fmt: str) -> dict[str, Any]:
        code = visit_language(language, self.languages, self.language)
        if self.strict():
            out: dict[str, Any] = {"input": text, "response_format": fmt}
            if self.model:
                out["model"] = self.model
            if voice and voice != DEFAULT_VOICE:
                out["voice"] = voice
            if self.language or self.languages:
                # Only a code set in the panel (``tts.language``, ``tts.languages``), never one of another
                # language than the visit's (all languages, #314).
                out["language"] = code
            if self.speed:
                out["speed"] = self.speed
            return out
        language = code
        if self.wire != "template":
            wire = WIRES[self.wire]
            out = {
                wire.text_field: text,
                "language": language,
                "voice": voice,
                wire.format_field: fmt,
            }
            if self.model:
                out["model"] = self.model
            if self.speed:
                out["speed"] = self.speed
            return out
        fill = {
            "{text}": text,
            "{language}": language,
            "{voice}": voice,
            "{format}": fmt,
            "{model}": self.model,
        }

        def one(value: Any) -> Any:
            if not isinstance(value, str):
                return value
            for mark, real in fill.items():
                value = value.replace(mark, real)
            return value

        return {key: one(value) for key, value in self.body_template.items()}


class HttpTts:
    name = "http"

    def __init__(
        self,
        client: httpx.AsyncClient,
        url: str,
        *,
        timeout_s: float = 4.0,
        api_key: KeyRef = "",
        wire: str = "contract",
        language: str = "tr",
        voice: str = "default",
        fmt: str = "mp3",
        shape: TtsShape | None = None,
        secondary_url: str = "",
        strict_fields: bool = True,
    ) -> None:
        self._client = client
        self._url = url
        self._secondary_url = secondary_url
        self._timeout_s = timeout_s
        self._key = api_key
        self.shape = shape or TtsShape(wire=wire, strict_fields=strict_fields)
        #: ``body_template`` / ``audio_path`` of the secondary endpoint where they differ from the primary's.
        self._secondary: dict[str, Any] = {}
        self._probe = (language, voice, fmt)

    @property
    def wire_name(self) -> str:
        return self.shape.wire

    @property
    def timeout_s(self) -> float:
        return self._timeout_s

    def set_timeout(self, timeout_s: float) -> None:
        """Changed from the admin panel (``runtime_settings``); applies to the next request."""
        self._timeout_s = float(timeout_s)

    def set_url(self, url: str) -> None:
        """Changed from the admin panel (``runtime_settings``); applies to the next request."""
        self._url = url

    def set_secondary_url(self, url: str) -> None:
        self._secondary_url = url

    def set_shape(self, **changes: Any) -> None:
        """Fields of :class:`TtsShape` changed in the admin panel; a bad combination raises ``ValueError``."""
        self.shape = dataclasses.replace(self.shape, **changes)

    def set_secondary_shape(self, *, body_template: Mapping[str, Any] | None, audio_path: str | None) -> None:
        """The secondary endpoint's own template (empty: the primary's) and audio path (empty: found)."""
        if body_template is not None:
            self._secondary["body_template"] = dict(body_template)
        if audio_path is not None:
            self._secondary["audio_path"] = audio_path

    @property
    def configured(self) -> bool:
        return bool(self._url)

    def endpoint(self, which: str) -> tuple[str, TtsShape]:
        """(address, shape) of ``primary`` or ``secondary``."""
        if which == "primary":
            return self._url, self.shape
        template = self._secondary.get("body_template") or self.shape.body_template
        wire = "template" if self._secondary.get("body_template") else self.shape.wire
        changes = {
            "body_template": template,
            "wire": wire,
            "audio_path": self._secondary.get("audio_path", ""),
        }
        return self._secondary_url, dataclasses.replace(self.shape, **changes)

    async def synthesize(self, text: str, *, language: str, voice: str, fmt: str = "mp3") -> TtsAudio:
        last = AdapterError("unreachable")
        for which in ("primary", "secondary"):
            url, shape = self.endpoint(which)
            if not url:
                continue
            try:
                data, mime, _ = await self._one(url, shape, text, language, voice, fmt, which)
            except AdapterError as exc:
                last = AdapterError(exc.code)
                continue
            return TtsAudio(data=data, mime=mime, fingerprint=self._fingerprint(which, shape, voice, fmt))
        raise last

    def _fingerprint(self, which: str, shape: TtsShape, voice: str, fmt: str) -> str:
        facts = {"adapter": self.name, "wire": shape.wire, "voice": voice, "fmt": fmt} | shape.facts()
        if which == "secondary":  # another service, another voice: never mistaken for the primary's clip
            facts |= {"endpoint": which, "template": dict(shape.body_template)}
        elif shape.wire == "template":
            facts["template"] = dict(shape.body_template)
        return sha256_json(facts)[:16]

    def fingerprint_for(self, voice: str, fmt: str) -> str:
        """The fingerprint a line rendered now by the first endpoint gets: a kept clip with it is current
        (owner decision 202: Vida's told confirmations play again from the pod's cache)."""
        return self._fingerprint("primary", self.shape, voice, fmt)

    async def _one(
        self, url: str, shape: TtsShape, text: str, language: str, voice: str, fmt: str, which: str
    ) -> tuple[bytes, str, dict[str, Any]]:
        """(audio as ``fmt``, its MIME type, what the answer looked like) from one endpoint."""
        # Telemetry records the call under the endpoint's name: the local services may share one host.
        tag: dict[str, Any] = {"onvizit_endpoint": "tts" if which == "primary" else "tts_secondary"}
        body = shape.body(text, language, voice, fmt)
        tag.update(step_wiring.wire_tag(shape.wire, shape.wire_extra()))  # its fields checked as it leaves
        seen: dict[str, Any] = {"request": {"wire": shape.wire, "fields": sorted(body)}}
        try:
            resp = await self._client.post(
                url,
                json=body,
                headers=auth_headers(key_value(self._key), shape.auth_header),
                timeout=self._timeout_s,
                extensions=tag,
            )
        except httpx.HTTPError as exc:
            raise AdapterError(transport_code(exc)) from None
        mime = resp.headers.get("content-type", "").split(";")[0].strip().lower()
        seen["response"] = {"status": resp.status_code, "content_type": mime}
        if (error := status_error(resp)) is not None:
            raise _Seen(error.code, seen)
        try:
            raw = await self._audio_of(resp, mime, url, shape, seen["response"], tag)
            data, out_mime = await normalise(raw, fmt)
        except AdapterError as exc:
            raise _Seen(exc.code, seen) from None
        seen["audio"] = {"format": sniff(raw), "bytes": len(raw)}
        verifiers.tts_audio(out_mime, len(data))
        return data, out_mime, seen

    async def _audio_of(
        self,
        resp: httpx.Response,
        mime: str,
        url: str,
        shape: TtsShape,
        seen: dict[str, Any],
        tag: dict[str, Any],
    ) -> bytes:
        if len(resp.content) > MAX_AUDIO_BYTES:
            raise AdapterError("not_audio")
        is_audio = (
            mime.startswith("audio/") or mime == "application/octet-stream" or sniff(resp.content) is not None
        )
        if shape.response in ("auto", "audio") and is_audio:
            seen["kind"] = "audio"
            if not resp.content:
                raise AdapterError("not_audio")
            return resp.content
        if shape.response == "audio":
            raise AdapterError("not_audio")
        try:
            body = resp.json()
        except ValueError:
            raise AdapterError("not_audio") from None
        seen["keys"] = keys_of(body)
        kind, path, value = find_audio(
            body, "auto" if shape.response == "auto" else shape.response, shape.audio_path
        )
        if kind == "path":
            kind = "file" if shape.file_root and _under(value, shape.file_root) else "url"
        seen["kind"], seen["audio_path"] = kind, path
        if kind == "base64":
            return decode_base64(value)
        if kind == "url":
            return await self._fetch(url, value, tag)
        return await asyncio.to_thread(_read_under, value, shape.file_root)

    async def _fetch(self, endpoint: str, value: str, tag: dict[str, Any]) -> bytes:
        """``value`` (absolute, or relative to the endpoint) fetched only from the endpoint's own origin."""
        target = urljoin(endpoint, value)
        here, there = urlsplit(endpoint), urlsplit(target)
        if (here.scheme, here.hostname, here.port) != (there.scheme, there.hostname, there.port):
            raise AdapterError("not_audio")
        try:
            resp = await self._client.get(
                target,
                headers=auth_headers(key_value(self._key), self.shape.auth_header),
                timeout=self._timeout_s,
                extensions=tag,
            )
        except httpx.HTTPError as exc:
            raise AdapterError(transport_code(exc)) from None
        if (error := status_error(resp)) is not None:
            raise error
        if not resp.content or len(resp.content) > MAX_AUDIO_BYTES:
            raise AdapterError("not_audio")
        return resp.content

    async def voices(self) -> list[tuple[str, str | None]]:
        """The voices the first endpoint's service lists, ``(name, sex or None)`` (owner decision 202: the
        service's default male voice is Vida's when ``voices.vida.on_prem_voice`` is empty). Asked next to
        the endpoint (``…/voices``), then at ``/v1/audio/voices`` and ``/voices`` of its own origin, with the
        endpoint's key; [] when none of them answers with a list. No text is sent."""
        if not self._url:
            return []
        tag = {"onvizit_endpoint": "tts"}
        for target in dict.fromkeys(urljoin(self._url, p) for p in VOICE_LIST_PATHS):
            try:
                resp = await self._client.get(
                    target,
                    headers=auth_headers(key_value(self._key), self.shape.auth_header),
                    timeout=min(self._timeout_s, 3.0),
                    extensions=tag,
                )
            except httpx.HTTPError:
                continue
            if resp.status_code != 200 or len(resp.content) > MAX_LIST_BYTES:
                continue
            try:
                found = parse_voice_list(resp.json())
            except ValueError:
                continue
            if found:
                return found
        return []

    async def inspect(self, which: str = "primary") -> dict[str, Any]:
        """The admin probe of one endpoint: "Merhaba" with the configured shape. ``{ok, code, latency_ms,
        request, response, audio}``; ``response`` names what was found (``kind``, ``audio_path``) so the panel
        can offer to keep it."""
        language, voice, fmt = self._probe
        url, shape = self.endpoint(which)
        if not url:
            return {"ok": False, "code": "not_configured", "latency_ms": 0}
        started = time.perf_counter()
        code: str | None = None
        seen: dict[str, Any] = {}
        try:
            data, mime, seen = await self._one(url, shape, PROBE_TEXT, language, voice, fmt, which)
        except _Seen as exc:
            code, seen = exc.code, exc.seen
        except AdapterError as exc:
            code = exc.code
        report: dict[str, Any] = {
            "ok": code is None,
            "code": "unauthorized" if seen.get("response", {}).get("status") in (401, 403) else code,
            "latency_ms": int((time.perf_counter() - started) * 1000),
            **seen,
        }
        if code is None:
            report["audio"] |= {
                "duration_ms": await duration_ms(data),
                "output": container_of_mime(mime),
            }
        return report

    async def health(self) -> AdapterHealth:
        report = await self.inspect("primary")
        # Health speaks the adapter's closed codes; the probe's own words map back to them.
        code = {"not_configured": "unreachable", "unauthorized": "http_4xx"}.get(
            report["code"], report["code"]
        )
        return AdapterHealth(ok=report["ok"], latency_ms=report["latency_ms"], code=code)


class _Seen(AdapterError):
    """An :class:`AdapterError` that also carries what the answer looked like (shape only, for the probe)."""

    def __init__(self, code: str, seen: dict[str, Any]) -> None:
        super().__init__(code)
        self.seen = seen


def _under(path: str, root: str) -> bool:
    real, base = os.path.realpath(path), os.path.realpath(root)
    return bool(root) and os.path.commonpath([real, base]) == base


def _read_under(path: str, root: str) -> bytes:
    """The file at ``path`` when it lies under ``root`` (links resolved first); ``not_audio`` otherwise."""
    if not root or not os.path.isabs(path) or not _under(path, root):
        raise AdapterError("not_audio")
    try:
        with open(os.path.realpath(path), "rb") as f:
            data = f.read(MAX_AUDIO_BYTES + 1)
    except OSError:
        raise AdapterError("not_audio") from None
    if not data or len(data) > MAX_AUDIO_BYTES:
        raise AdapterError("not_audio")
    return data
