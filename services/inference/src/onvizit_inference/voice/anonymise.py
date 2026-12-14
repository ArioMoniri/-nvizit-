"""Research voice anonymiser: ElevenLabs Speech-to-Speech (voice changer).

Converts a patient's recording to one fixed synthetic voice, keeping the words and removing speaker
identity. Endpoint: ``POST {base}/v1/voice-changer/{voice_id}?output_format=mp3_44100_128``,
multipart ``audio`` (file), ``model_id``, ``remove_background_noise`` and the ``xi-api-key`` header.
Audio is never logged or stored here; MEDLOG gets byte sizes only.
"""

from __future__ import annotations

from dataclasses import dataclass

import httpx

from onvizit_inference.provider_keys import KeyRef, key_value

# Accepted input media types (codecs parameters allowed) -> upload filename extension.
MEDIA_TYPES = {"audio/webm": "webm", "audio/ogg": "ogg", "audio/mpeg": "mp3"}


def media_type(content_type: str) -> str | None:
    """The accepted base media type of a Content-Type header, else None."""
    base = content_type.split(";", 1)[0].strip().lower()
    return base if base in MEDIA_TYPES else None


class VoiceAnonymiseError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code  # unreachable | timeout | http_<status> | not_audio


@dataclass(frozen=True)
class TargetVoice:
    voice_id: str
    model_id: str
    output_format: str


class ElevenLabsVoiceChanger:
    def __init__(self, client: httpx.AsyncClient, base_url: str, api_key: KeyRef, timeout_s: float) -> None:
        self._client = client
        self._base = base_url.rstrip("/")
        self._key = api_key
        self._timeout = timeout_s

    @property
    def configured(self) -> bool:
        return bool(key_value(self._key))

    async def convert(self, audio: bytes, mtype: str, voice: TargetVoice) -> bytes:
        try:
            resp = await self._client.post(
                f"{self._base}/v1/voice-changer/{voice.voice_id}",
                params={"output_format": voice.output_format},
                files={"audio": (f"audio.{MEDIA_TYPES[mtype]}", audio, mtype)},
                data={"model_id": voice.model_id, "remove_background_noise": "true"},
                headers={"xi-api-key": key_value(self._key), "accept": "audio/mpeg"},
                timeout=self._timeout,
            )
        except httpx.TimeoutException as exc:
            raise VoiceAnonymiseError("timeout") from exc
        except httpx.HTTPError as exc:
            raise VoiceAnonymiseError("unreachable") from exc
        if resp.status_code != 200:
            raise VoiceAnonymiseError(f"http_{resp.status_code}")
        if not resp.headers.get("content-type", "").startswith("audio/") or not resp.content:
            raise VoiceAnonymiseError("not_audio")
        return resp.content
