"""FastAPI application for /ops/v1."""

import csv
import io
import logging
import os
import re
from collections.abc import Callable
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from typing import Annotated, Any, Literal

import httpx
from fastapi import APIRouter, Depends, FastAPI, Header, Path, Query
from fastapi.responses import Response, StreamingResponse
from onvizit_obs import (
    SafeError,
    health_router,
    install_exception_handlers,
    setup_error_tracking,
    setup_telemetry,
)
from pydantic import BaseModel, Field, HttpUrl, SecretStr, model_validator

from . import __version__, catalogue, health, views
from .auth import AuthError, JwksCache, Principal, authenticate
from .config import Settings
from .upstream import INFERENCE_CALLER, Internal, Loki, Prometheus, Tempo, UpstreamError

logger = logging.getLogger("onvizit.metrics")

ALL_ROLES = ("platform_operator", "content_author", "content_reviewer", "auditor")
ACCESS_READ = ("platform_operator", "auditor")
PROMOTE = ("platform_operator", "content_author", "content_reviewer")
OPERATOR = ("platform_operator",)
# The "Araştırma" screen: counts and metadata for every ops role; transcripts and clips for the admin role
# (owner decision 2026-12-14: research access is the admin role, every read audited by services/api).
RESEARCH_READ = ALL_ROLES
RESEARCH_READER = OPERATOR
_UUID = r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$"
FOUR_EYES_WINDOW = timedelta(minutes=15)
_ID = re.compile(r"^[A-Za-z0-9_.:@\-]{1,128}$")
RangeName = Literal["day", "week", "month", "6m"]
Day = Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
HHMM = r"^([01][0-9]|2[0-3]):[0-5][0-9]$"
StatsGroup = Literal["models", "gpu", "voice", "funnel"]
Provider = Literal["elevenlabs", "llm", "lambda", "glitchtip"]
GPU_TARGET = "llm_gpu"
PanelName = Literal["api_latency", "error_rate", "sessions"]
PanelRange = Literal["1h", "24h", "7d"]


class ResearchBatchBody(BaseModel):
    """The selection of a research batch download: records, or a span of days. services/api decides
    whether it is allowed, empty or too large, and audits it."""

    model_config = {"extra": "forbid"}
    research_ids: list[Annotated[str, Field(pattern=_UUID)]] | None = Field(default=None, max_length=5000)
    date_from: date | None = None
    date_to: date | None = None


class PromoteBody(BaseModel):
    canary_percent: int = Field(ge=0, le=100)


class ModelBody(BaseModel):
    provider: str = Field(min_length=1, max_length=64, pattern=r"^[a-z0-9_\-]+$")
    endpoint: HttpUrl
    model: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_.:/\-]+$")
    timeout_ms: int = Field(ge=50, le=120_000)
    enabled: bool


class GpuWindowBody(BaseModel):
    days: list[Day] = Field(min_length=1, max_length=7)
    start: str = Field(pattern=HHMM)
    end: str = Field(pattern=HHMM)

    @model_validator(mode="after")
    def _ends_after_start(self) -> "GpuWindowBody":
        if self.end <= self.start:
            raise ValueError("a window must end after it starts")
        return self


class GpuPolicyBody(BaseModel):
    """Weekly keep-warm windows (Europe/Istanbul), idle shutdown minutes, daily cost cap (USD)."""

    schedule: list[GpuWindowBody] = Field(default_factory=list, max_length=14)
    idle_minutes: int | None = Field(default=None, ge=5, le=240)
    daily_cost_cap_usd: float | None = Field(default=None, ge=0, le=1000)


class SecretBody(BaseModel):
    """A provider key typed in the panel: passed to services/api (→ OpenBao) and never logged."""

    value: SecretStr = Field(min_length=8, max_length=4096)


def _err(exc: AuthError | UpstreamError) -> SafeError:
    if isinstance(exc, AuthError):
        headers = {"WWW-Authenticate": "Bearer"} if exc.status == 401 else None
        return SafeError(exc.code, exc.message_tr, status_code=exc.status, headers=headers)
    ids = {"source": exc.source, **({"reason": exc.reason} if exc.reason else {})}
    return SafeError(exc.code, exc.message_tr, status_code=exc.status, retryable=exc.retryable, ids=ids)


def _safe_id(value: str) -> str:
    if not _ID.match(value):
        raise SafeError("invalid_id", "Kimlik biçimi geçersiz.", status_code=422)
    return value


def create_app(
    settings: Settings | None = None,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
    clock: Callable[[], datetime] | None = None,
    telemetry: bool = True,
) -> FastAPI:
    settings = settings or Settings.from_env()
    cat = catalogue.load()
    per_day = _target_from_env()
    if per_day is not None:
        cat = replace(cat, targets={**cat.targets, "intakes_per_day": per_day})
    now = clock or (lambda: datetime.now(UTC))
    http = httpx.AsyncClient(transport=transport, timeout=settings.request_timeout_s)
    ctx = views.Context(
        settings=settings,
        catalogue=cat,
        prom=Prometheus(http, settings.prometheus_url),
        loki=Loki(http, settings.loki_url),
        tempo=Tempo(http, settings.tempo_url),
        api=Internal(http, settings.api_url, settings.internal_token, "api"),
        inference=Internal(
            http, settings.inference_url, settings.internal_token, "inference", actor_role=INFERENCE_CALLER
        ),
        http=http,
        now=now,
    )
    jwks = JwksCache(http, settings.jwks_url)

    @asynccontextmanager
    async def lifespan(_: FastAPI):
        handles = setup_telemetry("onvizit-metrics", service_version=__version__) if telemetry else None
        if telemetry:  # GlitchTip, only with SENTRY_DSN; events are scrubbed of PHI before sending
            setup_error_tracking(
                "metrics",
                release=os.environ.get("ONVIZIT_GIT_SHA", "").strip() or None,
                environment=os.environ.get("ONVIZIT_ENV", "").strip() or None,
            )
        yield
        await http.aclose()
        if handles is not None:
            handles.shutdown()

    app = FastAPI(
        title="onvizit-metrics", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None
    )
    install_exception_handlers(app)
    app.include_router(
        health_router("onvizit-metrics", __version__, checks={"catalogue": lambda: bool(cat.queries)})
    )
    app.state.ctx = ctx

    async def principal(authorization: Annotated[str | None, Header()] = None) -> Principal:
        if not authorization or not authorization.lower().startswith("bearer "):
            raise SafeError(
                "unauthorized",
                "Oturum açmanız gerekiyor.",
                status_code=401,
                headers={"WWW-Authenticate": "Bearer"},
            )
        try:
            return await authenticate(authorization[7:].strip(), jwks, settings)
        except AuthError as exc:
            raise _err(exc) from exc

    def require(*roles: str):
        async def dep(p: Annotated[Principal, Depends(principal)]) -> Principal:
            if not p.has_any(roles):
                raise SafeError("forbidden", "Bu işlem için yetkiniz yok.", status_code=403)
            return p

        return dep

    Reader = Annotated[Principal, Depends(require(*ALL_ROLES))]

    async def run(source: str, coro) -> dict:
        try:
            data = await coro
        except UpstreamError as exc:
            logger.warning("upstream_error code=%s", exc.code)
            raise _err(exc) from exc
        return views.envelope(source, data, now())

    async def audit(p: Principal, action: str, target: str) -> None:
        try:
            await ctx.api.send(
                "POST", "/internal/ops/audit", json={"action": action, "target": target}, user_token=p.token
            )
        except UpstreamError as exc:
            raise SafeError(
                "audit_unavailable",
                "Denetim kaydı yazılamadı; işlem yapılmadı.",
                status_code=502,
                retryable=True,
            ) from exc
        logger.info("ops_audit action=%s target=%s actor=%s", action, target, p.sub)

    r = APIRouter(prefix="/ops/v1")

    @r.get("/overview")
    async def overview(p: Reader, range: RangeName = "day") -> dict:
        return await run("prometheus", views.overview(ctx, range))

    @r.get("/events")
    async def events(
        p: Reader,
        limit: Annotated[int, Query(ge=1, le=100)] = 20,
        topic: Annotated[str | None, Query(pattern=r"^[a-z_]{1,32}$")] = None,
    ) -> dict:
        return await run("loki", views.events(ctx, limit, topic))

    @r.get("/monitors")
    async def monitors(p: Reader) -> dict:
        return await run("prometheus", views.monitors(ctx))

    @r.get("/health")
    async def health_view(p: Reader) -> dict:
        return await run("prometheus", health.health(ctx))

    @r.get("/alerts")
    async def alerts_view(p: Reader) -> dict:
        return await run("prometheus", health.alerts(ctx))

    @r.get("/errors")
    async def errors_view(p: Reader) -> dict:
        return await run("glitchtip", health.errors(ctx))

    @r.get("/timeseries")
    async def timeseries_view(p: Reader, panel: PanelName, range: PanelRange = "24h") -> dict:
        # Only named, allow-listed panels: the browser never sends PromQL.
        return await run("prometheus", health.timeseries(ctx, panel, range))

    @r.get("/slo")
    async def slo(p: Reader, range: RangeName = "day") -> dict:
        return await run("prometheus", views.slo(ctx, range))

    @r.get("/load")
    async def load(p: Reader, range: RangeName = "day") -> dict:
        return await run("prometheus", views.load(ctx, range))

    @r.get("/funnel")
    async def funnel(p: Reader, range: RangeName = "day") -> dict:
        return await run("prometheus", views.funnel(ctx, range))

    @r.get("/fatigue")
    async def fatigue(p: Reader, range: RangeName = "day") -> dict:
        return await run("event_store", views.fatigue(ctx, range, p.token))

    @r.get("/safety")
    async def safety(p: Reader, range: RangeName = "day") -> dict:
        return await run("event_store", views.safety(ctx, range, p.token))

    @r.get("/medlog")
    async def medlog(
        p: Reader,
        range: RangeName = "day",
        lane: Literal["ranker", "planner", "extraction", "summary", "stt", "triage"] | None = None,
        run_id: Annotated[str | None, Query(pattern=r"^[A-Za-z0-9\-]{8,64}$")] = None,
    ) -> dict:
        return await run("medlog", views.medlog(ctx, range, lane, run_id, p.token))

    @r.get("/packs")
    async def packs(p: Reader) -> dict:
        return await run("event_store", views.packs(ctx, p.token))

    @r.get("/packs/{pack_id}/diff")
    async def pack_diff(p: Reader, pack_id: Annotated[str, Path()]) -> dict:
        return await run("event_store", views.pack_diff(ctx, _safe_id(pack_id), p.token))

    @r.post("/packs/{pack_id}/promote", status_code=202)
    async def promote(
        body: PromoteBody,
        p: Annotated[Principal, Depends(require(*PROMOTE))],
        pack_id: Annotated[str, Path()],
    ) -> dict:
        payload = {"kind": "pack.promote", "target": _safe_id(pack_id), "payload": body.model_dump()}
        return await run(
            "event_store", ctx.api.send("POST", "/internal/ops/actions", json=payload, user_token=p.token)
        )

    @r.get("/voice")
    async def voice(p: Reader, range: RangeName = "day") -> dict:
        return await run("prometheus", views.voice(ctx, range, p.token))

    @r.get("/models")
    async def models(p: Reader) -> dict:
        return await run("event_store", views.models(ctx, p.token))

    @r.put("/models/{lane}", status_code=202)
    async def put_model(
        body: ModelBody,
        p: Annotated[Principal, Depends(require(*OPERATOR))],
        lane: Literal["ranker", "planner", "extraction", "summary", "stt", "tts"],
    ) -> dict:
        payload = {"kind": "model.update", "target": lane, "payload": body.model_dump(mode="json")}
        return await run(
            "event_store", ctx.api.send("POST", "/internal/ops/actions", json=payload, user_token=p.token)
        )

    @r.get("/gpu")
    async def gpu(p: Reader) -> dict:
        return await run("event_store", views.gpu(ctx, p.token))

    async def four_eyes(p: Principal, kind: str, target: str, payload: dict) -> dict:
        """Request a four-eyes action in services/api (audited there); a second operator approves."""
        body = {"kind": kind, "target": target, "payload": payload}
        return await run(
            "event_store", ctx.api.send("POST", "/internal/ops/actions", json=body, user_token=p.token)
        )

    async def gpu_command(p: Principal, kind: str) -> dict:
        """One ops admin alone (owner decision 2026-12-14). services/api records the command and the
        audit event (who, when, estimated cost) in one transaction and refuses a start once today's
        spend reaches the daily cost cap; the GPU controller applies it on its next policy poll."""
        return await run("event_store", ctx.api.send("POST", f"/internal/ops/gpu/{kind}", user_token=p.token))

    @r.post("/gpu/warm", status_code=202)
    async def gpu_warm(p: Annotated[Principal, Depends(require(*OPERATOR))]) -> dict:
        """ "Şimdi başlat"."""
        return await gpu_command(p, "start")

    @r.post("/gpu/terminate", status_code=202)
    async def gpu_terminate(p: Annotated[Principal, Depends(require(*OPERATOR))]) -> dict:
        """ "Şimdi kapat"."""
        return await gpu_command(p, "stop")

    @r.put("/gpu/policy", status_code=202)
    async def gpu_policy(body: GpuPolicyBody, p: Annotated[Principal, Depends(require(*OPERATOR))]) -> dict:
        return await four_eyes(p, "gpu.policy", GPU_TARGET, body.model_dump(mode="json"))

    @r.get("/voice/elevenlabs")
    async def voice_elevenlabs(p: Reader) -> dict:
        return await run("event_store", views.elevenlabs(ctx, p.token))

    @r.get("/secrets")
    async def secrets(p: Annotated[Principal, Depends(require(*ACCESS_READ))]) -> dict:
        return await run("openbao", views.secrets(ctx, p.token))

    @r.put("/secrets/{provider}", status_code=202)
    async def put_secret(
        body: SecretBody, provider: Provider, p: Annotated[Principal, Depends(require(*OPERATOR))]
    ) -> dict:
        """Write-only: the key goes to services/api, which stages it in OpenBao for four-eyes approval.
        It is never logged, stored here or returned."""
        return await run(
            "openbao",
            ctx.api.send(
                "POST",
                f"/internal/ops/secrets/{provider}",
                json={"value": body.value.get_secret_value()},
                user_token=p.token,
            ),
        )

    @r.get("/stats/resets")
    async def stats_resets(p: Reader) -> dict:
        return await run("event_store", views.stats_resets(ctx, p.token))

    @r.post("/stats/{group}/reset", status_code=202)
    async def stats_reset(group: StatsGroup, p: Annotated[Principal, Depends(require(*OPERATOR))]) -> dict:
        return await four_eyes(p, "stats.reset", group, {})

    @r.get("/access")
    async def access(p: Annotated[Principal, Depends(require(*ACCESS_READ))]) -> dict:
        return await run("event_store", views.access(ctx, p.token))

    @r.get("/access/review.csv")
    async def access_csv(p: Annotated[Principal, Depends(require(*ACCESS_READ))]) -> Response:
        try:
            data = await views.access(ctx, p.token)
        except UpstreamError as exc:
            raise _err(exc) from exc
        buf = io.StringIO()
        w = csv.writer(buf)
        w.writerow(
            ["realm", "account_id", "username", "roles", "last_login_at", "disabled", "inactivity_disable_at"]
        )
        for realm in data["realms"]:
            for a in realm.get("accounts", []):
                w.writerow(
                    [
                        realm.get("realm"),
                        a.get("account_id"),
                        _csv_safe(a.get("username")),
                        " ".join(a.get("roles", [])),
                        a.get("last_login_at"),
                        a.get("disabled"),
                        a.get("inactivity_disable_at"),
                    ]
                )
        stamp = now().strftime("%Y%m%d")
        return Response(
            buf.getvalue(),
            media_type="text/csv; charset=utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="erisim-gozden-gecirme-{stamp}.csv"',
                "Cache-Control": "no-store",
            },
        )

    @r.get("/research")
    async def research(p: Annotated[Principal, Depends(require(*RESEARCH_READ))]) -> dict:
        return await run("event_store", views.research(ctx, p.token))

    @r.get("/research/{research_id}/transcript")
    async def research_transcript(
        p: Annotated[Principal, Depends(require(*RESEARCH_READER))],
        research_id: Annotated[str, Path(pattern=_UUID)],
    ) -> dict:
        try:
            return await ctx.api.get_checked(
                f"/internal/ops/research/{research_id}/transcript", user_token=p.token
            )
        except UpstreamError as exc:
            raise _err(exc) from exc

    @r.get("/research/{research_id}/audio/{clip}")
    async def research_audio(
        p: Annotated[Principal, Depends(require(*RESEARCH_READER))],
        research_id: Annotated[str, Path(pattern=_UUID)],
        clip: Annotated[str, Path(pattern=r"^(\d{1,3}|passage)$")],
    ) -> Response:
        try:
            body, _ = await ctx.api.get_bytes(
                f"/internal/ops/research/{research_id}/audio/{clip}", user_token=p.token
            )
        except UpstreamError as exc:
            raise _err(exc) from exc
        # Only voice-converted MP3 is ever served (services/api checks the key shape).
        return Response(body, media_type="audio/mpeg", headers={"Cache-Control": "no-store"})

    @r.post("/research/batch")
    async def research_batch(
        p: Annotated[Principal, Depends(require(*RESEARCH_READER))], body: ResearchBatchBody
    ) -> StreamingResponse:
        try:
            upstream = await ctx.api.post_stream(
                "/internal/ops/research/batch",
                json=body.model_dump(mode="json", exclude_none=True),
                user_token=p.token,
            )
        except UpstreamError as exc:
            raise _err(exc) from exc

        async def pieces():
            # passed on as it arrives: the archive is never held whole here
            try:
                async for chunk in upstream.aiter_raw():
                    yield chunk
            finally:
                await upstream.aclose()

        headers = {"Cache-Control": "no-store"}
        if "content-disposition" in upstream.headers:
            headers["Content-Disposition"] = upstream.headers["content-disposition"]
        return StreamingResponse(pieces(), media_type="application/zip", headers=headers)

    @r.get("/actions/pending")
    async def pending(p: Reader) -> dict:
        return await run("event_store", views.pending_actions(ctx, p.token))

    @r.post("/actions/{action_id}/approve")
    async def approve(
        p: Annotated[Principal, Depends(require("platform_operator", "content_reviewer"))],
        action_id: Annotated[str, Path()],
    ) -> dict:
        action_id = _safe_id(action_id)
        try:
            actions = await views.pending_actions(ctx, p.token)
        except UpstreamError as exc:
            raise _err(exc) from exc
        action = next((a for a in actions if a.get("action_id") == action_id), None)
        if action is None:
            raise SafeError("not_found", "Bekleyen işlem bulunamadı.", status_code=404)
        check_four_eyes(action, p, now())
        await audit(p, "action.approve", action_id)
        return await run(
            "event_store",
            ctx.api.send("POST", f"/internal/ops/actions/{action_id}/approve", json={}, user_token=p.token),
        )

    app.include_router(r)
    return app


def check_four_eyes(action: dict[str, Any], approver: Principal, at: datetime) -> None:
    kind = str(action.get("kind", ""))
    if not kind.startswith("pack.") and "platform_operator" not in approver.roles:
        raise SafeError("forbidden", "Bu işlemi yalnızca platform operatörü onaylayabilir.", status_code=403)
    if action.get("requested_by") == approver.sub:
        raise SafeError("same_person", "İşlemi isteyen kişi onaylayamaz.", status_code=403)
    # The WebAuthn credential is not in ops tokens (no Keycloak mapper): services/api resolves it through
    # the Keycloak admin API and refuses the same authenticator (403 four_eyes_same_authenticator).
    requested = views.parse_ts(action.get("requested_at"))
    expires = views.parse_ts(action.get("expires_at"))
    deadlines = [d for d in (expires, requested + FOUR_EYES_WINDOW if requested else None) if d is not None]
    if not deadlines or at > min(deadlines):
        raise SafeError("expired", "Onay süresi (15 dakika) doldu.", status_code=410)


def _csv_safe(value: Any) -> str:
    text = "" if value is None else str(value)
    return "'" + text if text[:1] in ("=", "+", "-", "@") else text


def _target_from_env() -> float | None:
    raw = os.environ.get("OPS_TARGET_INTAKES_PER_DAY", "").strip()
    return float(raw) if raw else None
