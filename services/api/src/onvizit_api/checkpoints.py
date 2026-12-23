"""Daily chain-head checkpoints of the audit trail, with an optional qualified time-stamp (A18).

Once a day the api records the head of every hash chain in ``audit_checkpoints`` (write-once):

- ``admin_audit.v1`` and ``data_access.v1`` (``audit_log``) and ``medlog``: last row id, row count, head hash;
- ``events``: the per-session chains, as one digest over every session's head hash (sorted by session id)
  for the rows up to a last id that is a few minutes old, so no transaction still in flight is left out;
- ``previsit`` (only once a pre-visit revision exists): one digest over every revision's row id, number and
  content digest (:mod:`onvizit_api.previsit_store`), up to a time a few minutes old.

The day's document (schema, day, heads) is hashed (sha256 of canonical JSON); with ``ONVIZIT_TSA_URL`` set
that digest is time-stamped by the qualified time-stamp authority (:mod:`onvizit_api.tsa`) and the token is
kept in ``audit_checkpoint_timestamps`` (write-once). :func:`verify` walks the chains and checks every
checkpoint against them, so rewriting a chain, even consistently and with the triggers off, is detected.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import random
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import TYPE_CHECKING, Any

from sqlalchemy import func, select, text, union_all
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from onvizit_api import audit, codehash, medlog, previsit_store, research, tsa
from onvizit_api.canonical import GENESIS_HASH, canonical_json, hash_obj, iso, sha256_hex, utcnow
from onvizit_api.chain import ChainReport, lock_chain, lock_key
from onvizit_api.metrics import AUDIT_CHECKPOINTS
from onvizit_api.models import (
    AuditCheckpoint,
    AuditCheckpointTimestamp,
    AuditRecord,
    Event,
    MedlogRecord,
    PurgedEvent,
)

if TYPE_CHECKING:
    import httpx

logger = logging.getLogger("onvizit.checkpoints")

SCHEMA = "onvizit.audit_checkpoint.v1"
EVENTS = "events"
#: Events newer than this are left to the next checkpoint (a transaction may still be committing them).
EVENTS_SETTLE = timedelta(minutes=10)
#: Days back the job still tries to time-stamp a checkpoint the authority could not stamp at once.
STAMP_BACKLOG_DAYS = 7
JOB_LOCK = "audit:checkpoint-job"


# ---------------------------------------------------------------- heads


async def _linear_head(db: AsyncSession, chain: str) -> dict[str, Any]:
    if chain == medlog.CHAIN:
        await lock_chain(db, medlog.CHAIN)
        model: Any = MedlogRecord
        where: list[Any] = []
    else:
        await lock_chain(db, f"audit:{chain}")
        model = AuditRecord
        where = [AuditRecord.stream == chain]
    last = (
        await db.execute(select(model.id, model.hash).where(*where).order_by(model.id.desc()).limit(1))
    ).first()
    count = (await db.execute(select(func.count()).select_from(model).where(*where))).scalar_one()
    if last is None:
        return {"last_id": 0, "count": 0, "head_hash": GENESIS_HASH}
    return {"last_id": int(last.id), "count": int(count), "head_hash": str(last.hash).strip()}


def _all_events() -> Any:
    """The event rows with the hash skeletons of those a test-data purge deleted (migration 0035), so a
    checkpoint written before a purge still verifies."""
    return union_all(
        select(Event.id, Event.session_id, Event.seq, Event.hash, Event.at),
        select(PurgedEvent.id, PurgedEvent.session_id, PurgedEvent.seq, PurgedEvent.hash, PurgedEvent.at),
    ).subquery()


async def events_digest(db: AsyncSession, last_id: int) -> tuple[int, str]:
    """(row count, digest over every session's head hash) for the event rows with id <= ``last_id``."""
    rows = _all_events()
    last_seq = (
        select(rows.c.session_id, func.max(rows.c.seq).label("seq"))
        .where(rows.c.id <= last_id)
        .group_by(rows.c.session_id)
        .subquery()
    )
    heads = (
        await db.execute(
            select(rows.c.session_id, rows.c.hash)
            .join(last_seq, (rows.c.session_id == last_seq.c.session_id) & (rows.c.seq == last_seq.c.seq))
            .order_by(rows.c.session_id)
        )
    ).all()
    count = (
        await db.execute(select(func.count()).select_from(rows).where(rows.c.id <= last_id))
    ).scalar_one()
    body = [[str(sid), str(h).strip()] for sid, h in heads]
    return int(count), sha256_hex(canonical_json(body))


async def _events_head(db: AsyncSession) -> dict[str, Any]:
    horizon = utcnow() - EVENTS_SETTLE
    rows = _all_events()
    last_id = (await db.execute(select(func.max(rows.c.id)).where(rows.c.at <= horizon))).scalar_one()
    last_id = int(last_id or 0)
    count, digest = await events_digest(db, last_id)
    return {"last_id": last_id, "count": count, "head_hash": digest}


async def heads(db: AsyncSession) -> dict[str, dict[str, Any]]:
    out = {chain: await _linear_head(db, chain) for chain in (audit.ADMIN, audit.DATA_ACCESS, medlog.CHAIN)}
    out[EVENTS] = await _events_head(db)
    # The pre-visit revisions (on-prem profile). Absent while there are none, so a deployment without
    # pre-visit rows writes the same document as before.
    previsit_head = await previsit_store.checkpoint_head(db)
    if previsit_head is not None:
        out[previsit_store.CHAIN] = previsit_head
    return out


def document(day: date, chain_heads: dict[str, dict[str, Any]]) -> dict[str, Any]:
    return {"schema": SCHEMA, "day": day.isoformat(), "heads": chain_heads}


def digest_of(day: date, chain_heads: dict[str, dict[str, Any]]) -> str:
    """The checkpoint's digest: sha256 of its canonical JSON document (what the TSA time-stamps)."""
    return hash_obj(document(day, chain_heads))


async def write_daily(db: AsyncSession, day: date | None = None) -> AuditCheckpoint | None:
    """Record today's heads (UTC day). None when the day already has its checkpoint."""
    day = day or utcnow().date()
    exists = (await db.execute(select(AuditCheckpoint.id).where(AuditCheckpoint.day == day))).first()
    if exists is not None:
        return None
    chain_heads = await heads(db)
    row = AuditCheckpoint(day=day, heads=chain_heads, digest=digest_of(day, chain_heads), created_at=utcnow())
    db.add(row)
    await db.flush()
    AUDIT_CHECKPOINTS.labels(outcome="written").inc()
    return row


async def unstamped(db: AsyncSession, today: date | None = None) -> list[AuditCheckpoint]:
    since = (today or utcnow().date()) - timedelta(days=STAMP_BACKLOG_DAYS)
    stamped = select(AuditCheckpointTimestamp.checkpoint_id)
    rows = await db.execute(
        select(AuditCheckpoint)
        .where(AuditCheckpoint.day >= since, AuditCheckpoint.id.not_in(stamped))
        .order_by(AuditCheckpoint.day.desc())
    )
    return list(rows.scalars())


async def store_timestamp(
    db: AsyncSession, checkpoint: AuditCheckpoint, token: tsa.TimestampToken, tsa_host: str
) -> bool:
    stmt = (
        insert(AuditCheckpointTimestamp)
        .values(
            checkpoint_id=checkpoint.id,
            tsa_host=tsa_host[:255],
            token=token.token,
            gen_time=token.gen_time,
            serial=token.serial,
            created_at=utcnow(),
        )
        .on_conflict_do_nothing(index_elements=[AuditCheckpointTimestamp.checkpoint_id])
    )
    return bool((await db.execute(stmt)).rowcount)


# ---------------------------------------------------------------- verification


@dataclass
class CheckpointReport:
    ok: bool = True
    checked: int = 0
    first_bad: str | None = None
    latest: dict[str, Any] | None = None
    timestamp: dict[str, Any] = field(default_factory=lambda: {"status": "not_configured"})

    def fail(self, where: str) -> None:
        if self.ok:
            self.ok, self.first_bad = False, where

    def as_dict(self) -> dict[str, Any]:
        return {
            "ok": self.ok,
            "checked": self.checked,
            "first_bad": self.first_bad,
            "latest": self.latest,
            "timestamp": self.timestamp,
        }


async def _walk(db: AsyncSession, walked: dict[str, ChainReport] | None) -> dict[str, ChainReport]:
    reports = dict(walked or {})
    for stream in (audit.ADMIN, audit.DATA_ACCESS):
        if stream not in reports:
            reports[stream] = await audit.verify(db, stream)
    if medlog.CHAIN not in reports:
        reports[medlog.CHAIN] = await medlog.verify(db)
    return reports


async def _row_hash(db: AsyncSession, chain: str, last_id: int) -> str | None:
    if chain == medlog.CHAIN:
        query = select(MedlogRecord.hash).where(MedlogRecord.id == last_id)
    else:
        query = select(AuditRecord.hash).where(AuditRecord.id == last_id, AuditRecord.stream == chain)
    found = (await db.execute(query)).scalar_one_or_none()
    return None if found is None else str(found).strip()


async def verify(
    db: AsyncSession,
    *,
    tsa_configured: bool = False,
    walked: dict[str, ChainReport] | None = None,
    events_checks: int | None = 7,
) -> CheckpointReport:
    """Check every checkpoint against the chains as they are now.

    The linear chains are walked (or ``walked`` reports are reused): a valid chain whose row at a
    checkpoint's last id still has the checkpointed hash is unchanged up to that point. The events digest
    is recomputed for the ``events_checks`` most recent checkpoints (None: all). Stored time-stamp tokens
    are checked against their checkpoint's digest."""
    report = CheckpointReport()
    reports = await _walk(db, walked)
    for chain, walk in reports.items():
        if not walk.ok:
            report.fail(f"{chain}:{walk.first_bad}")
    rows = list((await db.execute(select(AuditCheckpoint).order_by(AuditCheckpoint.day.desc()))).scalars())
    stamps = {s.checkpoint_id: s for s in (await db.execute(select(AuditCheckpointTimestamp))).scalars()}
    for index, cp in enumerate(rows):
        label = cp.day.isoformat()
        report.checked += 1
        if digest_of(cp.day, cp.heads) != cp.digest.strip():
            report.fail(f"{label}:digest")
            continue
        for chain in (audit.ADMIN, audit.DATA_ACCESS, medlog.CHAIN):
            head = cp.heads.get(chain) or {}
            last_id = int(head.get("last_id") or 0)
            if last_id == 0:
                continue
            if await _row_hash(db, chain, last_id) != head.get("head_hash"):
                report.fail(f"{label}:{chain}")
        if events_checks is None or index < events_checks:
            head = cp.heads.get(EVENTS) or {}
            count, digest = await events_digest(db, int(head.get("last_id") or 0))
            if (count, digest) != (head.get("count"), head.get("head_hash")):
                report.fail(f"{label}:{EVENTS}")
            previsit_head = cp.heads.get(previsit_store.CHAIN)
            if previsit_head is not None and not await previsit_store.checkpoint_matches(db, previsit_head):
                report.fail(f"{label}:{previsit_store.CHAIN}")
        stamp = stamps.get(cp.id)
        if stamp is not None:
            try:
                tsa.verify_token(bytes(stamp.token), bytes.fromhex(cp.digest.strip()))
            except tsa.TsaError:
                report.fail(f"{label}:timestamp")
    if rows:
        latest = rows[0]
        report.latest = {
            "day": latest.day.isoformat(),
            "digest": latest.digest.strip(),
            "created_at": iso(latest.created_at),
            "heads": latest.heads,
        }
    report.timestamp = _timestamp_status(rows[0] if rows else None, stamps, tsa_configured)
    return report


def _timestamp_status(
    latest: AuditCheckpoint | None, stamps: dict[int, AuditCheckpointTimestamp], tsa_configured: bool
) -> dict[str, Any]:
    stamp = stamps.get(latest.id) if latest is not None else None
    if latest is not None and stamp is not None:
        try:
            tsa.verify_token(bytes(stamp.token), bytes.fromhex(latest.digest.strip()))
        except tsa.TsaError as exc:
            return {"status": "invalid", "reason": str(exc)}
        return {
            "status": "stamped",
            "gen_time": iso(stamp.gen_time),
            "serial": stamp.serial,
            "tsa_host": stamp.tsa_host,
        }
    if not tsa_configured:
        return {"status": "not_configured"}
    return {"status": "pending" if latest is not None else "no_checkpoint"}


# ---------------------------------------------------------------- daily job


class CheckpointJob:
    """Runs hourly in the api: writes the day's checkpoint once, time-stamps it when a TSA is configured,
    and re-keys research records still holding an unkeyed withdrawal-code hash (G6). One process does the
    work at a time (advisory lock); every step is idempotent, so a restart or a missed hour is harmless."""

    def __init__(
        self,
        sessionmaker: async_sessionmaker[AsyncSession],
        http: httpx.AsyncClient,
        tsa_config: tsa.TsaConfig | None,
        hasher: codehash.CodeHasher | None,
        *,
        interval_s: float = 3600,
    ) -> None:
        self._sm = sessionmaker
        self._http = http
        self._tsa = tsa_config
        self._hasher = hasher
        self._interval = interval_s
        self._task: asyncio.Task[None] | None = None
        self.last_error: str | None = None

    async def run_once(self) -> dict[str, int]:
        done = {"written": 0, "stamped": 0, "rekeyed": 0}
        async with self._sm() as db, db.begin():
            got = (
                await db.execute(text("SELECT pg_try_advisory_xact_lock(:k)"), {"k": lock_key(JOB_LOCK)})
            ).scalar_one()
            if not got:
                return done
            if await write_daily(db) is not None:
                done["written"] = 1
        if self._hasher is not None:
            async with self._sm() as db, db.begin():
                done["rekeyed"] = await research.wrap_legacy_hashes(db, self._hasher)
        if self._tsa is not None:
            done["stamped"] = await self._stamp_pending()
        return done

    async def _stamp_pending(self) -> int:
        assert self._tsa is not None  # noqa: S101 - checked by the caller
        async with self._sm() as db:
            pending = await unstamped(db)
        stamped = 0
        for cp in pending:
            try:
                token = await tsa.stamp(self._http, self._tsa, bytes.fromhex(cp.digest.strip()))
            except tsa.TsaError as exc:
                self.last_error = str(exc)
                AUDIT_CHECKPOINTS.labels(outcome="stamp_failed").inc()
                logger.warning("audit_checkpoint_stamp_failed reason=%s", exc)
                break
            async with self._sm() as db, db.begin():
                if await store_timestamp(db, cp, token, self._tsa.host):
                    stamped += 1
                    AUDIT_CHECKPOINTS.labels(outcome="stamped").inc()
            self.last_error = None
        return stamped

    async def run_loop(self) -> None:
        while True:
            try:
                await self.run_once()
            except Exception as exc:  # noqa: BLE001 - background job: log the type only, retry next hour
                AUDIT_CHECKPOINTS.labels(outcome="failed").inc()
                logger.warning("audit_checkpoint_failed error=%s", type(exc).__name__)
            await asyncio.sleep(self._interval * random.uniform(0.9, 1.1))  # noqa: S311 - jitter

    def start(self) -> None:
        if self._interval > 0 and (self._task is None or self._task.done()):
            self._task = asyncio.create_task(self.run_loop(), name="audit-checkpoints")

    async def stop(self) -> None:
        task, self._task = self._task, None
        if task is None:
            return
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
