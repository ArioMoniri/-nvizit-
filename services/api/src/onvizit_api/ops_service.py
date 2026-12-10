"""Ops-facing reads from projections/MEDLOG/audit, model registry and four-eyes pending actions."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from onvizit_obs import SafeError
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api import audit, medlog
from onvizit_api.auth import Principal
from onvizit_api.canonical import iso, utcnow
from onvizit_api.ids import uuid7
from onvizit_api.metrics import PENDING_ACTIONS
from onvizit_api.models import (
    AuditRecord,
    ExportGrant,
    MedlogRecord,
    ModelRegistryEntry,
    PackPromotion,
    PendingAction,
    SessionProjection,
)
from onvizit_api.projections import SCREEN_ORDER

RANGES = {
    "day": timedelta(days=1),
    "week": timedelta(days=7),
    "month": timedelta(days=30),
    "6m": timedelta(days=182),
}
ACTION_KINDS = ("model.put", "pack.promote", "export.fhir")


def since(range_: str) -> datetime:
    return utcnow() - RANGES[range_]


def envelope(source: str, data: Any) -> dict[str, Any]:
    return {"source": source, "updated_at": iso(utcnow()), "data": data}


async def funnel(db: AsyncSession, range_: str) -> dict[str, Any]:
    rows = (
        await db.execute(
            select(SessionProjection.furthest_screen, func.count())
            .where(SessionProjection.started_at >= since(range_))
            .group_by(SessionProjection.furthest_screen)
        )
    ).all()
    reached = dict.fromkeys(SCREEN_ORDER, 0)
    for screen, count in rows:
        idx = SCREEN_ORDER.index(screen) if screen in SCREEN_ORDER else -1
        for s in SCREEN_ORDER[: idx + 1]:
            if s == "red" and screen != "red":
                continue
            reached[s] += count
    statuses = dict(
        (
            await db.execute(
                select(SessionProjection.status, func.count())
                .where(SessionProjection.started_at >= since(range_))
                .group_by(SessionProjection.status)
            )
        ).all()
    )
    return {"reached": [{"screen": s, "sessions": reached[s]} for s in SCREEN_ORDER], "status": statuses}


async def durations(db: AsyncSession, range_: str) -> dict[str, Any] | None:
    secs = func.extract("epoch", SessionProjection.completed_at - SessionProjection.started_at)
    row = (
        await db.execute(
            select(
                func.count(),
                func.avg(secs),
                func.percentile_cont(0.5).within_group(secs),
                func.percentile_cont(0.9).within_group(secs),
            ).where(
                SessionProjection.completed_at.is_not(None), SessionProjection.started_at >= since(range_)
            )
        )
    ).one()
    if not row[0]:
        return None
    return {"completed": row[0], "mean_s": float(row[1]), "p50_s": float(row[2]), "p90_s": float(row[3])}


async def fatigue(db: AsyncSession, range_: str) -> dict[str, Any]:
    total, early = (
        await db.execute(
            select(
                func.count(),
                func.coalesce(func.sum(case((SessionProjection.finish_early, 1), else_=0)), 0),
            ).where(SessionProjection.started_at >= since(range_))
        )
    ).one()
    return {"sessions": total, "finish_early": int(early), "rate": (int(early) / total) if total else None}


async def red_events(db: AsyncSession, range_: str) -> list[dict[str, Any]]:
    rows = (
        await db.execute(
            select(SessionProjection.department, func.count())
            .where(SessionProjection.red.is_(True), SessionProjection.started_at >= since(range_))
            .group_by(SessionProjection.department)
            .order_by(SessionProjection.department)
        )
    ).all()
    return [{"department": d, "sessions": c} for d, c in rows]


async def medlog_stats(db: AsyncSession, range_: str, lane: str | None, run_id: uuid.UUID | None) -> Any:
    if run_id is not None:
        rows = (
            await db.execute(
                select(MedlogRecord).where(MedlogRecord.run_id == run_id).order_by(MedlogRecord.id)
            )
        ).scalars()
        return [medlog.record_body(r) | {"hash": r.hash} for r in rows]
    q = (
        select(
            MedlogRecord.lane,
            MedlogRecord.stage,
            func.count(),
            func.avg(MedlogRecord.latency_ms),
            func.avg(
                case((MedlogRecord.schema_valid.is_(True), 1.0), (MedlogRecord.schema_valid.is_(False), 0.0))
            ),
        )
        .where(MedlogRecord.created_at >= since(range_))
        .group_by(MedlogRecord.lane, MedlogRecord.stage)
    )
    if lane:
        q = q.where(MedlogRecord.lane == lane)
    out: dict[str, dict[str, Any]] = {}
    for ln, stage, count, latency, valid in (await db.execute(q)).all():
        lane_stats = out.setdefault(
            ln, {"lane": ln, "stages": {}, "mean_latency_ms": None, "schema_valid_rate": None}
        )
        lane_stats["stages"][stage] = count
        if stage == "responded" and latency is not None:
            lane_stats["mean_latency_ms"] = float(latency)
        if stage == "validated" and valid is not None:
            lane_stats["schema_valid_rate"] = float(valid)
    return sorted(out.values(), key=lambda x: x["lane"])


async def access_log(db: AsyncSession, range_: str, limit: int = 200) -> list[dict[str, Any]]:
    rows = (
        await db.execute(
            select(AuditRecord)
            .where(AuditRecord.stream == audit.DATA_ACCESS, AuditRecord.at >= since(range_))
            .order_by(AuditRecord.id.desc())
            .limit(limit)
        )
    ).scalars()
    return [audit.record_body(r) | {"id": r.id} for r in rows]


def model_dict(m: ModelRegistryEntry) -> dict[str, Any]:
    return {
        "lane": m.lane,
        "provider": m.provider,
        "endpoint": m.endpoint,
        "model": m.model,
        "timeout_ms": m.timeout_ms,
        "enabled": m.enabled,
        "updated_at": iso(m.updated_at),
        "updated_by": m.updated_by,
    }


async def list_models(db: AsyncSession) -> list[dict[str, Any]]:
    return [
        model_dict(m)
        for m in (await db.execute(select(ModelRegistryEntry).order_by(ModelRegistryEntry.lane))).scalars()
    ]


def action_dict(a: PendingAction) -> dict[str, Any]:
    return {
        "action_id": str(a.id),
        "kind": a.kind,
        "target": a.target,
        "payload": a.payload,
        "status": a.status,
        "requested_by": a.requested_by.get("sub"),
        "created_at": iso(a.created_at),
        "expires_at": iso(a.expires_at),
    }


async def request_action(
    db: AsyncSession, who: Principal, kind: str, target: str, payload: dict[str, Any], minutes: int
) -> dict[str, Any]:
    if kind not in ACTION_KINDS:
        raise ValueError(kind)
    if not who.credential_id:
        raise SafeError("authenticator_required", "Güçlü kimlik doğrulaması gerekiyor.", status_code=403)
    now = utcnow()
    action = PendingAction(
        id=uuid7(),
        kind=kind,
        target=target,
        payload=payload,
        requested_by=who.assertion(),
        status="pending",
        created_at=now,
        expires_at=now + timedelta(minutes=minutes),
    )
    db.add(action)
    await db.flush()
    await audit.write(
        db,
        audit.ADMIN,
        actor_sub=who.sub,
        actor_realm=who.realm,
        action="action.requested",
        target_type=kind,
        target_id=str(action.id),
        details={"target": target, "requester": who.assertion()},
    )
    PENDING_ACTIONS.labels(kind=kind, outcome="requested").inc()
    return action_dict(action)


async def pending_actions(db: AsyncSession) -> list[dict[str, Any]]:
    rows = (
        await db.execute(
            select(PendingAction)
            .where(PendingAction.status == "pending", PendingAction.expires_at > utcnow())
            .order_by(PendingAction.created_at)
        )
    ).scalars()
    return [action_dict(a) for a in rows]


def _distinct_authenticators(a: dict[str, Any], b: Principal) -> bool:
    if not a.get("credential_id") or not b.credential_id:
        return False
    return a["credential_id"] != b.credential_id


async def approve_action(
    db: AsyncSession, action_id: uuid.UUID, approver: Principal, grant_minutes: int
) -> dict[str, Any]:
    action = (
        await db.execute(select(PendingAction).where(PendingAction.id == action_id).with_for_update())
    ).scalar_one_or_none()
    if action is None:
        raise SafeError("action_not_found", "İşlem bulunamadı.", status_code=404)
    if action.status != "pending":
        raise SafeError("action_not_pending", "İşlem beklemede değil.", status_code=409)
    now = utcnow()
    if now > action.expires_at:
        action.status = "expired"
        action.decided_at = now
        PENDING_ACTIONS.labels(kind=action.kind, outcome="expired").inc()
        await audit.write(
            db,
            audit.ADMIN,
            actor_sub=approver.sub,
            actor_realm=approver.realm,
            action="action.expired",
            target_type=action.kind,
            target_id=str(action.id),
        )
        return action_dict(action) | {"error": "expired"}
    if approver.sub == action.requested_by.get("sub"):
        PENDING_ACTIONS.labels(kind=action.kind, outcome="rejected_same_user").inc()
        raise SafeError("four_eyes_same_user", "Onay farklı bir kullanıcıdan gelmelidir.", status_code=403)
    if not _distinct_authenticators(action.requested_by, approver):
        PENDING_ACTIONS.labels(kind=action.kind, outcome="rejected_same_authenticator").inc()
        raise SafeError(
            "four_eyes_same_authenticator", "Onay farklı bir doğrulayıcı ile yapılmalıdır.", status_code=403
        )
    await audit.write(
        db,
        audit.ADMIN,
        actor_sub=approver.sub,
        actor_realm=approver.realm,
        action="action.approved",
        target_type=action.kind,
        target_id=str(action.id),
        details={"requester": action.requested_by, "approver": approver.assertion()},
    )
    await _execute(db, action, now, grant_minutes)
    action.status = "executed"
    action.approved_by = approver.assertion()
    action.decided_at = now
    await audit.write(
        db,
        audit.ADMIN,
        actor_sub=approver.sub,
        actor_realm=approver.realm,
        action="action.executed",
        target_type=action.kind,
        target_id=str(action.id),
        details={"target": action.target},
    )
    PENDING_ACTIONS.labels(kind=action.kind, outcome="executed").inc()
    return action_dict(action)


async def _execute(db: AsyncSession, action: PendingAction, now: datetime, grant_minutes: int) -> None:
    p = action.payload
    if action.kind == "model.put":
        existing = await db.get(ModelRegistryEntry, action.target)
        values = {k: p[k] for k in ("provider", "endpoint", "model", "timeout_ms", "enabled")}
        if existing is None:
            db.add(
                ModelRegistryEntry(
                    lane=action.target, updated_at=now, updated_by=action.requested_by["sub"], **values
                )
            )
        else:
            for k, v in values.items():
                setattr(existing, k, v)
            existing.updated_at = now
            existing.updated_by = action.requested_by["sub"]
    elif action.kind == "pack.promote":
        db.add(
            PackPromotion(
                department=action.target, pack_hash=p["pack_hash"], action_id=action.id, promoted_at=now
            )
        )
    else:
        db.add(
            ExportGrant(
                id=uuid7(),
                session_id=uuid.UUID(action.target),
                grantee_sub=action.requested_by["sub"],
                basis="four_eyes",
                action_id=action.id,
                granted_at=now,
                expires_at=now + timedelta(minutes=grant_minutes),
            )
        )
    await db.flush()


async def active_export_grant(db: AsyncSession, session_id: uuid.UUID, sub: str) -> ExportGrant | None:
    return (
        await db.execute(
            select(ExportGrant)
            .where(
                ExportGrant.session_id == session_id,
                ExportGrant.grantee_sub == sub,
                ExportGrant.expires_at > utcnow(),
            )
            .limit(1)
        )
    ).scalar_one_or_none()


async def packs(db: AsyncSession) -> list[dict[str, Any]]:
    rows = (await db.execute(select(PackPromotion).order_by(PackPromotion.id.desc()))).scalars()
    return [
        {
            "department": r.department,
            "pack_hash": r.pack_hash,
            "action_id": str(r.action_id),
            "promoted_at": iso(r.promoted_at),
        }
        for r in rows
    ]
