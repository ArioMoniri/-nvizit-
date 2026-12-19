"""A video generator reached over a small HTTP interface of our own (``MascotVideoGenerator``).

This is the interface a video endpoint has to speak to be used by the question catalogue, on the pod
(``mascot.generator_url``) or outside it (the cloud video provider):

    POST {base}/v1/lipsync        multipart: ``plate`` (video/mp4, silent speaking plate), ``audio``
                                  (audio/mpeg, the approved voice clip), fields ``width``, ``height``,
                                  ``fps``                                → 200/202 {"job_id": "<id>"}
    GET  {base}/v1/lipsync/{id}   → {"status": "queued" | "running" | "done" | "failed",
                                     "duration_ms"?: int, "audio_track"?: bool, "error_code"?: str}
    GET  {base}/v1/lipsync/{id}/video   → the video bytes (video/mp4) once ``done``

    Authorization: Bearer <key> when a key is configured.

The generator never gets text: only the plate and the clip. NEEDS THE VENDOR'S API DETAILS: no cloud
vendor is known to speak this interface. Until the vendor's real interface is supplied (and either this
adapter is adjusted or a small bridge speaking the interface above is put in front of the vendor), the
cloud video provider has no address configured and stays disabled. Nothing here is a statement about any
vendor's API.

Errors are closed codes; a body is read for a status and never kept, logged or returned.
"""

from __future__ import annotations

import httpx

from onvizit_inference.mascot.generator import MascotJob, MascotResult
from onvizit_inference.provider_keys import KeyRef, key_value

#: What ``error_code`` of a failed job may be; anything else a generator says becomes ``generator_failed``.
ERROR_CODES = frozenset({"unreachable", "timeout", "quota", "rejected", "bad_response", "generator_failed"})
ID_MAX = 128


def _transport_code(exc: httpx.HTTPError) -> str:
    return "timeout" if isinstance(exc, httpx.TimeoutException) else "unreachable"


def _status_code(status: int) -> str:
    if status == 429:
        return "quota"
    return "rejected" if 400 <= status < 500 else "bad_response"


class GeneratorError(Exception):
    """``code`` is one of :data:`ERROR_CODES`."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code if code in ERROR_CODES else "generator_failed"


class HttpVideoGenerator:
    needs_inputs = True

    def __init__(
        self,
        client: httpx.AsyncClient,
        base_url: str,
        *,
        api_key: KeyRef = "",
        profile: str,
        spends: bool,
        timeout_s: float = 30.0,
    ) -> None:
        self._client = client
        self._base = base_url.rstrip("/")
        self._key = api_key
        self.profile = profile
        self.spends = spends
        self._timeout_s = timeout_s

    @property
    def configured(self) -> bool:
        return bool(self._base)

    @property
    def has_key(self) -> bool:
        return bool(key_value(self._key))

    def quote(self, seconds: float) -> float:
        """No price is known for this interface: a regeneration is quoted in items, not credits."""
        return 0

    def _headers(self) -> dict[str, str]:
        key = key_value(self._key)
        return {"Authorization": f"Bearer {key}"} if key else {}

    async def submit(self, job: MascotJob) -> str:
        if not self._base:
            raise GeneratorError("unreachable")
        files = {
            "plate": ("plate.mp4", job.plate_path.read_bytes(), "video/mp4"),
            "audio": ("audio.mp3", job.audio_path.read_bytes(), "audio/mpeg"),
        }
        fields = {"width": str(job.width), "height": str(job.height), "fps": str(job.fps)}
        try:
            resp = await self._client.post(
                f"{self._base}/v1/lipsync",
                files=files,
                data=fields,
                headers=self._headers(),
                timeout=self._timeout_s,
            )
        except httpx.HTTPError as exc:
            raise GeneratorError(_transport_code(exc)) from None
        if resp.status_code not in (200, 202):
            raise GeneratorError(_status_code(resp.status_code))
        try:
            job_id = resp.json().get("job_id")
        except (ValueError, AttributeError):
            job_id = None
        if not isinstance(job_id, str) or not job_id.isascii() or not 0 < len(job_id) <= ID_MAX:
            raise GeneratorError("bad_response")
        if not all(c.isalnum() or c in "-_" for c in job_id):
            raise GeneratorError("bad_response")
        return job_id

    async def poll(self, job_id: str) -> MascotResult:
        try:
            resp = await self._client.get(
                f"{self._base}/v1/lipsync/{job_id}", headers=self._headers(), timeout=self._timeout_s
            )
            if resp.status_code != 200:
                return MascotResult("failed", error_code=_status_code(resp.status_code))
            try:
                body = resp.json()
            except ValueError:
                body = None
            if not isinstance(body, dict) or body.get("status") not in (
                "queued",
                "running",
                "done",
                "failed",
            ):
                return MascotResult("failed", error_code="bad_response")
            if body["status"] == "failed":
                code = body.get("error_code")
                return MascotResult("failed", error_code=code if code in ERROR_CODES else "generator_failed")
            if body["status"] != "done":
                return MascotResult(body["status"])
            duration = body.get("duration_ms")
            video = await self._client.get(
                f"{self._base}/v1/lipsync/{job_id}/video", headers=self._headers(), timeout=self._timeout_s
            )
        except httpx.HTTPError as exc:
            return MascotResult("failed", error_code=_transport_code(exc))
        mime = video.headers.get("content-type", "").split(";")[0].strip().lower()
        if video.status_code != 200 or mime != "video/mp4" or not video.content:
            return MascotResult("failed", error_code="bad_response")
        if type(duration) is not int or duration <= 0:
            return MascotResult("failed", error_code="bad_response")
        return MascotResult(
            "done", video=video.content, duration_ms=duration, audio_track=body.get("audio_track") is True
        )
