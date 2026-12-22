"""Service-to-service endpoints: inference (models, MEDLOG) and the ops metrics service."""

from __future__ import annotations

import re
import uuid
from datetime import date, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Request, Response
from fastapi.responses import StreamingResponse
from onvizit_obs import SafeError
from pydantic import BaseModel, Field, ValidationError

from onvizit_api import (
    audit,
    checkpoints,
    icd_admin,
    medlog,
    ops_control,
    ops_service,
    research_batch,
    research_corpus,
    settings_store,
)
from onvizit_api.canonical import utcnow
from onvizit_api.deps import principal, require_internal, services, strong_ops_principal, tx
from onvizit_api.keycloak_admin import CredentialLookupError
from onvizit_api.medlog import MedlogConflict, MedlogEntry
from onvizit_api.schemas import (
    ActionBody,
    AuditBody,
    EmptyPayload,
    GpuCommandApplied,
    GpuPolicyPayload,
    GpuUsageBody,
    MedlogBody,
    ModelLinesBody,
    ModelPut,
    PackPromotePayload,
    SecretBody,
    UsageBody,
)
from onvizit_api.vault import PROVIDER_KEYS, SecretStoreError, fingerprint

router = APIRouter(prefix="/internal", tags=["internal"])
Range = Literal["day", "week", "month", "6m"]
# Ops realm roles (infra/keycloak/ops-realm.json).
OPS_ROLES = ("platform_operator", "content_author", "content_reviewer", "auditor")
OPERATOR = ("platform_operator",)
# Reads anonymised research transcripts and voice-converted clips (ops "Araştırma" screen). Owner decision
# 2026-12-14: research access is the admin role; there is no separate researcher role. Every read is audited.
RESEARCH_READER = OPERATOR
PROMOTE = ("platform_operator", "content_author", "content_reviewer")
APPROVERS = ("platform_operator", "content_reviewer")
MODEL_LANES = ("ranker", "planner", "extraction", "summary", "stt", "tts")
PACK_ID = re.compile(r"^[a-z0-9_\-]{1,64}@[0-9A-Za-z.\-]{1,32}$")


@router.get("/models")
async def models_for_inference(request: Request) -> list[dict[str, Any]]:
    require_internal(request, "inference")
    async with tx(request) as db:
        return await ops_service.list_models(db)


# Outcomes reported by the inference service for which the model produced (and we validated) a response.
#: Outcomes of a lane that answered. ``partial``: extraction answered with the chunks that came back (some
#: chunk failed or was late); its facts are used, so it responded.
#: ``rejected``: the note or the story answered within its schema and the guards replaced every sentence.
RESPONDED_OUTCOMES = frozenset({"ok", "invalid", "rejected", "degraded", "short_circuit", "partial"})


def _medlog_stages(body: MedlogBody) -> list[str]:
    """Explicit stage, or the stages implied by a single per-call record from the inference service."""
    if body.stage is not None:
        return [body.stage]
    if body.outcome is None:
        raise SafeError("validation_error", "Gönderilen bilgiler geçersiz.", status_code=422)
    if body.outcome in RESPONDED_OUTCOMES:
        return ["requested", "responded", "validated"]
    return ["requested"]


@router.post("/medlog", status_code=201)
async def post_medlog(body: MedlogBody, request: Request) -> dict[str, Any]:
    require_internal(request, "inference")
    stages = _medlog_stages(body)
    try:
        run_id = uuid.UUID(body.run_id)
        session_id = uuid.UUID(body.session_id) if body.session_id else None
    except ValueError:
        raise SafeError("validation_error", "Gönderilen bilgiler geçersiz.", status_code=422) from None
    try:
        async with tx(request) as db:
            created = False
            for stage in stages:
                done = stage != "requested" or len(stages) == 1
                row, made = await medlog.write(
                    db,
                    MedlogEntry(
                        run_id=run_id,
                        lane=body.lane,
                        stage=stage,
                        model_id=body.model_id,
                        model_version=body.model_version,
                        input_ref=body.input_ref,
                        output_ref=body.output_ref if done else None,
                        schema_valid=body.schema_valid if stage == "validated" or body.stage else None,
                        latency_ms=body.latency_ms if done else None,
                        session_id=session_id,
                    ),
                )
                created = created or made
            if "validated" in stages:
                await medlog.apply_pending(db, run_id)
            return {"id": row.id, "hash": row.hash, "created": created, "stages": stages}
    except MedlogConflict:
        raise SafeError("medlog_conflict", "Kayıt zaten farklı içerikle yazılmış.", status_code=409) from None


@router.get("/ops/funnel")
async def ops_funnel(request: Request, range: Range = "day") -> dict[str, Any]:  # noqa: A002
    require_internal(request, "ops")
    async with tx(request) as db:
        return ops_service.envelope("event_store", await ops_service.funnel(db, range))


@router.get("/ops/durations")
async def ops_durations(request: Request, range: Range = "day") -> dict[str, Any]:  # noqa: A002
    require_internal(request, "ops")
    async with tx(request) as db:
        return ops_service.envelope("event_store", await ops_service.durations(db, range))


def _window(start: datetime | None, end: datetime | None) -> tuple[datetime, datetime]:
    end = end or utcnow()
    start = start or end - timedelta(days=1)
    if start >= end or end - start > timedelta(days=200):
        raise SafeError("validation_error", "Gönderilen bilgiler geçersiz.", status_code=422)
    return start, end


@router.get("/ops/fatigue")
async def ops_fatigue(
    request: Request, start: datetime | None = None, end: datetime | None = None
) -> dict[str, Any]:
    require_internal(request, "ops")
    window = _window(start, end)
    async with tx(request) as db:
        return await ops_service.fatigue_view(db, *window)


@router.get("/ops/safety")
async def ops_safety(
    request: Request,
    start: datetime | None = None,
    end: datetime | None = None,
    today_start: datetime | None = None,
) -> dict[str, Any]:
    require_internal(request, "ops")
    s, e = _window(start, end)
    async with tx(request) as db:
        return await ops_service.safety_view(db, s, e, today_start or e - timedelta(days=1))


@router.get("/medlog/{run_id}")
async def medlog_record(run_id: uuid.UUID, request: Request) -> dict[str, Any]:
    require_internal(request, "ops")
    async with tx(request) as db:
        record = await ops_service.medlog_record(db, run_id)
    if record is None:
        raise SafeError("not_found", "Kayıt bulunamadı.", status_code=404)
    return record


@router.get("/ops/red")
async def ops_red(request: Request, range: Range = "day") -> dict[str, Any]:  # noqa: A002
    require_internal(request, "ops")
    async with tx(request) as db:
        return ops_service.envelope("event_store", await ops_service.red_events(db, range))


@router.get("/ops/medlog")
async def ops_medlog(
    request: Request,
    range: Range = "day",  # noqa: A002
    lane: Literal["ranker", "planner", "extraction", "summary", "stt", "triage", "voice_anonymise"]
    | None = None,
    run_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    require_internal(request, "ops")
    async with tx(request) as db:
        return ops_service.envelope("medlog", await ops_service.medlog_stats(db, range, lane, run_id))


@router.get("/ops/access")
async def ops_access(request: Request) -> dict[str, Any]:
    """Ops realm accounts for the access review (Keycloak admin API); ids, roles and login times."""
    require_internal(request, "ops")
    svc = services(request)
    try:
        accounts = await svc.credentials.accounts(svc.settings.ops_inactivity_days)
    except CredentialLookupError as exc:
        raise SafeError(
            "auth_unavailable",
            f"Kimlik sağlayıcısının yönetim arayüzü yanıt vermedi ({_admin_reason_tr(exc.reason)}).",
            status_code=503,
            retryable=True,
            ids={"source": "keycloak_admin", "reason": exc.reason},
        ) from exc
    realms = [{"realm": svc.credentials.realm, "accounts": accounts}]
    return {"realms": realms, "inactivity_days": svc.settings.ops_inactivity_days}


def _admin_reason_tr(reason: str) -> str:
    if reason == "unreachable":
        return "bağlantı kurulamadı"
    if reason == "bad_response":
        return "yanıt okunamadı"
    status = reason.rsplit("_", 1)[-1]
    return f"giriş anahtarı alınamadı, {status}" if reason.startswith("token_") else status


@router.get("/ops/data-access")
async def ops_data_access(request: Request, range: Range = "day") -> dict[str, Any]:  # noqa: A002
    require_internal(request, "ops")
    async with tx(request) as db:
        return ops_service.envelope("event_store", await ops_service.access_log(db, range))


@router.get("/ops/chains")
async def ops_chains(request: Request) -> dict[str, Any]:
    require_internal(request, "ops")
    settings = services(request).settings
    async with tx(request) as db:
        walked = {
            medlog.CHAIN: await medlog.verify(db),
            audit.ADMIN: await audit.verify(db, audit.ADMIN),
            audit.DATA_ACCESS: await audit.verify(db, audit.DATA_ACCESS),
        }
        data: dict[str, Any] = {name: report.as_dict() for name, report in walked.items()}
        # Daily chain-head checkpoints checked against the chains, and the latest one's qualified time-stamp.
        report = await checkpoints.verify(db, tsa_configured=settings.tsa is not None, walked=walked)
        data["checkpoints"] = report.as_dict()
    return ops_service.envelope("event_store", data)


@router.get("/settings")
async def runtime_settings(request: Request) -> dict[str, Any]:
    """Every runtime setting with its value now (``settings_registry``); no secrets. The inference
    service pulls this and applies a change with no restart."""
    require_internal(request, "inference", "ops")
    async with tx(request) as db:
        return (await settings_store.snapshot(db)).as_dict()


@router.get("/icd/active")
async def icd_active(request: Request) -> dict[str, Any]:
    """The ICD table version in use (activated in the admin panel): its name, the sha256 of its manifest
    and its files. The inference service pulls this and fetches a version it does not hold yet."""
    require_internal(request, "inference", "ops")
    async with tx(request) as db:
        return await icd_admin.descriptor(db, services(request).settings)


@router.get("/icd/files/{version}/{name}")
async def icd_file(version: str, name: str, request: Request) -> Response:
    require_internal(request, "inference")
    async with tx(request) as db:
        data = await icd_admin.file_of(db, services(request).settings, version, name)
    if data is None:
        raise icd_admin.not_found()
    return Response(data, media_type="application/octet-stream", headers={"Cache-Control": "no-store"})


@router.get("/ops/models")
async def ops_models(request: Request) -> list[dict[str, Any]]:
    require_internal(request, "ops")
    async with tx(request) as db:
        return await ops_service.list_models(db)


@router.get("/ops/packs")
async def ops_packs(request: Request) -> list[dict[str, Any]]:
    require_internal(request, "ops")
    async with tx(request) as db:
        return await ops_service.packs_view(db, services(request).registry)


@router.get("/ops/packs/{pack_id}/diff")
async def ops_pack_diff(pack_id: str, request: Request) -> dict[str, Any]:
    require_internal(request, "ops")
    diff = await ops_service.pack_diff(services(request).registry, pack_id)
    if diff is None:
        raise SafeError("not_found", "Paket bulunamadı.", status_code=404)
    return diff


@router.get("/ops/voice/evals/hb-c10")
async def ops_voice_eval(request: Request) -> dict[str, Any]:
    """HB-C10 STT evaluations are produced by the voice pipeline, not recorded by the API: empty."""
    require_internal(request, "ops")
    return {}


@router.get("/ops/voice/build-jobs")
async def ops_voice_build_jobs(request: Request) -> list[dict[str, Any]]:
    """Clip build jobs run in services/inference; the API records none."""
    require_internal(request, "ops")
    return []


async def _research_audit(
    db: Any, who: Any, action: str, target_type: str, target_id: str, details: dict[str, Any] | None = None
) -> None:
    await audit.write(
        db,
        audit.DATA_ACCESS,
        actor_sub=who.sub,
        actor_realm=who.realm,
        action=action,
        target_type=target_type,
        target_id=target_id,
        details=details,
    )


async def _readable_research(db: Any, request: Request, research_id: uuid.UUID) -> research_corpus.Item:
    corpus = await research_corpus.load(db, services(request).storage, utcnow().date())
    item = research_corpus.readable(corpus, research_id)
    if item is None:
        raise SafeError("not_found", "Kayıt bulunamadı.", status_code=404)
    if item is False:
        raise SafeError(
            "research_consent_unverified",
            "Bu kaydın araştırma onayı doğrulanamadı; kayıt gösterilmez.",
            status_code=409,
        )
    return item


@router.get("/ops/research")
async def ops_research(request: Request) -> dict[str, Any]:
    """The research corpus: counts, per-record metadata (no transcript, no audio) and the consent check.
    Every view is attributed to the ops user and audited."""
    require_internal(request, "ops")
    who = await principal(request, "ops", *OPS_ROLES)
    svc = services(request)
    today = utcnow().date()
    async with tx(request) as db:
        corpus = await research_corpus.load(db, svc.storage, today)
        data = research_corpus.view(corpus, svc.settings, today)
        await _research_audit(
            db,
            who,
            "research.corpus_viewed",
            "research_corpus",
            "research",
            {"records": data["totals"]["records"], "errors": len(data["errors"])},
        )
    return ops_service.envelope("event_store", data)


@router.get("/ops/research/{research_id}/transcript")
async def ops_research_transcript(research_id: uuid.UUID, request: Request) -> dict[str, Any]:
    require_internal(request, "ops")
    who = await principal(request, "ops", *RESEARCH_READER)
    async with tx(request) as db:
        item = await _readable_research(db, request, research_id)
        await _research_audit(db, who, "research.transcript_viewed", "research_record", str(research_id))
    return research_corpus.transcript(item)


@router.get("/ops/research/{research_id}/audio/{clip}")
async def ops_research_audio(research_id: uuid.UUID, clip: str, request: Request) -> Response:
    """One voice-converted clip (never raw audio: only ``audio/NNN.mp3`` and ``passage/audio.mp3``)."""
    require_internal(request, "ops")
    who = await principal(request, "ops", *RESEARCH_READER)
    if not research_corpus.CLIP.match(clip):
        raise SafeError("not_found", "Kayıt bulunamadı.", status_code=404)
    async with tx(request) as db:
        item = await _readable_research(db, request, research_id)
        found = research_corpus.clip_key(item, clip)
        if found is None:
            raise SafeError("not_found", "Kayıt bulunamadı.", status_code=404)
        key, label = found
        data = await services(request).storage.get(key)
        await _research_audit(
            db, who, "research.audio_played", "research_record", str(research_id), {"clip": label}
        )
    return Response(data, media_type="audio/mpeg", headers={"Cache-Control": "no-store"})


class ResearchBatchBody(BaseModel):
    """Either ``research_ids`` or both dates. The list bound only keeps the request small; the
    operator-facing limit is ``research_batch_max_records``."""

    research_ids: list[uuid.UUID] | None = Field(default=None, max_length=5000)
    date_from: date | None = None
    date_to: date | None = None


def _batch_selection(body: ResearchBatchBody) -> research_batch.Selection:
    has_range = body.date_from is not None or body.date_to is not None
    if body.research_ids and has_range:
        raise SafeError(
            "validation_error",
            "Kayıt listesi ya da tarih aralığı verin; ikisi birlikte olmaz.",
            status_code=422,
        )
    if body.research_ids:
        return research_batch.Selection("ids", requested=len(set(body.research_ids)))
    if not has_range:
        raise SafeError(
            "research_batch_empty",
            "İndirilecek kayıt seçilmedi. Kayıt seçin ya da tarih aralığı verin.",
            status_code=422,
        )
    if body.date_from is None or body.date_to is None or body.date_from > body.date_to:
        raise SafeError(
            "validation_error", "Tarih aralığının başlangıcı ve bitişi sırasıyla verilmeli.", status_code=422
        )
    return research_batch.Selection("date_range", date_from=body.date_from, date_to=body.date_to)


@router.post("/ops/research/batch")
async def ops_research_batch(body: ResearchBatchBody, request: Request) -> StreamingResponse:
    """Many records as one ZIP archive (voice-converted clips, anonymised transcript chunks, manifest).
    The access rule of a single read; one ``research.batch_downloaded`` entry lists what is included."""
    require_internal(request, "ops")
    who = await principal(request, "ops", *RESEARCH_READER)
    selection = _batch_selection(body)
    svc = services(request)
    now = utcnow()
    limit = svc.settings.research_batch_max_records
    async with tx(request) as db:
        corpus = await research_corpus.load(db, svc.storage, now.date())
        unverified = SafeError(
            "research_consent_unverified",
            "Araştırma onayı doğrulanamayan kayıt var; toplu indirme yapılamaz.",
            status_code=409,
        )
        if corpus.blocked:
            raise unverified
        if selection.mode == "ids":
            found = [research_corpus.readable(corpus, rid) for rid in dict.fromkeys(body.research_ids or [])]
            if any(item is None for item in found):
                raise SafeError("not_found", "Seçilen kayıtlardan biri bulunamadı.", status_code=404)
            if any(item is False for item in found):
                raise unverified
            items = [item for item in found if isinstance(item, research_corpus.Item)]
        else:
            # as in the listing: a record with an error, or still being built, is not served
            items = [
                item
                for item in corpus.items
                if not item.errors
                and item.record is not None
                and body.date_from <= item.row.created_at <= body.date_to  # type: ignore[operator]
            ]
        rows = sorted((item.row for item in items), key=lambda r: (r.created_at, str(r.research_id)))
        if not rows:
            raise SafeError(
                "research_batch_empty", "Seçilen aralıkta indirilebilecek kayıt yok.", status_code=422
            )
        if len(rows) > limit:
            raise SafeError(
                "research_batch_too_large",
                f"Tek seferde en çok {limit} kayıt indirilebilir; seçiminizde {len(rows)} kayıt var. "
                "Seçimi ya da tarih aralığını daraltın.",
                status_code=413,
            )
        included = research_batch.included(rows)
        details: dict[str, Any] = {"mode": selection.mode}
        if selection.mode == "date_range":
            details |= {k: v for k, v in selection.as_dict().items() if k != "mode"}
        details |= {
            "records": len(rows),
            "audio_clips": sum(len(i["clips"]) for i in included),
            "included": included,
        }
        await _research_audit(db, who, "research.batch_downloaded", "research_corpus", "research", details)
        for row in rows:
            db.expunge(row)  # read after the transaction, while the archive is written
    name = f"onvizit-arastirma-{now:%Y%m%d-%H%M%S}.zip"
    return StreamingResponse(
        research_batch.stream(svc.storage, rows, selection, now),
        media_type="application/zip",
        headers={"Cache-Control": "no-store", "Content-Disposition": f'attachment; filename="{name}"'},
    )


@router.post("/ops/audit", status_code=201)
async def ops_audit(body: AuditBody, request: Request) -> dict[str, Any]:
    """Operator actions performed elsewhere (e.g. GPU warm/terminate via services/metrics)."""
    require_internal(request, "ops")
    who = await principal(request, "ops", *OPS_ROLES)
    async with tx(request) as db:
        row = await audit.write(
            db,
            audit.ADMIN,
            actor_sub=who.sub,
            actor_realm=who.realm,
            action=body.action,
            target_type="ops",
            target_id=body.target,
            details={"actor": who.assertion()},
        )
        return {"id": row.id, "hash": row.hash}


@router.post("/ops/actions", status_code=202)
async def ops_request_action(body: ActionBody, request: Request) -> dict[str, Any]:
    require_internal(request, "ops")
    if body.kind == "model.update":
        who = await strong_ops_principal(request, *OPERATOR)
        if body.target not in MODEL_LANES:
            raise SafeError("validation_error", "Gönderilen bilgiler geçersiz.", status_code=422)
        payload = _validated(ModelPut, body.payload)
    elif body.kind in ("gpu.policy", "stats.reset"):
        who = await strong_ops_principal(request, *OPERATOR)
        targets = ops_control.STATS_GROUPS if body.kind == "stats.reset" else (ops_control.GPU_TARGET,)
        if body.target not in targets:
            raise SafeError("validation_error", "Gönderilen bilgiler geçersiz.", status_code=422)
        payload = _validated(GpuPolicyPayload if body.kind == "gpu.policy" else EmptyPayload, body.payload)
        if body.kind == "gpu.policy":
            async with tx(request) as db:
                payload["estimate"] = await ops_control.estimate(db, payload, utcnow())
    else:
        who = await strong_ops_principal(request, *PROMOTE)
        if not PACK_ID.match(body.target):
            raise SafeError("validation_error", "Gönderilen bilgiler geçersiz.", status_code=422)
        payload = _validated(PackPromotePayload, body.payload)
    async with tx(request) as db:
        return await ops_service.request_action(
            db, who, body.kind, body.target, payload, services(request).settings.four_eyes_minutes
        )


@router.get("/ops/actions/pending")
async def ops_pending(request: Request) -> list[dict[str, Any]]:
    require_internal(request, "ops")
    async with tx(request) as db:
        return await ops_service.pending_list(db)


@router.post("/ops/actions/{action_id}/approve")
async def ops_approve(action_id: uuid.UUID, request: Request) -> dict[str, Any]:
    require_internal(request, "ops")
    who = await strong_ops_principal(request, *APPROVERS)
    async with tx(request) as db:
        result = await ops_service.approve_action(db, action_id, who, services(request).provider_keys)
    if result.get("error") == "expired":
        raise SafeError("action_expired", "Onay süresi doldu.", status_code=410)
    return result


def _validated(model: type[BaseModel], payload: dict[str, Any]) -> dict[str, Any]:
    try:
        return model.model_validate(payload).model_dump(mode="json")
    except ValidationError:
        raise SafeError("validation_error", "Gönderilen bilgiler geçersiz.", status_code=422) from None


# ---------------------------------------------------------------- ops control: model lines, usage, GPU


@router.post("/models/lines", status_code=201)
async def register_model_lines(body: ModelLinesBody, request: Request) -> dict[str, Any]:
    """services/inference registers the lines it is configured with at startup (hosts only)."""
    require_internal(request, "inference")
    async with tx(request) as db:
        count = await ops_control.register_lines(db, [line.model_dump() for line in body.lines], utcnow())
    return {"registered": count}


@router.post("/usage", status_code=201)
async def post_usage(body: UsageBody, request: Request) -> dict[str, Any]:
    """Per-call usage: text-to-speech, and one row per model call from the inference model pool.
    Counts and closed-set codes only, no text."""
    require_internal(request, "inference")
    now = utcnow()
    if any(not now - timedelta(days=7) <= e.at <= now + timedelta(minutes=5) for e in body.events):
        raise SafeError("validation_error", "Gönderilen bilgiler geçersiz.", status_code=422)
    async with tx(request) as db:
        count = await ops_control.record_usage(db, [e.model_dump() for e in body.events])
    return {"recorded": count}


@router.post("/gpu/usage", status_code=201)
async def post_gpu_usage(body: GpuUsageBody, request: Request) -> dict[str, Any]:
    """A GPU runtime/cost delta from the controller (idempotent on report_id)."""
    require_internal(request, "inference")
    async with tx(request) as db:
        created = await ops_control.record_gpu_usage(db, body.model_dump(), utcnow())
    return {"created": created}


@router.get("/gpu/policy")
async def gpu_policy(request: Request) -> dict[str, Any]:
    """The panel's GPU schedule, idle minutes, daily cost cap and a pending start/stop command."""
    require_internal(request, "inference")
    async with tx(request) as db:
        return await ops_control.controller_policy(db, utcnow())


@router.post("/gpu/commands/{command_id}/applied")
async def gpu_command_applied(
    command_id: uuid.UUID, body: GpuCommandApplied, request: Request
) -> dict[str, Any]:
    require_internal(request, "inference")
    async with tx(request) as db:
        if not await ops_control.mark_command_applied(db, command_id, body.outcome, utcnow()):
            raise SafeError("not_found", "Kayıt bulunamadı.", status_code=404)
        await audit.write(
            db,
            audit.ADMIN,
            actor_sub="onvizit-inference",
            actor_realm="service",
            action="gpu.command_applied",
            target_type="gpu_command",
            target_id=str(command_id),
            details={"outcome": body.outcome},
        )
    return {"applied": True}


@router.get("/ops/model-lines")
async def ops_model_lines(request: Request) -> dict[str, Any]:
    require_internal(request, "ops")
    async with tx(request) as db:
        return ops_service.envelope("event_store", await ops_control.lines_view(db, utcnow()))


@router.get("/ops/gpu/usage")
async def ops_gpu_usage(request: Request) -> dict[str, Any]:
    require_internal(request, "ops")
    async with tx(request) as db:
        return ops_service.envelope("event_store", await ops_control.gpu_usage_view(db, utcnow()))


@router.get("/ops/voice/usage")
async def ops_voice_usage(request: Request) -> dict[str, Any]:
    require_internal(request, "ops")
    async with tx(request) as db:
        return ops_service.envelope("event_store", await ops_control.voice_usage_view(db, utcnow()))


@router.get("/ops/stats/resets")
async def ops_stats_resets(request: Request) -> dict[str, Any]:
    require_internal(request, "ops")
    async with tx(request) as db:
        return ops_service.envelope("event_store", await ops_control.baselines(db))


# ---------------------------------------------------------------- ops control: provider API keys

Provider = Literal["elevenlabs", "llm", "lambda", "glitchtip"]


@router.get("/ops/secrets")
async def ops_secrets(request: Request) -> dict[str, Any]:
    """Set / not set, version, update time, fingerprint and who set it. Never a key."""
    require_internal(request, "ops")
    store = services(request).provider_keys
    async with tx(request) as db:
        setters = await ops_service.secret_setters(db)
    rows = []
    for name in PROVIDER_KEYS:
        status: dict[str, Any] = {"set": None, "version": None, "updated_at": None, "fingerprint": None}
        error = None
        if store is None:
            error = "secret_store_unavailable"
        else:
            try:
                status = await store.status(name)
            except SecretStoreError:
                error = "secret_store_unavailable"
        rows.append({"provider": name, **status, "set_by": setters.get(name), "error": error})
    return ops_service.envelope("openbao", {"providers": rows})


@router.post("/ops/gpu/{kind}", status_code=202)
async def ops_gpu_command(kind: Literal["start", "stop"], request: Request) -> dict[str, Any]:
    """ "Şimdi başlat" / "Şimdi kapat": one ops admin alone (owner decision 2026-12-14), audited with
    who, when and the estimated cost; a start is refused once today's spend reaches the daily cap."""
    require_internal(request, "ops")
    who = await strong_ops_principal(request, *OPERATOR)
    async with tx(request) as db:
        try:
            result = await ops_control.issue_command(db, kind, who.sub, utcnow())
        except ops_control.CostCapReachedError as exc:
            raise SafeError(
                "daily_cost_cap_reached",
                "Günlük maliyet sınırına ulaşıldı; GPU bugün başlatılamaz.",
                status_code=409,
            ) from exc
        await audit.write(
            db,
            audit.ADMIN,
            actor_sub=who.sub,
            actor_realm=who.realm,
            action=f"gpu.{kind}",
            target_type="ops",
            target_id=ops_control.GPU_TARGET,
            details={
                "actor": who.assertion(),
                "command_id": result["command_id"],
                "estimate": result["estimate"],
            },
        )
        return result


@router.post("/ops/secrets/{provider}", status_code=202)
async def ops_request_secret(provider: Provider, body: SecretBody, request: Request) -> dict[str, Any]:
    """Four-eyes key change: the key is staged in OpenBao (never Postgres) until a second operator
    with a different security key approves; the pending action holds its fingerprint only."""
    require_internal(request, "ops")
    who = await strong_ops_principal(request, *OPERATOR)
    store = services(request).provider_keys
    if store is None:
        raise SafeError("secret_store_unavailable", "Anahtar deposuna ulaşılamıyor.", status_code=503)
    value = body.value.get_secret_value().strip()
    if len(value) < 8 or any(ch.isspace() for ch in value):
        raise SafeError("validation_error", "Gönderilen bilgiler geçersiz.", status_code=422)
    async with tx(request) as db:
        action = await ops_service.request_action(
            db,
            who,
            "secret.rotate",
            provider,
            {"fingerprint": fingerprint(value)},
            services(request).settings.four_eyes_minutes,
        )
        try:
            await store.stage(uuid.UUID(action["action_id"]), value)
        except SecretStoreError:
            raise SafeError(
                "secret_store_unavailable", "Anahtar deposuna yazılamadı.", status_code=502, retryable=True
            ) from None
    return action
