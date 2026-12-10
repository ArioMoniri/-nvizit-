"""Hash-chained audit streams: ``admin_audit.v1`` and ``data_access.v1``."""

from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api.canonical import GENESIS_HASH, chain_hash, iso, utcnow
from onvizit_api.chain import ChainReport, lock_chain
from onvizit_api.metrics import AUDIT_RECORDS
from onvizit_api.models import AuditRecord

ADMIN = "admin_audit.v1"
DATA_ACCESS = "data_access.v1"
STREAMS = (ADMIN, DATA_ACCESS)


def record_body(r: AuditRecord) -> dict[str, Any]:
    return {
        "stream": r.stream,
        "actor_sub": r.actor_sub,
        "actor_realm": r.actor_realm,
        "action": r.action,
        "target_type": r.target_type,
        "target_id": r.target_id,
        "details": r.details,
        "at": iso(r.at),
    }


async def write(
    db: AsyncSession,
    stream: str,
    *,
    actor_sub: str,
    actor_realm: str,
    action: str,
    target_type: str,
    target_id: str,
    details: dict[str, Any] | None = None,
) -> AuditRecord:
    if stream not in STREAMS:
        raise ValueError("unknown audit stream")
    await lock_chain(db, f"audit:{stream}")
    last = (
        await db.execute(
            select(AuditRecord).where(AuditRecord.stream == stream).order_by(AuditRecord.id.desc()).limit(1)
        )
    ).scalar_one_or_none()
    prev = last.hash if last else GENESIS_HASH
    row = AuditRecord(
        stream=stream,
        actor_sub=actor_sub,
        actor_realm=actor_realm,
        action=action,
        target_type=target_type,
        target_id=target_id,
        details=details or {},
        at=utcnow(),
        prev_hash=prev,
        hash="",
    )
    row.hash = chain_hash(prev, record_body(row))
    db.add(row)
    await db.flush()
    AUDIT_RECORDS.labels(stream=stream).inc()
    return row


async def verify(db: AsyncSession, stream: str) -> ChainReport:
    prev = GENESIS_HASH
    n = 0
    rows = (
        await db.execute(select(AuditRecord).where(AuditRecord.stream == stream).order_by(AuditRecord.id))
    ).scalars()
    for r in rows:
        if r.prev_hash != prev or r.hash != chain_hash(prev, record_body(r)):
            return ChainReport(False, n, str(r.id))
        prev = r.hash
        n += 1
    return ChainReport(True, n)
