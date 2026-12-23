"""Request and response shapes of the generic HTTP speech adapters (docs/contracts/onprem-v1.md section 7.4).

A hospital's own speech services each answer in their own shape. The adapters find what they need with the
helpers here, and an administrator can name it exactly from the admin panel:

- a **path** is dotted (``result.text``); ``name[]`` walks a list and joins the strings it finds with a space
  (``segments[].text``); a number picks one item of a list (``outputs.0.audio``);
- :func:`find_text` reads a transcript: the configured path, else the first of :data:`TEXT_PATHS` present;
- :func:`find_audio` reads where synthesised audio is: base64 in the body, a URL to fetch, or a file path,
  under the configured path, else the first of :data:`BASE64_KEYS`, :data:`URL_KEYS`, :data:`FILE_KEYS`
  (also inside ``result``, ``data`` or ``output``);
- :func:`sniff` names an audio container from its first bytes, and :func:`convert` changes it with ffmpeg.

Nothing here logs or keeps text or audio; an error is an :class:`AdapterError` with a closed code.
"""

from __future__ import annotations

import asyncio
import base64
import binascii
import io
import re
import wave
from collections.abc import Mapping
from typing import Any

from onvizit_inference.voice.adapters.base import AdapterError

#: What a dotted path may look like (also the settings' pattern).
PATH_PATTERN = r"^(|[A-Za-z0-9_]+(\[\])?(\.[A-Za-z0-9_]+(\[\])?)*)$"
_PATH = re.compile(PATH_PATTERN)
TEXT_PATHS = (
    "text",
    "transcript",
    "transcription",
    "result.text",
    "result.transcript",
    "data.text",
    "output.text",
    "segments[].text",
    "result.segments[].text",
    "chunks[].text",
)
BASE64_KEYS = ("audio", "audio_base64", "wav", "data", "b64")
URL_KEYS = ("url", "audio_url", "file_url")
FILE_KEYS = ("path", "file", "audio_path", "file_path", "output_path")
_CONTAINERS = ("", "result.", "data.", "output.")
#: Response kinds of a text-to-speech answer (``tts.response``).
AUDIO_KINDS = ("audio", "base64", "url", "file")
MIME = {
    "wav": "audio/wav",
    "mp3": "audio/mpeg",
    "ogg": "audio/ogg",
    "flac": "audio/flac",
}
_MISSING = object()


#: The booth languages a per-language speech setting (``stt.languages``, ``tts.languages``, ``tts.voices``)
#: may name.
BOOTH_LANGUAGES = ("tr", "en", "ar", "ru")


def visit_language(visit: str, by_language: Mapping[str, str], fixed: str = "") -> str:
    """The language code sent for a visit in ``visit``: its own entry of ``by_language`` (``{"en":
    "en-GB"}``), else ``fixed`` (``stt.language`` / ``tts.language``) when that code is of the visit's
    language (``tr-TR`` for a Turkish visit), else the visit's language itself. A code set for one
    language is never sent for a visit in another: an Arabic visit is never transcribed or spoken as
    Turkish."""
    own = by_language.get(visit)
    if isinstance(own, str) and own:
        return own
    if fixed and fixed.split("-", 1)[0].lower() == visit:
        return fixed
    return visit


def valid_path(path: str) -> bool:
    return bool(_PATH.match(path))


def lookup(body: Any, path: str) -> Any:
    """The value at ``path`` in ``body``, or ``None`` when it is not there."""
    found = _lookup(body, path.split(".")) if path else body
    return None if found is _MISSING else found


def _lookup(node: Any, parts: list[str]) -> Any:
    for i, part in enumerate(parts):
        each = part.endswith("[]")
        key = part[:-2] if each else part
        if isinstance(node, dict) and key in node:
            node = node[key]
        elif isinstance(node, list) and key.isdigit() and int(key) < len(node):
            node = node[int(key)]
        else:
            return _MISSING
        if each:
            if not isinstance(node, list):
                return _MISSING
            rest = parts[i + 1 :]
            items = [_lookup(item, rest) if rest else item for item in node]
            return " ".join(s.strip() for s in items if isinstance(s, str) and s.strip())
    return node


def find_text(body: Any, path: str = "") -> tuple[str, str]:
    """(transcript, the path it was read from). ``bad_response`` when there is none."""
    if isinstance(body, str):
        return body, ""
    for candidate in (path,) if path else TEXT_PATHS:
        value = lookup(body, candidate)
        if isinstance(value, str):
            return value, candidate
    raise AdapterError("bad_response")


def keys_of(body: Any) -> list[str]:
    """The top-level keys of an answer and those one level down, dotted (what the probe shows)."""
    if not isinstance(body, dict):
        return []
    out: list[str] = []
    for key, value in list(body.items())[:32]:
        out.append(str(key))
        if isinstance(value, dict):
            out += [f"{key}.{inner}" for inner in list(value)[:16]]
        elif isinstance(value, list) and value and isinstance(value[0], dict):
            out += [f"{key}[].{inner}" for inner in list(value[0])[:16]]
    return out


def kind_of(value: str) -> str:
    """The response kind a string stands for when no kind is configured: ``url`` (absolute), ``path`` (``/…``:
    a file on this machine, or a path on the endpoint's own host; the adapter decides) or ``base64``."""
    if value.startswith(("http://", "https://")):
        return "url"
    if value.startswith("/"):
        return "path"
    return "base64"


def find_audio(body: Any, kind: str = "auto", path: str = "") -> tuple[str, str, str]:
    """(kind, path, value) of the audio an answer points at; kind is ``base64``, ``url``, ``file`` or (auto,
    a ``/…`` string) ``path``. ``not_audio`` when there is none."""
    if path:
        value = lookup(body, path)
        if not isinstance(value, str) or not value:
            raise AdapterError("not_audio")
        return (kind if kind != "auto" else kind_of(value)), path, value
    groups = {"base64": BASE64_KEYS, "url": URL_KEYS, "file": FILE_KEYS}
    for name in [kind] if kind in groups else list(groups):
        for container in _CONTAINERS:
            for key in groups[name]:
                value = lookup(body, container + key)
                if not isinstance(value, str) or not value:
                    continue
                if kind != "auto":
                    return name, container + key, value
                guess = kind_of(value)
                if name == "base64" and guess != "base64":
                    continue  # ``data: "https://…"`` is not base64: a later key names it
                # A ``url`` key is a URL (relative ones on the endpoint's host); a ``path`` key is a file
                # unless it holds an absolute URL.
                return ("url" if name == "file" and guess == "url" else name), container + key, value
    raise AdapterError("not_audio")


def decode_base64(value: str) -> bytes:
    text = value.split(",", 1)[1] if value.startswith("data:") and "," in value else value
    try:
        return base64.b64decode(text.strip(), validate=True)
    except (binascii.Error, ValueError):
        raise AdapterError("not_audio") from None


def sniff(data: bytes) -> str | None:
    """``wav``, ``mp3``, ``ogg`` or ``flac`` from the first bytes; None for anything else."""
    if data[:4] == b"RIFF" and data[8:12] == b"WAVE":
        return "wav"
    if data[:3] == b"ID3" or (len(data) > 1 and data[0] == 0xFF and data[1] & 0xE0 == 0xE0):
        return "mp3"
    if data[:4] == b"OggS":
        return "ogg"
    if data[:4] == b"fLaC":
        return "flac"
    return None


def container_of_mime(mime: str) -> str | None:
    mime = mime.split(";")[0].strip().lower()
    return {
        "audio/wav": "wav",
        "audio/x-wav": "wav",
        "audio/wave": "wav",
        "audio/vnd.wave": "wav",
        "audio/mpeg": "mp3",
        "audio/mp3": "mp3",
        "audio/ogg": "ogg",
        "audio/flac": "flac",
        "audio/x-flac": "flac",
    }.get(mime)


#: ffmpeg output arguments of each target.
_TARGETS = {
    "mp3": ["-f", "mp3", "-codec:a", "libmp3lame", "-b:a", "128k"],
    "wav": ["-f", "wav", "-codec:a", "pcm_s16le"],
    # The booth's playback copy of a master (owner decision 110): MP3 44.1 kHz 128 kbit/s mono.
    "mp3_playback": ["-f", "mp3", "-codec:a", "libmp3lame", "-b:a", "128k", "-ar", "44100", "-ac", "1"],
    "wav16k": ["-f", "wav", "-codec:a", "pcm_s16le", "-ar", "16000", "-ac", "1"],
    "wav44k": ["-f", "wav", "-codec:a", "pcm_s16le", "-ar", "44100", "-ac", "1"],
    "flac": ["-f", "flac", "-ar", "16000", "-ac", "1"],
    "ogg": ["-f", "ogg", "-codec:a", "libopus", "-ar", "16000", "-ac", "1"],
}
CONVERT_TARGETS = tuple(_TARGETS)


async def convert(data: bytes, target: str, *, timeout_s: float = 30.0) -> bytes:
    """``data`` (any container ffmpeg reads) as ``target``. ``not_audio`` when ffmpeg cannot."""
    args = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-i", "pipe:0", *_TARGETS[target], "pipe:1"]
    try:
        proc = await asyncio.create_subprocess_exec(
            *args,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
    except OSError:
        raise AdapterError("not_audio") from None
    try:
        out, _ = await asyncio.wait_for(proc.communicate(data), timeout_s)
    except TimeoutError:
        proc.kill()
        await proc.wait()
        raise AdapterError("timeout") from None
    if proc.returncode != 0 or not out:
        raise AdapterError("not_audio")
    return out


async def normalise(data: bytes, fmt: str) -> tuple[bytes, str]:
    """(audio as ``fmt`` (``mp3`` or ``wav``), its MIME type); converted only when it is not already."""
    found = sniff(data)
    if found is None:
        raise AdapterError("not_audio")
    if found != fmt:
        data = await convert(data, fmt)
    return data, MIME[fmt]


async def duration_ms(data: bytes) -> int | None:
    """Length of ``data`` in ms (WAV read directly, anything else decoded with ffmpeg); None if unreadable."""
    if sniff(data) != "wav":
        try:
            data = await convert(data, "wav16k")
        except AdapterError:
            return None
    try:
        with wave.open(io.BytesIO(data)) as w:
            rate, width = w.getframerate(), w.getsampwidth() * w.getnchannels()
            frames = len(w.readframes(w.getnframes())) // max(1, width)
    except (wave.Error, EOFError):
        return None
    return round(frames * 1000 / rate) if rate else None
