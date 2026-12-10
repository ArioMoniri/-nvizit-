"""FastAPI application for onvizit_inference."""

from __future__ import annotations

import asyncio
import contextlib
import hmac
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from dataclasses import dataclass
from typing import Any

import boto3
from fastapi import BackgroundTasks, Depends, FastAPI, Header, HTTPException, Request, WebSocket
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel, Field

from onvizit_inference import __version__
from onvizit_inference.config import Settings, load_settings
from onvizit_inference.egress import EgressPolicy, guarded_client
from onvizit_inference.gpu.controller import GpuController, GpuUnavailableError
from onvizit_inference.gpu.lambda_api import LambdaCloud
from onvizit_inference.gpu.state import StateStore
from onvizit_inference.lanes.common import LaneDeps, LaneOutcome
from onvizit_inference.lanes.extract import ExtractRequest, extract
from onvizit_inference.lanes.plan import PlanRequest, plan
from onvizit_inference.lanes.rank import RankRequest, rank
from onvizit_inference.lanes.summarise import SummariseRequest, summarise
from onvizit_inference.llm import LlmClient
from onvizit_inference.medlog import MedlogWriter
from onvizit_inference.metrics import Metrics
from onvizit_inference.prompts import load_prompt
from onvizit_inference.registry import LLM_LANES, ModelRegistry
from onvizit_inference.voice.spoken import SpokenFn, resolve_spoken
from onvizit_inference.voice.storage import SHA_RE, ClipStore, FsClipStore, S3ClipStore
from onvizit_inference.voice.stt import Connector, SttRelay, default_connector
from onvizit_inference.voice.tts import ClipService, ElevenLabsTts, TtsError, Voice

GPU_TERMINATE_ROLES = frozenset({"platform_operator", "ops_admin"})
GPU_WARM_ROLES = frozenset({"platform_operator", "ops_admin", "booth_bff", "api"})


class TtsRequest(BaseModel):
    text_tr: str = Field(min_length=1, max_length=2000)


class ActivityRequest(BaseModel):
    active_sessions: int = Field(ge=0, le=10000)


@dataclass
class Services:
    settings: Settings
    metrics: Metrics
    policy: EgressPolicy
    deps: LaneDeps
    registry: ModelRegistry
    medlog: MedlogWriter
    gpu: GpuController
    clips: ClipService
    store: ClipStore
    relay: SttRelay
    closers: list[Callable[[], Any]]


def _error(status: int, code: str, retryable: bool = False) -> JSONResponse:
    return JSONResponse(
        {"error": {"code": code, "message_tr": "", "retryable": retryable}}, status_code=status
    )


def build_services(
    settings: Settings,
    *,
    spoken: SpokenFn | None = None,
    clip_store: ClipStore | None = None,
    stt_connector: Connector = default_connector,
    gpu_controller_factory: Callable[..., GpuController] = GpuController,
) -> Services:
    metrics = Metrics()
    policy = EgressPolicy.from_settings(settings)
    policy.on_deny = metrics.egress_denied.inc
    http = guarded_client(policy, timeout=30.0)
    medlog = MedlogWriter(http, settings.api_base_url, settings.internal_token, metrics)
    cloud = (
        LambdaCloud(http, settings.lambda_base_url, settings.lambda_api_key, settings.gpu_name_prefix)
        if settings.gpu_enabled
        else None
    )
    gpu = gpu_controller_factory(settings, cloud, StateStore(settings.gpu_state_path), policy, metrics, http)
    registry = ModelRegistry(settings, http, metrics, managed_endpoint=gpu.endpoint)
    deps = LaneDeps(settings=settings, registry=registry, llm=LlmClient(http), metrics=metrics, gpu=gpu)
    if clip_store is None:
        if settings.clip_store == "s3":
            s3 = boto3.client(
                "s3", region_name=settings.s3_region, endpoint_url=settings.s3_endpoint_url or None
            )
            clip_store = S3ClipStore(s3, settings.clip_bucket, settings.clip_prefix)
        else:
            clip_store = FsClipStore(settings.clip_fs_root, settings.clip_prefix)
    clips = ClipService(
        ElevenLabsTts(http, settings.elevenlabs_base_url, settings.elevenlabs_api_key),
        clip_store,
        spoken or resolve_spoken(),
        metrics,
    )
    relay = SttRelay(
        ws_url=settings.elevenlabs_ws_url,
        api_key=settings.elevenlabs_api_key,
        model_id=settings.stt_model_id,
        language=settings.stt_language,
        policy=policy,
        metrics=metrics,
        record=medlog.write,
        connector=stt_connector,
    )
    return Services(
        settings, metrics, policy, deps, registry, medlog, gpu, clips, clip_store, relay, [http.aclose]
    )


def create_app(settings: Settings | None = None, *, run_gpu_loop: bool = True, **kwargs: Any) -> FastAPI:
    settings = settings or load_settings()
    svc = build_services(settings, **kwargs)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        loop_task: asyncio.Task[None] | None = None
        if svc.gpu.enabled:
            await svc.gpu.reconcile()
            if run_gpu_loop:
                loop_task = asyncio.create_task(svc.gpu.run())
        try:
            yield
        finally:
            if loop_task is not None:
                loop_task.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await loop_task
            for close in svc.closers:
                await close()

    app = FastAPI(
        title="onvizit-inference", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None
    )
    app.state.services = svc

    def require_internal(authorization: str = Header(default="")) -> None:
        token = settings.internal_token
        presented = authorization.removeprefix("Bearer ").strip()
        if not token or not hmac.compare_digest(presented.encode(), token.encode()):
            raise HTTPException(status_code=401, detail="unauthorized")

    internal = [Depends(require_internal)]

    def respond(outcome: LaneOutcome, background: BackgroundTasks) -> JSONResponse:
        background.add_task(svc.medlog.write, outcome.record)
        return JSONResponse(outcome.body, status_code=outcome.status_code)

    # ---- service endpoints
    @app.get("/healthz")
    async def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/readyz")
    async def readyz() -> JSONResponse:
        try:
            for lane in LLM_LANES:
                load_prompt(lane)
        except FileNotFoundError:
            return JSONResponse({"status": "not_ready", "reason": "prompts_missing"}, status_code=503)
        return JSONResponse({"status": "ready", "gpu": svc.gpu.state.state})

    @app.get("/metrics")
    async def metrics() -> Response:
        return Response(generate_latest(svc.metrics.registry), media_type=CONTENT_TYPE_LATEST)

    @app.get("/version")
    async def version() -> dict[str, Any]:
        return {
            "service": "onvizit-inference",
            "version": __version__,
            "prompts": {lane: load_prompt(lane).tag for lane in LLM_LANES},
        }

    # ---- lanes
    @app.post("/internal/rank", dependencies=internal)
    async def rank_ep(req: RankRequest, background: BackgroundTasks) -> JSONResponse:
        return respond(await rank(svc.deps, req), background)

    @app.post("/internal/plan", dependencies=internal)
    async def plan_ep(req: PlanRequest, background: BackgroundTasks) -> JSONResponse:
        return respond(await plan(svc.deps, req), background)

    @app.post("/internal/extract", dependencies=internal)
    async def extract_ep(req: ExtractRequest, background: BackgroundTasks) -> JSONResponse:
        return respond(await extract(svc.deps, req), background)

    @app.post("/internal/summarise", dependencies=internal)
    async def summarise_ep(req: SummariseRequest, background: BackgroundTasks) -> JSONResponse:
        return respond(await summarise(svc.deps, req), background)

    @app.get("/internal/models", dependencies=internal)
    async def models() -> dict[str, Any]:
        lanes = await svc.registry.lanes()
        return {"lanes": [cfg.public() for cfg in lanes.values()], "gpu": svc.gpu.status()["state"]}

    # ---- GPU lifecycle
    def role_in(allowed: frozenset[str]) -> Callable[[str], None]:
        def check(x_onvizit_actor_role: str = Header(default="")) -> None:
            if x_onvizit_actor_role not in allowed:
                raise HTTPException(status_code=403, detail="forbidden")

        return check

    @app.get("/internal/gpu/status", dependencies=internal)
    async def gpu_status() -> dict[str, object]:
        return svc.gpu.status()

    @app.post("/internal/gpu/warm", dependencies=[*internal, Depends(role_in(GPU_WARM_ROLES))])
    async def gpu_warm() -> JSONResponse:
        try:
            return JSONResponse(await svc.gpu.warm(), status_code=202)
        except GpuUnavailableError as exc:
            return _error(409, str(exc))

    @app.post("/internal/gpu/terminate", dependencies=[*internal, Depends(role_in(GPU_TERMINATE_ROLES))])
    async def gpu_terminate() -> JSONResponse:
        if not svc.gpu.enabled:
            return _error(409, "gpu_controller_disabled")
        return JSONResponse(await svc.gpu.terminate("operator"), status_code=202)

    @app.post("/internal/gpu/activity", dependencies=internal)
    async def gpu_activity(req: ActivityRequest) -> dict[str, object]:
        svc.gpu.report_activity(req.active_sessions)
        return svc.gpu.status()

    # ---- voice
    @app.post("/tts", dependencies=internal)
    async def tts(req: TtsRequest) -> JSONResponse:
        cfg = await svc.registry.lane("tts")
        voice = Voice(
            voice_id=cfg.voice_id or settings.tts_voice_id,
            model_id=cfg.model or settings.tts_model_id,
            output_format=settings.tts_output_format,
            seed=settings.tts_seed,
        )
        try:
            sha, _ = await svc.clips.ensure(req.text_tr, voice)
        except TtsError as exc:
            status = 422 if exc.code == "numeral_after_normalisation" else 502
            return _error(status, exc.code, retryable=status == 502)
        return JSONResponse({"clip_url": f"{settings.clip_url_prefix}{sha}.mp3"})

    @app.get("/clips/{name}")
    async def clip(name: str, request: Request) -> Response:
        sha = name.removesuffix(".mp3")
        if not name.endswith(".mp3") or not SHA_RE.match(sha):
            return _error(404, "not_found")
        data = await svc.store.get(sha)
        if data is None:
            svc.metrics.clip_cache.labels(result="not_found").inc()
            return _error(404, "not_found")
        etag = f'"{sha}"'
        headers = {"Cache-Control": "public, max-age=31536000, immutable", "ETag": etag}
        if request.headers.get("if-none-match") == etag:
            return Response(status_code=304, headers=headers)
        return Response(data, media_type="audio/mpeg", headers=headers)

    @app.websocket("/internal/stt/{session_id}")
    async def stt(websocket: WebSocket, session_id: str) -> None:
        token = settings.internal_token
        presented = websocket.headers.get("authorization", "").removeprefix("Bearer ").strip()
        if not token or not hmac.compare_digest(presented.encode(), token.encode()):
            await websocket.close(code=4401)
            return
        await svc.relay.serve(websocket, session_id)

    return app


def main() -> None:
    import uvicorn

    uvicorn.run(create_app(), host="0.0.0.0", port=8080, proxy_headers=True)  # noqa: S104
