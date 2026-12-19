"""The pre-visit store (RB-18) on PostgreSQL: bind, write, revisions, context read, red latch, erasure.

Contract: docs/contracts/onprem-v1.md section 3 and docs/contracts/previsit-sql.md. Every identity is
synthetic (onvizit_devtools). Assertions compare booleans, counts and digests, never a TC, a name or
content, so a failing test prints none of them.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import hashlib
import io
import json
import logging
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import asyncpg
import pytest
from onvizit_devtools.identities import IdentityGenerator, SyntheticCase

from onvizit_api import audit, checkpoints, cli, eventstore
from onvizit_api import previsit_store as store
from onvizit_api.config import Settings, get_settings
from onvizit_api.db import make_engine, make_sessionmaker, upgrade_head
from onvizit_api.models import ResearchRecord
from onvizit_api.storage import FilesystemStorage
from tests.conftest import ADMIN_DSN

pytestmark = pytest.mark.integration

DAY = dt.date(2026, 12, 19)
PHRASE = "sentetik-icerik-isareti"
STORY = "sentetik-oyku-isareti"


def _case(seed: int = 18, scenario: str = "multiple") -> SyntheticCase:
    return IdentityGenerator(seed).case(scenario, on=DAY)


def _content(marker: str = PHRASE, *, pain: str = "1", name: str = "") -> dict[str, Any]:
    return {
        "schema": "onvizit.previsit/1",
        "form_map_version": "muayene-1",
        "frmnewcomplaint": {"complaintdefination": marker, "9900_TC": f"{marker} {name}".strip()},
        "ExaminationNoteForm": {"633_LS": pain, "4229_LS": "6"},
        "other": {"momBlood": "", "dadBlood": ""},
        "_onvizit": {"red": {"value": False}},
    }


def _html(marker: str = PHRASE) -> str:
    return f"<!doctype html><html><body><p>{marker}</p></body></html>"


@pytest.fixture
async def sm(db_url):
    engine = make_engine(db_url)
    yield make_sessionmaker(engine)
    await engine.dispose()


@pytest.fixture
def storage(tmp_path) -> FilesystemStorage:
    return FilesystemStorage(tmp_path / "objects")


async def _bind(
    sm, case: SyntheticCase, appointment: int = 0, session_id: uuid.UUID | None = None, **kw: Any
):
    """What the booth does at session start: bind the row, then write the chained start event."""
    session_id = session_id or uuid.uuid4()
    appt = case.appointments[appointment]
    async with sm() as db, db.begin():
        binding = await store.create_or_bind(
            db,
            tc=case.person.tc,
            appointment_id=appt.appointment_id,
            visit_date=DAY,
            session_id=session_id,
            identifiers={
                "patient": {"first_name": case.person.first_name, "last_name": case.person.last_name}
            },
            appointment_time=appt.starts_at.timetz().replace(tzinfo=None) if appt.starts_at else None,
            department=appt.department_name,
            department_code=appt.department_code,
            doctor=appt.doctor_name,
            **kw,
        )
        await eventstore.append(
            db, session_id, "session_started", {"language": "tr", **store.start_event_payload(binding)}
        )
    return binding, session_id


async def _write(sm, previsit_id: uuid.UUID, session_id: uuid.UUID, **kw: Any):
    values: dict[str, Any] = {"content_json": _content(), "html": _html(), "patient_story": STORY}
    values.update(kw)
    async with sm() as db, db.begin():
        return await store.write(db, previsit_id, session_id, **values)


async def _fetch(raw_dsn: str, sql: str, *args: Any) -> list[asyncpg.Record]:
    conn = await asyncpg.connect(raw_dsn)
    try:
        return await conn.fetch(sql, *args)
    finally:
        await conn.close()


async def _execute(raw_dsn: str, sql: str, *args: Any) -> None:
    conn = await asyncpg.connect(raw_dsn)
    try:
        await conn.execute(sql, *args)
    finally:
        await conn.close()


async def _fetchval(raw_dsn: str, sql: str, *args: Any) -> Any:
    conn = await asyncpg.connect(raw_dsn)
    try:
        return await conn.fetchval(sql, *args)
    finally:
        await conn.close()


async def _row_digest(raw_dsn: str, previsit_id: uuid.UUID) -> str:
    """One digest over every byte of the head row and its revisions."""
    head = await _fetch(raw_dsn, "SELECT p::text AS t FROM previsit_record p WHERE id = $1", previsit_id)
    revs = await _fetch(
        raw_dsn,
        "SELECT r::text AS t FROM previsit_revision r WHERE previsit_id = $1 ORDER BY revision",
        previsit_id,
    )
    return hashlib.sha256("\n".join(r["t"] for r in [*head, *revs]).encode()).hexdigest()


# ---------------------------------------------------------------------------------------------------------
# existing row check, bind
# ---------------------------------------------------------------------------------------------------------


async def test_nothing_for_the_day_then_an_empty_row_then_a_filled_one(sm):
    case = _case()
    async with sm() as db:
        assert await store.find_for_day(db, case.person.tc, DAY) == []
    binding, sid = await _bind(sm, case)
    assert binding.created and binding.status == "in_progress" and binding.revision == 0
    async with sm() as db:
        found = await store.find_for_day(db, case.person.tc, DAY)
    assert [(f.status, f.filled, f.revision, f.parts) for f in found] == [("in_progress", False, 0, ())]
    await _write(sm, binding.previsit_id, sid)
    async with sm() as db:
        found = await store.find_for_day(db, case.person.tc, DAY)
        other_day = await store.find_for_day(db, case.person.tc, DAY + dt.timedelta(days=1))
    assert other_day == []
    assert len(found) == 1 and found[0].filled and found[0].status == "filled" and found[0].revision == 1
    assert found[0].written_at is not None and found[0].written_on is not None
    assert found[0].parts == ("ExaminationNoteForm", "frmnewcomplaint")
    assert found[0].previsit_id == binding.previsit_id
    assert (found[0].appointment_id == case.appointments[0].appointment_id) is True


async def test_an_invalid_tc_is_refused_before_any_query(sm):
    async with sm() as db:
        with pytest.raises(store.InvalidTc) as excinfo:
            await store.find_for_day(db, "12345678901", DAY)
        assert "12345678901" not in str(excinfo.value)
        with pytest.raises(store.InvalidTc):
            await store.create_or_bind(
                db, tc=store.ERASED_TC, appointment_id="R1", visit_date=DAY, session_id=uuid.uuid4()
            )


async def test_two_appointments_are_two_rows_and_a_write_to_one_leaves_the_other_unchanged(sm, raw_dsn):
    case = _case()
    first, sid_a = await _bind(sm, case, 0)
    second, sid_b = await _bind(sm, case, 1)
    assert first.previsit_id != second.previsit_id
    await _write(sm, second.previsit_id, sid_b, content_json=_content("ikinci"), html=_html("ikinci"))
    before = await _row_digest(raw_dsn, second.previsit_id)
    await _write(sm, first.previsit_id, sid_a)
    async with sm() as db:
        await store.set_red(db, first.previsit_id, sid_a)
        await db.commit()
    await _write(sm, first.previsit_id, sid_a, content_json=_content(pain="2"), change_kind="part")
    assert await _row_digest(raw_dsn, second.previsit_id) == before
    async with sm() as db:
        found = await store.find_for_day(db, case.person.tc, DAY)
        assert len(found) == 2 and {f.revision for f in found} == {1, 2}
        other = await store.read(db, second.previsit_id)
    assert other.red is False and other.revision == 1 and other.session_id == sid_b


async def test_a_write_from_a_session_bound_to_another_row_is_refused(sm, raw_dsn):
    case = _case()
    first, sid_a = await _bind(sm, case, 0)
    second, sid_b = await _bind(sm, case, 1)
    before = await _row_digest(raw_dsn, first.previsit_id)
    with pytest.raises(store.PrevisitNotBound):
        await _write(sm, first.previsit_id, sid_b)
    async with sm() as db:
        with pytest.raises(store.PrevisitNotBound):
            await store.set_red(db, first.previsit_id, sid_b)
    with pytest.raises(store.PrevisitNotBound):
        await _write(sm, first.previsit_id, uuid.uuid4())
    assert await _row_digest(raw_dsn, first.previsit_id) == before
    # one session, one row: the session of the first appointment cannot take the second as well
    with pytest.raises(store.SessionBoundElsewhere):
        await _bind(sm, case, 1, session_id=sid_a, takeover=True)
    assert second.previsit_id != first.previsit_id


async def test_the_row_column_alone_is_not_enough_the_start_event_must_name_the_row(sm, raw_dsn):
    """Someone who repoints ``session_id`` with SQL still cannot write: the session's chained start
    event names another row."""
    case = _case()
    first, _sid_a = await _bind(sm, case, 0)
    second, sid_b = await _bind(sm, case, 1)
    await _execute(raw_dsn, "UPDATE previsit_record SET session_id = NULL WHERE id = $1", second.previsit_id)
    await _execute(
        raw_dsn, "UPDATE previsit_record SET session_id = $2 WHERE id = $1", first.previsit_id, sid_b
    )
    with pytest.raises(store.PrevisitNotBound):
        await _write(sm, first.previsit_id, sid_b)
    # and a session with no start event at all is not bound either
    stray = uuid.uuid4()
    await _execute(
        raw_dsn, "UPDATE previsit_record SET session_id = $2 WHERE id = $1", first.previsit_id, stray
    )
    with pytest.raises(store.PrevisitNotBound):
        await _write(sm, first.previsit_id, stray)


async def test_concurrent_bind_gives_one_winner(sm):
    case = _case()

    async def attempt() -> str:
        try:
            await _bind(sm, case, 0)
        except store.PrevisitBusy:
            return "busy"
        return "bound"

    results = await asyncio.gather(*(attempt() for _ in range(6)))
    assert sorted(results) == ["bound"] + ["busy"] * 5
    async with sm() as db:
        found = await store.find_for_day(db, case.person.tc, DAY)
    assert len(found) == 1 and found[0].status == "in_progress"


async def test_binding_again_is_idempotent_and_release_frees_the_row(sm):
    case = _case()
    binding, sid = await _bind(sm, case, 0)
    async with sm() as db, db.begin():
        again = await store.create_or_bind(
            db,
            tc=case.person.tc,
            appointment_id=case.appointments[0].appointment_id,
            visit_date=DAY,
            session_id=sid,
        )
    assert again.previsit_id == binding.previsit_id and not again.created
    with pytest.raises(store.PrevisitBusy):
        await _bind(sm, case, 0)
    async with sm() as db, db.begin():
        assert await store.release(db, binding.previsit_id, uuid.uuid4()) is False
        assert await store.release(db, binding.previsit_id, sid) is True
    async with sm() as db:
        row = await store.read(db, binding.previsit_id)
    assert row.status == "empty" and row.session_id is None
    # the booth's copies of the appointment data survive the release
    assert (row.department_code == case.appointments[0].department_code) is True
    rebound, _ = await _bind(sm, case, 0)
    assert rebound.previsit_id == binding.previsit_id and not rebound.created


async def test_takeover_is_explicit(sm):
    """A session that never wrote keeps the row until the caller says its resume window has ended."""
    case = _case()
    binding, old = await _bind(sm, case, 0)
    with pytest.raises(store.PrevisitBusy):
        await _bind(sm, case, 0)
    taken, new = await _bind(sm, case, 0, takeover=True)
    assert taken.previsit_id == binding.previsit_id
    with pytest.raises(store.PrevisitNotBound):
        await _write(sm, binding.previsit_id, old)
    assert (await _write(sm, binding.previsit_id, new)).revision == 1


# ---------------------------------------------------------------------------------------------------------
# write, revisions
# ---------------------------------------------------------------------------------------------------------


async def test_first_write_fills_the_row_and_stamps_date_and_time(sm, raw_dsn):
    case = _case()
    binding, sid = await _bind(sm, case)
    # 23:30 UTC on the 18th is 02:30 on the 19th in Istanbul: the written date is the local one
    at = dt.datetime(2026, 12, 18, 23, 30, tzinfo=dt.UTC)
    result = await _write(sm, binding.previsit_id, sid, now=at, patient_story_approved_at=at)
    assert (result.revision, result.change_kind) == (1, "initial")
    assert result.changed_parts == ("ExaminationNoteForm", "frmnewcomplaint")
    assert result.content_sha256 == hashlib.sha256(store.canonical_json(_content())).hexdigest()
    rows = await _fetch(raw_dsn, "SELECT * FROM previsit_record WHERE id = $1", binding.previsit_id)
    row = rows[0]
    assert row["status"] == "filled" and row["revision"] == 1 and row["session_id"] == sid
    assert row["written_at"] == at and row["written_on"] == dt.date(2026, 12, 19)
    assert row["patient_story_approved_at"] == at and row["red"] is False and row["red_at"] is None
    revs = await _fetch(
        raw_dsn, "SELECT * FROM previsit_revision WHERE previsit_id = $1", binding.previsit_id
    )
    assert len(revs) == 1
    rev = revs[0]
    assert (rev["revision"], rev["change_kind"], rev["session_id"]) == (1, "initial", sid)
    assert rev["written_at"] == at and rev["written_on"] == dt.date(2026, 12, 19)
    assert rev["content_sha256"] == result.content_sha256
    assert (rev["content_json"] == row["content_json"]) and (rev["html"] == row["html"])


async def test_changing_a_part_gives_revision_2_and_revision_1_stays_readable(sm):
    case = _case()
    binding, sid = await _bind(sm, case)
    await _write(sm, binding.previsit_id, sid)
    # the patient comes back: a new session binds the filled row and changes one part
    again, sid2 = await _bind(sm, case)
    assert again.previsit_id == binding.previsit_id and again.status == "filled" and again.revision == 1
    result = await _write(
        sm, binding.previsit_id, sid2, content_json=_content(pain="2"), html=_html("yeni"), change_kind="part"
    )
    assert (result.revision, result.change_kind, result.changed_parts) == (
        2,
        "part",
        ("ExaminationNoteForm",),
    )
    async with sm() as db:
        head = await store.read(db, binding.previsit_id)
        history = await store.history(db, binding.previsit_id)
        one = await store.read_revision(db, binding.previsit_id, 1)
        two = await store.read_revision(db, binding.previsit_id, 2)
        assert await store.read_revision(db, binding.previsit_id, 3) is None
    assert head.revision == 2 and head.status == "filled" and head.session_id == sid2
    assert [(h.revision, h.change_kind, h.changed_parts) for h in history] == [
        (1, "initial", ("ExaminationNoteForm", "frmnewcomplaint")),
        (2, "part", ("ExaminationNoteForm",)),
    ]
    assert one.content_json["ExaminationNoteForm"]["633_LS"] == "1" and one.session_id == sid
    assert two.content_json["ExaminationNoteForm"]["633_LS"] == "2" and two.content_json == head.content_json
    assert (one.html != two.html) and (two.html == head.html)
    # the first session is finished: it cannot write over the second one's work
    with pytest.raises(store.PrevisitNotBound):
        await _write(sm, binding.previsit_id, sid)


async def test_restart_gives_a_restart_revision(sm):
    case = _case()
    binding, sid = await _bind(sm, case)
    await _write(sm, binding.previsit_id, sid)
    _, sid2 = await _bind(sm, case)
    result = await _write(
        sm, binding.previsit_id, sid2, content_json=_content("bastan"), change_kind="restart"
    )
    assert (result.revision, result.change_kind) == (2, "restart")
    assert result.changed_parts == ("ExaminationNoteForm", "frmnewcomplaint")
    async with sm() as db:
        kinds = [h.change_kind for h in await store.history(db, binding.previsit_id)]
    assert kinds == ["initial", "restart"]


async def test_change_kind_follows_the_row_not_the_caller(sm):
    case = _case()
    binding, sid = await _bind(sm, case)
    assert (await _write(sm, binding.previsit_id, sid, change_kind="restart")).change_kind == "initial"
    assert (await _write(sm, binding.previsit_id, sid)).change_kind == "part"
    assert (await _write(sm, binding.previsit_id, sid, change_kind="initial")).change_kind == "part"
    with pytest.raises(ValueError, match="change_kind"):
        await _write(sm, binding.previsit_id, sid, change_kind="rebuilt")


async def test_a_bound_session_that_has_not_written_blocks_a_second_one_on_a_filled_row(sm):
    case = _case()
    binding, sid = await _bind(sm, case)
    await _write(sm, binding.previsit_id, sid)
    _, changing = await _bind(sm, case)
    with pytest.raises(store.PrevisitBusy):
        await _bind(sm, case)
    # the row stays readable as filled for the doctor while the patient is changing a part
    async with sm() as db:
        head = await store.read(db, binding.previsit_id)
    assert head.status == "filled" and head.revision == 1 and head.session_id == changing


# ---------------------------------------------------------------------------------------------------------
# red
# ---------------------------------------------------------------------------------------------------------


async def test_red_never_clears_across_edits_and_restart(sm, raw_dsn):
    case = _case()
    binding, sid = await _bind(sm, case)
    at = dt.datetime(2026, 12, 19, 7, 0, tzinfo=dt.UTC)
    async with sm() as db, db.begin():
        assert await store.set_red(db, binding.previsit_id, sid, now=at) is True
        assert await store.set_red(db, binding.previsit_id, sid) is False  # already latched
    first = await _write(sm, binding.previsit_id, sid, red=False)
    assert first.red is True
    _, sid2 = await _bind(sm, case)
    part = await _write(
        sm, binding.previsit_id, sid2, content_json=_content(pain="2"), change_kind="part", red=False
    )
    _, sid3 = await _bind(sm, case)
    restart = await _write(sm, binding.previsit_id, sid3, change_kind="restart", red=False)
    assert part.red is True and restart.red is True
    rows = await _fetch(raw_dsn, "SELECT red, red_at FROM previsit_record WHERE id = $1", binding.previsit_id)
    assert rows[0]["red"] is True and rows[0]["red_at"] == at
    revs = await _fetch(
        raw_dsn, "SELECT red FROM previsit_revision WHERE previsit_id = $1", binding.previsit_id
    )
    assert [r["red"] for r in revs] == [True, True, True]


async def test_red_set_by_the_write_itself_and_rolled_back_with_its_transaction(sm):
    case = _case()
    binding, sid = await _bind(sm, case)
    async with sm() as db:
        await store.set_red(db, binding.previsit_id, sid)
        await db.rollback()  # the triggering answer was not stored: neither is red
    async with sm() as db:
        assert (await store.read(db, binding.previsit_id)).red is False
    result = await _write(sm, binding.previsit_id, sid, red=True)
    assert result.red is True
    async with sm() as db:
        head = await store.read(db, binding.previsit_id)
    assert head.red is True and head.red_at is not None


# ---------------------------------------------------------------------------------------------------------
# previous-visit context
# ---------------------------------------------------------------------------------------------------------

CONTEXT_SQL = (
    "INSERT INTO previsit_record (tc, appointment_id, visit_date, previous_context, previous_context_at)"
    " VALUES ($1, $2, $3, $4::jsonb, now())"
    " ON CONFLICT (tc, appointment_id) DO UPDATE"
    " SET previous_context = EXCLUDED.previous_context, previous_context_at = EXCLUDED.previous_context_at"
)


async def test_a_context_written_by_sql_is_read_by_the_next_session(sm, raw_dsn):
    case = _case()
    appt = case.appointments[0]
    context = '{"schema": "onvizit.prev-context/1", "known": {"medicines": ["sentetik-ilac"]}}'
    await _execute(raw_dsn, CONTEXT_SQL, case.person.tc, appt.appointment_id, DAY, context)
    async with sm() as db:
        found = await store.find_for_day(db, case.person.tc, DAY)
    assert len(found) == 1 and found[0].status == "empty" and not found[0].filled and found[0].has_context
    binding, sid = await _bind(sm, case)
    assert not binding.created and binding.has_context and binding.status == "in_progress"
    async with sm() as db:
        got = await store.read_context(db, binding.previsit_id)
        row = await store.read(db, binding.previsit_id)
    assert got == {"schema": "onvizit.prev-context/1", "known": {"medicines": ["sentetik-ilac"]}}
    # binding filled the booth's columns and left the owner's column alone
    assert (
        (row.department_code == appt.department_code)
        and row.identifiers != {}
        and row.previous_context == got
    )
    # the booth never writes the column: a write keeps the owner's value byte for byte
    await _write(sm, binding.previsit_id, sid)
    rows = await _fetch(
        raw_dsn, "SELECT previous_context::text AS c FROM previsit_record WHERE id = $1", row.id
    )
    await _execute(raw_dsn, CONTEXT_SQL, case.person.tc, appt.appointment_id, DAY, "{}")
    async with sm() as db:
        assert await store.read_context(db, binding.previsit_id) is None  # {} means: run as planned
        assert (
            await store.read(db, binding.previsit_id)
        ).revision == 1  # the owner's upsert kept the content
    assert "sentetik-ilac" in rows[0]["c"]


async def test_no_context_reads_as_none(sm):
    case = _case()
    binding, _ = await _bind(sm, case)
    async with sm() as db:
        assert await store.read_context(db, binding.previsit_id) is None
        with pytest.raises(store.PrevisitNotFound):
            await store.read_context(db, uuid.uuid4())


# ---------------------------------------------------------------------------------------------------------
# identifiers stay on the row
# ---------------------------------------------------------------------------------------------------------


async def test_no_identifier_or_content_in_events_audit_or_logs(sm, raw_dsn, caplog):
    case = _case()
    caplog.set_level(logging.DEBUG)
    binding, sid = await _bind(sm, case)
    await _write(sm, binding.previsit_id, sid, content_json=_content(name=case.person.last_name))
    async with sm() as db, db.begin():
        await store.set_red(db, binding.previsit_id, sid)
    with pytest.raises(store.PrevisitNotBound) as excinfo:
        await _write(sm, binding.previsit_id, uuid.uuid4())
    needles = [case.person.tc, case.person.last_name, case.appointments[0].appointment_id, PHRASE, STORY]
    logged = "\n".join(r.getMessage() for r in caplog.records) + str(excinfo.value)
    rows = await _fetch(
        raw_dsn, "SELECT e::text AS t FROM events e UNION ALL SELECT a::text FROM audit_log a"
    )
    haystack = logged + "\n".join(r["t"] for r in rows)
    assert [n in haystack for n in needles] == [False] * len(needles)
    assert str(binding.previsit_id) in haystack  # the row id is how a record is named


# ---------------------------------------------------------------------------------------------------------
# verification and the daily checkpoint
# ---------------------------------------------------------------------------------------------------------


async def test_verify_passes_and_detects_a_changed_revision_and_a_changed_head(sm, raw_dsn):
    case = _case()
    binding, sid = await _bind(sm, case)
    await _write(sm, binding.previsit_id, sid)
    await _write(sm, binding.previsit_id, sid, content_json=_content(pain="3"))
    await _bind(sm, case, 1)  # an in-progress row with no content is fine
    async with sm() as db:
        report = await store.verify(db)
    assert report.ok and report.checked == 2 and report.first_bad is None
    await _execute(
        raw_dsn, "UPDATE previsit_record SET html = html || ' ' WHERE id = $1", binding.previsit_id
    )
    async with sm() as db:
        report = await store.verify(db)
    assert not report.ok and report.first_bad == f"{binding.previsit_id}:2:head"
    await _execute(
        raw_dsn, "UPDATE previsit_record SET html = rtrim(html) WHERE id = $1", binding.previsit_id
    )
    await _execute(raw_dsn, "ALTER TABLE previsit_revision DISABLE TRIGGER previsit_revision_append_only")
    await _execute(
        raw_dsn,
        "UPDATE previsit_revision SET content_json = '{\"x\": 1}' WHERE previsit_id = $1 AND revision = 1",
        binding.previsit_id,
    )
    async with sm() as db:
        report = await store.verify(db)
    assert not report.ok and report.first_bad == f"{binding.previsit_id}:1:content_sha256"


async def test_daily_checkpoint_covers_the_revisions(sm, raw_dsn):
    async with sm() as db, db.begin():
        heads = await checkpoints.heads(db)
    assert store.CHAIN not in heads  # no pre-visit yet: the checkpoint document is what it was before
    case = _case()
    binding, sid = await _bind(sm, case)
    old = checkpoints.utcnow() - dt.timedelta(hours=1)
    await _write(sm, binding.previsit_id, sid, now=old)
    await _write(sm, binding.previsit_id, sid, content_json=_content(pain="2"))  # too fresh: next checkpoint
    async with sm() as db, db.begin():
        row = await checkpoints.write_daily(db)
    assert row.heads[store.CHAIN]["count"] == 1
    async with sm() as db:
        assert (await checkpoints.verify(db)).ok
    # a consistent rewrite (content and its digest) passes the row check but not the checkpoint
    forged = {"schema": "onvizit.previsit/1", "frmnewcomplaint": {"complaintdefination": "x"}}
    await _execute(raw_dsn, "ALTER TABLE previsit_revision DISABLE TRIGGER previsit_revision_append_only")
    await _execute(
        raw_dsn,
        "UPDATE previsit_revision SET content_json = $2::jsonb, content_sha256 = $3"
        " WHERE previsit_id = $1 AND revision = 1",
        binding.previsit_id,
        store.canonical_json(forged).decode(),
        hashlib.sha256(store.canonical_json(forged)).hexdigest(),
    )
    async with sm() as db:
        report = await checkpoints.verify(db)
    assert not report.ok and report.first_bad.endswith(f":{store.CHAIN}")


# ---------------------------------------------------------------------------------------------------------
# erasure and retention
# ---------------------------------------------------------------------------------------------------------


async def _inventory(raw_dsn: str, root: Path, needles: list[str]) -> list[str]:
    """Every column of every table as text, every file name and every file's bytes: where a needle is
    still readable. Returns places, never values."""
    places: list[str] = []
    conn = await asyncpg.connect(raw_dsn)
    try:
        tables = await conn.fetch("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
        for t in tables:
            name = t["tablename"]
            for r in await conn.fetch(f'SELECT x::text AS t FROM "{name}" x'):  # noqa: S608 - catalogue name
                places += [f"table:{name}" for n in needles if n in r["t"]]
    finally:
        await conn.close()
    for path in root.rglob("*") if root.exists() else []:
        rel = str(path.relative_to(root))
        places += [f"file_name:{rel}" for n in needles if n in rel]
        if path.is_file():
            data = path.read_bytes()
            places += [f"file:{rel}" for n in needles if n.encode() in data]
    return places


async def _filled_person(
    sm, raw_dsn, storage, case: SyntheticCase
) -> tuple[list[uuid.UUID], uuid.UUID, list[str]]:
    """Two appointments, both written (one twice, one red), a lookup ticket, and research files linked
    from the first row."""
    research_id = uuid.uuid4()
    folder = f"research/2026/12/19/{research_id}"
    keys = [f"{folder}/chunks/001.wav", f"{folder}/chunks/001.txt"]
    for key in keys:
        await storage.put(key, f"{STORY} ses".encode(), "application/octet-stream")
    refs = {"consent": True, "research_id": str(research_id), "folder": folder, "chunks": 1}
    ids: list[uuid.UUID] = []
    for n in (0, 1):
        binding, sid = await _bind(sm, case, n)
        content = _content(name=case.person.last_name)
        await _write(
            sm, binding.previsit_id, sid, content_json=content, research_refs=refs if n == 0 else None
        )
        ids.append(binding.previsit_id)
    _, sid = await _bind(sm, case, 0)
    await _write(sm, ids[0], sid, content_json=_content(pain="2"), change_kind="part", red=True)
    async with sm() as db, db.begin():
        db.add(
            ResearchRecord(
                research_id=research_id,
                withdrawal_code_sha256=hashlib.sha256(research_id.bytes).hexdigest(),
                object_keys=keys,
                created_at=DAY,
            )
        )
    await _execute(
        raw_dsn,
        "INSERT INTO lookup_ticket (id, kiosk_id, tc, result, expires_at)"
        " VALUES ($1, 'kiosk-1', $2, $3::jsonb, now() + interval '5 minutes')",
        uuid.uuid4(),
        case.person.tc,
        f'{{"last_name": "{case.person.last_name}"}}',
    )
    needles = [case.person.tc, case.person.last_name, PHRASE, STORY]
    needles += [a.appointment_id for a in case.appointments[:2]]
    needles += [a.doctor_name for a in case.appointments[:2]]
    return ids, research_id, needles


async def test_after_erasure_nothing_readable_is_left_for_that_person(sm, raw_dsn, storage):
    people = IdentityGenerator(18)
    case, bystander = people.case("multiple", on=DAY), people.case("multiple", on=DAY)
    ids, research_id, needles = await _filled_person(sm, raw_dsn, storage, case)
    # another person, with another doctor and other words, whose row must not change
    keep, keep_sid = await _bind(sm, bystander, 2)
    await _write(
        sm, keep.previsit_id, keep_sid, content_json=_content("komsu"), html=_html("komsu"), patient_story="k"
    )
    keep_before = await _row_digest(raw_dsn, keep.previsit_id)
    assert await _inventory(raw_dsn, storage.root, needles)  # the inventory does see the person first

    async with sm() as db, db.begin():
        report = await store.erase_person(db, storage, case.person.tc, actor="op-test")
    assert (report.rows, report.revisions, report.research_objects, report.lookup_tickets) == (2, 3, 2, 1)
    assert sorted(report.previsit_ids) == sorted(ids)

    assert await _inventory(raw_dsn, storage.root, needles) == []
    assert not (storage.root / "research" / "2026" / "12" / "19" / str(research_id)).exists()
    async with sm() as db:
        assert await store.find_for_day(db, case.person.tc, DAY) == []
        head = await store.read(db, ids[0])
        history = await store.history(db, ids[0])
        assert await store.read_context(db, ids[0]) is None
        assert (await store.verify(db)).ok
        assert await db.get(ResearchRecord, research_id) is None
    # what is left is a skeleton: dates, revision numbers, red; no session link, no content
    assert head.erased and head.status == "empty" and head.session_id is None and head.content_json is None
    assert head.red is True and head.revision == 2 and head.visit_date == DAY
    assert [(h.revision, h.content_json, h.html, h.patient_story) for h in history] == [
        (1, {}, "", None),
        (2, {}, "", None),
    ]
    assert {h.session_id for h in history} == {uuid.UUID(int=0)}
    # the append-only guard is back, and the other person's bytes did not change
    conn = await asyncpg.connect(raw_dsn)
    try:
        with pytest.raises(asyncpg.PostgresError):
            await conn.execute("UPDATE previsit_revision SET html = 'x'")
    finally:
        await conn.close()
    assert await _row_digest(raw_dsn, keep.previsit_id) == keep_before
    # it is recorded that it ran: one audit row per erased pre-visit, with counts and no identifier
    audits = await _fetch(
        raw_dsn, "SELECT actor_sub, target_id, details FROM audit_log WHERE action = $1", store.AUDIT_ERASED
    )
    assert sorted(a["target_id"] for a in audits) == sorted(str(i) for i in ids)
    assert {a["actor_sub"] for a in audits} == {"op-test"}
    async with sm() as db:
        assert (await audit.verify(db, audit.ADMIN)).ok
    # the same person can come again: a fresh row, no trace of the old one
    again, _ = await _bind(sm, case, 0)
    assert again.created and again.previsit_id not in ids


async def test_erasure_of_an_unknown_person_changes_nothing_and_a_second_run_finds_nothing(
    sm, raw_dsn, storage
):
    case = _case()
    ids, _, _ = await _filled_person(sm, raw_dsn, storage, case)
    async with sm() as db, db.begin():
        nothing = await store.erase_person(db, storage, _case(99).person.tc, actor="op-test")
        assert nothing.rows == 0
        first = await store.erase_person(db, storage, case.person.tc, actor="op-test")
        second = await store.erase_person(db, storage, case.person.tc, actor="op-test")
    assert first.rows == 2 and second.rows == 0
    audits = await _fetch(raw_dsn, "SELECT 1 FROM audit_log WHERE action = $1", store.AUDIT_ERASED)
    assert len(audits) == len(ids)


async def test_erasure_that_cannot_remove_the_files_changes_nothing(sm, raw_dsn, storage):
    """A research folder outside the research tree is not removed on trust: the run stops first."""
    case = _case()
    binding, sid = await _bind(sm, case)
    await _write(sm, binding.previsit_id, sid, research_refs={"consent": True, "folder": "../elsewhere"})
    before = await _row_digest(raw_dsn, binding.previsit_id)
    with pytest.raises(RuntimeError):
        async with sm() as db, db.begin():
            await store.erase_person(db, storage, case.person.tc, actor="op-test")
    assert await _row_digest(raw_dsn, binding.previsit_id) == before
    conn = await asyncpg.connect(raw_dsn)
    try:
        with pytest.raises(asyncpg.PostgresError):
            await conn.execute("DELETE FROM previsit_revision")
    finally:
        await conn.close()


async def test_an_erased_row_takes_no_write(sm, raw_dsn, storage):
    case = _case()
    binding, sid = await _bind(sm, case)
    await _write(sm, binding.previsit_id, sid)
    async with sm() as db, db.begin():
        await store.erase_person(db, storage, case.person.tc, actor="op-test")
    with pytest.raises(store.PrevisitErased):
        await _write(sm, binding.previsit_id, sid)


async def test_erasure_does_not_break_the_daily_checkpoint(sm, raw_dsn, storage):
    case = _case()
    binding, sid = await _bind(sm, case)
    await _write(sm, binding.previsit_id, sid, now=checkpoints.utcnow() - dt.timedelta(hours=1))
    async with sm() as db, db.begin():
        await checkpoints.write_daily(db)
    async with sm() as db, db.begin():
        await store.erase_person(db, storage, case.person.tc, actor="op-test")
    async with sm() as db:
        assert (await checkpoints.verify(db)).ok


async def test_retention_unset_keeps_rows_and_set_blanks_the_old_ones(sm, raw_dsn, storage):
    assert Settings.model_fields["previsit_retention_days"].default is None
    old, new = _case(18), _case(81)
    binding, sid = await _bind(sm, old)
    await _write(sm, binding.previsit_id, sid)
    await _execute(
        raw_dsn,
        "UPDATE previsit_record SET visit_date = $2 WHERE id = $1",
        binding.previsit_id,
        DAY - dt.timedelta(40),
    )
    fresh, fresh_sid = await _bind(sm, new)
    await _write(sm, fresh.previsit_id, fresh_sid)
    async with sm() as db, db.begin():
        assert await store.apply_retention(db, storage, None, today=DAY) == 0  # unset: rows are kept
        assert (await store.read(db, binding.previsit_id)).status == "filled"
        assert await store.apply_retention(db, storage, 30, today=DAY) == 1
        assert await store.apply_retention(db, storage, 30, today=DAY) == 0
    async with sm() as db:
        assert (await store.read(db, binding.previsit_id)).erased
        assert (await store.read(db, fresh.previsit_id)).status == "filled"
    audits = await _fetch(
        raw_dsn, "SELECT actor_sub, details FROM audit_log WHERE action = $1", store.AUDIT_ERASED
    )
    assert [a["actor_sub"] for a in audits] == ["retention"]


# ---------------------------------------------------------------------------------------------------------
# operator commands
# ---------------------------------------------------------------------------------------------------------


def _cli(db_url: str, *args: str) -> int:
    return cli.admin_main([*args, "--database-url", db_url])


def _seed(db_url: str, raw_dsn: str, storage: FilesystemStorage, case: SyntheticCase) -> list[uuid.UUID]:
    async def go() -> list[uuid.UUID]:
        engine = make_engine(db_url, "null")
        try:
            ids, _, _ = await _filled_person(make_sessionmaker(engine), raw_dsn, storage, case)
            return ids
        finally:
            await engine.dispose()

    return asyncio.run(go())


def test_previsit_verify_command(db_url, raw_dsn, storage, capsys):
    case = _case()
    ids = _seed(db_url, raw_dsn, storage, case)
    assert _cli(db_url, "previsit", "verify") == 0
    assert '"ok": true' in capsys.readouterr().out
    asyncio.run(_execute(raw_dsn, "UPDATE previsit_record SET html = 'x' WHERE id = $1", ids[1]))
    assert _cli(db_url, "previsit", "verify") == 1
    out = capsys.readouterr().out
    assert '"ok": false' in out and str(ids[1]) in out
    assert case.person.tc not in out and PHRASE not in out


def test_previsit_erase_command_reads_the_tc_from_standard_input(
    db_url, raw_dsn, storage, capsys, monkeypatch
):
    case = _case()
    _seed(db_url, raw_dsn, storage, case)
    monkeypatch.setenv("ONVIZIT_STORAGE_ROOT", str(storage.root))
    monkeypatch.setenv("ONVIZIT_STORAGE_BACKEND", "filesystem")
    monkeypatch.setenv("ONVIZIT_STORAGE_ENCRYPT", "false")
    monkeypatch.setattr("sys.stdin", io.StringIO("not-a-tc\n"))
    assert _cli(db_url, "previsit", "erase", "--actor", "op-test") == 2
    monkeypatch.setattr("sys.stdin", io.StringIO(case.person.tc + "\n"))
    assert _cli(db_url, "previsit", "erase", "--actor", "op-test") == 0
    captured = capsys.readouterr()
    assert "pre-visits erased: 2" in captured.out and "research files deleted: 2" in captured.out
    assert case.person.tc not in captured.out + captured.err
    needles = [case.person.tc, case.person.last_name, PHRASE, STORY]
    assert asyncio.run(_inventory(raw_dsn, storage.root, needles)) == []
    # the number is never an argument: it would stay in the shell history and the process list
    with pytest.raises(SystemExit):
        _cli(db_url, "previsit", "erase", "--actor", "op-test", "--tc", case.person.tc)


@pytest.fixture
def scratch_install() -> Iterator[tuple[str, str, str, str]]:
    """A database made the way the pod's is (owner decision 67): empty, and owned by a login that is no
    superuser and may create neither roles nor databases. Our migrations create every object in it.
    Gives the owner's two addresses (SQLAlchemy, plain) and those of a second login that holds every
    table privilege but owns nothing."""
    tag = uuid.uuid4().hex[:12]
    owner, other, name = f"onvizit_own_{tag}", f"onvizit_oth_{tag}", f"onvizit_s_{tag}"
    word = uuid.uuid4().hex  # made up for this run; never a real login
    at = urlsplit(ADMIN_DSN)
    host = f"{at.hostname}:{at.port or 5432}"

    def plain(role: str) -> str:
        return f"postgresql://{role}:{word}@{host}/{name}"

    def sa(role: str) -> str:
        return plain(role).replace("postgresql://", "postgresql+asyncpg://", 1)

    limits = "LOGIN NOSUPERUSER NOCREATEROLE NOCREATEDB"
    for role in (owner, other):
        asyncio.run(_execute(ADMIN_DSN, f"CREATE ROLE {role} {limits} PASSWORD '{word}'"))
    asyncio.run(_execute(ADMIN_DSN, f"CREATE DATABASE {name} OWNER {owner}"))
    try:
        upgrade_head(sa(owner))
        asyncio.run(_execute(plain(owner), f"GRANT ALL ON ALL TABLES IN SCHEMA public TO {other}"))
        yield sa(owner), plain(owner), sa(other), plain(other)
    finally:
        asyncio.run(_execute(ADMIN_DSN, f"DROP DATABASE IF EXISTS {name} WITH (FORCE)"))
        for role in (other, owner):
            asyncio.run(_execute(ADMIN_DSN, f"DROP ROLE IF EXISTS {role}"))


def test_erase_passes_its_owner_check_on_a_from_scratch_install(
    scratch_install, storage, capsys, monkeypatch
):
    """Owner decision 67: we create the database objects, so our login owns the tables and the erase
    command needs no superuser and no database administrator. A login that only holds privileges is
    refused and changes nothing."""
    owner_url, owner_dsn, other_url, other_dsn = scratch_install
    ours = "SELECT tableowner = current_user AS ours FROM pg_tables WHERE schemaname = 'public'"
    tables = asyncio.run(_fetch(owner_dsn, ours))
    assert len(tables) > 10 and all(t["ours"] for t in tables)
    assert asyncio.run(_fetch(owner_dsn, "SELECT rolsuper FROM pg_roles WHERE rolname = current_user")) == [
        (False,)
    ]

    case = _case()
    _seed(owner_url, owner_dsn, storage, case)
    monkeypatch.setenv("ONVIZIT_STORAGE_ROOT", str(storage.root))
    monkeypatch.setenv("ONVIZIT_STORAGE_BACKEND", "filesystem")
    monkeypatch.setenv("ONVIZIT_STORAGE_ENCRYPT", "false")
    get_settings.cache_clear()  # another test's storage folder must not be the one that is emptied
    needles = [case.person.tc, case.person.last_name, PHRASE, STORY]

    monkeypatch.setattr("sys.stdin", io.StringIO(case.person.tc + "\n"))
    assert _cli(other_url, "previsit", "erase", "--actor", "op-test") == 2
    assert "refused: erasure must run as the owner of the pre-visit tables" in capsys.readouterr().err
    assert asyncio.run(_inventory(other_dsn, storage.root, needles))  # nothing was changed

    monkeypatch.setattr("sys.stdin", io.StringIO(case.person.tc + "\n"))
    assert _cli(owner_url, "previsit", "erase", "--actor", "op-test") == 0
    done = capsys.readouterr().out
    assert "pre-visits erased: 2" in done and "research files deleted: 2" in done
    assert asyncio.run(_inventory(owner_dsn, storage.root, needles)) == []
    # the history is append-only again once the command has ended
    with pytest.raises(asyncpg.PostgresError):
        asyncio.run(_execute(owner_dsn, "DELETE FROM previsit_revision"))
    get_settings.cache_clear()


def test_previsit_retention_command_does_nothing_while_the_setting_is_unset(
    db_url, raw_dsn, storage, capsys, monkeypatch
):
    case = _case()
    _seed(db_url, raw_dsn, storage, case)
    monkeypatch.setenv("ONVIZIT_STORAGE_ROOT", str(storage.root))
    monkeypatch.setenv("ONVIZIT_STORAGE_BACKEND", "filesystem")
    monkeypatch.setenv("ONVIZIT_STORAGE_ENCRYPT", "false")
    monkeypatch.delenv("ONVIZIT_PREVISIT_RETENTION_DAYS", raising=False)
    assert _cli(db_url, "previsit", "retention") == 0
    assert "retention is not set" in capsys.readouterr().out
    rows = asyncio.run(_fetch(raw_dsn, "SELECT count(*) AS n FROM previsit_record WHERE status = 'filled'"))
    assert rows[0]["n"] == 2


def test_previsit_check_command_reports_one_session_row(db_url, raw_dsn, storage, capsys, monkeypatch):
    """``onvizit-admin previsit check`` (``onvizitctl acceptance``): the panel's checks for the row of one
    session, check names and codes only."""
    monkeypatch.setenv("ONVIZIT_FORMS_DIR", str(Path(__file__).resolve().parents[3] / "content" / "forms"))
    get_settings.cache_clear()
    case = _case()
    ids = _seed(db_url, raw_dsn, storage, case)
    session = asyncio.run(_fetchval(raw_dsn, "SELECT session_id FROM previsit_record WHERE id = $1", ids[0]))
    code = _cli(db_url, "previsit", "check", "--session-id", str(session))
    report = json.loads(capsys.readouterr().out)
    assert report["status"] == "filled"
    assert {c["check"] for c in report["checks"]} >= {"history", "form_json", "page", "red", "story"}
    assert code == (0 if all(c["ok"] for c in report["checks"]) else 1)
    assert case.person.tc not in json.dumps(report)
    assert _cli(db_url, "previsit", "check", "--session-id", str(uuid.uuid4())) == 1
    assert json.loads(capsys.readouterr().out) == {"status": "not_found", "checks": []}
    get_settings.cache_clear()
