"""MEDLOG writer: hash-chained, write-once lifecycle records for every AI lane call and rules triage.

See ``services/api/MEDLOG.md``: the nine-field record is a reconstruction pending ROUND3 §2.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api.canonical import GENESIS_HASH, chain_hash, iso, utcnow
from onvizit_api.chain import ChainReport, lock_chain
from onvizit_api.metrics import MEDLOG_RECORDS
from onvizit_api.models import MedlogRecord

LANES = ("ranker", "planner", "extraction", "summary", "stt", "triage")
STAGES = ("requested", "responded", "validated", "contradicted", "partial", "outcome_linked")
_REQUIRES: dict[str, tuple[str, ...]] = {
    "requested": (),
    "responded": ("requested",),
    "validated": ("responded",),
    "contradicted": ("validated",),
    "partial": ("validated",),
    "outcome_linked": ("validated",),
}
CHAIN = "medlog"


class MedlogConflict(Exception):
    """A stage was already written with different content, or written out of order."""


@dataclass(frozen=True)
class MedlogEntry:
    run_id: uuid.UUID
    lane: str
    stage: str
    model_id: str
    model_version: str
    input_ref: str
    output_ref: str | None = None
    schema_valid: bool | None = None
    latency_ms: int | None = None
    session_id: uuid.UUID | None = None


def record_body(r: MedlogRecord) -> dict[str, Any]:
    return {
        "run_id": str(r.run_id),
        "session_id": str(r.session_id) if r.session_id else None,
        "stage": r.stage,
        "lane": r.lane,
        "model_id": r.model_id,
        "model_version": r.model_version,
        "input_ref": r.input_ref,
        "output_ref": r.output_ref,
        "schema_valid": r.schema_valid,
        "latency_ms": r.latency_ms,
        "created_at": iso(r.created_at),
    }


def _same(row: MedlogRecord, e: MedlogEntry) -> bool:
    return (row.lane, row.model_id, row.model_version, row.input_ref, row.output_ref, row.schema_valid) == (
        e.lane,
        e.model_id,
        e.model_version,
        e.input_ref,
        e.output_ref,
        e.schema_valid,
    )


async def write(
    db: AsyncSession, entry: MedlogEntry, at: datetime | None = None
) -> tuple[MedlogRecord, bool]:
    """Write one lifecycle stage. Returns (record, created). Identical re-writes are idempotent."""
    if entry.lane not in LANES or entry.stage not in STAGES:
        raise ValueError("unknown lane or stage")
    await lock_chain(db, CHAIN)
    existing = {
        r.stage: r
        for r in (await db.execute(select(MedlogRecord).where(MedlogRecord.run_id == entry.run_id))).scalars()
    }
    if entry.stage in existing:
        if _same(existing[entry.stage], entry):
            return existing[entry.stage], False
        raise MedlogConflict(f"stage {entry.stage} already written for run")
    if any(req not in existing for req in _REQUIRES[entry.stage]):
        raise MedlogConflict(f"stage {entry.stage} written before its predecessor")
    if entry.stage in ("contradicted", "partial") and ({"contradicted", "partial"} & existing.keys()):
        raise MedlogConflict("run already judged")
    if existing and next(iter(existing.values())).lane != entry.lane:
        raise MedlogConflict("lane differs from earlier stages")
    last = (
        await db.execute(select(MedlogRecord).order_by(MedlogRecord.id.desc()).limit(1))
    ).scalar_one_or_none()
    prev = last.hash if last else GENESIS_HASH
    row = MedlogRecord(
        run_id=entry.run_id,
        session_id=entry.session_id,
        stage=entry.stage,
        lane=entry.lane,
        model_id=entry.model_id,
        model_version=entry.model_version,
        input_ref=entry.input_ref,
        output_ref=entry.output_ref,
        schema_valid=entry.schema_valid,
        latency_ms=entry.latency_ms,
        created_at=at or utcnow(),
        prev_hash=prev,
        hash="",
    )
    row.hash = chain_hash(prev, record_body(row))
    db.add(row)
    await db.flush()
    MEDLOG_RECORDS.labels(lane=entry.lane, stage=entry.stage).inc()
    return row, True


async def verify(db: AsyncSession) -> ChainReport:
    prev = GENESIS_HASH
    n = 0
    for r in (await db.execute(select(MedlogRecord).order_by(MedlogRecord.id))).scalars():
        if r.prev_hash != prev or r.hash != chain_hash(prev, record_body(r)):
            return ChainReport(False, n, str(r.id))
        prev = r.hash
        n += 1
    return ChainReport(True, n)


async def runs_for_session(db: AsyncSession, session_id: uuid.UUID) -> dict[uuid.UUID, set[str]]:
    out: dict[uuid.UUID, set[str]] = {}
    for r in (await db.execute(select(MedlogRecord).where(MedlogRecord.session_id == session_id))).scalars():
        out.setdefault(r.run_id, set()).add(r.stage)
    return out
