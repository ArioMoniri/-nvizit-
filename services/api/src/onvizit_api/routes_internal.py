"""Service-to-service endpoints: inference (models, MEDLOG) and the ops metrics service."""

from __future__ import annotations

import uuid
from typing import Any, Literal

from fastapi import APIRouter, Request
from onvizit_obs import SafeError

from onvizit_api import audit, medlog, ops_service
from onvizit_api.deps import principal, require_internal, services, tx
from onvizit_api.medlog import MedlogConflict, MedlogEntry
from onvizit_api.schemas import MedlogBody, ModelPut, PackPromoteBody

router = APIRouter(prefix="/internal", tags=["internal"])
Range = Literal["day", "week", "month", "6m"]
OPS_READ = ("ops_viewer", "ops_admin")
OPS_ADMIN = ("ops_admin",)


@router.get("/models")
async def models_for_inference(request: Request) -> list[dict[str, Any]]:
    require_internal(request)
    async with tx(request) as db:
        return await ops_service.list_models(db)


@router.post("/medlog", status_code=201)
async def post_medlog(body: MedlogBody, request: Request) -> dict[str, Any]:
    require_internal(request)
    try:
        entry = MedlogEntry(
            run_id=uuid.UUID(body.run_id),
            lane=body.lane,
            stage=body.stage,
            model_id=body.model_id,
            model_version=body.model_version,
            input_ref=body.input_ref,
            output_ref=body.output_ref,
            schema_valid=body.schema_valid,
            latency_ms=body.latency_ms,
            session_id=uuid.UUID(body.session_id) if body.session_id else None,
        )
    except ValueError:
        raise SafeError("validation_error", "Gönderilen bilgiler geçersiz.", status_code=422) from None
    try:
        async with tx(request) as db:
            row, created = await medlog.write(db, entry)
            return {"id": row.id, "hash": row.hash, "created": created}
    except MedlogConflict:
        raise SafeError("medlog_conflict", "Kayıt zaten farklı içerikle yazılmış.", status_code=409) from None


@router.get("/ops/funnel")
async def ops_funnel(request: Request, range: Range = "day") -> dict[str, Any]:  # noqa: A002
    require_internal(request)
    async with tx(request) as db:
        return ops_service.envelope("event_store", await ops_service.funnel(db, range))


@router.get("/ops/durations")
async def ops_durations(request: Request, range: Range = "day") -> dict[str, Any]:  # noqa: A002
    require_internal(request)
    async with tx(request) as db:
        return ops_service.envelope("event_store", await ops_service.durations(db, range))


@router.get("/ops/fatigue")
async def ops_fatigue(request: Request, range: Range = "day") -> dict[str, Any]:  # noqa: A002
    require_internal(request)
    async with tx(request) as db:
        return ops_service.envelope("event_store", await ops_service.fatigue(db, range))


@router.get("/ops/red")
async def ops_red(request: Request, range: Range = "day") -> dict[str, Any]:  # noqa: A002
    require_internal(request)
    async with tx(request) as db:
        return ops_service.envelope("event_store", await ops_service.red_events(db, range))


@router.get("/ops/medlog")
async def ops_medlog(
    request: Request,
    range: Range = "day",  # noqa: A002
    lane: Literal["ranker", "planner", "extraction", "summary", "stt", "triage"] | None = None,
    run_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    require_internal(request)
    async with tx(request) as db:
        return ops_service.envelope("medlog", await ops_service.medlog_stats(db, range, lane, run_id))


@router.get("/ops/access")
async def ops_access(request: Request, range: Range = "day") -> dict[str, Any]:  # noqa: A002
    require_internal(request)
    async with tx(request) as db:
        return ops_service.envelope("event_store", await ops_service.access_log(db, range))


@router.get("/ops/chains")
async def ops_chains(request: Request) -> dict[str, Any]:
    require_internal(request)
    async with tx(request) as db:
        data = {
            "medlog": (await medlog.verify(db)).as_dict(),
            audit.ADMIN: (await audit.verify(db, audit.ADMIN)).as_dict(),
            audit.DATA_ACCESS: (await audit.verify(db, audit.DATA_ACCESS)).as_dict(),
        }
    return ops_service.envelope("event_store", data)


@router.get("/ops/models")
async def ops_models(request: Request) -> dict[str, Any]:
    require_internal(request)
    async with tx(request) as db:
        return ops_service.envelope("event_store", await ops_service.list_models(db))


@router.put("/ops/models/{lane}", status_code=202)
async def ops_put_model(
    lane: Literal["ranker", "planner", "extraction", "summary", "stt"], body: ModelPut, request: Request
) -> dict[str, Any]:
    require_internal(request)
    who = await principal(request, "ops", *OPS_ADMIN)
    async with tx(request) as db:
        return await ops_service.request_action(
            db, who, "model.put", lane, body.model_dump(), services(request).settings.four_eyes_minutes
        )


@router.get("/ops/packs")
async def ops_packs(request: Request) -> dict[str, Any]:
    require_internal(request)
    async with tx(request) as db:
        return ops_service.envelope("event_store", await ops_service.packs(db))


@router.post("/ops/packs/{department}/promote", status_code=202)
async def ops_promote_pack(department: str, body: PackPromoteBody, request: Request) -> dict[str, Any]:
    require_internal(request)
    who = await principal(request, "ops", *OPS_ADMIN)
    async with tx(request) as db:
        return await ops_service.request_action(
            db,
            who,
            "pack.promote",
            department,
            body.model_dump(),
            services(request).settings.four_eyes_minutes,
        )


@router.post("/ops/exports/{session_id}/request", status_code=202)
async def ops_request_export(session_id: uuid.UUID, request: Request) -> dict[str, Any]:
    require_internal(request)
    who = await principal(request, "ops", *OPS_ADMIN)
    async with tx(request) as db:
        return await ops_service.request_action(
            db, who, "export.fhir", str(session_id), {}, services(request).settings.four_eyes_minutes
        )


@router.get("/ops/actions/pending")
async def ops_pending(request: Request) -> dict[str, Any]:
    require_internal(request)
    async with tx(request) as db:
        return ops_service.envelope("event_store", await ops_service.pending_actions(db))


@router.post("/ops/actions/{action_id}/approve")
async def ops_approve(action_id: uuid.UUID, request: Request) -> dict[str, Any]:
    require_internal(request)
    who = await principal(request, "ops", *OPS_ADMIN)
    async with tx(request) as db:
        result = await ops_service.approve_action(
            db, action_id, who, services(request).settings.export_grant_minutes
        )
    if result.get("error") == "expired":
        raise SafeError("action_expired", "Onay süresi doldu.", status_code=410)
    return result
