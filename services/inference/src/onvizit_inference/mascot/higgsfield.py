"""The cloud video provider of the question catalogue: lip-sync through Higgsfield's public API
(``MascotVideoGenerator``).

What the provider's public documentation states, and this adapter follows:

* base address ``https://api.higgsfield.ai``; every call carries ``Authorization: Key <key id>:<key secret>``
  (the secret ``higgsfield.api_key`` is written in that form in the admin panel);
* a file is uploaded with ``POST /files/generate-upload-url {"content_type"}`` → ``{public_url, upload_url,
  upload_headers}``, then ``PUT upload_url`` with exactly ``upload_headers`` and no credentials; audio is
  taken as ``audio/wav``; the ``public_url`` goes in a model's ``video_url`` / ``audio_url`` input;
* a generation is ``POST /<model path>`` (an ``Idempotency-Key`` makes a retry safe) and answers
  ``{status, request_id, status_url, cancel_url}``; ``GET /requests/{id}/status`` answers ``status`` in
  ``queued``, ``in_progress``, ``completed``, ``failed``, ``nsfw``, ``canceled`` and, when completed,
  ``video.url``.

What it does not state: the REST path of a lip-sync model and its input names. The lip-syncs made so far
used ``sync_so`` ("Sync Lipsync 3", owner decision 112): inputs ``input_video`` and ``input_audio``,
``sync_mode`` one of bounce, loop, cut_off, silence, remap (bounce by default). Every unknown is a live
setting of the admin panel (:data:`CLOUD_DEFAULTS`): the model path ``media.video.cloud_model`` (empty, the
default: the provider is off), the input names ``media.video.cloud_video_input`` / ``cloud_audio_input``
(``video_url`` / ``audio_url``, the names the documentation gives for media inputs) and
``media.video.cloud_sync_mode``. A generator never gets text. "Bağlantıyı dene" (:meth:`health`) spends
nothing: a status read checks the key and, while the path is empty, answers ``model_unknown``.

The upload and the result live on hosts the provider names in its answers (storage and delivery); each one
is admitted to the egress allow-list when the provider names it, over HTTPS only. The video that comes back
carries the clip's sound; it is removed, the last frame held 300 ms (the tail the checks expect) and the
picture scaled to the booth's width (720 px, never up), with ffmpeg, which the pod has for the clip build.
The download itself is handed back untouched as the master (owner decision 110). Errors are closed
codes; no body, key or address is logged or returned.
"""

from __future__ import annotations

import asyncio
import json
import re
import shutil
import tempfile
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any, Protocol
from urllib.parse import urlsplit

import httpx

from onvizit_inference.egress import EgressPolicy
from onvizit_inference.mascot.generator import MascotJob, MascotResult
from onvizit_inference.mascot.http_generator import GeneratorError
from onvizit_inference.provider_keys import KeyRef, key_value

BASE_URL = "https://api.higgsfield.ai"
#: Credits one lip-synced line costs (measured on the approved lines, owner decision 93).
CREDITS_PER_LINE = 18.48
TAIL_S = 0.3
#: The booth plays line videos at this width (the playback copy; the master keeps the provider's size).
PLAYBACK_WIDTH = 720
_ID = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
_MODEL = re.compile(r"^[a-z0-9][a-z0-9._/-]{0,127}$")
_INPUT = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
SYNC_MODES = ("bounce", "loop", "cut_off", "silence", "remap")
#: The admin panel's live settings of this provider and their defaults (owner decision 112).
CLOUD_DEFAULTS = {
    "media.video.cloud_model": "",
    "media.video.cloud_video_input": "video_url",
    "media.video.cloud_audio_input": "audio_url",
    "media.video.cloud_sync_mode": "bounce",
}
_RUNNING = {"queued": "queued", "in_progress": "running"}
_FAILED = {"failed": "generator_failed", "nsfw": "rejected", "canceled": "generator_failed"}


class MediaTool(Protocol):
    async def to_wav(self, mp3: bytes) -> bytes: ...

    async def finish(self, mp4: bytes) -> tuple[bytes, int]:
        """The video without sound and with the last frame held :data:`TAIL_S`, and its length in ms."""
        ...


class Ffmpeg:
    """The two conversions, with the ffmpeg and ffprobe of the pod."""

    @staticmethod
    def available() -> bool:
        return bool(shutil.which("ffmpeg") and shutil.which("ffprobe"))

    @staticmethod
    async def _run(*args: str) -> bytes:
        proc = await asyncio.create_subprocess_exec(
            *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.DEVNULL
        )
        out, _ = await proc.communicate()
        if proc.returncode != 0:
            raise GeneratorError("bad_response")
        return out

    async def to_wav(self, mp3: bytes) -> bytes:
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp) / "in.mp3", Path(tmp) / "out.wav"
            src.write_bytes(mp3)
            await self._run("ffmpeg", "-v", "error", "-y", "-i", str(src), "-ac", "1", str(dst))
            return dst.read_bytes()

    async def finish(self, mp4: bytes) -> tuple[bytes, int]:
        with tempfile.TemporaryDirectory() as tmp:
            src, dst = Path(tmp) / "in.mp4", Path(tmp) / "out.mp4"
            src.write_bytes(mp4)
            await self._run(
                "ffmpeg", "-v", "error", "-y", "-i", str(src), "-an",
                "-vf", f"scale='min({PLAYBACK_WIDTH},iw)':-2,tpad=stop_mode=clone:stop_duration={TAIL_S}",
                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(dst),
            )  # fmt: skip
            probe = await self._run(
                "ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(dst)
            )
            try:
                seconds = float(json.loads(probe)["format"]["duration"])
            except (ValueError, KeyError, TypeError):
                raise GeneratorError("bad_response") from None
            return dst.read_bytes(), max(1, round(seconds * 1000))


def _paired(key: str) -> bool:
    return key.count(":") == 1 and all(key.split(":"))


class HiggsfieldLipSync:
    profile = "cloud"
    spends = True
    needs_inputs = True

    def __init__(
        self,
        client: httpx.AsyncClient,
        policy: EgressPolicy,
        *,
        api_key: KeyRef,
        settings: Mapping[str, Any],
        base_url: str = BASE_URL,
        tool: MediaTool | None = None,
        tool_available: Callable[[], bool] | None = None,
        timeout_s: float = 60.0,
    ) -> None:
        self._client = client
        self._policy = policy
        self._key = api_key
        #: The live settings (:data:`CLOUD_DEFAULTS` keys), changed in the admin panel with no restart.
        self._settings = settings
        self._base = base_url.rstrip("/")
        self._tool = tool or Ffmpeg()
        # Looked up when asked, not bound at import, so the check follows the tool as installed now.
        self._tool_available = tool_available or (lambda: Ffmpeg.available())
        self._timeout_s = timeout_s

    def _setting(self, name: str) -> str:
        value = self._settings.get(name)
        return value if isinstance(value, str) else CLOUD_DEFAULTS[name]

    @property
    def model(self) -> str:
        value = self._setting("media.video.cloud_model")
        return value if _MODEL.match(value) and ".." not in value else ""

    def _inputs(self, video_url: str, audio_url: str) -> dict[str, str]:
        names = []
        for kind in ("video", "audio"):
            name = self._setting(f"media.video.cloud_{kind}_input")
            names.append(name if _INPUT.match(name) else CLOUD_DEFAULTS[f"media.video.cloud_{kind}_input"])
        if names[0] == names[1]:
            raise GeneratorError("unreachable")  # the panel refuses this; never send one input twice
        mode = self._setting("media.video.cloud_sync_mode")
        return {
            names[0]: video_url,
            names[1]: audio_url,
            "sync_mode": mode if mode in SYNC_MODES else "bounce",
        }

    @property
    def has_key(self) -> bool:
        return _paired(key_value(self._key))

    @property
    def ready(self) -> bool:
        """Connected: a key in ``<id>:<secret>`` form, a model path, and the conversion tool."""
        return self.has_key and bool(self.model) and self._tool_available()

    def quote(self, seconds: float) -> float:
        return CREDITS_PER_LINE

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Key {key_value(self._key)}"}

    def _admit(self, url: Any) -> str:
        """An address the provider named (upload or result): HTTPS only, then allowed for egress."""
        if not isinstance(url, str):
            raise GeneratorError("bad_response")
        try:
            parts = urlsplit(url)
        except ValueError:
            raise GeneratorError("bad_response") from None
        if parts.scheme != "https" or not parts.hostname or parts.username or parts.password:
            raise GeneratorError("bad_response")
        self._policy.allow_dynamic(parts.hostname)
        return url

    async def _call(self, method: str, url: str, **kwargs: Any) -> httpx.Response:
        try:
            resp = await self._client.request(method, url, timeout=self._timeout_s, **kwargs)
        except httpx.TimeoutException:
            raise GeneratorError("timeout") from None
        except httpx.HTTPError:
            raise GeneratorError("unreachable") from None
        if resp.status_code in (401, 403):
            raise GeneratorError("rejected")
        if resp.status_code == 429:
            raise GeneratorError("quota")
        if resp.status_code >= 400:
            raise GeneratorError("rejected" if resp.status_code < 500 else "bad_response")
        return resp

    @staticmethod
    def _json(resp: httpx.Response) -> dict[str, Any]:
        try:
            body = resp.json()
        except ValueError:
            body = None
        if not isinstance(body, dict):
            raise GeneratorError("bad_response")
        return body

    async def _upload(self, data: bytes, content_type: str) -> str:
        made = self._json(
            await self._call(
                "POST",
                f"{self._base}/files/generate-upload-url",
                json={"content_type": content_type},
                headers=self._headers(),
            )
        )
        headers = made.get("upload_headers") or {}
        if not isinstance(headers, dict) or not all(isinstance(v, str) for v in headers.values()):
            raise GeneratorError("bad_response")
        public = self._admit(made.get("public_url"))
        await self._call("PUT", self._admit(made.get("upload_url")), content=data, headers=headers)
        return public

    async def submit(self, job: MascotJob) -> str:
        model = self.model
        if not model or not self.has_key:
            raise GeneratorError("unreachable")
        wav = await self._tool.to_wav(job.audio_path.read_bytes())
        video_url = await self._upload(job.plate_path.read_bytes(), "video/mp4")
        audio_url = await self._upload(wav, "audio/wav")
        body = self._json(
            await self._call(
                "POST",
                f"{self._base}/{model}",
                json=self._inputs(video_url, audio_url),
                headers={**self._headers(), "Idempotency-Key": job.video_key[:64]},
            )
        )
        request_id = body.get("request_id")
        if not isinstance(request_id, str) or not _ID.match(request_id):
            raise GeneratorError("bad_response")
        return request_id

    async def poll(self, job_id: str) -> MascotResult:
        if not _ID.match(job_id):
            return MascotResult("failed", error_code="bad_response")
        try:
            body = self._json(
                await self._call("GET", f"{self._base}/requests/{job_id}/status", headers=self._headers())
            )
            status = body.get("status")
            if status in _RUNNING:
                return MascotResult(_RUNNING[status])  # type: ignore[arg-type]
            if status in _FAILED:
                return MascotResult("failed", error_code=_FAILED[status])
            if status != "completed":
                return MascotResult("failed", error_code="bad_response")
            video = body.get("video")
            url = self._admit(video.get("url") if isinstance(video, dict) else None)
            got = await self._call("GET", url)
            if not got.content:
                return MascotResult("failed", error_code="bad_response")
            data, duration_ms = await self._tool.finish(got.content)
        except GeneratorError as exc:
            return MascotResult("failed", error_code=exc.code)
        return MascotResult(
            "done", video=data, duration_ms=duration_ms, audio_track=False, original=got.content
        )

    async def health(self) -> tuple[bool, str | None]:
        """ "Bağlantıyı dene": a status read of a request id that does not exist. Refused key →
        ``unauthorized``; any other answer → reached with an accepted key, then ``model_unknown`` while the
        model path is not set. Nothing is submitted, generated or spent."""
        if not self.has_key:
            return False, "not_configured"
        try:
            resp = await self._client.get(
                f"{self._base}/requests/00000000-0000-0000-0000-000000000000/status",
                headers=self._headers(),
                timeout=10.0,
            )
        except httpx.TimeoutException:
            return False, "timeout"
        except httpx.HTTPError:
            return False, "unreachable"
        if resp.status_code in (401, 403):
            return False, "unauthorized"
        if resp.status_code >= 500:
            return False, "http_5xx"
        if not self.model:
            return False, "model_unknown"
        return True, None
