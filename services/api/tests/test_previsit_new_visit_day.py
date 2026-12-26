"""A new visit never shows a previous visit's report (12-24 review, issue 1).

On 12-24 a demo patient's appointment service gave the same appointment id as on 12-23. The day's row
lookup (by date) found nothing, the bind (by T.C. and appointment id only) took the 12-23 row, filled and
RED, and the new session that never wrote left the doctor the 12-23 report as today's. Now that earlier
row moves aside (content, history and red kept; red is latched by migration 0008) and the new visit gets a
row of its own. Assertions compare booleans, counts and dates, never a T.C., a name or content.
"""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any

import asyncpg
import pytest
from onvizit_devtools.identities import IdentityGenerator, SyntheticCase

from onvizit_api import admin_previsit, eventstore
from onvizit_api import previsit_store as store
from onvizit_api.auth import Principal
from onvizit_api.db import make_engine, make_sessionmaker

pytestmark = pytest.mark.integration

DAY1 = dt.date(2026, 12, 23)
DAY2 = dt.date(2026, 12, 24)


@pytest.fixture
async def sm(db_url):
    engine = make_engine(db_url)
    yield make_sessionmaker(engine)
    await engine.dispose()


def _case() -> SyntheticCase:
    return IdentityGenerator(1224).case("single", on=DAY1)


def _content() -> dict[str, Any]:
    return {
        "schema": "onvizit.previsit/1",
        "form_map_version": "muayene-1",
        "frmnewcomplaint": {"complaintdefination": "sentetik", "9900_TC": "sentetik"},
        "ExaminationNoteForm": {"633_LS": "1"},
        "other": {},
        "_onvizit": {"red": {"value": True}},
    }


async def _bind(
    sm, case: SyntheticCase, day: dt.date, *, takeover: bool = False
) -> tuple[store.Binding, uuid.UUID]:
    sid = uuid.uuid4()
    async with sm() as db, db.begin():
        binding = await store.create_or_bind(
            db,
            tc=case.person.tc,
            appointment_id=case.appointments[0].appointment_id,
            visit_date=day,
            session_id=sid,
            takeover=takeover,
        )
        await eventstore.append(
            db, sid, "session_started", {"language": "tr", **store.start_event_payload(binding)}
        )
    return binding, sid


async def _fetch(raw_dsn: str, sql: str, *args: Any) -> list[asyncpg.Record]:
    conn = await asyncpg.connect(raw_dsn)
    try:
        return await conn.fetch(sql, *args)
    finally:
        await conn.close()


async def test_a_new_visit_day_gets_a_clean_row_and_the_earlier_red_report_stays_its_own(sm, raw_dsn) -> None:
    case = _case()
    appointment_id = case.appointments[0].appointment_id
    first, sid1 = await _bind(sm, case, DAY1)
    async with sm() as db, db.begin():
        await store.set_red(db, first.previsit_id, sid1)
        await store.write(
            db,
            first.previsit_id,
            sid1,
            content_json=_content(),
            html="<p>x</p>",
            red=True,
            completion="incomplete",
        )

    second, sid2 = await _bind(sm, case, DAY2)

    # The new visit's row: its own, empty, not red, bound to the new session.
    assert second.previsit_id != first.previsit_id and second.created and second.revision == 0
    async with sm() as db:
        today = await store.find_for_appointment(db, case.person.tc, appointment_id, DAY2)
        assert today is not None and today.previsit_id == second.previsit_id
        assert not today.filled and today.revision == 0 and today.session_id == sid2
        new = await store.read(db, second.previsit_id)
        assert new.content_json is None and new.red is False
        # The earlier visit: content, history and red kept, unbound, under its own date, still sound.
        assert await store.check(db, first.previsit_id) is None
        earlier = await store.read(db, first.previsit_id)  # still readable, red and all
        assert earlier.content_json == _content() and earlier.red is True
    old = (await _fetch(raw_dsn, "SELECT * FROM previsit_record WHERE id = $1", first.previsit_id))[0]
    assert old["appointment_id"] == f"{appointment_id}{store.PREVIOUS_VISIT_MARK}{DAY1.isoformat()}"
    assert old["red"] is True and old["revision"] == 1 and old["session_id"] is None
    assert old["visit_date"] == DAY1
    # Its session can no longer write to it.
    async with sm() as db, db.begin():
        with pytest.raises(store.PrevisitNotBound):
            await store.write(db, first.previsit_id, sid1, content_json=_content(), html="<p>y</p>")
    audit = await _fetch(
        raw_dsn,
        "SELECT target_id, details::text AS d FROM audit_log WHERE action = $1",
        store.AUDIT_PREVIOUS_VISIT,
    )
    assert [a["target_id"] for a in audit] == [str(first.previsit_id)]
    assert case.person.tc not in audit[0]["d"] and DAY2.isoformat() in audit[0]["d"]


async def test_the_same_day_and_an_unwritten_row_are_not_set_aside(sm, raw_dsn) -> None:
    case = _case()
    first, _sid = await _bind(sm, case, DAY1)  # bound, nothing written
    again, _ = await _bind(sm, case, DAY2)
    assert again.previsit_id == first.previsit_id  # an empty row simply serves the new day
    async with sm() as db:
        assert (await store.read(db, first.previsit_id)).visit_date == DAY2
    # The same day, the earlier session still holds the empty row: a new session takes it only as the booth
    # does once that session was closed without writing (``takeover``).
    async with sm() as db, db.begin():
        with pytest.raises(store.PrevisitBusy):
            await store.create_or_bind(
                db,
                tc=case.person.tc,
                appointment_id=case.appointments[0].appointment_id,
                visit_date=DAY2,
                session_id=uuid.uuid4(),
            )
    filled, sid = await _bind(sm, case, DAY2, takeover=True)
    async with sm() as db, db.begin():
        await store.write(db, filled.previsit_id, sid, content_json=_content(), html="<p>x</p>")
    same_day, _ = await _bind(sm, case, DAY2)
    assert same_day.previsit_id == filled.previsit_id  # the same visit day keeps its row (resume, redo)
    audit = await _fetch(
        raw_dsn, "SELECT count(*) AS n FROM audit_log WHERE action = $1", store.AUDIT_PREVIOUS_VISIT
    )
    assert audit[0]["n"] == 0


async def test_a_third_visit_sets_the_second_aside_under_its_own_date(sm, raw_dsn) -> None:
    case = _case()
    appointment_id = case.appointments[0].appointment_id
    ids = []
    for day in (DAY1, DAY2, DAY2 + dt.timedelta(days=1)):
        binding, sid = await _bind(sm, case, day)
        async with sm() as db, db.begin():
            await store.write(db, binding.previsit_id, sid, content_json=_content(), html="<p>x</p>")
        ids.append(binding.previsit_id)
    assert len(set(ids)) == 3
    rows = await _fetch(
        raw_dsn,
        "SELECT appointment_id FROM previsit_record WHERE id = ANY($1::uuid[]) ORDER BY visit_date",
        ids,
    )
    mark = store.PREVIOUS_VISIT_MARK
    assert [r["appointment_id"] for r in rows] == [
        f"{appointment_id}{mark}{DAY1.isoformat()}",
        f"{appointment_id}{mark}{DAY2.isoformat()}",
        appointment_id,
    ]


async def test_the_earlier_red_row_set_aside_stays_listed_on_the_admin_side_with_its_red(sm) -> None:
    """C-MED: the owner moves rows to the doctor side from the admin panel's records; a row set aside must
    stay there, under its own visit date and with its red, or an earlier RED report would vanish."""
    case = _case()
    first, sid1 = await _bind(sm, case, DAY1)
    async with sm() as db, db.begin():
        await store.set_red(db, first.previsit_id, sid1)
        await store.write(db, first.previsit_id, sid1, content_json=_content(), html="<p>x</p>", red=True)
    second, _ = await _bind(sm, case, DAY2)
    who = Principal(sub="kayit-okur", realm="ops", roles=frozenset({"records_viewer"}))
    async with sm() as db, db.begin():
        earlier = await admin_previsit.list_rows(db, who, day=DAY1.isoformat())
        today = await admin_previsit.list_rows(db, who, day=DAY2.isoformat())
        red_only = await admin_previsit.list_rows(db, who, red=True)
    assert [(i["id"], i["red"], i["status"]) for i in earlier["items"]] == [
        (str(first.previsit_id), True, "filled")
    ]
    assert [i["id"] for i in today["items"]] == [str(second.previsit_id)]
    assert str(first.previsit_id) in [i["id"] for i in red_only["items"]]
