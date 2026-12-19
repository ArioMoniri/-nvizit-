"""Ops-facing reads from projections/MEDLOG/audit, model registry and four-eyes pending actions."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from typing import Any

from onvizit_obs import SafeError
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api import audit, medlog, ops_control
from onvizit_api.auth import Principal
from onvizit_api.canonical import iso, utcnow
from onvizit_api.engine_adapter import departments_list, get
from onvizit_api.ids import uuid7
from onvizit_api.metrics import PENDING_ACTIONS
from onvizit_api.models import (
    AuditRecord,
    Event,
    MedlogRecord,
    ModelRegistryEntry,
    PackPromotion,
    PendingAction,
    SessionProjection,
)
from onvizit_api.projections import SCREEN_ORDER
from onvizit_api.vault import ProviderKeyStore, SecretStoreError

RANGES = {
    "day": timedelta(days=1),
    "week": timedelta(days=7),
    "month": timedelta(days=30),
    "6m": timedelta(days=182),
}
ACTION_KINDS = (
    "model.update",
    "pack.promote",
    "gpu.policy",
    "stats.reset",
    "secret.rotate",
)


def since(range_: str) -> datetime:
    return utcnow() - RANGES[range_]


def envelope(source: str, data: Any) -> dict[str, Any]:
    return {"source": source, "updated_at": iso(utcnow()), "data": data}


async def funnel(db: AsyncSession, range_: str) -> dict[str, Any]:
    baseline = await ops_control.baseline_at(db, "funnel")
    start = max(since(range_), baseline) if baseline else since(range_)
    rows = (
        await db.execute(
            select(SessionProjection.furthest_screen, func.count())
            .where(SessionProjection.started_at >= start)
            .group_by(SessionProjection.furthest_screen)
        )
    ).all()
    reached = dict.fromkeys(SCREEN_ORDER, 0)
    for screen, count in rows:
        idx = SCREEN_ORDER.index(screen) if screen in SCREEN_ORDER else -1
        for s in SCREEN_ORDER[: idx + 1]:
            if s in {"red_core", "red"} and screen != s:
                continue
            reached[s] += count
    statuses = dict(
        (
            await db.execute(
                select(SessionProjection.status, func.count())
                .where(SessionProjection.started_at >= start)
                .group_by(SessionProjection.status)
            )
        ).all()
    )
    return {
        "reached": [{"screen": s, "sessions": reached[s]} for s in SCREEN_ORDER],
        "status": statuses,
        "reset": (await ops_control.baselines(db))["funnel"],
    }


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
    db: AsyncSession, action_id: uuid.UUID, approver: Principal, provider_keys: ProviderKeyStore | None = None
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
        if action.kind == "secret.rotate" and provider_keys is not None:
            try:
                await provider_keys.discard(action.id)
            except SecretStoreError:
                # The staged copy stays in OpenBao under onvizit/pending/; nothing reads it.
                PENDING_ACTIONS.labels(kind=action.kind, outcome="discard_failed").inc()
        return action_dict(action) | {"error": "expired"}
    if not action.kind.startswith("pack.") and "platform_operator" not in approver.roles:
        raise SafeError("forbidden", "Bu işlemi yalnızca platform operatörü onaylayabilir.", status_code=403)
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
    await _execute(db, action, now, approver, provider_keys)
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


async def _execute(
    db: AsyncSession,
    action: PendingAction,
    now: datetime,
    approver: Principal,
    provider_keys: ProviderKeyStore | None,
) -> None:
    p = action.payload
    if action.kind == "secret.rotate":
        if provider_keys is None:
            raise SafeError("secret_store_unavailable", "Anahtar deposuna ulaşılamıyor.", status_code=503)
        try:
            await provider_keys.promote(action.id, action.target, str(p.get("fingerprint")))
        except SecretStoreError:
            raise SafeError(
                "secret_store_unavailable", "Anahtar deposuna yazılamadı.", status_code=502, retryable=True
            ) from None
        await audit.write(
            db,
            audit.ADMIN,
            actor_sub=approver.sub,
            actor_realm=approver.realm,
            action="secret.rotated",
            target_type="provider_key",
            target_id=action.target,
            details={
                "fingerprint": p.get("fingerprint"),
                "requested_by": action.requested_by.get("sub"),
                "approved_by": approver.sub,
            },
        )
        return
    if await ops_control.execute(db, action, approver.sub, now):
        return
    if action.kind == "model.update":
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
    else:
        db.add(
            PackPromotion(
                department=action.target.partition("@")[0],
                pack_hash=action.target,
                canary_percent=int(p["canary_percent"]),
                action_id=action.id,
                promoted_at=now,
            )
        )
    await db.flush()


async def secret_setters(db: AsyncSession) -> dict[str, dict[str, Any]]:
    """Who last changed each provider key and when (admin audit), by provider name."""
    rows = (
        await db.execute(
            select(AuditRecord)
            .where(AuditRecord.stream == audit.ADMIN, AuditRecord.action == "secret.rotated")
            .order_by(AuditRecord.id)
        )
    ).scalars()
    return {
        r.target_id: {
            "requested_by": (r.details or {}).get("requested_by"),
            "approved_by": (r.details or {}).get("approved_by"),
            "at": iso(r.at),
        }
        for r in rows
    }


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


# ---------------------------------------------------------------- services/metrics contract
# Shapes consumed by services/metrics (src/onvizit_metrics/views.py). Ids and codes only, no PHI.

FINISHED_EARLY_BUCKETS = ((1, 5, "1-5"), (6, 10, "6-10"), (11, 15, "11-15"), (16, 10_000, "16+"))


def _rate(count: int, total: int) -> float | None:
    return round(count / total, 4) if total else None


async def _projections(db: AsyncSession, start: datetime, end: datetime) -> list[SessionProjection]:
    return list(
        (
            await db.execute(
                select(SessionProjection).where(
                    SessionProjection.started_at >= start, SessionProjection.started_at < end
                )
            )
        ).scalars()
    )


def _stopped_without_signing(p: SessionProjection) -> bool:
    return p.signed_at is None and (p.finish_early or p.closed_at is not None)


def _answers_per_minute(rows: list[SessionProjection]) -> dict[str, float]:
    totals: dict[str, list[float]] = {}
    for p in rows:
        if p.signed_at is None or not p.department:
            continue
        minutes = (p.signed_at - p.started_at).total_seconds() / 60
        if minutes > 0:
            acc = totals.setdefault(p.department, [0.0, 0.0])
            acc[0] += p.answered
            acc[1] += minutes
    return {d: round(a / m, 3) for d, (a, m) in totals.items() if m}


async def fatigue_view(db: AsyncSession, start: datetime, end: datetime) -> dict[str, Any]:
    """per_turn.fatigue_mean = share of sessions reaching turn t that stopped there without signing."""
    rows = await _projections(db, start, end)
    total = len(rows)
    early = [p for p in rows if p.finish_early]
    per_turn = []
    for turn in range(1, max((p.answered for p in rows), default=0) + 1):
        reached = [p for p in rows if p.answered >= turn]
        stopped = sum(1 for p in reached if p.answered == turn and _stopped_without_signing(p))
        per_turn.append({"turn": turn, "fatigue_mean": _rate(stopped, len(reached)), "n": len(reached)})
    where: list[dict[str, Any]] = []
    for dimension, key_of in (
        ("department", lambda p: p.department or "none"),
        ("triage", lambda p: p.triage_level or "none"),
    ):
        groups: dict[str, list[SessionProjection]] = {}
        for p in rows:
            groups.setdefault(key_of(p), []).append(p)
        for key, members in sorted(groups.items()):
            count = sum(1 for p in members if p.finish_early)
            if count:
                where.append(
                    {"dimension": dimension, "key": key, "count": count, "rate": _rate(count, len(members))}
                )
    for low, high, label in FINISHED_EARLY_BUCKETS:
        members = [p for p in rows if low <= p.answered <= high]
        count = sum(1 for p in members if p.finish_early)
        if count:
            where.append(
                {
                    "dimension": "previous_questions",
                    "key": label,
                    "count": count,
                    "rate": _rate(count, len(members)),
                }
            )
    usual = _answers_per_minute(await _projections(db, start - timedelta(days=30), start))
    value = [
        {"dimension": "department", "key": d, "value": v, "usual": usual.get(d)}
        for d, v in sorted(_answers_per_minute(rows).items())
    ]
    return {
        "per_turn": per_turn,
        "finish_early": {"rate": _rate(len(early), total), "count": len(early), "sessions": total},
        "where": where,
        "value_per_minute": value,
    }


async def safety_view(
    db: AsyncSession, start: datetime, end: datetime, today_start: datetime
) -> dict[str, Any]:
    """RED events since ``today_start`` from rules-triage MEDLOG records. EK-4 grades are not captured
    by the booth and there is no hospital link, so ``under_triage`` and ``agreement`` stay empty."""
    red_rows = (
        await db.execute(
            select(MedlogRecord)
            .where(
                MedlogRecord.lane == "triage",
                MedlogRecord.stage == "validated",
                MedlogRecord.output_ref.like("RED|%"),
                MedlogRecord.created_at >= today_start,
                MedlogRecord.created_at < end,
            )
            .order_by(MedlogRecord.created_at)
        )
    ).scalars()
    events = []
    seen: set[uuid.UUID] = set()
    for r in red_rows:
        if r.session_id is None or r.session_id in seen:
            continue
        seen.add(r.session_id)
        proj = await db.get(SessionProjection, r.session_id)
        ack = (
            await db.execute(
                select(Event.at)
                .where(Event.session_id == r.session_id, Event.type == "red_acknowledged")
                .order_by(Event.seq)
                .limit(1)
            )
        ).scalar_one_or_none()
        parts = (r.output_ref or "").split("|")
        red_rule = parts[1] if len(parts) == 3 else parts[1].split(",")[0]
        events.append(
            {
                "session_id": str(r.session_id),
                "at": iso(r.created_at),
                "department": proj.department if proj else None,
                "rule_id": red_rule or None,
                "time_to_staff_alert_ms": int((ack - r.created_at).total_seconds() * 1000) if ack else None,
            }
        )
    # Patient calls for staff ride the same safety view at a lower severity than RED.
    calls = (
        await db.execute(
            select(Event)
            .where(Event.type == "staff_called", Event.at >= today_start, Event.at < end)
            .order_by(Event.at)
        )
    ).scalars()
    staff_calls = []
    for c in calls:
        proj = await db.get(SessionProjection, c.session_id)
        staff_calls.append(
            {
                "session_id": str(c.session_id),
                "at": iso(c.at),
                "department": proj.department if proj else None,
                "severity": "staff_call",
                "reason": (c.payload or {}).get("reason"),
            }
        )
    # Pack revision 13 (sim review r12 M9): a red flag the story told, not yet confirmed by the patient
    # (staff-only pre-alert; triage unchanged until the patient confirms).
    flagged = (
        await db.execute(
            select(Event)
            .where(Event.type == "story_red_flag_alerted", Event.at >= today_start, Event.at < end)
            .order_by(Event.at)
        )
    ).scalars()
    story_flags = []
    for f in flagged:
        proj = await db.get(SessionProjection, f.session_id)
        story_flags.append(
            {
                "session_id": str(f.session_id),
                "at": iso(f.at),
                "department": proj.department if proj else None,
                "severity": "story_red_flag",
                "item_id": (f.payload or {}).get("item_id"),
                # Sim review r23 m7: a rule-level pre-alert names every told input of its rule
                # (``item_ids``, with ``rule_id``); a single told red flag lists itself.
                "item_ids": [
                    str(i)
                    for i in (f.payload or {}).get("item_ids") or [(f.payload or {}).get("item_id")]
                    if i
                ],
                "rule_id": (f.payload or {}).get("rule_id"),
                "text_tr": (f.payload or {}).get("text_tr"),
            }
        )
    return {
        "red_events_today": events,
        "staff_calls_today": staff_calls,
        "story_red_flags_today": story_flags,
        "under_triage": [],
        "agreement": [],
    }


def _medlog_outcome(stages: dict[str, MedlogRecord]) -> str:
    if "contradicted" in stages:
        return "contradicted"
    if "partial" in stages:
        return "partial"
    validated = stages.get("validated")
    if validated is not None:
        return "ok" if validated.schema_valid else "invalid"
    return "responded" if "responded" in stages else "failed"


async def medlog_record(db: AsyncSession, run_id: uuid.UUID) -> dict[str, Any] | None:
    rows = list(
        (
            await db.execute(
                select(MedlogRecord).where(MedlogRecord.run_id == run_id).order_by(MedlogRecord.id)
            )
        ).scalars()
    )
    if not rows:
        return None
    stages = {r.stage: r for r in rows}
    first, last = rows[0], rows[-1]
    validated = stages.get("validated") or stages.get("responded")
    return {
        "run_id": str(run_id),
        "lane": first.lane,
        "session_id": str(first.session_id) if first.session_id else None,
        "model_id": first.model_id,
        "model_version": first.model_version,
        "schema_valid": validated.schema_valid if validated else None,
        "outcome": _medlog_outcome(stages),
        "latency_ms": validated.latency_ms if validated else None,
        "stages": [r.stage for r in rows],
        "input_ref": first.input_ref,
        "output_ref": validated.output_ref if validated else None,
        "hash": last.hash,
        "created_at": iso(first.created_at),
    }


def _pack_id(department: str, version: str) -> str:
    return f"{department}@{version}"


async def packs_view(db: AsyncSession, registry: Any) -> list[dict[str, Any]]:
    """Loaded (active) packs plus four-eyes promotions recorded for other versions."""
    promotions = list((await db.execute(select(PackPromotion).order_by(PackPromotion.id))).scalars())
    out: list[dict[str, Any]] = []
    active_ids = set()
    for dept in departments_list(registry):
        code = dept["code"]
        pack = registry.pack(code) if callable(getattr(registry, "pack", None)) else None
        version = str(get(pack, "version") or "unknown")
        pid = _pack_id(code, version)
        active_ids.add(pid)
        out.append(
            {
                "pack_id": pid,
                "department": code,
                "version": version,
                "hash": registry.pack_hash(code),
                "signer": get(pack, "signer"),
                "canary_percent": 100,
                "state": "active",
                "pipeline": [],
            }
        )
    for promo in promotions:
        if promo.pack_hash in active_ids:
            continue
        dept, _, version = promo.pack_hash.partition("@")
        out.append(
            {
                "pack_id": promo.pack_hash,
                "department": dept,
                "version": version or None,
                "hash": None,
                "signer": None,
                "canary_percent": promo.canary_percent,
                "state": "canary" if (promo.canary_percent or 0) < 100 else "promoted",
                "pipeline": [{"stage": "canary", "status": "done", "at": iso(promo.promoted_at)}],
            }
        )
    return out


async def pack_diff(registry: Any, pack_id: str) -> dict[str, Any] | None:
    """Only the loaded pack is available to the API, so a diff exists only against itself."""
    for dept in departments_list(registry):
        pack = registry.pack(dept["code"]) if callable(getattr(registry, "pack", None)) else None
        version = str(get(pack, "version") or "unknown")
        if _pack_id(dept["code"], version) == pack_id:
            return {"from_version": version, "to_version": version, "changes": []}
    return None


def summary_tr(kind: str, target: str, payload: dict[str, Any]) -> str:
    control = ops_control.summary_tr(kind, target, payload)
    if control is not None:
        return control
    if kind == "pack.promote":
        return f"{target} → %{payload.get('canary_percent')} kanarya"
    return f"{target} modeli: {payload.get('model')} ({payload.get('timeout_ms')} ms)"


def pending_view(a: PendingAction) -> dict[str, Any]:
    return {
        "action_id": str(a.id),
        "kind": a.kind,
        "target": a.target,
        "summary_tr": summary_tr(a.kind, a.target, a.payload),
        "requested_by": a.requested_by.get("sub"),
        "requested_authenticator": a.requested_by.get("credential_id"),
        "requested_at": iso(a.created_at),
        "expires_at": iso(a.expires_at),
    }


async def pending_list(db: AsyncSession) -> list[dict[str, Any]]:
    rows = (
        await db.execute(
            select(PendingAction)
            .where(PendingAction.status == "pending", PendingAction.expires_at > utcnow())
            .order_by(PendingAction.created_at)
        )
    ).scalars()
    return [pending_view(a) for a in rows]
