"""FastAPI application for onvizit_inference."""

from __future__ import annotations

import asyncio
import base64
import contextlib
import hmac
import json
import logging
import time
import traceback
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import asdict, dataclass, replace
from pathlib import Path
from typing import Any, Literal

import boto3
import httpx
from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Request, WebSocket
from fastapi.responses import JSONResponse, Response
from onvizit_obs import onnet, verifiers
from onvizit_obs.endpoints import DELIBERATE_HEADER, EndpointTelemetry, untracked
from onvizit_obs.jobruns import JobRuns
from onvizit_protocols.voices import VoiceSexError
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel, ConfigDict, Field

from onvizit_inference import __version__, connections, step_wiring
from onvizit_inference.ahead import AheadMiddleware
from onvizit_inference.config import Settings, load_settings
from onvizit_inference.connections import Endpoints, PromptSync, endpoint_names
from onvizit_inference.egress import EgressPolicy, guarded_client
from onvizit_inference.gpu.controller import GpuController, GpuUnavailableError
from onvizit_inference.gpu.lambda_api import LambdaCloud
from onvizit_inference.gpu.state import StateStore
from onvizit_inference.hashing import clip_key
from onvizit_inference.icd_sync import IcdSync
from onvizit_inference.ids import uuid7
from onvizit_inference.lanes.common import LaneDeps, LaneOutcome
from onvizit_inference.lanes.context_flags import JOB as CONTEXT_FLAGS_PROMPT
from onvizit_inference.lanes.context_flags import ContextFlagsRequest, context_flags
from onvizit_inference.lanes.context_questions import JOB as CONTEXT_QUESTIONS_PROMPT
from onvizit_inference.lanes.context_questions import ContextQuestionsRequest, context_questions
from onvizit_inference.lanes.extract import ExtractRequest, extract
from onvizit_inference.lanes.followup import JOB as FOLLOWUP_PROMPT
from onvizit_inference.lanes.followup import FollowupRequest, followup
from onvizit_inference.lanes.icd import IcdRequest, IcdRuntime, icd, self_check
from onvizit_inference.lanes.interpret import InterpretRequest, interpret
from onvizit_inference.lanes.list_name import ListNameRequest, list_name
from onvizit_inference.lanes.note import NoteRequest, note
from onvizit_inference.lanes.plan import PlanRequest, plan
from onvizit_inference.lanes.rank import RankRequest, rank
from onvizit_inference.lanes.rank_plan import PROMPT_LANE as RANK_PLAN_PROMPT
from onvizit_inference.lanes.rank_plan import RankPlanRequest, rank_plan
from onvizit_inference.lanes.red_check import JOB as RED_CHECK_PROMPT
from onvizit_inference.lanes.red_check import RedCheckRequest, red_check
from onvizit_inference.lanes.side_reply import JOB as SIDE_REPLY_PROMPT
from onvizit_inference.lanes.side_reply import SideReplyRequest, side_reply
from onvizit_inference.lanes.story_text import StoryRequest, patient_story
from onvizit_inference.lanes.summarise import SummariseRequest, summarise
from onvizit_inference.lanes.translate import JOB as TRANSLATE_PROMPT
from onvizit_inference.lanes.translate import TranslateRequest, translate
from onvizit_inference.logsafe import configure_app_logging, filter_server_logs
from onvizit_inference.mascot.higgsfield import CLOUD_DEFAULTS, HiggsfieldLipSync
from onvizit_inference.mascot.http_generator import HttpVideoGenerator
from onvizit_inference.media import KINDS as MEDIA_KINDS
from onvizit_inference.media import MediaService, VideoProvider, VoiceProvider
from onvizit_inference.media import failed as media_failed
from onvizit_inference.medlog import MedlogRecord, MedlogWriter
from onvizit_inference.metrics import Metrics
from onvizit_inference.model import ModelGateway
from onvizit_inference.model.probe import probe_lane
from onvizit_inference.ops_sync import OpsSync
from onvizit_inference.prompts import baselines as prompt_files
from onvizit_inference.prompts import load_prompt
from onvizit_inference.provider_keys import SecretSource
from onvizit_inference.registry import LLM_LANES, LLM_PROVIDERS, MANAGED, ModelRegistry
from onvizit_inference.runtime_settings import RuntimeSettings, apply_settings
from onvizit_inference.voice import quality
from onvizit_inference.voice.account import AccountError, ElevenLabsAccount
from onvizit_inference.voice.adapters import ElevenLabsTtsAdapter, HttpTts, build_stt, build_tts
from onvizit_inference.voice.anonymise import (
    ElevenLabsVoiceChanger,
    TargetVoice,
    VoiceAnonymiseError,
    media_type,
)
from onvizit_inference.voice.characters import CharacterVoices
from onvizit_inference.voice.live import LiveSpeech, LiveSpeechError
from onvizit_inference.voice.spoken import SpokenFn, resolve_spoken
from onvizit_inference.voice.storage import (
    ALIGN_SUFFIX,
    SESSION_CACHE,
    SHA_RE,
    STATIC_CACHE,
    ClipStore,
    FsClipStore,
    S3ClipStore,
    purge_session_clips,
)
from onvizit_inference.voice.stt import Connector, SttRelay, default_connector
from onvizit_inference.voice.tts import ClipService, ElevenLabsTts, TtsError, Voice

# Internal callers. Each holds its own token (ONVIZIT_INTERNAL_TOKENS); the caller is the role.
# `metrics` acts for the ops console, which checks the operator role and audits before calling.
log = logging.getLogger("onvizit.inference")
#: The session-clip purge in the job records (``onvizit_obs.jobruns``, ``retention.session_clips``).
CLIP_RETENTION_JOB = "session_clips"

# Prompt families that must load for the service to be ready (and are listed by /version).
PROMPT_LANES = (
    *LLM_LANES,
    RANK_PLAN_PROMPT,
    RED_CHECK_PROMPT,
    CONTEXT_FLAGS_PROMPT,
    CONTEXT_QUESTIONS_PROMPT,
    FOLLOWUP_PROMPT,
    SIDE_REPLY_PROMPT,
    TRANSLATE_PROMPT,
)
LANE_CALLERS = frozenset({"api"})
STATUS_CALLERS = frozenset({"api", "metrics"})
#: The endpoints the admin panel lists for this service, called or not.
TELEMETRY_ENDPOINTS = (
    "model",
    "stt",
    "tts",
    "tts_secondary",
    "elevenlabs",
    "higgsfield",
    "mascot_generator",
    "object_store",
    "lambda",
    "openbao",
)
GPU_WARM_CALLERS = frozenset({"api", "booth_bff", "metrics"})
GPU_TERMINATE_CALLERS = frozenset({"metrics"})
TTS_CALLERS = frozenset({"api", "booth_bff"})
VOICE_ANONYMISE_CALLERS = frozenset({"api"})
MEDIA_CALLERS = frozenset({"api"})
ACTOR_ROLE_HEADER = "x-onvizit-actor-role"


def internal_caller(tokens: dict[str, str], authorization: str) -> str | None:
    """The caller whose token is presented as ``Authorization: Bearer <token>``, else None."""
    scheme, _, presented = authorization.partition(" ")
    presented = presented.strip()
    if scheme.lower() != "bearer" or not presented:
        return None
    found = None
    for caller, token in tokens.items():
        # Compare against every configured token so timing does not reveal which caller matched.
        if token and hmac.compare_digest(presented.encode(), token.encode()):
            found = caller
    return found


def caller_allowed(caller: str, allowed: frozenset[str], asserted_role: str) -> bool:
    """The token's caller must be allowed; a role header, if sent, must name that same caller."""
    return caller in allowed and (not asserted_role or asserted_role == caller)


class TtsRequest(BaseModel):
    # The text in ``language`` (the field name predates other languages).
    text_tr: str = Field(min_length=1, max_length=2000)
    language: Literal["tr", "en", "ar", "ru"] = "tr"
    # Owner decision 103: ``vela`` (the off-screen character) is voiced by the on-prem provider only;
    # ``viva`` is the host's cloud voice, as before. Not named (the booth's own fixed texts, sent by its
    # BFF): on the pod with an on-prem voice a line with no pre-rendered clip is Vela's (owner addendum
    # 2026-12-22, item 7), elsewhere the host's. Owner decision 202: ``vida`` says the told confirmations
    # live, in his own male voice of the on-prem provider (voice/vida.py).
    speaker: Literal["viva", "vida", "vela"] | None = None


class MediaImportRequest(BaseModel):
    """A clip or video rendered offline from a clip request of the admin panel (the pod has no internet)."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["voice", "video"]
    clip_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    language: Literal["tr", "en", "ar", "ru"] = "tr"
    data_b64: str = Field(min_length=4, max_length=4_000_000)
    fingerprint: str = Field(default="", max_length=64)
    duration_ms: int = Field(default=0, ge=0, le=600_000)
    expression: Literal["neutral", "warm", "concerned", "encouraging", "celebrating"] = "neutral"


class MediaRenderRequest(BaseModel):
    """One signed or approved wording of the question catalogue to render as a clip or a video."""

    model_config = ConfigDict(extra="forbid")

    kind: Literal["voice", "video"]
    provider: Literal["cloud", "on_prem"]
    text: str = Field(min_length=1, max_length=600)
    language: Literal["tr", "en", "ar", "ru"] = "tr"
    # Picks the silent plate a video is made from; a clip does not use it.
    expression: Literal["neutral", "warm", "concerned", "encouraging", "celebrating"] = "neutral"
    # Owner decision 110: the master's quality (voice: standard, high, studio; video: 720, 1080,
    # original); none: this service's start value.
    quality: Literal["standard", "high", "studio", "720", "1080", "original"] | None = None


class LiveSpeechRequest(BaseModel):
    """One line with no pre-rendered clip. No speaking rate: rate is a playback property."""

    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(min_length=1, max_length=64)
    line_id: str = Field(min_length=1, max_length=64)
    text: str = Field(min_length=1, max_length=2000)
    language: Literal["tr", "en", "ar", "ru"] = "tr"


# Status of a live-speech refusal; every other closed code is an endpoint failure (502).
LIVE_SPEECH_STATUS = {
    "not_configured": 503,
    "deadline": 504,
    "timeout": 504,
    "cancelled": 409,
    "numeral_after_normalisation": 422,
    "language_unavailable": 422,
    "invalid_line": 422,
    "too_many_lines": 429,
}


class ActivityRequest(BaseModel):
    active_sessions: int = Field(ge=0, le=10000)


@dataclass
class Services:
    metrics: Metrics
    deps: LaneDeps
    registry: ModelRegistry
    medlog: MedlogWriter
    gpu: GpuController
    clips: ClipService
    store: ClipStore
    relay: SttRelay
    voice_changer: ElevenLabsVoiceChanger
    live: LiveSpeech
    closers: list[Callable[[], Any]]
    icd: IcdRuntime
    ops: OpsSync | None = None
    account: ElevenLabsAccount | None = None
    # The admin panel's settings, pulled and applied with no restart (on-prem profile only).
    runtime: RuntimeSettings | None = None
    #: Fetches the tables activated in the admin panel; None where a table directory is configured.
    icd_sync: IcdSync | None = None
    # Clip and video rendering for the admin panel's question catalogue.
    media: MediaService | None = None
    # Outbound calls (admin panel, "Bağlantılar") and the provider keys.
    telemetry: EndpointTelemetry | None = None
    secrets: SecretSource | None = None
    #: The addresses set in the admin panel (what "Bağlantılar" says of an endpoint that is not called).
    endpoints: Endpoints | None = None
    #: Each character's voice, by the character's sex (owner decisions 164, 183).
    characters: CharacterVoices | None = None


def _error(status: int, code: str, retryable: bool = False) -> JSONResponse:
    return JSONResponse(
        {"error": {"code": code, "message_tr": "", "retryable": retryable}}, status_code=status
    )


def _code(status: int, code: str) -> JSONResponse:
    return JSONResponse({"code": code}, status_code=status)


async def _read_capped(request: Request, limit: int) -> bytes | None:
    """The request body, or None once it exceeds ``limit`` bytes (Content-Length is not trusted)."""
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > limit:
        return None
    buf = bytearray()
    async for chunk in request.stream():
        buf += chunk
        if len(buf) > limit:
            return None
    return bytes(buf)


def build_services(
    settings: Settings,
    *,
    spoken: SpokenFn | None = None,
    clip_store: ClipStore | None = None,
    stt_connector: Connector = default_connector,
    gpu_controller_factory: Callable[..., GpuController] = GpuController,
) -> Services:
    metrics = Metrics()
    # Endpoint addresses by host name (``[network] allowed_hosts``): see onvizit_obs.onnet.
    onnet.GUARD.configure(allowed_hosts=settings.network_allowed_hosts)
    policy = EgressPolicy.from_settings(settings)
    policy.on_deny = metrics.egress_denied.inc
    telemetry = EndpointTelemetry()
    names = endpoint_names(settings)
    http = guarded_client(policy, timeout=30.0, telemetry=telemetry, names=names)
    medlog = MedlogWriter(http, settings.api_base_url, settings.internal_token, metrics)
    onprem = settings.deployment == "onprem"
    secrets = SecretSource(
        http,
        {
            "elevenlabs": settings.elevenlabs_api_key,
            "llm": settings.llm_api_key,
            "lambda": settings.lambda_api_key,
            "stt": settings.stt_api_key,
            "tts": settings.tts_api_key,
            "mascot_generator": settings.mascot_generator_key,
            "higgsfield": settings.higgsfield_api_key,
        },
        addr=settings.openbao_addr,
        token_file=settings.openbao_token_file,
        mount=settings.openbao_kv_mount,
        ttl_s=settings.secrets_ttl_s,
        # On the pod the keys are the admin panel's (``GET /internal/secrets``), re-read with the settings.
        panel_url=settings.api_base_url if onprem else "",
        panel_token=settings.internal_token,
    )
    el_key = secrets.getter("elevenlabs")
    cloud = (
        LambdaCloud(http, settings.lambda_base_url, secrets.getter("lambda"), settings.gpu_name_prefix)
        if settings.gpu_enabled
        else None
    )
    gpu = gpu_controller_factory(settings, cloud, StateStore(settings.gpu_state_path), policy, metrics, http)
    ops = OpsSync(settings, http, gpu, secrets, interval_s=settings.ops_sync_interval_s)
    registry = ModelRegistry(
        settings, http, metrics, managed_endpoint=gpu.endpoint, llm_key=secrets.getter("llm")
    )
    deps = LaneDeps(
        settings=settings,
        registry=registry,
        llm=ModelGateway(http, settings, metrics, on_usage=ops.record_model),
        metrics=metrics,
        gpu=gpu,
    )
    if clip_store is None:
        if settings.clip_store == "s3":
            s3 = boto3.client(
                "s3", region_name=settings.s3_region, endpoint_url=settings.s3_endpoint_url or None
            )
            clip_store = S3ClipStore(s3, settings.clip_bucket, settings.clip_prefix)
        else:
            clip_store = FsClipStore(settings.clip_fs_root, settings.clip_prefix)
    others = [lang for lang in settings.booth_languages if lang != "tr"]
    elevenlabs_tts = ElevenLabsTts(http, settings.elevenlabs_base_url, el_key)
    clips = ClipService(
        elevenlabs_tts,
        clip_store,
        spoken or resolve_spoken(),
        metrics,
        {lang: spoken or resolve_spoken(lang) for lang in others},
        on_synth=ops.record_tts,
        timestamps=settings.tts_timestamps,
    )
    stt_adapter = build_stt(settings, http, policy, el_key, stt_connector, key=secrets.getter("stt"))
    relay = SttRelay(
        adapter=stt_adapter,
        # MEDLOG names the provider model in the cloud deployment and the adapter elsewhere.
        model_id=settings.stt_model_id if settings.stt_adapter == "elevenlabs" else stt_adapter.name,
        language=settings.stt_language,
        metrics=metrics,
        record=medlog.write,
        silence_commit_ms=settings.stt_silence_commit_ms,
        interim_ms=settings.hearing_interim_ms,
        gate_margin_db=settings.stt_gate_margin_db,
    )
    characters = CharacterVoices.from_settings(settings)
    live = LiveSpeech(
        build_tts(settings, http, elevenlabs_tts, key=secrets.getter("tts")),
        clips.spoken_text,
        voice=settings.tts_voice,
        fmt=settings.tts_format,
        deadline_ms=settings.tts_live_deadline_ms,
        choose=characters.live_voice,
        languages=settings.booth_languages,
    )
    # On-demand clips (``POST /tts``) and catalogue renders follow ``tts.adapter`` too: the same adapter
    # object as the live speech (an on-prem pod never asks ElevenLabs), swapped with it from the panel.
    clips.set_adapter(live.adapter)
    clips.voice_of = lambda: live.voice
    live.viva_voice = settings.tts_voice_viva
    live.vida.set(settings.tts_voice_vida)
    live.vida.sexes = lambda: characters.catalogue().on_prem  # owner decision 164: never a female voice
    voice_changer = ElevenLabsVoiceChanger(
        http, settings.elevenlabs_base_url, el_key, settings.voice_anonymise_timeout_s
    )
    icd_runtime = IcdRuntime(settings.icd_tables_dir, allow_synthetic=settings.icd_allow_synthetic)
    cloud_video = {**CLOUD_DEFAULTS, "media.video.cloud_model": settings.media_video_cloud_model}
    media = build_media(
        settings, http, clips, clip_store, elevenlabs_tts, secrets, policy, cloud_video, characters
    )

    def speech_adapter(side: str, kind: str) -> Any:
        """A blank adapter of ``kind`` (``stt.adapter`` / ``tts.adapter`` changed in the panel); the endpoints
        hand it its address and shape."""
        if side == "stt":
            blank = replace(settings, stt_adapter=kind, stt_url="")
            return build_stt(blank, http, policy, el_key, stt_connector, key=secrets.getter("stt"))
        blank = replace(settings, tts_adapter=kind, tts_url="", tts_secondary_url="")
        return build_tts(blank, http, elevenlabs_tts, key=secrets.getter("tts"))

    endpoints = Endpoints(
        names,
        policy,
        registry,
        relay,
        live,
        media,
        cloud_video,
        make_adapter=speech_adapter,
        make_voice=lambda: on_prem_voice(replace(settings, tts_url=""), http, secrets, characters),
        clips=clips,
        telemetry=telemetry,
    )
    runtime = icd_sync = None
    if onprem:
        runtime = RuntimeSettings(
            settings,
            http,
            lambda values: apply_settings(
                values,
                gateway=deps.llm,
                relay=relay,
                live=live,
                icd=icd_runtime,
                endpoints=endpoints.apply,
                characters=characters,
            ),
            interval_s=settings.runtime_settings_interval_s,
            also=(secrets.refresh, PromptSync(settings, http).pull),
        )
        if not settings.icd_tables_dir:
            # No directory named at start: the tables are the version activated in the admin panel.
            icd_sync = IcdSync(settings, http, icd_runtime, interval_s=settings.runtime_settings_interval_s)
    return Services(
        metrics,
        deps,
        registry,
        medlog,
        gpu,
        clips,
        clip_store,
        relay,
        voice_changer,
        live,
        [http.aclose],
        icd=icd_runtime,
        ops=ops,
        account=ElevenLabsAccount(http, settings.elevenlabs_base_url, el_key),
        runtime=runtime,
        icd_sync=icd_sync,
        media=media,
        telemetry=telemetry,
        secrets=secrets,
        endpoints=endpoints,
        characters=characters,
    )


def on_prem_voice(
    settings: Settings,
    http: httpx.AsyncClient,
    secrets: SecretSource,
    characters: CharacterVoices | None = None,
) -> VoiceProvider:
    """The on-prem text-to-speech endpoint as a voice of the media catalogue (``tts.url``). It renders Vela's
    lines (owner decision 103) in her voice, chosen by her sex (``characters``, owner decision 164)."""
    adapter = HttpTts(
        http,
        settings.tts_url,
        # A clip is rendered once and kept: it may take longer than a live line.
        timeout_s=max(30.0, settings.tts_timeout_ms / 1000),
        api_key=secrets.getter("tts"),
        wire=settings.tts_wire,
        strict_fields=settings.tts_strict_fields,
        voice=settings.tts_voice,
        fmt="mp3",
        secondary_url=settings.tts_secondary_url,
    )
    choose = (lambda: characters.on_prem_voice("vela")) if characters is not None else None
    return VoiceProvider(adapter, settings.tts_voice, connected=lambda: adapter.configured, choose=choose)


def build_media(
    settings: Settings,
    http: httpx.AsyncClient,
    clips: ClipService,
    store: ClipStore,
    elevenlabs: ElevenLabsTts,
    secrets: SecretSource,
    policy: EgressPolicy,
    cloud_video: dict[str, str],
    characters: CharacterVoices | None = None,
) -> MediaService:
    """The providers a catalogue regeneration can use. Voice: the cloud provider while its key is present,
    the on-prem endpoint while its address is set. Video: the cloud provider (mascot/higgsfield.py) while
    its key and lip-sync model are set, the on-prem generator while its address is set. Keys, addresses,
    the model and its inputs (``cloud_video``) can change in the admin panel with no restart."""
    voice = {
        "cloud": VoiceProvider(
            ElevenLabsTtsAdapter(
                elevenlabs,
                lambda: Voice.from_settings(settings),
                lambda: quality.parse_formats(settings.tts_quality_formats),
            ),
            connected=lambda: elevenlabs.has_key,
            # The catalogue's cloud renders are the host's lines (voices.Provenance.of_asset): Viva's voice.
            choose=(lambda: characters.cloud_voice("viva") or "default") if characters is not None else None,
        )
    }
    if settings.tts_adapter == "http":
        voice["on_prem"] = on_prem_voice(settings, http, secrets, characters)
    cloud = HiggsfieldLipSync(
        http,
        policy,
        api_key=secrets.getter("higgsfield"),
        settings=cloud_video,
        base_url=settings.higgsfield_base_url,
    )
    generator = HttpVideoGenerator(
        http,
        settings.mascot_generator_url,
        api_key=secrets.getter("mascot_generator"),
        profile="on-prem",
        spends=False,
    )
    video = {
        "cloud": VideoProvider(cloud, connected=lambda: cloud.ready),
        "on_prem": VideoProvider(generator, connected=lambda: generator.configured),
    }
    return MediaService(
        clips,
        store,
        voice=voice,
        video=video,
        video_root=settings.media_video_root,
        character_rev=settings.mascot_character_rev,
        voice_quality=settings.tts_quality,
        booth_lines=settings.media_booth_lines_dir,
    )


#: Lane outcomes that answer 503 by design, not as a failure: the lane is switched off (the ranker on the
#: pod), or the visit gave no consent. Not logged as ``lane_failed``.
DELIBERATE = frozenset({"disabled", "no_consent"})


def content_self_check() -> list[Any]:
    """Load the lexicons (and the packs, when ``ONVIZIT_PACKS_DIR`` is set) once at start, as the lanes
    load them; each file that cannot be read is logged at ERROR (its name and the error class), so a
    missing file shows at start and in ``onvizitctl health`` instead of as a 500 in a visit."""
    import os

    from onvizit_protocols import content_check

    configure_app_logging()
    problems = content_check.check(os.environ.get("ONVIZIT_PACKS_DIR") or None)
    for p in problems:
        log.error("content_unreadable", extra={"lane": "startup", "file": p.file, "error": p.error})
    return problems


def create_app(settings: Settings | None = None, *, run_gpu_loop: bool = True, **kwargs: Any) -> FastAPI:
    settings = settings or load_settings()
    svc = build_services(settings, **kwargs)
    content_self_check()

    jobs = JobRuns(settings.job_state_dir)

    async def purge_clips() -> None:
        """Delete session clips past ``ONVIZIT_SESSION_CLIP_RETENTION_DAYS``. A failed pass is logged
        (count and error class only) and retried at the next interval. Each pass's end is recorded for
        the ``retention.session_clips`` check of ``onvizitctl health`` (on the pod)."""
        try:
            n = await purge_session_clips(svc.store, settings.session_clip_retention_days)
        except Exception as exc:  # storage errors must not stop the service
            log.warning("session_clip_purge_failed", extra={"error": type(exc).__name__})
            jobs.record(CLIP_RETENTION_JOB, interval_s=settings.clip_purge_interval_s, error=exc)
            return
        jobs.record(CLIP_RETENTION_JOB, interval_s=settings.clip_purge_interval_s, counts={"deleted": n})
        if n:
            log.info("session_clips_purged", extra={"deleted": n})

    async def purge_loop() -> None:
        while True:
            await asyncio.sleep(settings.clip_purge_interval_s)
            await purge_clips()

    async def live_speech_sweep() -> None:
        """Live speech of visits that never closed (voice/live.py); counts only in the log."""
        while True:
            await asyncio.sleep(min(600.0, settings.live_speech_ttl_s))
            if n := svc.live.sweep(settings.live_speech_ttl_s):
                log.info("live_speech_swept", extra={"visits": n})

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        # Here and not at import: the web server sets its log handlers up before it starts the
        # application, in every launch form.
        filter_server_logs()
        configure_app_logging()
        tasks: list[asyncio.Task[None]] = []
        if svc.gpu.enabled:
            await svc.gpu.try_reconcile()  # failure is retried by the loop; LLM lanes use static fallback
            if run_gpu_loop:
                tasks.append(asyncio.create_task(svc.gpu.run()))
        if run_gpu_loop and svc.ops is not None:
            # Registers the configured lines at startup, then usage, GPU ledger, policy, key refresh.
            tasks.append(asyncio.create_task(svc.ops.run()))
        if run_gpu_loop and svc.runtime is not None:
            tasks.append(asyncio.create_task(svc.runtime.run()))
        if run_gpu_loop and svc.icd_sync is not None:
            tasks.append(asyncio.create_task(svc.icd_sync.run()))
        await purge_clips()
        tasks.append(asyncio.create_task(purge_loop()))
        tasks.append(asyncio.create_task(live_speech_sweep()))
        try:
            yield
        finally:
            for task in tasks:
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await task
            for close in svc.closers:
                await close()

    # No docs pages anywhere; on the pod not even the schema (/openapi.json answers 404, issue #401).
    openapi_url = None if settings.deployment == "onprem" else "/openapi.json"
    app = FastAPI(
        title="onvizit-inference",
        version=__version__,
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url=openapi_url,
    )
    app.state.services = svc
    # Booth latency: a lane call the api makes ahead of the answer is background work, cancelled with it.
    app.add_middleware(AheadMiddleware)
    step_wiring.install(app)  # traceparent in, a span per lane and call, spans back in onvizit-steps

    def callers(allowed: frozenset[str]) -> list[Any]:
        def check(
            authorization: str = Header(default=""), x_onvizit_actor_role: str = Header(default="")
        ) -> None:
            caller = internal_caller(settings.internal_tokens, authorization)
            if caller is None:
                raise HTTPException(status_code=401, detail="unauthorized")
            if not caller_allowed(caller, allowed, x_onvizit_actor_role):
                raise HTTPException(status_code=403, detail="forbidden")

        return [Depends(check)]

    internal = callers(LANE_CALLERS)

    def respond(outcome: LaneOutcome, background: BackgroundTasks) -> JSONResponse:
        background.add_task(svc.medlog.write, outcome.record)
        if outcome.status_code >= 500 and outcome.record.outcome not in DELIBERATE:
            # A lane's own 5xx (a model refusal, an open breaker, a deadline): its closed code, never text.
            error = outcome.body.get("error") if isinstance(outcome.body.get("error"), dict) else {}
            log.error(
                "lane_failed",
                extra={
                    "lane": outcome.record.lane,
                    "http_status": outcome.status_code,
                    "error": str(error.get("code") or outcome.record.outcome)[:32],
                    "outcome": outcome.record.outcome,
                    "latency_ms": outcome.record.latency_ms,
                },
            )
        # A lane switched off on purpose says so in a header: the caller's endpoint telemetry does not count
        # the answer as a failure (onvizit_obs.endpoints.DELIBERATE_HEADER).
        headers = {DELIBERATE_HEADER: "disabled"} if outcome.record.outcome == "disabled" else None
        return JSONResponse(outcome.body, status_code=outcome.status_code, headers=headers)

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception) -> JSONResponse:
        """Any error no lane handled: its class and where it was raised (file, line, function) at ERROR, with
        the traceback (frames and error types only, logsafe) in inference.log; the caller gets a bare 500."""
        frames = traceback.extract_tb(exc.__traceback__)
        site = f"{Path(frames[-1].filename).name}:{frames[-1].lineno}:{frames[-1].name}" if frames else "-"
        log.error(
            "unhandled_exception",
            extra={"path": request.url.path, "exception": type(exc).__name__, "file": site},
            exc_info=exc,
        )
        return JSONResponse({"error": {"code": "internal", "retryable": True}}, status_code=500)

    # ---- service endpoints
    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    async def readyz() -> JSONResponse:
        try:
            for lane in PROMPT_LANES:
                load_prompt(lane)
        except FileNotFoundError:
            return JSONResponse({"status": "not_ready", "reason": "prompts_missing"}, status_code=503)
        # Sim review r31 F6: lanes whose model endpoint keeps answering 4xx (a wrong key, no credit, a wrong
        # model name): still ready (the booth goes on with the rules), but ``onvizitctl health`` warns.
        warnings = svc.deps.llm.client_errors.warning_lanes()
        return JSONResponse({"status": "ready", "gpu": svc.gpu.state.state, "model_client_errors": warnings})

    @app.get("/voice/vida")
    async def vida_voice() -> dict[str, str]:
        """Owner decision 202, the health row ``voice.vida_on_prem``: Vida's on-prem voice is ``set``
        (``voices.vida.on_prem_voice``), the service's ``default`` male voice, or ``missing`` (his told
        confirmations are then Vela's). Only the state: never a voice name."""
        provider = catalogue_media().voice.get("on_prem")
        if provider is None:
            return {"state": "missing", "reason": "no_on_prem_tts"}
        return {"state": await svc.live.vida.state(provider.adapter)}

    @app.get("/metrics")
    async def metrics() -> Response:
        return Response(generate_latest(svc.metrics.registry), media_type=CONTENT_TYPE_LATEST)

    @app.get("/version")
    async def version() -> dict[str, Any]:
        return {
            "service": "onvizit-inference",
            "version": __version__,
            "prompts": {lane: load_prompt(lane).tag for lane in PROMPT_LANES},
        }

    # ---- lanes
    @app.post("/internal/rank", dependencies=internal)
    async def rank_ep(req: RankRequest, background: BackgroundTasks) -> JSONResponse:
        return respond(await rank(svc.deps, req), background)

    @app.post("/internal/rank/plan", dependencies=internal)
    async def rank_plan_ep(req: RankPlanRequest, background: BackgroundTasks) -> JSONResponse:
        return respond(await rank_plan(svc.deps, req), background)

    @app.post("/internal/plan", dependencies=internal)
    async def plan_ep(req: PlanRequest, background: BackgroundTasks) -> JSONResponse:
        return respond(await plan(svc.deps, req), background)

    @app.post("/internal/interpret", dependencies=internal)
    async def interpret_ep(req: InterpretRequest, background: BackgroundTasks) -> JSONResponse:
        return respond(await interpret(svc.deps, req), background)

    @app.post("/internal/list-name", dependencies=internal)
    async def list_name_ep(req: ListNameRequest, background: BackgroundTasks) -> JSONResponse:
        return respond(await list_name(svc.deps, req), background)

    @app.post("/internal/extract", dependencies=internal)
    async def extract_ep(req: ExtractRequest, background: BackgroundTasks) -> JSONResponse:
        return respond(await extract(svc.deps, req), background)

    @app.post("/internal/red-check", dependencies=internal)
    async def red_check_ep(req: RedCheckRequest, background: BackgroundTasks) -> JSONResponse:
        return respond(await red_check(svc.deps, req), background)

    @app.post("/internal/context-flags", dependencies=internal)
    async def context_flags_ep(req: ContextFlagsRequest, background: BackgroundTasks) -> JSONResponse:
        return respond(await context_flags(svc.deps, req), background)

    @app.post("/internal/followup", dependencies=internal)
    async def followup_ep(req: FollowupRequest, background: BackgroundTasks) -> JSONResponse:
        return respond(await followup(svc.deps, req), background)

    @app.post("/internal/side-reply", dependencies=internal)
    async def side_reply_ep(req: SideReplyRequest, background: BackgroundTasks) -> JSONResponse:
        return respond(await side_reply(svc.deps, req), background)

    @app.post("/internal/translate", dependencies=internal)
    async def translate_ep(req: TranslateRequest, background: BackgroundTasks) -> JSONResponse:
        return respond(await translate(svc.deps, req), background)

    @app.post("/internal/context-questions", dependencies=internal)
    async def context_questions_ep(req: ContextQuestionsRequest, background: BackgroundTasks) -> JSONResponse:
        return respond(await context_questions(svc.deps, req), background)

    @app.post("/internal/summarise", dependencies=internal)
    async def summarise_ep(req: SummariseRequest, background: BackgroundTasks) -> JSONResponse:
        return respond(await summarise(svc.deps, req), background)

    @app.post("/internal/note", dependencies=internal)
    async def note_ep(req: NoteRequest, background: BackgroundTasks) -> JSONResponse:
        return respond(await note(svc.deps, req), background)

    @app.post("/internal/story", dependencies=internal)
    async def story_ep(req: StoryRequest, background: BackgroundTasks) -> JSONResponse:
        return respond(await patient_story(svc.deps, req), background)

    # ICD suggestions for the doctor's column: always 200; "disabled" / "unavailable" are answers.
    @app.post("/internal/icd", dependencies=internal)
    async def icd_ep(req: IcdRequest, background: BackgroundTasks) -> JSONResponse:
        return respond(await icd(svc.deps, req, svc.icd), background)

    # May icd.enabled be switched on? Table state, editions, row counts, the last self-check.
    @app.get("/internal/icd/status", dependencies=callers(STATUS_CALLERS))
    async def icd_status() -> dict[str, Any]:
        if svc.icd_sync is not None:
            await svc.icd_sync.pull()  # the panel asks right after an activation
        return await asyncio.to_thread(svc.icd.status)

    @app.post("/internal/icd/self-check", dependencies=internal)
    async def icd_self_check() -> dict[str, Any]:
        if svc.icd_sync is not None:
            await svc.icd_sync.pull()
        return await self_check(svc.deps, svc.icd)

    @app.get("/internal/models", dependencies=callers(STATUS_CALLERS))
    async def models() -> dict[str, Any]:
        lanes = await svc.registry.lanes()
        return {"lanes": [cfg.public() for cfg in lanes.values()], "gpu": svc.gpu.status()["state"]}

    @app.get("/internal/models/live", dependencies=callers(STATUS_CALLERS))
    async def models_live() -> dict[str, Any]:
        """The model pool now: calls in flight, queue depth per priority class, breaker state."""
        return svc.deps.llm.live()

    @app.post("/internal/probe/{lane}", dependencies=callers(STATUS_CALLERS))
    async def probe_ep(lane: str) -> JSONResponse:
        """Send a fixed, content-free canary to a model lane's endpoint: reachability and latency."""
        if lane not in LLM_LANES and (await svc.registry.lanes()).get(lane) is None:
            return _code(404, "unknown_lane")
        cfg = await svc.registry.lane(lane)
        if cfg.provider not in (*LLM_PROVIDERS, MANAGED):
            return _code(404, "unknown_lane")
        resolved = await svc.registry.resolve(lane)
        if resolved is None:
            return JSONResponse({"ok": False, "code": "not_ready", "latency_ms": 0})
        return JSONResponse(asdict(await probe_lane(svc.deps.llm, resolved)))

    # ---- connections (admin panel: probes, telemetry, prompts)
    @app.post("/internal/endpoint-probe/{target}", dependencies=callers(STATUS_CALLERS))
    async def endpoint_probe(target: str) -> JSONResponse:
        # An active check: its calls are kept out of the endpoint's traffic statistics.
        with untracked():
            answer = await connections.probe(target, svc)
        if answer is None:
            return _code(404, "unknown_target")
        log.info(
            "endpoint_probe",
            extra={
                "target": target,
                "outcome": "ok" if answer.get("ok") else "failed",
                "error": answer.get("code"),
            },
        )
        return JSONResponse(answer)

    @app.get("/internal/telemetry", dependencies=callers(STATUS_CALLERS))
    async def endpoint_telemetry(since: float | None = None) -> dict[str, Any]:
        """Each endpoint's summary; with ``since`` (epoch seconds) also every call after it, with its
        content-free drill-down (the api keeps them for the admin panel's "Bağlantılar")."""
        assert svc.telemetry is not None  # built with the services
        applied = svc.endpoints.applied if svc.endpoints is not None else {}
        # The name the model lanes send now (model.name once set), for the model guard (#414).
        model_name = svc.registry.known(LLM_LANES[1]).model
        guard = getattr(svc.deps.llm, "guard", None)
        rows = []
        for row in svc.telemetry.report(TELEMETRY_ENDPOINTS):
            note = connections.availability(str(row["endpoint"]), settings, applied, model_name, guard)
            if note is not None and note["mode"] == "not_applicable" and not row["calls_24h"]:
                continue  # a part of the cloud deployment only, never called here: not listed
            if note is not None:
                row["availability"] = note
            # Per clock hour, for the api's persisted history (the panel's 24 hourly bars).
            row["hourly"] = svc.telemetry.hourly(str(row["endpoint"]))
            rows.append(row)
        live = svc.deps.llm.live()
        # Sim review r31 F6: the model endpoint's 4xx answers per lane, for the panel's model card.
        model = {"client_errors": live["client_errors"], "warnings": live["warnings"]}
        doc: dict[str, Any] = {
            "endpoints": rows,
            "model": model,
            "boot": svc.telemetry.boot,
            "started_at": svc.telemetry.started_at,
        }
        if since is not None:
            doc["calls"] = svc.telemetry.calls_since(since)
        return doc

    @app.get("/internal/prompts", dependencies=callers(STATUS_CALLERS))
    async def prompt_baselines() -> dict[str, Any]:
        return {"prompts": prompt_files()}

    # ---- GPU lifecycle
    @app.get("/internal/gpu/status", dependencies=callers(STATUS_CALLERS))
    async def gpu_status() -> dict[str, object]:
        return svc.gpu.status()

    @app.post("/internal/gpu/warm", dependencies=callers(GPU_WARM_CALLERS))
    async def gpu_warm() -> JSONResponse:
        try:
            return JSONResponse(await svc.gpu.warm(), status_code=202)
        except GpuUnavailableError as exc:
            return _error(409, str(exc))

    @app.post("/internal/gpu/terminate", dependencies=callers(GPU_TERMINATE_CALLERS))
    async def gpu_terminate() -> JSONResponse:
        if not svc.gpu.enabled:
            return _error(409, "gpu_controller_disabled")
        return JSONResponse(await svc.gpu.terminate("operator"), status_code=202)

    @app.post("/internal/gpu/activity", dependencies=internal)
    async def gpu_activity(req: ActivityRequest) -> dict[str, object]:
        svc.gpu.report_activity(req.active_sessions)
        return svc.gpu.status()

    # ---- voice
    @app.get("/internal/voice/subscription", dependencies=callers(STATUS_CALLERS))
    async def voice_subscription() -> JSONResponse:
        """ElevenLabs tier, character usage vs. limit and reset date (read-only; never the key)."""
        assert svc.account is not None  # built with the services
        try:
            return JSONResponse(await svc.account.subscription())
        except AccountError as exc:
            status = 503 if exc.code == "no_api_key" else 502
            return _error(status, f"elevenlabs_{exc.code}", retryable=status == 502)

    shipped_manifest: dict[str, Any] | None = None

    def shipped_speakers() -> dict[str, Any]:
        """The pod's clip manifest (``ONVIZIT_CLIPS_MANIFEST``), read once: clip key -> entry."""
        nonlocal shipped_manifest
        if shipped_manifest is None:
            try:
                raw = json.loads(Path(settings.clips_manifest).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                raw = {}
            shipped_manifest = raw if isinstance(raw, dict) else {}
        return shipped_manifest

    async def shipped_clip(text: str, language: str, speaker: str = "viva") -> str | None:
        """The key of a character's pre-rendered clip of this text, or None: Viva's under the usual key,
        Vela's (owner decision 181) under her own (``clip_key(..., "vela")``). With the clip manifest named,
        the clip must be listed there as that character's (decision 103: another speaker's is not hers)."""
        try:
            sha = clip_key(svc.clips.spoken_text(text, language), language, speaker)
        except TtsError:
            return None
        shipped = getattr(svc.store, "shipped", None)
        if shipped is None or not await shipped(sha):
            return None
        if settings.clips_manifest:
            entry = shipped_speakers().get(sha)
            if not isinstance(entry, dict) or entry.get("speaker", "viva") != speaker:
                return None
        return sha

    async def shipped_viva(text: str, language: str) -> str | None:
        return await shipped_clip(text, language, "viva")

    @app.post("/tts", dependencies=callers(TTS_CALLERS))
    async def tts(req: TtsRequest) -> JSONResponse:
        cfg = await svc.registry.lane("tts")
        voice = Voice.from_settings(settings, voice_id=cfg.voice_id or "", model_id=cfg.model or "")
        if req.language not in settings.booth_languages:
            return _error(422, "language_unavailable")
        if req.speaker == "vida":
            said = await catalogue_media().speak_vida(req.text_tr, req.language, svc.live.vida)
            if said["status"] != "done":
                unavailable = said["reason"] == "provider_unavailable"
                return _error(
                    503 if unavailable else 502, "vida_voice_unavailable", retryable=not unavailable
                )
            url = f"{settings.clip_url_prefix}{said['clip_sha256']}.mp3?v={said['fingerprint'][:16]}"
            return JSONResponse({"clip_url": url, "speaker": "vida", "cached": bool(said.get("cached"))})
        # On the pod, a line that names no speaker (or Viva) is Viva's where her pre-rendered clip of exactly
        # this text is here (the release's or the media pack's clips, which carry no voice side file): Vela
        # says only what has no clip.
        if req.speaker in (None, "viva") and settings.deployment == "onprem":
            shipped = await shipped_viva(req.text_tr, req.language)
            if shipped is not None:
                return JSONResponse(
                    {"clip_url": f"{settings.clip_url_prefix}{shipped}.mp3", "speaker": "viva"}
                )
            # Owner decision 183: no clip of hers, but her own female on-prem voice is set: she says it live.
            # A voice of the other sex is never used for her (decision 164): her line is then Vela's.
            viva_voice = ""
            if svc.characters is not None:
                try:
                    viva_voice = svc.characters.viva_on_prem()
                except VoiceSexError as exc:
                    log.warning("voice refused: %s", exc.check.message)
                    if req.speaker == "viva":
                        return _error(503, "viva_voice_unavailable")
            if viva_voice and "on_prem" in catalogue_media().voice:
                said = await catalogue_media().speak_on_prem(req.text_tr, req.language, "viva", viva_voice)
                if said["status"] == "done":
                    url = f"{settings.clip_url_prefix}{said['clip_sha256']}.mp3?v={said['fingerprint'][:16]}"
                    return JSONResponse({"clip_url": url, "speaker": "viva"})
                if req.speaker == "viva":
                    return _error(503, "viva_voice_unavailable", retryable=True)
        speaker = req.speaker or (
            "vela" if settings.deployment == "onprem" and "on_prem" in catalogue_media().voice else "viva"
        )
        if speaker == "vela":
            # Owner decision 181: on the cloud profile her own shipped cloud clip of the text, under her own
            # key; on the pod she is the on-prem live voice only (decision 103), whatever clips there are.
            if settings.deployment != "onprem":
                hers = await shipped_clip(req.text_tr, req.language, "vela")
                if hers is not None:
                    return JSONResponse(
                        {"clip_url": f"{settings.clip_url_prefix}{hers}.mp3", "speaker": "vela"}
                    )
            said = await catalogue_media().speak_offscreen(req.text_tr, req.language)
            if said["status"] != "done":
                unavailable = said["reason"] == "provider_unavailable"
                return _error(
                    503 if unavailable else 502, "vela_voice_unavailable", retryable=not unavailable
                )
            url = f"{settings.clip_url_prefix}{said['clip_sha256']}.mp3?v={said['fingerprint'][:16]}"
            return JSONResponse({"clip_url": url, "speaker": "vela"})
        # The adapter that speaks is the one the settings name (an on-prem /tts once spoke the cloud's).
        # The adapter that actually speaks the clip: the configured one (#323), else the cloud provider.
        speaking = svc.clips.adapter
        used = speaking.name if speaking is not None else getattr(svc.clips.tts, "name", "elevenlabs")
        verifiers.adapter_matches(settings.tts_adapter, used, kind="tts")
        try:
            sha, _, fingerprint = await svc.clips.ensure_clip(req.text_tr, voice, req.language)
        except TtsError as exc:
            status = 422 if exc.code in {"numeral_after_normalisation", "language_unavailable"} else 502
            return _error(status, exc.code, retryable=status == 502)
        # ``?v=`` carries the voice fingerprint: clips are served as immutable, so a clip re-rendered
        # with other voice settings must get a new URL or browsers keep playing the old audio.
        return JSONResponse(
            {"clip_url": f"{settings.clip_url_prefix}{sha}.mp3?v={fingerprint}", "speaker": "viva"}
        )

    @app.get("/clips/{name}")
    async def clip(name: str, request: Request) -> Response:
        if name.endswith(ALIGN_SUFFIX):
            return await clip_alignment(name.removesuffix(ALIGN_SUFFIX), request)
        sha = name.removesuffix(".mp3")
        if not name.endswith(".mp3") or not SHA_RE.match(sha):
            return _error(404, "not_found")
        data = await svc.store.get(sha)
        if data is None:
            svc.metrics.clip_cache.labels(result="not_found").inc()
            return _error(404, "not_found")
        etag = f'"{sha}"'
        # Session clips (on-demand text, possibly the patient's read-back) are never kept by the browser.
        cache = SESSION_CACHE if await svc.store.is_session(sha) else STATIC_CACHE
        headers = {"Cache-Control": cache, "ETag": etag}
        if request.headers.get("if-none-match") == etag:
            return Response(status_code=304, headers=headers)
        return Response(data, media_type="audio/mpeg", headers=headers)

    async def clip_alignment(sha: str, request: Request) -> Response:
        """A clip's letter timing (``voice/alignment.py``), cached like its clip; 404 when it has none
        (the booth then estimates it from the clip's length)."""
        if not SHA_RE.match(sha):
            return _error(404, "not_found")
        getter = getattr(svc.store, "get_alignment", None)
        data = await getter(sha) if getter is not None else None
        if data is None:
            return _error(404, "not_found")
        etag = f'"{sha}.align"'
        cache = SESSION_CACHE if await svc.store.is_session(sha) else STATIC_CACHE
        headers = {"Cache-Control": cache, "ETag": etag}
        if request.headers.get("if-none-match") == etag:
            return Response(status_code=304, headers=headers)
        return Response(data, media_type="application/json", headers=headers)

    # ---- question catalogue of the admin panel: render the clip or the video of one wording (media.py)
    def catalogue_media() -> MediaService:
        assert svc.media is not None  # noqa: S101 - built with the services
        return svc.media

    @app.get("/internal/media/providers", dependencies=callers(MEDIA_CALLERS))
    async def media_providers() -> dict[str, dict[str, bool]]:
        """Which providers are connected, by presence only (never a key or an address)."""
        return catalogue_media().status()

    @app.post("/internal/media/render", dependencies=callers(MEDIA_CALLERS))
    async def media_render(req: MediaRenderRequest) -> dict[str, Any]:
        """``{"status": "done", …}`` or ``{"status": "failed", "reason": <closed code>}``, always 200."""
        started = time.perf_counter()
        out = await render(req)
        # One line per render (kind, provider, outcome, closed reason, ms; never the text): a batch shows
        # in inference.log as it runs.
        log.log(
            logging.INFO if out.get("status") == "done" else logging.WARNING,
            "media_render",
            extra={
                "kind": req.kind,
                "provider": req.provider,
                "outcome": out.get("status"),
                "error": out.get("reason"),
                "latency_ms": int((time.perf_counter() - started) * 1000),
            },
        )
        return out

    async def render(req: MediaRenderRequest) -> dict[str, Any]:
        if req.language not in settings.booth_languages:
            return media_failed("language_unavailable")
        try:
            voice_quality = req.quality in ("standard", "high", "studio")
            if req.quality is not None and voice_quality != (req.kind == "voice"):
                return media_failed("rejected")
            if req.kind == "voice":
                return await catalogue_media().render_voice(req.provider, req.text, req.language, req.quality)
            return await catalogue_media().render_video(
                req.provider, req.text, req.language, req.expression, req.quality
            )
        except Exception as exc:  # noqa: BLE001 - the caller gets a closed reason, the log a type name
            log.warning("media_render_failed", extra={"error": type(exc).__name__})
            return media_failed("internal")

    @app.post("/internal/media/import", dependencies=callers(MEDIA_CALLERS))
    async def media_import(req: MediaImportRequest) -> dict[str, Any]:
        """Store a clip or video from an offline clip kit; ``{"status": "done", …}`` or a closed reason."""
        try:
            data = base64.b64decode(req.data_b64, validate=True)
        except ValueError:
            return media_failed("bad_response")
        try:
            if req.kind == "voice":
                return await catalogue_media().import_voice(req.clip_sha256, data, req.fingerprint)
            return await catalogue_media().import_video(
                req.clip_sha256, req.language, data, req.duration_ms, req.expression
            )
        except Exception as exc:  # noqa: BLE001 - the caller gets a closed reason, the log a type name
            logging.getLogger(__name__).warning("media_import_failed", extra={"error": type(exc).__name__})
            return media_failed("internal")

    @app.get("/internal/media/file/{kind}/{sha}", dependencies=callers(MEDIA_CALLERS))
    async def media_file(kind: str, sha: str) -> Response:
        known = kind in MEDIA_KINDS and SHA_RE.match(sha)
        found = await catalogue_media().file(kind, sha) if known else None
        if found is None:
            return _error(404, "not_found")
        return Response(found[0], media_type=found[1], headers={"Cache-Control": "no-store"})

    # ---- live speech: lines with no pre-rendered clip, kept for the visit only (voice/live.py)
    @app.post("/internal/speech/live", dependencies=internal)
    async def live_speech_prepare(req: LiveSpeechRequest) -> JSONResponse:
        if req.language not in settings.booth_languages:
            return _code(422, "language_unavailable")
        try:
            line = await svc.live.prepare(req.session_id, req.line_id, req.text, req.language)
        except LiveSpeechError as exc:
            return _code(LIVE_SPEECH_STATUS.get(exc.code, 502), exc.code)
        return JSONResponse({"status": "ready", "mime": line.mime, "bytes": line.size})

    @app.get("/internal/speech/live/{session_id}/{line_id}", dependencies=internal)
    async def live_speech_audio(session_id: str, line_id: str) -> Response:
        audio = svc.live.get(session_id, line_id)
        if audio is None:
            return _code(404, "not_found")
        return Response(audio.data, media_type=audio.mime, headers={"Cache-Control": SESSION_CACHE})

    @app.delete("/internal/speech/live/{session_id}/{line_id}", dependencies=internal)
    async def live_speech_cancel(session_id: str, line_id: str) -> dict[str, bool]:
        """Barge-in: stop the line if it is still being made and drop it."""
        return {"cancelled": svc.live.cancel(session_id, line_id)}

    @app.delete("/internal/speech/live/{session_id}", dependencies=internal)
    async def live_speech_close(session_id: str) -> dict[str, int]:
        """The visit closed: every live line of it is removed."""
        return {"removed": svc.live.close_visit(session_id)}

    @app.post("/internal/voice/anonymise", dependencies=callers(VOICE_ANONYMISE_CALLERS))
    async def voice_anonymise(request: Request, background: BackgroundTasks) -> Response:
        counter = svc.metrics.voice_anonymise
        if settings.deployment == "onprem":
            # The pod keeps the patient's original voice (owner decision 96) and never calls this lane;
            # if anything does, nothing is sent off the pod.
            counter.labels(outcome="unavailable").inc()
            return _code(503, "voice_anonymiser_unavailable")
        mtype = media_type(request.headers.get("content-type", ""))
        if mtype is None:
            counter.labels(outcome="rejected").inc()
            return _code(415, "unsupported_media_type")
        audio = await _read_capped(request, settings.voice_anonymise_max_bytes)
        if audio is None:
            counter.labels(outcome="rejected").inc()
            return _code(413, "payload_too_large")
        if not audio:
            counter.labels(outcome="rejected").inc()
            return _code(422, "empty_audio")
        if not svc.voice_changer.configured:
            counter.labels(outcome="unavailable").inc()
            return _code(503, "voice_anonymiser_unavailable")
        voice = TargetVoice(
            voice_id=settings.research_voice,
            model_id=settings.voice_anonymise_model_id,
            output_format=settings.voice_anonymise_output_format,
        )
        run_id = uuid7()
        started = time.perf_counter()
        converted, outcome = b"", "ok"
        try:
            converted = await svc.voice_changer.convert(audio, mtype, voice)
        except VoiceAnonymiseError as exc:
            outcome = "timeout" if exc.code == "timeout" else "error"
        elapsed = time.perf_counter() - started
        label = "ok" if outcome == "ok" else "failed"
        counter.labels(outcome=label).inc()
        svc.metrics.voice_anonymise_duration.labels(outcome=label).observe(elapsed)
        # Model id and byte sizes only: no audio, audio hash or transcript leaves this service.
        record = MedlogRecord(
            run_id=run_id,
            lane="voice_anonymise",
            model_id=voice.model_id,
            model_version=f"{voice.model_id}:{voice.output_format}",
            input_ref=f"bytes:{len(audio)}",
            output_ref=f"bytes:{len(converted)}",
            schema_valid=outcome == "ok",
            latency_ms=int(elapsed * 1000),
            outcome=outcome,
        )
        background.add_task(svc.medlog.write, record)
        headers = {"X-Onvizit-Run-Id": run_id}
        if outcome != "ok":
            return JSONResponse({"code": "voice_anonymiser_failed"}, status_code=502, headers=headers)
        return Response(converted, media_type="audio/mpeg", headers=headers)

    @app.websocket("/internal/stt/{session_id}")
    async def stt(websocket: WebSocket, session_id: str) -> None:
        caller = internal_caller(settings.internal_tokens, websocket.headers.get("authorization", ""))
        if caller is None:
            await websocket.close(code=4401)
            return
        if not caller_allowed(caller, LANE_CALLERS, websocket.headers.get(ACTOR_ROLE_HEADER, "")):
            await websocket.close(code=4403)
            return
        # STT language follows the session language (?language=, sent by services/api).
        language = websocket.query_params.get("language") or settings.stt_language
        if language not in settings.booth_languages:
            await websocket.close(code=4422)
            return
        await svc.relay.serve(websocket, session_id, language)

    return app


def main() -> None:
    import uvicorn

    uvicorn.run(create_app(), host="0.0.0.0", port=8080, proxy_headers=True, access_log=False)  # noqa: S104
