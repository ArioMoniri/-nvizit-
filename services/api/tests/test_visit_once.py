"""One pre-visit per appointment (owner rule, on-site request 2026-12-23), at the API on Postgres:

- a completed pre-visit blocks a new one for that appointment (``previsit_done``), until an admin reopens
  it (audited), and then once;
- one left mid-way (in progress, or written as incomplete when it timed out) is given back after a booth
  reset: the same session, the same answers, the next unanswered item, a red already raised still raised;
- a consent text that changed since is asked again before the interview goes on.

Every identity is generated at run time."""

from __future__ import annotations

import datetime as dt
from typing import Any

import pytest
from onvizit_devtools.identities import IdentityGenerator

from onvizit_api import previsit_flow
from onvizit_api import previsit_store as store
from onvizit_api.canonical import utcnow
from onvizit_api.consent import AI_CROSS_BORDER, HEALTH_DATA
from onvizit_api.models import PrevisitRecord
from tests.pod import TEXT_HASH, case, safe_value

pytestmark = pytest.mark.integration

RED_ITEM = "blood_vomit_stool"  # a red-flag question every dahiliye interview asks
SHOWN = {HEALTH_DATA: TEXT_HASH, AI_CROSS_BORDER: TEXT_HASH}


def gen() -> IdentityGenerator:
    return IdentityGenerator(seed=2312)


def later(pod: Any) -> dt.datetime:
    return utcnow() + dt.timedelta(minutes=pod.services.settings.idle_minutes + 1)


async def reset(pod: Any, sid: str) -> None:
    """The booth's reset (done, idle, "not me"): its cookie stops working at once."""
    assert (await pod.client.post("/api/v1/booth/reset")).status_code == 200
    assert (await pod.client.get(f"/api/v1/sessions/{sid}/state")).status_code == 401


async def answers(pod: Any, sid: str) -> list[tuple[str, str]]:
    rows = await pod.fetch(
        "SELECT payload->>'item_id' AS i, payload->>'value' AS v FROM events"
        " WHERE session_id = $1 AND type = 'answer_recorded' ORDER BY seq",
        sid,
    )
    return [(r["i"], r["v"]) for r in rows]


async def test_a_completed_previsit_blocks_a_new_one_until_an_admin_reopens_it_once(pod_factory) -> None:
    one = case(gen(), "dahiliye")
    pod = pod_factory(one)
    sid, state = await pod.interview(one.person.tc)
    assert state["screen"] == "story"
    row = await pod.row(one.person.tc)
    assert (row["status"], row["completion"], row["revision"]) == ("filled", "complete", 1)
    found = await pod.lookup(one.person.tc)  # one lookup: the booth allows 5 a minute per kiosk
    for body in ({}, {"on_existing": "restart"}):
        r = await pod.session(found["lookup_id"], **body)
        assert r.status_code == 409 and r.json()["error"]["code"] == "previsit_done", r.text
        assert sid not in r.text and one.person.last_name not in r.text  # no detail of it
    assert len(await pod.fetch("SELECT DISTINCT session_id FROM events")) == 1

    async with pod.services.sessionmaker() as db, db.begin():
        assert await store.reopen(
            db, row["id"], actor_sub="op-1", actor_realm="ops", roles=["platform_operator"], reason="other"
        )
    r = await pod.session(found["lookup_id"])  # the same ticket: refusals do not use it up
    assert r.status_code == 409 and r.json()["error"]["code"] == "previsit_exists"  # the booth asks first
    sid2, state = await pod.interview(one.person.tc, on_existing="restart")
    assert sid2 != sid and state["screen"] == "story"
    kinds = [(r["revision"], r["change_kind"]) for r in await pod.revisions(one.person.tc)]
    assert kinds == [(1, "initial"), (2, "restart")]
    # Once: the new complete write closes it again.
    found = await pod.lookup(one.person.tc)
    r = await pod.session(found["lookup_id"], on_existing="restart")
    assert r.status_code == 409 and r.json()["error"]["code"] == "previsit_done"
    audit = await pod.fetch(
        "SELECT actor_sub, details::text AS d FROM audit_log WHERE action = 'previsit.reopened'"
    )
    assert len(audit) == 1 and audit[0]["actor_sub"] == "op-1" and '"reason": "other"' in audit[0]["d"]
    with pytest.raises(ValueError):
        async with pod.services.sessionmaker() as db, db.begin():
            await store.reopen(
                db, row["id"], actor_sub="op-1", actor_realm="ops", roles=[], reason="free text"
            )


async def test_after_a_booth_reset_the_same_session_resumes_with_its_answers_and_its_red(
    pod_factory, monkeypatch
) -> None:
    one = case(gen(), "dahiliye", age=61, sex="M")
    pod = pod_factory(one)
    sid, state = await pod.begin(one.person.tc)
    state = await pod.drive(sid, await pod.narrate(sid), until=RED_ITEM)
    state = await pod.answer(sid, RED_ITEM, "yes", 900)
    assert state["screen"] == "question"
    next_item = state["question"]["item_id"]
    given = await answers(pod, sid)
    row = await pod.row(one.person.tc)
    assert (row["status"], row["red"]) == ("in_progress", True)
    staff_view = await pod.fetch(
        "SELECT red, triage_level FROM session_projection WHERE session_id = $1", sid
    )
    await reset(pod, sid)

    # The booth was reset and the idle window passed: the next lookup of the same person and appointment.
    monkeypatch.setattr(previsit_flow, "utcnow", lambda: later(pod))
    found = await pod.lookup(one.person.tc)
    r = await pod.session(found["lookup_id"], consent_sha256=SHOWN)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["resumed"] is True and body["session_id"] == sid
    state = body["state"]
    assert state["screen"] == "question" and state["question"]["item_id"] == next_item
    assert await answers(pod, sid) == given
    # The red already raised stays raised on the row; the screen never shows it, and the staff view of the
    # session is what it was before the reset.
    row = await pod.row(one.person.tc)
    assert (row["red"], str(row["session_id"]), row["revision"]) == (True, sid, 0)
    assert state["red"] is None
    assert (
        await pod.fetch("SELECT red, triage_level FROM session_projection WHERE session_id = $1", sid)
        == staff_view
    )
    resumed = await pod.fetch("SELECT details::text AS d FROM audit_log WHERE action = 'session.resumed'")
    assert len(resumed) == 1 and '"after": "reset"' in resumed[0]["d"]
    monkeypatch.undo()

    state = await pod.drive(sid, state)
    assert state["screen"] == "story"
    row = await pod.row(one.person.tc)
    assert (row["status"], row["completion"], row["red"], row["revision"]) == ("filled", "complete", True, 1)
    assert len(await pod.fetch("SELECT DISTINCT session_id FROM events")) == 1


async def test_a_previsit_that_timed_out_resumes_and_its_next_write_completes_the_row(pod_factory) -> None:
    one = case(gen(), "dahiliye", age=61, sex="M")
    pod = pod_factory(one)
    sid, state = await pod.begin(one.person.tc)
    state = await pod.drive(sid, await pod.narrate(sid), until=RED_ITEM)
    state = await pod.answer(sid, RED_ITEM, "yes", 900)
    next_item = state["question"]["item_id"]
    await reset(pod, sid)
    assert await pod.services.previsit.sweep_idle(now=later(pod)) == 1  # gone quiet: written as incomplete
    row = await pod.row(one.person.tc)
    assert (row["status"], row["completion"], row["red"], row["revision"]) == (
        "filled",
        "incomplete",
        True,
        1,
    )

    found = await pod.lookup(one.person.tc)
    r = await pod.session(found["lookup_id"], consent_sha256=SHOWN)
    assert r.status_code == 201 and r.json()["resumed"] is True and r.json()["session_id"] == sid, r.text
    state = r.json()["state"]
    assert state["screen"] == "question" and state["question"]["item_id"] == next_item
    # Answered after the resume, then quiet again: the sweep writes the new answers too.
    state = await pod.answer(sid, next_item, safe_value(state["question"]), 901)
    await reset(pod, sid)
    assert await pod.services.previsit.sweep_idle(now=later(pod)) == 1
    assert (await pod.row(one.person.tc))["revision"] == 2

    found = await pod.lookup(one.person.tc)
    r = await pod.session(found["lookup_id"], consent_sha256=SHOWN)
    assert r.status_code == 201 and r.json()["session_id"] == sid, r.text
    state = await pod.drive(sid, r.json()["state"])
    assert state["screen"] == "story"
    row = await pod.row(one.person.tc)
    assert (row["completion"], row["red"], row["revision"]) == ("complete", True, 3)
    assert [r["change_kind"] for r in await pod.revisions(one.person.tc)] == ["initial", "part", "part"]
    found = await pod.lookup(one.person.tc)
    r = await pod.session(found["lookup_id"])
    assert r.status_code == 409 and r.json()["error"]["code"] == "previsit_done"


@pytest.mark.parametrize("shown", ["changed", "not_sent"])
async def test_a_resumed_session_asks_its_consent_again_when_the_texts_changed(
    pod_factory, monkeypatch, shown: str
) -> None:
    one = case(gen(), "dahiliye")
    pod = pod_factory(one)
    sid, state = await pod.begin(one.person.tc)
    state = await pod.drive(sid, await pod.narrate(sid), until=RED_ITEM)
    item = state["question"]["item_id"]
    await reset(pod, sid)
    monkeypatch.setattr(previsit_flow, "utcnow", lambda: later(pod))
    found = await pod.lookup(one.person.tc)
    body = (
        {"consent_sha256": {HEALTH_DATA: "b" * 64, AI_CROSS_BORDER: TEXT_HASH}} if shown == "changed" else {}
    )
    r = await pod.session(found["lookup_id"], **body)
    assert r.status_code == 201 and r.json()["session_id"] == sid, r.text
    assert r.json()["state"]["screen"] == "consent"
    assert (await pod.client.get(f"/api/v1/sessions/{sid}/state")).json()["screen"] == "consent"
    # Nothing of the interview goes on before the consent.
    r = await pod.client.post(
        f"/api/v1/sessions/{sid}/answers",
        json={"item_id": item, "value": "no", "mode": "typed", "client_ts": "x1"},
    )
    assert r.status_code == 409 and r.json()["error"]["code"] == "consent_renewal_required"
    state = await pod.consent(sid, [HEALTH_DATA])  # the AI consent is not ticked this time
    assert state["screen"] == "question" and state["question"]["item_id"] == item
    ledger = await pod.fetch(
        "SELECT scope, action FROM consent_ledger WHERE session_id = $1 ORDER BY id", sid
    )
    assert [(r["scope"], r["action"]) for r in ledger] == [
        (HEALTH_DATA, "granted"),
        (AI_CROSS_BORDER, "granted"),
        (HEALTH_DATA, "granted"),
        (AI_CROSS_BORDER, "withdrawn"),
    ]
    monkeypatch.undo()
    state = await pod.drive(sid, state)
    assert state["screen"] == "story"


async def test_unchanged_consent_texts_resume_without_asking_again(pod_factory, monkeypatch) -> None:
    one = case(gen(), "dahiliye")
    pod = pod_factory(one)
    sid, state = await pod.begin(one.person.tc)
    await pod.drive(sid, await pod.narrate(sid), until=RED_ITEM)
    await reset(pod, sid)
    monkeypatch.setattr(previsit_flow, "utcnow", lambda: later(pod))
    found = await pod.lookup(one.person.tc)
    r = await pod.session(found["lookup_id"], consent_sha256=SHOWN)
    assert r.status_code == 201 and r.json()["state"]["screen"] == "question", r.text
    events = await pod.fetch(
        "SELECT 1 FROM events WHERE session_id = $1 AND type = 'consent_renewal_required'", sid
    )
    assert events == []


async def test_a_session_past_its_resume_window_is_not_given_back(pod_factory, monkeypatch) -> None:
    one = case(gen(), "dahiliye")
    pod = pod_factory(one)
    sid, state = await pod.begin(one.person.tc)
    await pod.drive(sid, await pod.narrate(sid), until=RED_ITEM)
    await reset(pod, sid)
    days = pod.services.settings.resume_days
    monkeypatch.setattr(previsit_flow, "utcnow", lambda: utcnow() + dt.timedelta(days=days, minutes=1))
    found = await pod.lookup(one.person.tc)
    r = await pod.session(found["lookup_id"], consent_sha256=SHOWN)
    assert r.status_code == 201 and r.json()["resumed"] is False and r.json()["session_id"] != sid, r.text
    async with pod.services.sessionmaker() as db:
        row = (await db.execute(PrevisitRecord.__table__.select())).first()
        assert str(row.session_id) == r.json()["session_id"]
