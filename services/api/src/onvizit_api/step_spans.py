"""Step spans of the api process: the bounded table, the sink that fills it, and ``trace explain``.

Every request the api answers is traced by :mod:`onvizit_obs.steps` (booth screen -> api route -> engine
stage -> inference lane -> adapter -> database write). The spans of a trace stay in memory until one of
them fails (an error, or a gatekeeper verifier, :mod:`onvizit_obs.verifiers`); then that trace's spans,
and the ones that follow, are written to ``step_spans`` (migration 0032). A trace where nothing failed is
never written. A span holds closed tokens and numbers only, no session id and no patient text, so the
table needs no link to a visit and has none.

Bounded: :data:`RETENTION` days and :data:`MAX_ROWS` rows, whichever is less (:func:`retention_round`,
hourly). A failure here never costs a request: the sink drops what it cannot write and logs the type.

``python -m onvizit_api.step_spans explain <trace-id>`` (``onvizitctl trace explain``) prints the step chain
of a trace and its first failing verifier.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import logging
import sys
from collections import OrderedDict
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from onvizit_obs import origin, steps
from sqlalchemy import BigInteger, Boolean, DateTime, Float, String, delete, func, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker
from sqlalchemy.orm import Mapped, mapped_column

from onvizit_api.models import Base

logger = logging.getLogger("onvizit.step_spans")

RETENTION = timedelta(days=14)
MAX_ROWS = 200_000
RETENTION_INTERVAL_S = 3600
FLUSH_INTERVAL_S = 1.0
#: Traces held in memory before anything in them failed, and spans kept per trace.
PENDING_TRACES, PENDING_SPANS = 1024, 128
#: Traces being written (once failed), remembered so their later spans follow them.
HOT_TRACES = 4096
SEEN_SPANS = 8192
#: Most spans waiting for the next write; beyond it the oldest are dropped (counted in the log).
QUEUE_MAX = 5000


class StepSpan(Base):
    """One step of a trace in which something failed (migration 0032). Closed tokens and numbers only."""

    __tablename__ = "step_spans"
    seq: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    trace_id: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    span_id: Mapped[str] = mapped_column(String(16), nullable=False)
    parent_id: Mapped[str | None] = mapped_column(String(16))
    service: Mapped[str] = mapped_column(String(32), nullable=False)
    step: Mapped[str] = mapped_column(String(64), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    duration_ms: Mapped[float] = mapped_column(Float, nullable=False)
    status: Mapped[str] = mapped_column(String(8), nullable=False)
    error_class: Mapped[str | None] = mapped_column(String(96))
    error_code: Mapped[str | None] = mapped_column(String(96))
    check_id: Mapped[str | None] = mapped_column(String(64))
    check_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    origin_step: Mapped[str | None] = mapped_column(String(64))
    origin: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    fingerprint: Mapped[str | None] = mapped_column(String(16), index=True)
    links: Mapped[list[str]] = mapped_column(JSONB, nullable=False, default=list)
    attrs: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)


def _ts(value: float | None) -> datetime | None:
    return None if value is None else datetime.fromtimestamp(value, UTC)


def to_row(r: steps.SpanRecord) -> dict[str, Any]:
    return {
        "trace_id": r.trace_id,
        "span_id": r.span_id,
        "parent_id": r.parent_id,
        "service": r.service[:32],
        "step": r.step[:64],
        "started_at": _ts(r.started_at),
        "duration_ms": float(r.duration_ms),
        "status": r.status,
        "error_class": r.error_class,
        "error_code": r.error_code,
        "check_id": r.check,
        "check_at": _ts(r.check_at),
        "origin_step": r.origin_step,
        "origin": r.origin,
        "fingerprint": r.fingerprint,
        "links": list(r.links),
        "attrs": dict(r.attrs),
    }


def from_row(row: StepSpan) -> steps.SpanRecord | None:
    return steps.SpanRecord.from_dict(
        {
            "trace_id": row.trace_id,
            "span_id": row.span_id,
            "parent_id": row.parent_id,
            "service": row.service,
            "step": row.step,
            "started_at": row.started_at.timestamp(),
            "duration_ms": row.duration_ms,
            "status": row.status,
            "error_class": row.error_class,
            "error_code": row.error_code,
            "check": row.check_id,
            "check_at": row.check_at.timestamp() if row.check_at else None,
            "origin_step": row.origin_step,
            "origin": row.origin,
            "fingerprint": row.fingerprint,
            "links": row.links,
            "attrs": row.attrs,
        }
    )


class DbSink:
    """Keeps a trace's spans until something in it fails, then writes them (in the background)."""

    def __init__(self, sessionmaker: Callable[[], Any] | async_sessionmaker[AsyncSession]) -> None:
        self._sessionmaker = sessionmaker
        self._pending: OrderedDict[str, list[steps.SpanRecord]] = OrderedDict()
        self._hot: OrderedDict[str, None] = OrderedDict()
        self._queue: list[steps.SpanRecord] = []
        self._seen: OrderedDict[str, None] = OrderedDict()
        self.dropped = 0

    def __call__(self, record: steps.SpanRecord) -> None:
        if record.span_id in self._seen:
            return  # the same span handed back twice (a test running both services in one process)
        self._seen[record.span_id] = None
        if len(self._seen) > SEEN_SPANS:
            self._seen.popitem(last=False)
        trace = record.trace_id
        if trace in self._hot:
            self._enqueue([record])
            return
        if record.failed:
            self._hot[trace] = None
            if len(self._hot) > HOT_TRACES:
                self._hot.popitem(last=False)
            self._enqueue([*self._pending.pop(trace, []), record])
            return
        bucket = self._pending.get(trace)
        if bucket is None:
            bucket = self._pending[trace] = []
            if len(self._pending) > PENDING_TRACES:
                self._pending.popitem(last=False)
        if len(bucket) < PENDING_SPANS:
            bucket.append(record)

    def _enqueue(self, records: list[steps.SpanRecord]) -> None:
        self._queue.extend(records)
        if len(self._queue) > QUEUE_MAX:
            over = len(self._queue) - QUEUE_MAX
            del self._queue[:over]
            self.dropped += over

    async def flush(self) -> int:
        batch, self._queue = self._queue, []
        if not batch:
            return 0
        try:
            async with self._sessionmaker() as db, db.begin():
                db.add_all([StepSpan(**to_row(r)) for r in batch])
        except Exception as exc:  # noqa: BLE001 - the spans are dropped, the patient's flow goes on
            logger.warning("step_spans_write_failed error=%s spans=%s", type(exc).__name__, len(batch))
            return 0
        return len(batch)

    async def run(self) -> None:
        while True:
            await asyncio.sleep(FLUSH_INTERVAL_S)
            await self.flush()
            if self.dropped:
                logger.warning("step_spans_dropped spans=%s", self.dropped)
                self.dropped = 0


async def retention_round(db: AsyncSession, now: datetime | None = None) -> int:
    """Delete spans older than :data:`RETENTION`, then the oldest beyond :data:`MAX_ROWS`."""
    now = now or datetime.now(UTC)
    gone = (await db.execute(delete(StepSpan).where(StepSpan.started_at < now - RETENTION))).rowcount or 0
    total = int((await db.execute(select(func.count()).select_from(StepSpan))).scalar_one())
    if total > MAX_ROWS:
        cut = (
            await db.execute(select(StepSpan.seq).order_by(StepSpan.seq.desc()).offset(MAX_ROWS).limit(1))
        ).scalar_one_or_none()
        if cut is not None:
            gone += (await db.execute(delete(StepSpan).where(StepSpan.seq <= cut))).rowcount or 0
    return int(gone)


async def run_retention(sessionmaker: Any) -> None:
    while True:
        try:
            async with sessionmaker() as db, db.begin():
                await retention_round(db)
        except Exception as exc:  # noqa: BLE001 - the loop outlives a failed round
            logger.warning("step_spans_retention_failed error=%s", type(exc).__name__)
        await asyncio.sleep(RETENTION_INTERVAL_S)


async def trace_spans(db: AsyncSession, trace_id: str) -> list[steps.SpanRecord]:
    rows = (
        (await db.execute(select(StepSpan).where(StepSpan.trace_id == trace_id).order_by(StepSpan.seq)))
        .scalars()
        .all()
    )
    return [r for r in (from_row(row) for row in rows) if r is not None]


async def groups(db: AsyncSession, since: datetime, limit: int = 100) -> list[dict[str, Any]]:
    """Error groups of the origin spans since ``since``, with a per-day timeline of each."""
    rows = (
        (
            await db.execute(
                select(StepSpan)
                .where(StepSpan.origin.is_(True), StepSpan.started_at >= since)
                .order_by(StepSpan.seq.desc())
                .limit(20_000)
            )
        )
        .scalars()
        .all()
    )
    records = [r for r in (from_row(row) for row in rows) if r is not None]
    out = origin.group(records)[:limit]
    days: dict[str, dict[str, int]] = {}
    for r in records:
        fp = r.fingerprint or ""
        day = datetime.fromtimestamp(r.started_at, UTC).date().isoformat()
        days.setdefault(fp, {}).setdefault(day, 0)
        days[fp][day] += 1
    for g in out:
        g["timeline"] = [{"day": d, "count": n} for d, n in sorted(days.get(g["fingerprint"], {}).items())]
    return out


# ── onvizitctl trace explain ────────────────────────────────────────────────────────────────────────


async def _explain(database_url: str, trace_id: str) -> origin.Explanation:
    from onvizit_api.db import make_engine, make_sessionmaker

    engine = make_engine(database_url, "null")
    try:
        async with make_sessionmaker(engine)() as db:
            return origin.explain(trace_id, await trace_spans(db, trace_id))
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="onvizit-trace", description="step spans of a trace")
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("explain", help="the step chain of a trace and its first failing verifier")
    p.add_argument("trace_id")
    p.add_argument("--json", action="store_true")
    p.add_argument("--database-url", default=None)
    args = parser.parse_args(argv)
    trace_id = str(args.trace_id).strip().lower()
    if steps.parse_traceparent(trace_id) is not None:
        trace_id = trace_id.split("-")[1]  # a whole traceparent pasted
    if len(trace_id) != 32 or any(c not in "0123456789abcdef" for c in trace_id):
        sys.stderr.write("a trace id is 32 hexadecimal characters (the traceresponse header, the panel)\n")
        return 2
    from onvizit_api.config import get_settings

    url = args.database_url or get_settings().database_url
    explanation = asyncio.run(_explain(url, trace_id))
    if not explanation.spans:
        sys.stderr.write(
            f"trace {trace_id}: no spans kept (nothing in it failed, or it is older than kept)\n"
        )
        return 1
    if args.json:
        sys.stdout.write(json.dumps(explanation.as_dict(), indent=1) + "\n")
    else:
        sys.stdout.write(origin.text(explanation))
    return 0 if explanation.origin is None else 3


if __name__ == "__main__":
    raise SystemExit(main())
