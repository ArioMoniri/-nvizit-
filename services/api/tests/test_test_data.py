"""``onvizitctl test-data purge`` (on-site request 2026-12-23), on Postgres: the acceptance test rows and the
sessions tied to them are deleted; a real row never is (the purge refuses, nothing changed); the chains'
checkpoints still verify; the audit row holds counts only.

Every identity is generated at run time."""

from __future__ import annotations

import asyncio
import datetime as dt
import io
import json
import uuid
from typing import Any

import asyncpg
import pytest
from onvizit_devtools.identities import IdentityGenerator
from sqlalchemy import delete, text

from onvizit_api import checkpoints, cli, consent, eventstore, test_data
from onvizit_api import models as store_models
from onvizit_api import previsit_store as store
from onvizit_api.canonical import utcnow
from onvizit_api.db import make_engine, make_sessionmaker
from onvizit_api.models import PrevisitRevision

pytestmark = pytest.mark.integration
GEN = IdentityGenerator(seed=2323)
DAY = dt.date(2026, 12, 22)
CONTENT = {"schema": "onvizit.previsit/1", "form_map_version": "muayene-1", "other": {}, "_onvizit": {}}


@pytest.fixture
async def sm(db_url):
    engine = make_engine(db_url)
    yield make_sessionmaker(engine)
    await engine.dispose()


async def _fetch(raw_dsn: str, sql: str, *args: Any) -> list[asyncpg.Record]:
    conn = await asyncpg.connect(raw_dsn)
    try:
        return await conn.fetch(sql, *args)
    finally:
        await conn.close()


async def _visit(
    sm,
    *,
    test: bool,
    label: str = "kabul-1",
    day: dt.date = DAY,
    session_id: uuid.UUID | None = None,
    flag: bool | None = None,
    write: bool = True,
    person: Any = None,
) -> tuple[uuid.UUID, uuid.UUID]:
    """One booth visit as the pod writes it: the row, the session's events and consent, one revision."""
    session_id = session_id or uuid.uuid4()
    person = person or GEN.person()
    appointment = f"TEST-{label}" if test else f"RND-{uuid.uuid4().hex[:10]}"
    async with sm() as db, db.begin():
        binding = await store.create_or_bind(
            db, tc=person.tc, appointment_id=appointment, visit_date=day, session_id=session_id, test=test
        )
        start = {"flow": 2, "language": "tr", **store.start_event_payload(binding)}
        if test if flag is None else flag:
            start["test"] = True
        await eventstore.append(db, session_id, "session_started", start)
        await eventstore.append(db, session_id, "consent_given", {"scopes": [consent.HEALTH_DATA]})
        await consent.record(db, session_id, consent.HEALTH_DATA, "granted", "patient", "v1", "a" * 64)
    if write:
        async with sm() as db, db.begin():
            await store.write(db, binding.previsit_id, session_id, content_json=CONTENT, html="<p>x</p>")
    return binding.previsit_id, session_id


async def _counts(raw_dsn: str) -> dict[str, int]:
    out = {}
    for table in ("previsit_record", "previsit_revision", "events", "consent_ledger", "session_projection"):
        out[table] = (await _fetch(raw_dsn, f"SELECT count(*) AS n FROM {table}"))[0]["n"]  # noqa: S608
    return out


async def test_purge_deletes_the_test_rows_and_their_sessions_and_never_a_real_row(sm, raw_dsn) -> None:
    real, real_session = await _visit(sm, test=False)
    tests = [await _visit(sm, test=True, label=f"kabul-{n}") for n in range(3)]
    other = await _visit(sm, test=True, label="sim-1", write=False)  # in progress, never written

    async with sm() as db, db.begin():
        dry = await test_data.purge(db, actor="op", dry_run=True)
    assert (dry.records, dry.revisions, dry.sessions, dry.events, dry.consents) == (4, 3, 4, 8, 4)
    before = await _counts(raw_dsn)
    assert before["previsit_record"] == 5  # a dry run changes nothing

    async with sm() as db, db.begin():
        done = await test_data.purge(db, actor="op", label="kabul")
    assert (done.records, done.sessions, done.revisions) == (3, 3, 3)
    left = await _fetch(raw_dsn, "SELECT id, is_test FROM previsit_record ORDER BY is_test")
    assert [(r["id"], r["is_test"]) for r in left] == [(real, False), (other[0], True)]
    for _, sid in tests:
        assert await _fetch(raw_dsn, "SELECT 1 FROM events WHERE session_id = $1", sid) == []
        assert await _fetch(raw_dsn, "SELECT 1 FROM consent_ledger WHERE session_id = $1", sid) == []
    # The real visit is whole: its row, its revision, its events and its consent.
    assert len(await _fetch(raw_dsn, "SELECT 1 FROM events WHERE session_id = $1", real_session)) == 2
    assert len(await _fetch(raw_dsn, "SELECT 1 FROM previsit_revision WHERE previsit_id = $1", real)) == 1
    assert len(await _fetch(raw_dsn, "SELECT 1 FROM consent_ledger WHERE session_id = $1", real_session)) == 1
    # The skeletons were kept, and the write-once guards are back on.
    assert len(await _fetch(raw_dsn, "SELECT 1 FROM purged_event")) == 6
    assert len(await _fetch(raw_dsn, "SELECT 1 FROM purged_revision")) == 3
    with pytest.raises(asyncpg.exceptions.InsufficientPrivilegeError):
        await _fetch(raw_dsn, "DELETE FROM events WHERE session_id = $1", real_session)
    with pytest.raises(asyncpg.exceptions.InsufficientPrivilegeError):
        await _fetch(raw_dsn, "DELETE FROM previsit_revision WHERE previsit_id = $1", real)
    # One audit row, counts only.
    audit = await _fetch(
        raw_dsn,
        "SELECT actor_sub, details::text AS d FROM audit_log WHERE action = $1",
        test_data.AUDIT_PURGED,
    )
    assert len(audit) == 1 and audit[0]["actor_sub"] == "op"
    details = json.loads(audit[0]["d"])
    assert details["records"] == 3 and all(isinstance(v, int) for v in details.values())

    async with sm() as db, db.begin():
        rest = await test_data.purge(db, actor="op")
    assert rest.records == 1
    assert [r["id"] for r in await _fetch(raw_dsn, "SELECT id FROM previsit_record")] == [real]
    async with sm() as db, db.begin():
        assert (await test_data.purge(db, actor="op")).records == 0  # nothing left: no audit row either
    assert (
        len(await _fetch(raw_dsn, "SELECT 1 FROM audit_log WHERE action = $1", test_data.AUDIT_PURGED)) == 2
    )


@pytest.mark.parametrize("how", ["session_of_a_real_row", "session_not_flagged_test"])
async def test_purge_refuses_and_changes_nothing_when_a_real_row_would_be_touched(sm, raw_dsn, how) -> None:
    real, real_session = await _visit(sm, test=False)
    await _visit(sm, test=True, label="kabul-1")
    if how == "session_of_a_real_row":
        # A test row whose history names the real visit's session: deleting it would take the real events.
        async with sm() as db, db.begin():
            row = await store.create_or_bind(
                db, tc=GEN.person().tc, appointment_id="TEST-kabul-2", visit_date=DAY,
                session_id=uuid.uuid4(), test=True,
            )  # fmt: skip
        await _fetch(
            raw_dsn, "UPDATE previsit_record SET session_id = $1 WHERE id = $2", real_session, row.previsit_id
        )
    else:
        # An is_test row whose session does not say it is a test session.
        await _visit(sm, test=True, label="kabul-3", flag=False)
    before = await _counts(raw_dsn)
    for dry_run in (True, False):
        async with sm() as db, db.begin():
            with pytest.raises(test_data.PurgeRefused):
                await test_data.purge(db, actor="op", dry_run=dry_run)
    assert await _counts(raw_dsn) == before
    assert await _fetch(raw_dsn, "SELECT 1 FROM purged_event") == []
    assert await _fetch(raw_dsn, "SELECT 1 FROM audit_log WHERE action = $1", test_data.AUDIT_PURGED) == []
    assert len(await _fetch(raw_dsn, "SELECT 1 FROM events WHERE session_id = $1", real_session)) == 2


async def test_a_checkpoint_written_before_a_purge_still_verifies(sm, raw_dsn, monkeypatch) -> None:
    await _visit(sm, test=False)
    for n in range(2):
        await _visit(sm, test=True, label=f"kabul-{n}")
    later = utcnow() + dt.timedelta(hours=1)
    monkeypatch.setattr(checkpoints, "utcnow", lambda: later)
    monkeypatch.setattr(store, "utcnow", lambda: later)
    async with sm() as db, db.begin():
        assert await checkpoints.write_daily(db, DAY) is not None
        heads = await checkpoints.heads(db)
    async with sm() as db, db.begin():
        assert (await test_data.purge(db, actor="op")).records == 2
    async with sm() as db, db.begin():
        now = await checkpoints.heads(db)
        # The events' and the revisions' digests are what they were (the audit log has the purge's row).
        assert (now[checkpoints.EVENTS], now[store.CHAIN]) == (heads[checkpoints.EVENTS], heads[store.CHAIN])
        report = await checkpoints.verify(db)
        assert report.ok, report.as_dict()


async def test_before_and_exact_label_choose_the_rows(sm, raw_dsn) -> None:
    old = await _visit(sm, test=True, label="kabul-1", day=DAY - dt.timedelta(days=3))
    await _visit(sm, test=True, label="kabul-10", day=DAY)
    async with sm() as db, db.begin():
        assert (await test_data.purge(db, actor="op", before=DAY - dt.timedelta(days=1))).records == 1
    assert old[0] not in {r["id"] for r in await _fetch(raw_dsn, "SELECT id FROM previsit_record")}
    await _visit(sm, test=True, label="kabul-1", day=DAY)
    async with sm() as db, db.begin():
        assert (await test_data.purge(db, actor="op", label="kabul-1", exact=True)).records == 1
    left = await _fetch(raw_dsn, "SELECT appointment_id FROM previsit_record")
    assert [r["appointment_id"] for r in left] == ["TEST-kabul-10"]


async def test_an_exact_label_also_takes_its_earlier_days_rows_set_aside(sm, raw_dsn) -> None:
    """12-24 review B1: the same test patient and appointment on a new day sets the earlier row aside as
    ``TEST-<label>@visit:<date>``; removing that test patient still takes it, and nothing else."""
    person = GEN.person()
    await _visit(sm, test=True, label="kabul-1", day=DAY - dt.timedelta(days=1), person=person)
    await _visit(sm, test=True, label="kabul-1", day=DAY, person=person)
    await _visit(sm, test=True, label="kabul-10", day=DAY)
    ids = [r["appointment_id"] for r in await _fetch(raw_dsn, "SELECT appointment_id FROM previsit_record")]
    assert sorted(ids) == sorted(
        [
            "TEST-kabul-1",
            f"TEST-kabul-1{store.PREVIOUS_VISIT_MARK}{(DAY - dt.timedelta(days=1)).isoformat()}",
            "TEST-kabul-10",
        ]
    )
    async with sm() as db, db.begin():
        assert (await test_data.purge(db, actor="op", label="kabul-1", exact=True)).records == 2
    left = await _fetch(raw_dsn, "SELECT appointment_id FROM previsit_record")
    assert [r["appointment_id"] for r in left] == ["TEST-kabul-10"]


def test_the_commands_purge_and_acceptance_remove_takes_its_rows(
    db_url, raw_dsn, capsys, monkeypatch
) -> None:
    async def seed() -> None:
        engine = make_engine(db_url, "null")
        try:
            sm = make_sessionmaker(engine)
            await _visit(sm, test=False)
            await _visit(sm, test=True, label="kabul-1")
            await _visit(sm, test=True, label="kabul-2")
        finally:
            await engine.dispose()

    asyncio.run(seed())
    base = ["--database-url", db_url]
    assert cli.admin_main(["test-data", "purge", "--dry-run", *base]) == 0
    out = capsys.readouterr().out
    assert "dry run" in out and "records: 2" in out
    assert cli.admin_main(["test-data", "purge", "--before", "yesterday", *base]) == 2
    assert "--before" in capsys.readouterr().err
    assert cli.admin_main(["test-data", "purge", "--label", "kabul-2", *base]) == 0
    assert "records: 1" in capsys.readouterr().out

    monkeypatch.setattr(cli, "_pack_name", lambda code: {"dahiliye": "Dahiliye"}.get(code))
    monkeypatch.setattr("sys.stdin", io.StringIO(GEN.tc() + "\n"))
    add = ["acceptance", "add", "--label", "kabul-1", "--department", "dahiliye", *base]
    assert cli.admin_main(add) == 0
    assert cli.admin_main(["acceptance", "remove", "--label", "kabul-1", *base]) == 0
    out = capsys.readouterr().out
    assert "removed kabul-1" in out and "records: 1" in out
    rows = asyncio.run(_fetch(raw_dsn, "SELECT is_test FROM previsit_record"))
    assert [r["is_test"] for r in rows] == [False]


GUARDED = (
    "events_append_only",
    "consent_ledger_append_only",
    "pii_vault_append_only",
    "previsit_revision_append_only",
    "previsit_record_purge_guard",
    "previsit_record_is_test_fixed",
)
STATE = (
    "SELECT tgname, tgenabled::text AS tgenabled FROM pg_trigger WHERE tgname = ANY($1::text[]) ORDER BY 1"
)


async def _enabled(raw_dsn: str) -> list[tuple[str, str]]:
    return [(r["tgname"], r["tgenabled"]) for r in await _fetch(raw_dsn, STATE, list(GUARDED))]


async def test_the_guards_stay_on_throughout_and_a_real_row_is_never_deletable(
    sm, raw_dsn, monkeypatch
) -> None:
    on = sorted((name, "O") for name in GUARDED)
    assert await _enabled(raw_dsn) == on
    real, real_session = await _visit(sm, test=False)
    unflagged, unflagged_session = await _visit(sm, test=True, label="kabul-9", flag=False)
    await _visit(sm, test=True, label="kabul-1")
    during: list[list[tuple[str, str]]] = []
    delete_all = test_data._delete

    async def watched(db, *args):
        await delete_all(db, *args)
        rows = await db.execute(
            text("SELECT tgname, tgenabled::text AS tgenabled FROM pg_trigger WHERE tgname = ANY(:n)"),
            {"n": list(GUARDED)},
        )
        during.append(sorted((name, str(state)) for name, state in rows.all()))

    monkeypatch.setattr(test_data, "_delete", watched)
    async with sm() as db, db.begin():
        assert (await test_data.purge(db, actor="op", label="kabul-1", exact=True)).records == 1
    assert during == [on] and await _enabled(raw_dsn) == on

    # With the purge setting on, by hand: a real visit's rows, and a test row's session that does not say
    # it is a test session, are refused by the database itself.
    conn = await asyncpg.connect(raw_dsn)
    try:
        for sql, arg in (
            ("DELETE FROM events WHERE session_id = $1", real_session),
            ("DELETE FROM consent_ledger WHERE session_id = $1", real_session),
            ("DELETE FROM previsit_revision WHERE previsit_id = $1", real),
            ("DELETE FROM previsit_record WHERE id = $1", real),
            ("DELETE FROM events WHERE session_id = $1", unflagged_session),
            ("UPDATE events SET type = type WHERE session_id = $1", unflagged_session),
        ):
            async with conn.transaction():
                await conn.execute("SELECT set_config('onvizit.purge_test_data', 'on', true)")
                with pytest.raises(asyncpg.exceptions.InsufficientPrivilegeError):
                    await conn.execute(sql, arg)
    finally:
        await conn.close()
    assert len(await _fetch(raw_dsn, "SELECT 1 FROM events WHERE session_id = $1", real_session)) == 2
    assert (
        len(
            await _fetch(
                raw_dsn, "SELECT 1 FROM previsit_record WHERE id = ANY($1::uuid[])", [real, unflagged]
            )
        )
        == 2
    )


async def test_a_purge_that_fails_midway_changes_nothing_and_leaves_no_guard_off(
    sm, raw_dsn, monkeypatch
) -> None:
    await _visit(sm, test=False)
    for n in range(2):
        await _visit(sm, test=True, label=f"kabul-{n}")
    before = await _counts(raw_dsn)
    delete_all = test_data._delete

    async def crash(db, ids, sessions, storage):
        await db.execute(delete(PrevisitRevision).where(PrevisitRevision.previsit_id.in_(ids)))
        raise RuntimeError("the machine went away")

    monkeypatch.setattr(test_data, "_delete", crash)
    with pytest.raises(RuntimeError):
        async with sm() as db, db.begin():
            await test_data.purge(db, actor="op")
    monkeypatch.setattr(test_data, "_delete", delete_all)
    assert await _counts(raw_dsn) == before
    assert await _enabled(raw_dsn) == sorted((name, "O") for name in GUARDED)
    async with sm() as db:
        setting = (
            await db.execute(text("SELECT current_setting('onvizit.purge_test_data', true)"))
        ).scalar_one()
        assert setting in (None, "", "off")
    assert await _fetch(raw_dsn, "SELECT 1 FROM purged_event") == []


def test_only_the_purge_module_sets_the_purge_setting_and_only_the_admin_tool_imports_it() -> None:
    """docs/ops/test-data-purge.md: the api never sets ``onvizit.purge_test_data``; the purge runs from the
    admin tool (``onvizitctl test-data purge``, ``acceptance-patient remove``) and from nowhere else."""
    from pathlib import Path

    root = Path(test_data.__file__).parent
    setters = {p.name for p in root.glob("*.py") if "purge_test_data" in p.read_text(encoding="utf-8")}
    assert setters == {"test_data.py"}
    importers = {
        p.name
        for p in root.glob("*.py")
        if "import test_data" in p.read_text(encoding="utf-8")
        or "from onvizit_api.test_data" in p.read_text(encoding="utf-8")
    }
    assert importers == {"cli.py"}


async def test_is_test_is_fixed_when_the_row_is_made_and_a_purge_after_a_refused_flip_deletes_nothing_real(
    sm, raw_dsn
) -> None:
    """Migration 0035a: the api's login could set the purge setting (owner decision 67: one login), so a
    row's mark is what keeps it out of a purge, and the mark never changes."""
    real, real_session = await _visit(sm, test=False)
    test_row, _ = await _visit(sm, test=True, label="kabul-1")
    conn = await asyncpg.connect(raw_dsn)
    try:
        for setting in ("off", "on"):
            for row, value in ((real, True), (test_row, False)):
                async with conn.transaction():
                    await conn.execute("SELECT set_config('onvizit.purge_test_data', $1, true)", setting)
                    with pytest.raises(asyncpg.exceptions.InsufficientPrivilegeError, match="is_test"):
                        await conn.execute(
                            "UPDATE previsit_record SET is_test = $1 WHERE id = $2", value, row
                        )
        # Other columns still change as before; the mark stays.
        await conn.execute("UPDATE previsit_record SET doctor = 'Dr. Deneme' WHERE id = $1", real)
    finally:
        await conn.close()
    marks = await _fetch(raw_dsn, "SELECT id, is_test FROM previsit_record ORDER BY is_test")
    assert [(r["id"], r["is_test"]) for r in marks] == [(real, False), (test_row, True)]
    # A test session cannot take a real row, nor a real session a test row.
    async with sm() as db, db.begin():
        appointment = (await db.get(store_models.PrevisitRecord, real)).appointment_id
        tc = (await db.get(store_models.PrevisitRecord, real)).tc
    with pytest.raises(store.PrevisitTestMismatch):
        async with sm() as db, db.begin():
            await store.create_or_bind(
                db, tc=tc, appointment_id=appointment, visit_date=DAY, session_id=uuid.uuid4(), test=True,
                takeover=True,
            )  # fmt: skip
    async with sm() as db, db.begin():
        assert (await test_data.purge(db, actor="op")).records == 1
    assert [r["id"] for r in await _fetch(raw_dsn, "SELECT id FROM previsit_record")] == [real]
    assert len(await _fetch(raw_dsn, "SELECT 1 FROM events WHERE session_id = $1", real_session)) == 2


class _Store:
    """The object store's delete, recorded."""

    def __init__(self) -> None:
        self.deleted: list[str] = []

    async def delete(self, key: str) -> None:
        self.deleted.append(key)


async def test_the_purge_deletes_test_research_records_with_their_audio_and_keeps_real_ones(sm, raw_dsn):
    """Owner choice B (research.allow_test_patients): a test session's research record is marked is_test
    and the
    test-data purge deletes it with every file it names; a real record is never touched, and a dry run
    counts."""
    test_id, real_id = uuid.uuid4(), uuid.uuid4()
    async with sm() as db, db.begin():
        for rid, is_test, key in ((test_id, True, "research/t.wav"), (real_id, False, "research/r.wav")):
            db.add(
                store_models.ResearchRecord(
                    research_id=rid,
                    withdrawal_code_sha256=uuid.uuid4().hex + uuid.uuid4().hex,
                    object_keys=[key],
                    created_at=utcnow().date(),
                    language="tr",
                    is_test=is_test,
                )
            )
    storage = _Store()
    async with sm() as db, db.begin():
        dry = await test_data.purge(db, actor="op", dry_run=True, storage=storage)
    assert dry.research_records == 1 and storage.deleted == []
    async with sm() as db, db.begin():
        done = await test_data.purge(db, actor="op", storage=storage)
    assert done.research_records == 1 and storage.deleted == ["research/t.wav"]
    left = await _fetch(
        raw_dsn, "SELECT research_id FROM research_records WHERE research_id = ANY($1)", [test_id, real_id]
    )
    assert [r["research_id"] for r in left] == [real_id]
