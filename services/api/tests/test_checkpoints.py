"""Daily chain-head checkpoints (write-once), their verification and qualified time-stamps (A18)."""

from __future__ import annotations

import asyncio
import json
import uuid
from datetime import date, timedelta

import asyncpg
import httpx
import pytest
from prometheus_client import REGISTRY

from onvizit_api import audit, checkpoints, eventstore, tsa
from onvizit_api.canonical import GENESIS_HASH, chain_hash, iso, utcnow
from onvizit_api.checkpoints import CheckpointJob
from onvizit_api.db import make_engine, make_sessionmaker
from tests.conftest import INTERNAL
from tests.tsa_fixture import GEN_TIME, LocalTsa

pytestmark = pytest.mark.integration
TSA = tsa.TsaConfig(url="https://tsa.test/tsp")
DAY = date(2026, 12, 14)


@pytest.fixture
async def sm(db_url):
    engine = make_engine(db_url)
    yield make_sessionmaker(engine)
    await engine.dispose()


async def _audit(sm, n: int = 3) -> None:
    async with sm() as db, db.begin():
        for i in range(n):
            await audit.write(
                db,
                audit.ADMIN,
                actor_sub="op",
                actor_realm="ops",
                action="x.y",
                target_type="t",
                target_id=str(i),
            )


async def _rewrite_admin_chain(dsn: str) -> None:
    """A superuser rewriting a whole chain consistently: triggers off, every hash recomputed."""
    conn = await asyncpg.connect(dsn)
    try:
        await conn.execute("ALTER TABLE audit_log DISABLE TRIGGER audit_log_append_only")
        rows = await conn.fetch("SELECT * FROM audit_log WHERE stream='admin_audit.v1' ORDER BY id")
        prev = GENESIS_HASH
        for i, r in enumerate(rows):
            details = {"rewritten": True} if i == 0 else json.loads(r["details"])
            body = {
                "stream": r["stream"],
                "actor_sub": r["actor_sub"],
                "actor_realm": r["actor_realm"],
                "action": r["action"],
                "target_type": r["target_type"],
                "target_id": r["target_id"],
                "details": details,
                "at": iso(r["at"]),
            }
            digest = chain_hash(prev, body)
            await conn.execute(
                "UPDATE audit_log SET details=$1, prev_hash=$2, hash=$3 WHERE id=$4",
                json.dumps(details),
                prev,
                digest,
                r["id"],
            )
            prev = digest
        await conn.execute("ALTER TABLE audit_log ENABLE TRIGGER audit_log_append_only")
    finally:
        await conn.close()


async def test_checkpoint_records_every_chain_head_once_a_day(sm):
    await _audit(sm)
    sid = uuid.uuid4()
    async with sm() as db, db.begin():
        await eventstore.append(db, sid, "mode_set", {"mode": "typed"}, at=utcnow() - timedelta(hours=1))
        await eventstore.append(db, sid, "mode_set", {"mode": "voice"}, at=utcnow() - timedelta(hours=1))
        # too recent: left to the next checkpoint (a transaction may still be committing such rows)
        await eventstore.append(db, uuid.uuid4(), "mode_set", {"mode": "typed"})
    async with sm() as db, db.begin():
        cp = await checkpoints.write_daily(db, DAY)
        assert cp is not None
        assert await checkpoints.write_daily(db, DAY) is None
    admin = cp.heads[audit.ADMIN]
    assert admin["count"] == 3 and admin["last_id"] > 0 and len(admin["head_hash"]) == 64
    assert cp.heads[audit.DATA_ACCESS] == {"last_id": 0, "count": 0, "head_hash": GENESIS_HASH}
    assert cp.heads["medlog"]["count"] == 0
    assert cp.heads["events"]["count"] == 2
    assert cp.digest == checkpoints.digest_of(DAY, cp.heads)
    async with sm() as db:
        report = await checkpoints.verify(db)
    assert report.ok and report.checked == 1 and report.latest["day"] == "2026-12-14"
    assert report.timestamp == {"status": "not_configured"}


async def test_consistent_rewrite_of_a_chain_is_detected(sm, raw_dsn):
    await _audit(sm)
    async with sm() as db, db.begin():
        await checkpoints.write_daily(db, DAY)
    await _rewrite_admin_chain(raw_dsn)
    async with sm() as db:
        assert (await audit.verify(db, audit.ADMIN)).ok  # the chain alone no longer shows it
        report = await checkpoints.verify(db)
    assert not report.ok and report.first_bad == f"{DAY.isoformat()}:{audit.ADMIN}"


async def test_rewritten_events_are_detected(sm, raw_dsn):
    sid = uuid.uuid4()
    async with sm() as db, db.begin():
        for mode in ("typed", "voice"):
            await eventstore.append(db, sid, "mode_set", {"mode": mode}, at=utcnow() - timedelta(hours=1))
        await checkpoints.write_daily(db, DAY)
    conn = await asyncpg.connect(raw_dsn)
    try:
        await conn.execute("ALTER TABLE events DISABLE TRIGGER events_append_only")
        await conn.execute("UPDATE events SET hash=repeat('a', 64) WHERE session_id=$1 AND seq=2", sid)
        await conn.execute("ALTER TABLE events ENABLE TRIGGER events_append_only")
    finally:
        await conn.close()
    async with sm() as db:
        report = await checkpoints.verify(db)
    assert not report.ok and report.first_bad == f"{DAY.isoformat()}:events"


@pytest.mark.parametrize(
    "sql",
    [
        "UPDATE audit_checkpoints SET digest=repeat('0', 64)",
        "DELETE FROM audit_checkpoints",
        "TRUNCATE audit_checkpoints CASCADE",
        "UPDATE audit_checkpoint_timestamps SET serial='x'",
        "DELETE FROM audit_checkpoint_timestamps",
    ],
)
async def test_checkpoints_are_write_once(sm, raw_dsn, sql):
    async with sm() as db, db.begin():
        cp = await checkpoints.write_daily(db, DAY)
        token = tsa.TimestampToken(b"\x30\x00", GEN_TIME, "1")
        assert await checkpoints.store_timestamp(db, cp, token, "tsa.test")
    conn = await asyncpg.connect(raw_dsn)
    try:
        with pytest.raises(asyncpg.InsufficientPrivilegeError, match="append-only table audit_checkpoint"):
            await conn.execute(sql)
    finally:
        await conn.close()


def _job(sm, http=None, config=TSA) -> CheckpointJob:
    return CheckpointJob(sm, http or httpx.AsyncClient(), config, None, interval_s=0)


def _metric(outcome: str) -> float:
    return REGISTRY.get_sample_value("onvizit_api_audit_checkpoints_total", {"outcome": outcome}) or 0.0


async def test_job_writes_and_time_stamps_the_checkpoint(sm):
    await _audit(sm)
    authority = LocalTsa()
    async with httpx.AsyncClient(transport=authority.transport()) as http:
        job = _job(sm, http)
        before = _metric("stamped")
        assert await job.run_once() == {"written": 1, "stamped": 1, "rekeyed": 0}
        assert await job.run_once() == {"written": 0, "stamped": 0, "rekeyed": 0}
    assert len(authority.requests) == 1 and _metric("stamped") == before + 1
    async with sm() as db:
        report = await checkpoints.verify(db, tsa_configured=True)
        (cp,) = await checkpoints.unstamped(db) or [None]
    assert cp is None
    assert report.ok, report.first_bad
    assert report.timestamp["status"] == "stamped" and report.timestamp["tsa_host"] == "tsa.test"
    assert report.timestamp["gen_time"].startswith("2026-12-14T21:00:05")


async def test_failed_time_stamp_is_retried_on_the_next_run(sm):
    async with httpx.AsyncClient(transport=LocalTsa().transport(http_status=503)) as http:
        job = _job(sm, http)
        before = _metric("stamp_failed")
        assert await job.run_once() == {"written": 1, "stamped": 0, "rekeyed": 0}
    assert job.last_error == "http_503" and _metric("stamp_failed") == before + 1
    async with sm() as db:
        report = await checkpoints.verify(db, tsa_configured=True)
    assert report.ok and report.timestamp == {"status": "pending"}
    async with httpx.AsyncClient(transport=LocalTsa().transport()) as http:
        assert (await _job(sm, http).run_once())["stamped"] == 1


async def test_without_a_tsa_nothing_is_sent(sm):
    def never(request: httpx.Request) -> httpx.Response:
        raise AssertionError("no time-stamp request without ONVIZIT_TSA_URL")

    async with httpx.AsyncClient(transport=httpx.MockTransport(never)) as http:
        assert (await _job(sm, http, None).run_once())["written"] == 1
    async with sm() as db:
        report = await checkpoints.verify(db, tsa_configured=False)
    assert report.ok and report.timestamp == {"status": "not_configured"}


async def test_a_token_over_another_digest_fails_verification(sm):
    async with sm() as db, db.begin():
        cp = await checkpoints.write_daily(db, DAY)
        other = LocalTsa().token(b"\x01" * 32, None).dump()
        await checkpoints.store_timestamp(db, cp, tsa.TimestampToken(other, GEN_TIME, "9"), "tsa.test")
    async with sm() as db:
        report = await checkpoints.verify(db, tsa_configured=True)
    assert not report.ok and report.first_bad == f"{DAY.isoformat()}:timestamp"
    assert report.timestamp == {"status": "invalid", "reason": "imprint_mismatch"}


async def test_job_loop_starts_and_stops(sm):
    job = CheckpointJob(sm, httpx.AsyncClient(), None, None, interval_s=3600)
    job.start()
    for _ in range(100):
        async with sm() as db:
            if (await checkpoints.verify(db)).latest is not None:
                break
        await asyncio.sleep(0.05)
    await job.stop()
    await job.stop()
    async with sm() as db:
        assert (await checkpoints.verify(db)).latest is not None
    CheckpointJob(sm, httpx.AsyncClient(), None, None, interval_s=0).start()  # 0: off, nothing scheduled


async def test_ops_chains_shows_the_latest_checkpoint(client, app):
    r = await client.get("/internal/ops/chains", headers=INTERNAL)
    data = r.json()["data"]
    assert data["checkpoints"]["latest"] is None and data["checkpoints"]["ok"] is True
    assert data["checkpoints"]["timestamp"] == {"status": "not_configured"}
    await app.state.services.checkpoints.run_once()
    data = (await client.get("/internal/ops/chains", headers=INTERNAL)).json()["data"]
    assert all(v["ok"] for v in data.values())
    assert data["checkpoints"]["latest"]["day"] == utcnow().date().isoformat()
    assert set(data["checkpoints"]["latest"]["heads"]) == {
        "admin_audit.v1",
        "data_access.v1",
        "medlog",
        "events",
    }
