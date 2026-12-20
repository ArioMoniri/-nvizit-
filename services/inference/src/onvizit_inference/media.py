"""Rendering the voice clip and the video of one catalogue wording (admin panel, ``/internal/media``).

Voice: the wording is normalised to its spoken form, synthesised through a ``TtsAdapter`` (the cloud
provider when its key is connected, or the on-prem endpoint) and stored in the clip store under the hash
of the spoken text, the same key the booth looks a clip up by. Video: the stored clip and the silent
speaking plate of the line's expression go to a ``MascotVideoGenerator``; the result passes the same
checks as the offline build and is recorded in the pod-local video index. A generator never gets text.

Every outcome is ``done`` or ``failed`` with one closed reason. Only signed or approved wording comes
through here, never anything a patient said. No text, key or address is logged or returned.
"""

from __future__ import annotations

import logging
import tempfile
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from onvizit_protocols.expression import EXPRESSIONS

from onvizit_inference.hashing import clip_key, sha256_bytes, sha256_text
from onvizit_inference.mascot import keys, manifest, qc
from onvizit_inference.mascot.generator import MascotJob, MascotVideoGenerator, await_result
from onvizit_inference.mascot.http_generator import GeneratorError
from onvizit_inference.voice.adapters.base import AdapterError, TtsAdapter
from onvizit_inference.voice.storage import ClipStore
from onvizit_inference.voice.tts import ClipService, TtsError

log = logging.getLogger(__name__)

KINDS = ("voice", "video")
PROVIDERS = ("cloud", "on_prem")
#: The reasons a render can fail with. services/api holds the same set (``onvizit_api.media.FAILURES``).
REASONS = frozenset(
    {
        "provider_unavailable",
        "unreachable",
        "timeout",
        "quota",
        "rejected",
        "bad_response",
        "language_unavailable",
        "no_voice_clip",
        "no_plate",
        "qc_failed",
        "internal",
    }
)
_ADAPTER_REASONS = {
    "unreachable": "unreachable",
    "timeout": "timeout",
    "quota": "quota",
    "language_unavailable": "language_unavailable",
    "http_4xx": "rejected",
    "http_5xx": "bad_response",
    "not_audio": "bad_response",
    "bad_response": "bad_response",
}
SPEAKING = "speaking"
RATE = 1.0  # rate is a playback property of the booth; nothing is rendered at another rate
INDEX_NAME = "video_manifest.json"
MP3_BITRATE = 128_000


def offscreen_key(clip_sha256: str) -> str:
    """The store key of Vela's clip of a text: domain-separated from the host's clip key of it."""
    return sha256_text(f"vela:{clip_sha256}")


def failed(reason: str) -> dict[str, Any]:
    return {"status": "failed", "reason": reason if reason in REASONS else "bad_response"}


def mp3_ms(size: int) -> int:
    """Length of a 128 kbit/s MP3 clip from its size; what the plate is matched against."""
    return max(1, round(size * 8 * 1000 / MP3_BITRATE))


def always() -> bool:
    return True


@dataclass
class VoiceProvider:
    adapter: TtsAdapter
    #: The voice name the adapter is asked for (``default``: the adapter's configured voice).
    voice: str = "default"
    #: Whether the provider can be used right now (a key set later connects it with no restart).
    connected: Callable[[], bool] = always


@dataclass
class VideoProvider:
    generator: MascotVideoGenerator
    connected: Callable[[], bool] = always


class MediaService:
    def __init__(
        self,
        clips: ClipService,
        store: ClipStore,
        *,
        voice: Mapping[str, VoiceProvider],
        video: Mapping[str, VideoProvider],
        video_root: str | Path,
        character_rev: str,
        poll_sleep_s: float = 2.0,
        max_polls: int = 240,
    ) -> None:
        self.clips = clips
        self.store = store
        self.voice = dict(voice)
        self.video = dict(video)
        self.video_root = Path(video_root)
        self.character_rev = character_rev
        self.poll_sleep_s = poll_sleep_s
        self.max_polls = max_polls

    def status(self) -> dict[str, dict[str, bool]]:
        """Which providers can be used, by presence only."""
        return {
            "voice": {p: p in self.voice and self.voice[p].connected() for p in PROVIDERS},
            "video": {p: p in self.video and self.video[p].connected() for p in PROVIDERS},
        }

    def _spoken(self, text: str, language: str) -> tuple[str, str] | None:
        try:
            spoken = self.clips.spoken_text(text, language)
        except TtsError:
            return None
        return spoken, clip_key(spoken, language)

    # ------------------------------------------------------------------ voice
    async def render_voice(self, provider: str, text: str, language: str) -> dict[str, Any]:
        chosen = self.voice.get(provider)
        if chosen is None or not chosen.connected():
            return failed("provider_unavailable")
        keyed = self._spoken(text, language)
        if keyed is None:
            return failed("language_unavailable")
        spoken, sha = keyed
        try:
            audio = await chosen.adapter.synthesize(spoken, language=language, voice=chosen.voice, fmt="mp3")
        except AdapterError as exc:
            return failed(_ADAPTER_REASONS[exc.code])
        if audio.mime != "audio/mpeg" or not audio.data:
            return failed("bad_response")  # clips are served as MP3
        await self.store.put(sha, audio.data, audio.fingerprint)
        return {
            "status": "done",
            "clip_sha256": sha,
            "fingerprint": audio.fingerprint,
            "bytes": len(audio.data),
            "duration_ms": mp3_ms(len(audio.data)),
        }

    # ------------------------------------------------------------------ Vela
    async def speak_offscreen(self, text: str, language: str) -> dict[str, Any]:
        """A live line of Vela, the off-screen character (owner decision 103): voiced by the on-prem
        provider only, never the cloud voice in her place, and kept as a visit clip under her own key so
        it never takes the place of the host's clip of the same text."""
        chosen = self.voice.get("on_prem")
        if chosen is None or not chosen.connected():
            return failed("provider_unavailable")
        keyed = self._spoken(text, language)
        if keyed is None:
            return failed("language_unavailable")
        spoken, sha = keyed
        try:
            audio = await chosen.adapter.synthesize(spoken, language=language, voice=chosen.voice, fmt="mp3")
        except AdapterError as exc:
            return failed(_ADAPTER_REASONS[exc.code])
        if audio.mime != "audio/mpeg" or not audio.data:
            return failed("bad_response")
        key = offscreen_key(sha)
        await self.store.put(key, audio.data, audio.fingerprint, session=True)
        return {"status": "done", "clip_sha256": key, "fingerprint": audio.fingerprint}

    # ------------------------------------------------------------------ video
    def _index_path(self) -> Path:
        return self.video_root / INDEX_NAME

    def _plate(self, expression: str) -> Path:
        return self.video_root / keys.plate_object_key(self.character_rev, expression)

    async def render_video(self, provider: str, text: str, language: str, expression: str) -> dict[str, Any]:
        chosen = self.video.get(provider)
        if chosen is None or not chosen.connected():
            return failed("provider_unavailable")
        generator = chosen.generator
        keyed = self._spoken(text, language)
        if keyed is None or expression not in EXPRESSIONS:
            return failed("language_unavailable" if keyed is None else "rejected")
        _, sha = keyed
        audio = await self.store.get(sha)
        fingerprint = await self.store.fingerprint(sha)
        if audio is None or not fingerprint:
            return failed("no_voice_clip")  # the video is made from the approved clip, never from text
        plate = self._plate(expression)
        if not plate.is_file():
            return failed("no_plate")
        with tempfile.TemporaryDirectory() as scratch:
            audio_path = Path(scratch) / "audio.mp3"
            audio_path.write_bytes(audio)
            job = MascotJob(
                video_key=keys.video_key(**self._key_fields(sha, language, fingerprint, expression)),
                expression=expression,
                state=SPEAKING,
                plate_path=plate,
                audio_path=audio_path,
                audio_sha256=sha256_bytes(audio),
                audio_ms=mp3_ms(len(audio)),
            )
            try:
                job_id = await generator.submit(job)
            except GeneratorError as exc:
                return failed(exc.code)
            result = await await_result(
                generator, job_id, max_polls=self.max_polls, sleep_s=self.poll_sleep_s
            )
        if result.status != "done":
            return failed(result.error_code or "bad_response")
        # A file that still carries sound of the generator's own, or has the wrong length, never enters
        # the index: the only sound in the booth is the approved voice line.
        if qc.check(result, job):
            return failed("qc_failed")
        assert result.video is not None and result.duration_ms is not None  # noqa: S101 - qc passed
        key, entry = manifest.make_entry(
            audio_sha256=job.audio_sha256,
            video=result.video,
            duration_ms=result.duration_ms,
            generator_profile=generator.profile,
            **self._key_fields(sha, language, fingerprint, expression),
        )
        target = self.video_root / entry["object_key"]
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(result.video)
        index = manifest.load_index(self._index_path(), self.character_rev)
        index["clips"][key] = entry
        manifest.save_index(self._index_path(), index)
        return {
            "status": "done",
            "clip_sha256": sha,
            "fingerprint": entry["video_sha256"][:16],
            "bytes": len(result.video),
            "duration_ms": result.duration_ms,
        }

    def _key_fields(self, sha: str, language: str, fingerprint: str, expression: str) -> dict[str, Any]:
        return {
            "text_sha256": sha,
            "language": language,
            "voice_fingerprint": fingerprint,
            "rate": RATE,
            "state": SPEAKING,
            "expression": expression,
            "character_rev": self.character_rev,
        }

    # ------------------------------------------------------------------ files for the panel's player
    async def file(self, kind: str, sha: str) -> tuple[bytes, str] | None:
        if kind == "voice":
            # A visit's own clip (text spoken once for one patient) is never handed to the panel.
            if await self.store.is_session(sha):
                return None
            data = await self.store.get(sha)
            return (data, "audio/mpeg") if data else None
        fingerprint = await self.store.fingerprint(sha)
        index = manifest.load_index(self._index_path(), self.character_rev)
        for entry in index.get("clips", {}).values():
            # A video rendered for another voice of the same text is not this text's video any more.
            if entry.get("text_sha256") != sha or entry.get("voice_fingerprint") != fingerprint:
                continue
            path = self.video_root / str(entry.get("object_key", ""))
            if (entry.get("qc") or {}).get("passed") and path.is_file():
                return path.read_bytes(), "video/mp4"
        return None
