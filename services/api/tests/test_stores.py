"""Event store, MEDLOG, audit chain, vault and consent ledger against PostgreSQL 16."""

from __future__ import annotations

import base64
import uuid

import asyncpg
import pytest
from sqlalchemy.exc import DBAPIError

from onvizit_api import audit, consent, eventstore, medlog
from onvizit_api.cli import main as cli_main
from onvizit_api.cli import verify_all
from onvizit_api.codehash import LocalCodeHasher
from onvizit_api.crypto import LocalKeyProvider
from onvizit_api.db import make_engine, make_sessionmaker
from onvizit_api.medlog import MedlogConflict, MedlogEntry
from onvizit_api.vault import PiiVault, parse_text_ref

pytestmark = pytest.mark.integration
HASHER = LocalCodeHasher(b"h" * 32)


@pytest.fixture
async def sm(db_url):
    engine = make_engine(db_url)
    yield make_sessionmaker(engine)
    await engine.dispose()


async def _tamper(raw_dsn: str, table: str, sql: str, *args) -> None:
    conn = await asyncpg.connect(raw_dsn)
    try:
        await conn.execute(f"ALTER TABLE {table} DISABLE TRIGGER {table}_append_only")
        await conn.execute(sql, *args)
        await conn.execute(f"ALTER TABLE {table} ENABLE TRIGGER {table}_append_only")
    finally:
        await conn.close()


async def test_event_chain_and_tamper_detection(sm, raw_dsn):
    sid = uuid.uuid4()
    async with sm() as db, db.begin():
        for i in range(5):
            await eventstore.append(db, sid, "mode_set", {"mode": "typed" if i % 2 else "voice"})
    async with sm() as db:
        events = await eventstore.load(db, sid)
    assert [e.seq for e in events] == [1, 2, 3, 4, 5]
    assert events[0].prev_hash == "0" * 64 and events[1].prev_hash == events[0].hash
    assert eventstore.verify_events(events).ok
    await _tamper(
        raw_dsn, "events", 'UPDATE events SET payload=\'{"mode":"typed"}\' WHERE session_id=$1 AND seq=3', sid
    )
    async with sm() as db:
        report = eventstore.verify_events(await eventstore.load(db, sid))
    assert not report.ok and report.first_bad == f"{sid}:3" and report.checked == 2


@pytest.mark.parametrize("sql", ["UPDATE events SET type='x'", "DELETE FROM events", "TRUNCATE events"])
async def test_events_are_append_only(sm, raw_dsn, sql):
    async with sm() as db, db.begin():
        await eventstore.append(db, uuid.uuid4(), "mode_set", {"mode": "typed"})
    conn = await asyncpg.connect(raw_dsn)
    try:
        with pytest.raises(asyncpg.InsufficientPrivilegeError):
            await conn.execute(sql)
    finally:
        await conn.close()


async def test_unknown_event_type_rejected(sm):
    async with sm() as db, db.begin():
        with pytest.raises(ValueError):
            await eventstore.append(db, uuid.uuid4(), "made_up", {})


async def test_answer_idempotency_index(sm):
    sid = uuid.uuid4()
    payload = {"item_id": "a", "client_ts": "t1", "value": "yes"}
    async with sm() as db, db.begin():
        await eventstore.append(db, sid, "answer_recorded", payload)
        with pytest.raises(eventstore.DuplicateAnswer):
            await eventstore.append(db, sid, "answer_recorded", payload)
        await eventstore.append(db, sid, "answer_recorded", {**payload, "client_ts": "t2"})


def _entry(run_id, stage, **kw):
    base = dict(
        run_id=run_id, lane="extraction", stage=stage, model_id="m", model_version="1", input_ref="sha256:x"
    )
    base.update(kw)
    return MedlogEntry(**base)


async def test_medlog_lifecycle_write_once(sm, raw_dsn):
    run = uuid.uuid4()
    async with sm() as db, db.begin():
        with pytest.raises(MedlogConflict):
            await medlog.write(db, _entry(run, "responded"))
        await medlog.write(db, _entry(run, "requested"))
        _, created = await medlog.write(db, _entry(run, "requested"))
        assert created is False
        with pytest.raises(MedlogConflict):
            await medlog.write(db, _entry(run, "requested", model_id="other"))
        await medlog.write(db, _entry(run, "responded", output_ref="codes:a", latency_ms=12))
        await medlog.write(db, _entry(run, "validated", output_ref="codes:a", schema_valid=True))
        await medlog.write(db, _entry(run, "contradicted", output_ref="fact:1"))
        with pytest.raises(MedlogConflict):
            await medlog.write(db, _entry(run, "partial", output_ref="fact:2"))
        with pytest.raises(MedlogConflict):
            await medlog.write(db, _entry(run, "outcome_linked", lane="ranker"))
        await medlog.write(db, _entry(run, "outcome_linked", output_ref="signed:x"))
        with pytest.raises(ValueError):
            await medlog.write(db, _entry(run, "nope"))
    async with sm() as db:
        report = await medlog.verify(db)
        assert report.ok and report.checked == 5
    await _tamper(raw_dsn, "medlog", "UPDATE medlog SET latency_ms=1 WHERE stage='responded'")
    async with sm() as db:
        assert not (await medlog.verify(db)).ok


async def test_audit_chain_tamper(sm, raw_dsn):
    async with sm() as db, db.begin():
        for i in range(3):
            await audit.write(
                db,
                audit.ADMIN,
                actor_sub=f"u{i}",
                actor_realm="ops",
                action="x",
                target_type="t",
                target_id=str(i),
                details={"n": i},
            )
        await audit.write(
            db,
            audit.DATA_ACCESS,
            actor_sub="u",
            actor_realm="ops",
            action="read",
            target_type="session",
            target_id="s",
        )
        with pytest.raises(ValueError):
            await audit.write(
                db, "bogus", actor_sub="u", actor_realm="ops", action="x", target_type="t", target_id="1"
            )
    async with sm() as db:
        assert (await audit.verify(db, audit.ADMIN)).checked == 3
        assert (await audit.verify(db, audit.DATA_ACCESS)).ok
    url = raw_dsn.replace("postgresql://", "postgresql+asyncpg://")
    assert all(v["ok"] for v in (await verify_all(url)).values())
    await _tamper(raw_dsn, "audit_log", "UPDATE audit_log SET target_id='9' WHERE target_id='1'")
    async with sm() as db:
        report = await audit.verify(db, audit.ADMIN)
    assert not report.ok and report.checked == 1
    assert (await verify_all(url))[audit.ADMIN]["ok"] is False


async def test_audit_rows_cannot_be_deleted(sm, raw_dsn):
    async with sm() as db, db.begin():
        await audit.write(
            db, audit.ADMIN, actor_sub="u", actor_realm="ops", action="x", target_type="t", target_id="1"
        )
    async with sm() as db:
        with pytest.raises(DBAPIError):
            async with db.begin():
                from sqlalchemy import text

                await db.execute(text("DELETE FROM audit_log"))


async def test_joined_fragments_show_a_repeat_once_and_keep_it_in_the_vault(sm):
    """Story fragments of one item joined by the engine ("txt_a, txt_b"): a fragment repeating an
    earlier one (case, Turkish letters, spoken form) is left out of the joined display text with its
    separator; every fragment stays in the vault verbatim."""
    vault = PiiVault(LocalKeyProvider(b"k" * 32))
    sid = uuid.uuid4()
    async with sm() as db, db.begin():
        a = await vault.put_text(db, sid, "answer_text", "başım çatlıyor")
        b = await vault.put_text(db, sid, "answer_text", "Basim catliy")
        c = await vault.put_text(db, sid, "answer_text", "midem bulanıyor.")
        d = await vault.put_text(db, sid, "answer_text", "başım çatlıyor ve kusuyorum")
    async with sm() as db:
        assert await vault.resolve_refs(db, f"{a}, {b}") == "başım çatlıyor"
        assert await vault.resolve_refs(db, f"{a}, {b}, {c}") == "başım çatlıyor, midem bulanıyor."
        assert await vault.resolve_refs(db, f"{c} {a}, {b}") == "midem bulanıyor. başım çatlıyor"
        # Saying more is not a repeat; a literal (not a separator) before a fragment keeps it.
        assert await vault.resolve_refs(db, f"{a}, {d}") == "başım çatlıyor, başım çatlıyor ve kusuyorum"
        assert await vault.resolve_refs(db, f"{a} ve {b}") == "başım çatlıyor ve Basim catliy"
        assert await vault.get(db, parse_text_ref(b)) == "Basim catliy"  # verbatim, untouched


async def test_vault_roundtrip_and_aad_binding(sm, raw_dsn):
    vault = PiiVault(LocalKeyProvider(b"k" * 32))
    sid = uuid.uuid4()
    async with sm() as db, db.begin():
        a = await vault.put(db, sid, "identity", {"first_name": "Ayşe"})
        b = await vault.put(db, sid, "narrative", "Göğsümde ağrı")
        ref = await vault.put_text(db, sid, "answer_text", "serbest metin")
    async with sm() as db:
        assert await vault.get(db, a) == {"first_name": "Ayşe"}
        assert await vault.resolve_refs(db, {"x": [ref, 1, "plain"]}) == {"x": ["serbest metin", 1, "plain"]}
    assert parse_text_ref("txt_not-a-uuid") is None
    conn = await asyncpg.connect(raw_dsn)
    try:
        await conn.execute("ALTER TABLE pii_vault DISABLE TRIGGER pii_vault_append_only")
        row = await conn.fetchrow("SELECT ciphertext, nonce, wrapped_key FROM pii_vault WHERE id=$1", b)
        await conn.execute(
            "UPDATE pii_vault SET ciphertext=$1, nonce=$2, wrapped_key=$3 WHERE id=$4",
            row["ciphertext"],
            row["nonce"],
            row["wrapped_key"],
            a,
        )
    finally:
        await conn.close()
    async with sm() as db:
        with pytest.raises(Exception, match="InvalidTag|"):
            await vault.get(db, a)
    other = PiiVault(LocalKeyProvider(base64.b64decode(base64.b64encode(b"z" * 32))))
    async with sm() as db:
        with pytest.raises(Exception, match="InvalidTag|"):
            await other.get(db, ref and b)


async def test_consent_ledger_current_and_withdrawal_codes(sm):
    sid = uuid.uuid4()
    code = consent.new_withdrawal_code()
    async with sm() as db, db.begin():
        await consent.record(db, sid, consent.HEALTH_DATA, "granted", "patient", "v1", "a" * 64)
        await consent.record(
            db,
            sid,
            consent.RESEARCH,
            "granted",
            "patient",
            "r1",
            "b" * 64,
            withdrawal_code=code,
            hasher=HASHER,
        )
        await consent.record(db, sid, consent.HEALTH_DATA, "withdrawn", "patient")
        with pytest.raises(ValueError):
            await consent.record(db, sid, "care", "granted", "patient")
    async with sm() as db:
        assert await consent.current_scopes(db, sid) == {consent.RESEARCH}
        assert await consent.session_for_withdrawal_code(db, code.lower(), HASHER) == sid
        assert await consent.session_for_withdrawal_code(db, "XXXX-XXXX-XXXX", HASHER) is None
        summary = await consent.ledger_summary(db, sid)
    assert summary == [{"scope": "research", "terms_version": "r1", "text_sha256": "b" * 64}]


def test_cli_exit_codes(db_url, raw_dsn, capsys):
    import asyncio

    async def seed():
        engine = make_engine(db_url)
        async with make_sessionmaker(engine)() as db, db.begin():
            await eventstore.append(db, uuid.uuid4(), "mode_set", {"mode": "typed"})
        await engine.dispose()

    asyncio.run(seed())
    assert cli_main(["--database-url", db_url]) == 0
    assert '"events"' in capsys.readouterr().out
    asyncio.run(_tamper(raw_dsn, "events", "UPDATE events SET type='signed'"))
    assert cli_main(["--database-url", db_url]) == 1
