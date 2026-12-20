"""Master and playback copies of a voice clip (owner decision 110).

Every generated clip keeps a *master*, the highest-quality audio the provider returned, next to the
*playback* copy the booth plays (MP3, 44.1 kHz, 128 kbit/s: ``PLAYBACK_FORMAT``, unchanged). The quality
asked of the provider is a setting (``media.voice.quality`` in the admin panel, ``ONVIZIT_TTS_QUALITY``
for the offline clip build): ``standard``, ``high`` or ``studio``, each mapped to a provider output format
(``ONVIZIT_TTS_QUALITY_FORMATS``; ElevenLabs by default: ``mp3_44100_128``, ``mp3_44100_192`` (Creator
tier and above), ``pcm_44100`` (Pro tier and above)). A format the account does not allow is refused by
the provider without a charge; the request then steps down to the next quality (:func:`ladder`), so the
master is the best output the account allows.

Raw PCM is kept as a WAV file. The playback copy is made from the master (ffmpeg) unless the master is
already in the playback format, in which case both are the same object.

A master is recorded as ``{object_key, sha256, format, sample_rate, bitrate, bytes}`` (``object_key``
relative to the clip store prefix; ``bitrate`` in bit/s, null for PCM). ``object_key`` and ``sha256`` are
the fields the media pack reads. Clips made before masters existed have
``master: null``.
"""

from __future__ import annotations

import re
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from typing import Any

from onvizit_inference.hashing import sha256_bytes
from onvizit_inference.voice.adapters.base import pcm16_wav
from onvizit_inference.voice.adapters.shapes import convert, sniff

QUALITIES = ("standard", "high", "studio")
PLAYBACK_FORMAT = "mp3_44100_128"
DEFAULT_FORMATS = "standard=mp3_44100_128,high=mp3_44100_192,studio=pcm_44100"
_FORMAT = re.compile(r"^(?P<codec>mp3|pcm|wav)_(?P<rate>\d{4,6})(?:_(?P<kbps>\d{2,3}))?$")

ToPlayback = Callable[[bytes], Awaitable[bytes]]


@dataclass(frozen=True)
class Format:
    name: str
    codec: str
    sample_rate: int
    bitrate: int | None  # bit/s; None for PCM

    @property
    def ext(self) -> str:
        return "mp3" if self.codec == "mp3" else "wav"


def describe(name: str) -> Format:
    """A provider output format such as ``mp3_44100_192`` or ``pcm_44100``. ValueError otherwise."""
    m = _FORMAT.match(name or "")
    if m is None or (m["codec"] == "mp3") != bool(m["kbps"]):
        raise ValueError(f"unsupported output format: {name!r}")
    return Format(name, m["codec"], int(m["rate"]), int(m["kbps"]) * 1000 if m["kbps"] else None)


def parse_formats(spec: str) -> dict[str, str]:
    """``standard=…,high=…,studio=…`` as a mapping; every quality must name a supported format."""
    found: dict[str, str] = {}
    for part in (spec or DEFAULT_FORMATS).split(","):
        quality, _, name = part.strip().partition("=")
        if quality in QUALITIES:
            describe(name)
            found[quality] = name
    if set(found) != set(QUALITIES):
        raise ValueError("every quality needs an output format")
    return found


def ladder(quality: str, formats: Mapping[str, str]) -> list[str]:
    """The formats to try for ``quality``, best first, down to ``standard`` (no repeats)."""
    if quality not in QUALITIES:
        raise ValueError(f"unknown quality: {quality!r}")
    names = [formats[q] for q in reversed(QUALITIES[: QUALITIES.index(quality) + 1])]
    return list(dict.fromkeys(names))


def achieved(fmt: Format) -> str:
    """The quality a master in ``fmt`` has (a format the account refused stepped down to a lower one)."""
    if fmt.codec in ("pcm", "wav"):
        return "studio"
    return "high" if (fmt.bitrate or 0) > 128_000 else "standard"


def as_file(data: bytes, fmt: Format) -> bytes:
    """The provider's bytes as a file: raw PCM (16-bit mono) is wrapped in WAV, anything else is kept."""
    if fmt.codec == "pcm" and sniff(data) != "wav":
        return pcm16_wav(data, fmt.sample_rate)
    return data


async def ffmpeg_playback(master: bytes) -> bytes:
    """The booth's copy (MP3 44.1 kHz 128 kbit/s mono) of a master."""
    return await convert(master, "mp3_playback")


@dataclass(frozen=True)
class Master:
    data: bytes
    fmt: Format

    @property
    def sha256(self) -> str:
        return sha256_bytes(self.data)

    @property
    def is_playback(self) -> bool:
        return self.fmt.name == PLAYBACK_FORMAT

    def name(self, clip_sha: str) -> str:
        """The store name of this master: content-addressed, so a new master never overwrites the old one
        before it has verified."""
        return f"masters/{clip_sha}.{self.sha256[:16]}.{self.fmt.ext}"

    def entry(self, key: str) -> dict[str, Any]:
        return {
            "object_key": key,
            "sha256": self.sha256,
            "format": self.fmt.name,
            "sample_rate": self.fmt.sample_rate,
            "bitrate": self.fmt.bitrate,
            "bytes": len(self.data),
        }

    async def playback(self, to_playback: ToPlayback = ffmpeg_playback) -> bytes:
        return self.data if self.is_playback else await to_playback(self.data)


MASTER_KEYS = ("object_key", "sha256", "format", "sample_rate", "bitrate", "bytes")
_SHA = re.compile(r"^[0-9a-f]{64}$")


def master_problems(master: Any) -> list[str]:
    """What is wrong with a manifest ``master`` field (None is fine: made before masters existed)."""
    if master is None:
        return []
    if not isinstance(master, dict) or not set(MASTER_KEYS) <= set(master):
        return ["master: not a master record"]
    out = []
    if not isinstance(master["object_key"], str) or not master["object_key"]:
        out.append("master: bad object_key")
    if not _SHA.match(str(master["sha256"])):
        out.append("master: bad sha256")
    try:
        fmt = describe(str(master["format"]))
    except ValueError:
        return [*out, "master: unknown format"]
    if master["sample_rate"] != fmt.sample_rate or master["bitrate"] != fmt.bitrate:
        out.append("master: sample rate or bitrate does not match its format")
    if not isinstance(master["bytes"], int) or master["bytes"] <= 0:
        out.append("master: bad byte count")
    return out
