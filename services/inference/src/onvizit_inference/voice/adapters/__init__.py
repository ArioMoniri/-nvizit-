"""Speech adapters and the one place that picks them from settings.

``stt.adapter`` / ``tts.adapter``: ``http`` (an endpoint, ``http_stt.py`` / ``http_tts.py``), ``fake`` (in
process, ``fake.py``) or ``elevenlabs`` (the cloud deployment, ``elevenlabs.py``). Wiring a real endpoint
is a settings change and, when its wire shape differs, one adapter file; it must pass
``services/inference/tests/adapters/conformance.py``.
"""

from __future__ import annotations

import httpx

from onvizit_inference.config import Settings
from onvizit_inference.egress import EgressPolicy
from onvizit_inference.provider_keys import KeyRef
from onvizit_inference.voice.adapters.base import SttAdapter, TtsAdapter
from onvizit_inference.voice.adapters.elevenlabs import (
    Connector,
    ElevenLabsStt,
    ElevenLabsTts,
    ElevenLabsTtsAdapter,
    Voice,
    default_connector,
)
from onvizit_inference.voice.adapters.fake import ScriptedStt, SilentTts
from onvizit_inference.voice.adapters.http_stt import HttpStt
from onvizit_inference.voice.adapters.http_tts import HttpTts


def build_stt(
    settings: Settings,
    http: httpx.AsyncClient,
    policy: EgressPolicy,
    elevenlabs_key: KeyRef,
    connector: Connector = default_connector,
    *,
    key: KeyRef | None = None,
) -> SttAdapter:
    if settings.stt_adapter == "http":
        return HttpStt(
            http,
            settings.stt_url,
            timeout_s=settings.stt_timeout_ms / 1000,
            api_key=settings.stt_api_key if key is None else key,
            wire=settings.stt_wire,
            mode=settings.stt_mode,
        )
    if settings.stt_adapter == "fake":
        return ScriptedStt()
    return ElevenLabsStt(
        ws_url=settings.elevenlabs_ws_url,
        api_key=elevenlabs_key,
        model_id=settings.stt_model_id,
        policy=policy,
        connector=connector,
    )


def build_tts(
    settings: Settings, http: httpx.AsyncClient, elevenlabs: ElevenLabsTts, *, key: KeyRef | None = None
) -> TtsAdapter:
    if settings.tts_adapter == "http":
        return HttpTts(
            http,
            settings.tts_url,
            timeout_s=settings.tts_timeout_ms / 1000,
            api_key=settings.tts_api_key if key is None else key,
            wire=settings.tts_wire,
            strict_fields=settings.tts_strict_fields,
            voice=settings.tts_voice,
            fmt=settings.tts_format,
            secondary_url=settings.tts_secondary_url,
        )
    if settings.tts_adapter == "fake":
        return SilentTts()
    return ElevenLabsTtsAdapter(elevenlabs, lambda: Voice.from_settings(settings))
