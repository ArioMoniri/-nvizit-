"""Rendering the voice clip and the video of one catalogue wording (admin panel, ``/internal/media``).

Voice: the wording is normalised to its spoken form, synthesised through a ``TtsAdapter`` (the cloud
provider when its key is connected, or the on-prem endpoint) and stored in the clip store under the hash
of the spoken text, the same key the booth looks a clip up by. Video: the stored clip and the silent
speaking plate of the line's expression go to a ``MascotVideoGenerator``; the result passes the same
checks as the offline build and is recorded in the pod-local video index. A generator never gets text.

Quality (owner decision 110): a voice clip keeps its master, the best audio the provider returns for the
chosen quality (``voice/quality.py``), next to the MP3 playback copy the booth plays; a video keeps the
provider's download (or a copy scaled to 1080 px, or none beyond the 720 px playback copy, as chosen) next
to the booth's 720 px copy. A regeneration writes the new master under a new name, verifies both copies,
and only then replaces the playback copy and removes the old master; until then the old pair stays. A
regenerated voice no longer matches a lip-sync video made from the old one: such a video is not handed
out any more (its ``audio_sha256`` differs) and the booth's line index marks it stale, so the booth
shows the listening pose for that line until the video is made again (owner decision 103).

Every outcome is ``done`` or ``failed`` with one closed reason. Only signed or approved wording comes
through here, never anything a patient said. No text, key or address is logged or returned.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import tempfile
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from onvizit_protocols.expression import EXPRESSIONS
from onvizit_protocols.voices import VoiceSexError

from onvizit_inference.hashing import clip_key, sha256_bytes, sha256_text
from onvizit_inference.mascot import keys, manifest, qc
from onvizit_inference.mascot.generator import MascotJob, MascotVideoGenerator, await_result
from onvizit_inference.mascot.http_generator import GeneratorError
from onvizit_inference.voice import quality
from onvizit_inference.voice.adapters.base import AdapterError, TtsAdapter
from onvizit_inference.voice.adapters.shapes import container_of_mime, sniff
from onvizit_inference.voice.storage import ClipStore, object_key
from onvizit_inference.voice.tts import ClipService, TtsError
from onvizit_inference.voice.vida import VidaVoice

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
        "server_error",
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
    # A server error is its own reason: the api's batch runner tries such a line again (api media.py).
    "http_5xx": "server_error",
    "not_audio": "bad_response",
    "bad_response": "bad_response",
}
SPEAKING = "speaking"
RATE = 1.0  # rate is a playback property of the booth; nothing is rendered at another rate
INDEX_NAME = "video_manifest.json"
MP3_BITRATE = 128_000
VIDEO_QUALITIES = ("720", "1080", "original")
#: The booth's line index (scripts/bundle/collect_videos.py) in the folder the gateway serves.
BOOTH_INDEX = "index.json"

ScaleVideo = Callable[[bytes, int], Awaitable[bytes]]


async def ffmpeg_scale(data: bytes, width: int) -> bytes:
    """``data`` scaled to at most ``width`` px wide (never up), sound kept: a 1080 px master."""
    with tempfile.TemporaryDirectory() as tmp:
        src, dst = Path(tmp) / "in.mp4", Path(tmp) / "out.mp4"
        src.write_bytes(data)
        proc = await asyncio.create_subprocess_exec(
            "ffmpeg", "-v", "error", "-y", "-i", str(src), "-vf", f"scale='min({width},iw)':-2",
            "-c:v", "libx264", "-crf", "16", "-pix_fmt", "yuv420p", "-c:a", "copy", str(dst),
            stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
        )  # fmt: skip
        await proc.wait()
        if proc.returncode != 0 or not dst.is_file():
            raise ValueError("scale_failed")
        return dst.read_bytes()


def _write_atomic(path: Path, data: bytes) -> None:
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".media.")
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
    os.replace(tmp, path)


def retire_line_video(lines_dir: Path, clip_sha256: str, audio_sha256: str) -> bool:
    """Move the booth's line video of ``clip_sha256`` to ``stale`` when it was made from other audio than
    ``audio_sha256`` (a regenerated voice). The booth then plays no video for the line and shows the
    listening pose. True when the index changed."""
    path = lines_dir / BOOTH_INDEX
    try:
        body = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    lines = body.get("lines") if isinstance(body, dict) else None
    entry = lines.get(clip_sha256) if isinstance(lines, dict) else None
    if not isinstance(entry, dict) or entry.get("audio_sha256") == audio_sha256:
        return False
    del lines[clip_sha256]
    body.setdefault("stale", {})[clip_sha256] = entry
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(body, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)
    return True


def live_key(speaker: str, clip_sha256: str) -> str:
    """The store key of a character's live clip of a text on the pod: domain-separated from the shipped
    clip key of it (Vela's is :func:`offscreen_key`)."""
    return offscreen_key(clip_sha256) if speaker == "vela" else sha256_text(f"{speaker}-live:{clip_sha256}")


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
    #: The voice of the character whose lines this provider renders, by the character's sex (owner decision
    #: 164, voice/characters.py): asked at each render, in place of ``voice``; raises ``VoiceSexError`` for a
    #: voice of the other sex, and nothing is rendered.
    choose: Callable[[], str] | None = None

    def voice_now(self) -> str:
        return self.choose() if self.choose is not None else self.voice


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
        voice_quality: str = "studio",
        video_quality: str = "original",
        to_playback: quality.ToPlayback = quality.ffmpeg_playback,
        scale_video: ScaleVideo = ffmpeg_scale,
        booth_lines: str | Path = "",
    ) -> None:
        self.clips = clips
        self.store = store
        self.voice = dict(voice)
        self.video = dict(video)
        self.video_root = Path(video_root)
        self.character_rev = character_rev
        self.poll_sleep_s = poll_sleep_s
        self.max_polls = max_polls
        #: The quality asked for when a render names none (the admin panel's setting is sent with each).
        self.voice_quality = voice_quality
        self.video_quality = video_quality
        self.to_playback = to_playback
        self.scale_video = scale_video
        #: The booth's line-video folder (``<media>/mascot/lines``); empty: not on this machine.
        self.booth_lines = Path(booth_lines) if booth_lines else None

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
    async def render_voice(
        self, provider: str, text: str, language: str, quality_name: str | None = None
    ) -> dict[str, Any]:
        chosen = self.voice.get(provider)
        if chosen is None or not chosen.connected():
            return failed("provider_unavailable")
        keyed = self._spoken(text, language)
        if keyed is None:
            return failed("language_unavailable")
        spoken, sha = keyed
        wanted = quality_name or self.voice_quality
        try:
            voice = chosen.voice_now()
        except VoiceSexError as exc:
            log.warning("voice render refused: %s", exc.check.message)
            return failed("provider_unavailable")
        try:
            master, fingerprint = await self._master(chosen, voice, spoken, language, wanted)
            playback = await master.playback(self.to_playback)
        except AdapterError as exc:
            return failed(_ADAPTER_REASONS.get(exc.code, "bad_response"))
        # Verified before anything is replaced: the booth's copy is an MP3.
        if sniff(playback) != "mp3":
            return failed("bad_response")
        entry = await self._replace_clip(sha, master, playback, fingerprint)
        if entry is None:
            return failed("qc_failed")
        audio_sha = sha256_bytes(playback)
        if self.booth_lines is not None:
            retire_line_video(self.booth_lines, sha, audio_sha)
        return {
            "status": "done",
            "clip_sha256": sha,
            "fingerprint": fingerprint,
            "bytes": len(playback),
            "duration_ms": mp3_ms(len(playback)),
            "audio_sha256": audio_sha,
            "quality": quality.achieved(master.fmt),
            "master": entry,
        }

    async def _master(
        self, chosen: VoiceProvider, voice: str, spoken: str, language: str, wanted: str
    ) -> tuple[quality.Master, str]:
        """The cloud provider is asked for ``wanted`` (stepping down to what the account allows); an
        on-prem endpoint is asked for WAV, its lossless output (MP3 for ``standard``)."""
        best = getattr(chosen.adapter, "master", None)
        if best is not None:
            return await best(spoken, language=language, voice=voice, quality_name=wanted)
        fmt = "mp3" if wanted == "standard" else "wav"
        audio = await chosen.adapter.synthesize(spoken, language=language, voice=voice, fmt=fmt)
        found = sniff(audio.data)
        if not audio.data or found is None or container_of_mime(audio.mime) != found:
            raise AdapterError("not_audio")  # audio under a wrong type is never stored
        if found == "mp3":
            return quality.Master(audio.data, quality.describe(quality.PLAYBACK_FORMAT)), audio.fingerprint
        if found != "wav":
            raise AdapterError("not_audio")
        rate = int.from_bytes(audio.data[24:28], "little") or 44100
        return quality.Master(audio.data, quality.describe(f"wav_{rate}")), audio.fingerprint

    async def _replace_clip(
        self, sha: str, master: quality.Master, playback: bytes, fingerprint: str
    ) -> dict[str, Any] | None:
        """Both copies of a clip, replaced only once the new ones verify; the old ones stay until then.
        The master's record, or None when a copy did not read back as written (nothing changed)."""
        if master.is_playback:
            path = object_key("", sha)
            master_name = None
        else:
            master_name = master.name(sha)
            path = await self.store.put_master(master_name, master.data)
            path = path[len(self.store.prefix) :]
            back = await self.store.get_master(master_name)
            if back is None or sha256_bytes(back) != master.sha256:
                await self.store.delete_master(master_name)
                return None
        before, before_fp = await self.store.get(sha), await self.store.fingerprint(sha)
        await self.store.put(sha, playback, fingerprint)
        if sha256_bytes(await self.store.get(sha) or b"") != sha256_bytes(playback):
            if before is not None:
                await self.store.put(sha, before, before_fp)
            if master_name is not None:
                await self.store.delete_master(master_name)
            return None
        for old in await self.store.list_masters(sha):
            if old != master_name:
                await self.store.delete_master(old)
        return master.entry(path)

    # ------------------------------------------------------------------ Vela
    async def speak_vida(self, text: str, language: str, vida: VidaVoice) -> dict[str, Any]:
        """A told confirmation said live by Vida (owner decision 202): the on-prem provider, in his own male
        voice (``vida``: ``voices.vida.on_prem_voice``, else the service's default male voice; none known:
        ``provider_unavailable``, and the line stays Vela's), never Vela's voice or the cloud voice in his
        place. Kept on the pod as a visit clip under his own key (``clip_key(…, "vida")``, the protocols'
        ``speaker_clip_sha256``) with the voice's fingerprint, so the same text in the same language and
        voice plays again at once (``cached``); another voice renders it anew."""
        chosen = self.voice.get("on_prem")
        if chosen is None or not chosen.connected():
            return failed("provider_unavailable")
        try:
            spoken = self.clips.spoken_text(text, language)
        except TtsError:
            return failed("language_unavailable")
        key = clip_key(spoken, language, "vida")
        choice = await vida.choose(chosen.adapter)
        if choice.voice is None:
            return failed("provider_unavailable")  # no male voice known: he has no on-prem voice
        expected = getattr(chosen.adapter, "fingerprint_for", None)
        last = "bad_response"
        for voice in dict.fromkeys(v for v in (choice.voice, choice.fallback) if v):
            current = expected(voice, "mp3") if expected is not None else None
            if current is not None and await self.store.fingerprint(key) == current:
                return {"status": "done", "clip_sha256": key, "fingerprint": current, "cached": True}
            try:
                audio = await chosen.adapter.synthesize(spoken, language=language, voice=voice, fmt="mp3")
            except AdapterError as exc:
                last = _ADAPTER_REASONS.get(exc.code, "bad_response")
                continue  # the set voice failed: his default male voice, when there is another
            if audio.mime != "audio/mpeg" or not audio.data:
                continue
            await self.store.put(key, audio.data, audio.fingerprint, session=True)
            return {"status": "done", "clip_sha256": key, "fingerprint": audio.fingerprint, "cached": False}
        return failed(last)

    async def speak_offscreen(self, text: str, language: str) -> dict[str, Any]:
        """A live line of Vela, the off-screen character (owner decision 103): voiced by the on-prem
        provider only, never the cloud voice in her place, and kept as a visit clip under her own key so
        it never takes the place of the host's clip of the same text."""
        return await self.speak_on_prem(text, language, "vela")

    async def speak_on_prem(
        self, text: str, language: str, speaker: str, voice: str | None = None
    ) -> dict[str, Any]:
        """A live line of a character by the on-prem provider, with that character's own voice (``voice``;
        Vela: the provider's voice, ``tts.voice``), kept as a visit clip under the character's own key
        (:func:`live_key`). Owner decision 183: Viva's live lines on the pod in her female on-prem voice."""
        chosen = self.voice.get("on_prem")
        if chosen is None or not chosen.connected():
            return failed("provider_unavailable")
        keyed = self._spoken(text, language)
        if keyed is None:
            return failed("language_unavailable")
        spoken, sha = keyed
        try:
            # Vela: her voice as the pod's settings choose it (decision 164); another character's own voice is
            # passed in, already chosen by its sex (decision 183).
            voice = chosen.voice_now() if voice is None else voice
        except VoiceSexError as exc:
            log.warning("voice render refused: %s", exc.check.message)
            return failed("provider_unavailable")
        said_in = voice or chosen.voice
        key = live_key(speaker, sha)
        # Kept from an earlier visit with the endpoint's settings as they are now: played again, not
        # rendered again (a busy local speech server is asked once per line, not once per visit).
        expected = getattr(chosen.adapter, "fingerprint_for", None)
        current = expected(said_in, "mp3") if expected is not None else None
        if current is not None and await self.store.fingerprint(key) == current:
            return {"status": "done", "clip_sha256": key, "fingerprint": current}
        try:
            audio = await chosen.adapter.synthesize(spoken, language=language, voice=said_in, fmt="mp3")
        except AdapterError as exc:
            return failed(_ADAPTER_REASONS[exc.code])
        if audio.mime != "audio/mpeg" or not audio.data:
            return failed("bad_response")
        await self.store.put(key, audio.data, audio.fingerprint, session=True)
        return {"status": "done", "clip_sha256": key, "fingerprint": audio.fingerprint}

    # ------------------------------------------------------------------ video
    def _index_path(self) -> Path:
        return self.video_root / INDEX_NAME

    def _plate(self, expression: str) -> Path:
        return self.video_root / keys.plate_object_key(self.character_rev, expression)

    async def render_video(
        self, provider: str, text: str, language: str, expression: str, quality_name: str | None = None
    ) -> dict[str, Any]:
        wanted = quality_name or self.video_quality
        if wanted not in VIDEO_QUALITIES:
            return failed("rejected")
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
        try:
            master = await self._video_master(result, wanted)
        except ValueError:
            return failed("qc_failed")
        key, entry = manifest.make_entry(
            audio_sha256=job.audio_sha256,
            video=result.video,
            duration_ms=result.duration_ms,
            generator_profile=generator.profile,
            **self._key_fields(sha, language, fingerprint, expression),
        )
        index = manifest.load_index(self._index_path(), self.character_rev)
        old = (index["clips"].get(key) or {}).get("master")
        entry["master"] = self._write_master(key, master, entry)
        if entry["master"] is None:
            return failed("qc_failed")
        target = self.video_root / entry["object_key"]
        target.parent.mkdir(parents=True, exist_ok=True)
        _write_atomic(target, result.video)
        index["clips"][key] = entry
        manifest.save_index(self._index_path(), index)
        keep = (entry["master"]["object_key"], entry["object_key"])
        if isinstance(old, dict) and old.get("object_key") not in keep:
            (self.video_root / str(old.get("object_key"))).unlink(missing_ok=True)
        return {
            "status": "done",
            "clip_sha256": sha,
            "fingerprint": entry["video_sha256"][:16],
            "bytes": len(result.video),
            "duration_ms": result.duration_ms,
            "audio_sha256": job.audio_sha256,
            "quality": master[1],
            "master": entry["master"],
        }

    async def _video_master(self, result: Any, wanted: str) -> tuple[bytes | None, str]:
        """(master bytes, quality): the provider's download, a 1080 px copy of it, or None (the 720 px
        playback copy is the master) when 720 is chosen or the generator gives only its finished file."""
        if wanted == "720" or not result.original:
            return None, "720"
        if wanted == "1080":
            return await self.scale_video(result.original, 1080), "1080"
        return result.original, "original"

    def _write_master(
        self, key: str, master: tuple[bytes | None, str], entry: Mapping[str, Any]
    ) -> dict[str, Any] | None:
        """The master written and read back (a new name: the old one stays until the index points at the
        new); None when it does not read back as written."""
        data, chosen = master
        if data is None:
            return {
                "object_key": entry["object_key"],
                "sha256": entry["video_sha256"],
                "format": chosen,
                "bytes": entry["bytes"],
            }
        digest = sha256_bytes(data)
        path = keys.master_object_key(self.character_rev, key, digest)
        target = self.video_root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        _write_atomic(target, data)
        if sha256_bytes(target.read_bytes()) != digest:
            target.unlink(missing_ok=True)
            return None
        return {"object_key": path, "sha256": digest, "format": chosen, "bytes": len(data)}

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

    # ------------------------------------------------------------------ offline clip kits (import)
    async def import_voice(self, sha: str, data: bytes, fingerprint: str) -> dict[str, Any]:
        """A clip rendered on a connected machine from a clip request of the admin panel (owner: no internet
        on the pod). The API has checked the request, the line and the hash; here the bytes must be an MP3
        and read back as written. Stored under the clip key exactly as a render here would be."""
        if sniff(data) != "mp3" or not fingerprint:
            return failed("bad_response")
        entry = await self._replace_clip(
            sha, quality.Master(data, quality.describe(quality.PLAYBACK_FORMAT)), data, fingerprint
        )
        if entry is None:
            return failed("qc_failed")
        audio_sha = sha256_bytes(data)
        if self.booth_lines is not None:
            retire_line_video(self.booth_lines, sha, audio_sha)
        return {
            "status": "done",
            "clip_sha256": sha,
            "fingerprint": fingerprint,
            "bytes": len(data),
            "duration_ms": mp3_ms(len(data)),
            "audio_sha256": audio_sha,
            "quality": quality.achieved(quality.describe(quality.PLAYBACK_FORMAT)),
            "master": entry,
        }

    async def import_video(
        self, sha: str, language: str, data: bytes, duration_ms: int, expression: str
    ) -> dict[str, Any]:
        """A lip-synced video rendered offline for the clip of ``sha``. It must be an MP4 made for the clip
        stored here now (its voice fingerprint), and it is checked for length like a render here."""
        audio = await self.store.get(sha)
        fingerprint = await self.store.fingerprint(sha)
        if audio is None or not fingerprint:
            return failed("no_voice_clip")
        if data[4:8] != b"ftyp" or expression not in EXPRESSIONS or duration_ms <= 0:
            return failed("bad_response")
        limits = qc.Thresholds()
        expected = mp3_ms(len(audio)) + limits.tail_ms
        if abs(duration_ms - expected) > limits.duration_tolerance_ms or len(data) > limits.max_bytes:
            return failed("qc_failed")
        audio_sha = sha256_bytes(audio)
        key, entry = manifest.make_entry(
            audio_sha256=audio_sha,
            video=data,
            duration_ms=duration_ms,
            generator_profile="offline-kit",
            **self._key_fields(sha, language, fingerprint, expression),
        )
        entry["master"] = {
            "object_key": entry["object_key"],
            "sha256": entry["video_sha256"],
            "format": "720",
            "bytes": len(data),
        }
        target = self.video_root / entry["object_key"]
        target.parent.mkdir(parents=True, exist_ok=True)
        _write_atomic(target, data)
        if sha256_bytes(target.read_bytes()) != entry["video_sha256"]:
            target.unlink(missing_ok=True)
            return failed("qc_failed")
        index = manifest.load_index(self._index_path(), self.character_rev)
        index["clips"][key] = entry
        manifest.save_index(self._index_path(), index)
        return {
            "status": "done",
            "clip_sha256": sha,
            "fingerprint": entry["video_sha256"][:16],
            "bytes": len(data),
            "duration_ms": duration_ms,
            "audio_sha256": audio_sha,
            "quality": "720",
            "master": entry["master"],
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
        audio = await self.store.get(sha)
        audio_sha = sha256_bytes(audio) if audio else None
        index = manifest.load_index(self._index_path(), self.character_rev)
        for entry in index.get("clips", {}).values():
            # A video rendered for another voice of the same text, or from audio since regenerated (a
            # higher quality, owner decision 110), is not this text's video any more.
            if entry.get("text_sha256") != sha or entry.get("voice_fingerprint") != fingerprint:
                continue
            if entry.get("audio_sha256") != audio_sha:
                continue
            path = self.video_root / str(entry.get("object_key", ""))
            if (entry.get("qc") or {}).get("passed") and path.is_file():
                return path.read_bytes(), "video/mp4"
        return None
