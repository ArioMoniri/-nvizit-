"""RED core (owner instruction, 2026-12-12): on a RED, staff are alerted at once, in the request that
decided it, exactly as before; the patient then answers a short core set (allergies, medicines,
chronic conditions, age, sex, pregnancy) under a "staff are coming" banner before the full RED screen.
The core ends when it is done, when the patient stops it, when staff take over or after the API's time
limit; the RED screen and the staff view then carry the core answers."""

from __future__ import annotations

import uuid
from typing import Any

import asyncpg
import pytest

from tests.conftest import INTERNAL, client_for
from tests.test_staff_handoff import answer, at_narrative, fact, make_app, say  # noqa: F401

pytestmark = pytest.mark.integration
#: Owner decision 221 (ruling of 2026-12-26): an unasked RED-core row is empty; its status says not_asked.
NOT_ASKED = ""


async def bleeding_to_red(client, staff_headers, inference) -> tuple[str, dict[str, Any]]:
    """Gastroenteroloji: the patient tells their medicines in the story, then black stool (a red flag);
    "Evet" to it decides RED."""
    sid = await at_narrative(client, staff_headers, "gastroenteroloji")
    inference.extract_facts = [fact("current_medicines", "yes"), fact("medicine_list", "aspirin")]
    await say(client, sid, "her gün aspirin içiyorum")
    inference.extract_facts = []
    state = await say(client, sid, "dışkım kömür gibi kapkaraydı")
    assert state["question"]["item_id"] == "blood_vomit_stool"
    state = await answer(client, sid, "blood_vomit_stool", "yes", "r1")
    return sid, state


async def _rows(dsn: str, sql: str, *args: Any) -> list[asyncpg.Record]:
    conn = await asyncpg.connect(dsn)
    try:
        return list(await conn.fetch(sql, *args))
    finally:
        await conn.close()


async def test_staff_alert_is_written_in_the_request_that_decides_red(
    make_app,  # noqa: F811
    staff_headers,
    inference,
    raw_dsn,
):
    async with client_for(make_app()) as client:
        sid, state = await bleeding_to_red(client, staff_headers, inference)
        # The patient is now on the core questions, with the RED script and the staff handoff ready.
        assert state["screen"] == "red_core"
        assert state["red"]["script_id"] and state["red"]["staff_handoff"]["level"] == "RED"
        assert state["red"]["staff_handoff"]["core_status"] == "asking"
        assert state["red_core"]["max_questions"] == 6 and state["red_core"]["asked"] == 0
        assert 0 < state["red_core"]["time_left_s"] <= 120
        assert state["question"]["item_id"] == "age_years"  # sim review r12 M8: age and sex first

        events = await _rows(raw_dsn, "SELECT seq, type, payload, at FROM events ORDER BY seq")
        decided = next(e for e in events if e["type"] == "answer_recorded")
        core = next(e for e in events if e["type"] == "red_core_started")
        assert decided["seq"] < core["seq"]
        # Nothing was answered between the RED decision and now.
        assert [e["type"] for e in events if e["seq"] > decided["seq"]] == [
            "red_core_started",
            "question_presented",
        ]
        # The staff alert: the rules-triage MEDLOG RED record (read by the ops safety view), written
        # before the core started and in the same request as the deciding answer.
        medlog = await _rows(
            raw_dsn,
            "SELECT output_ref, created_at FROM medlog WHERE lane = 'triage' AND stage = 'validated'"
            " AND session_id = $1 ORDER BY id",
            uuid.UUID(sid),
        )
        red = [m for m in medlog if m["output_ref"].startswith("RED|r_blood_vomit_stool|")]
        assert len(red) == 1
        assert decided["at"] <= red[0]["created_at"] <= core["at"]
        # The ops safety view and the projection already show the RED, before any core answer.
        safety = (await client.get("/internal/ops/safety", headers=INTERNAL)).json()
        [event] = safety["red_events_today"]
        assert event["session_id"] == sid and event["rule_id"] == "r_blood_vomit_stool"
        reds = (await client.get("/internal/ops/red", headers=INTERNAL)).json()["data"]
        assert reds == [{"department": "gastroenteroloji", "sessions": 1, "clinicalSeverity": "red"}]
        projection = await _rows(raw_dsn, "SELECT red, screen FROM session_projection")
        assert projection[0]["red"] is True and projection[0]["screen"] == "red_core"


async def test_core_questions_then_red_screen_with_core_answers(make_app, staff_headers, inference):  # noqa: F811
    async with client_for(make_app()) as client:
        sid, state = await bleeding_to_red(client, staff_headers, inference)
        asked = []
        values = {
            "allergies": "yes",
            "allergy_list": "penisilin",
            "current_medicines": "yes",
            "medicine_list": "aspirin",
            "chronic_illness": "no",
            "age_years": 61,
            "sex": "erkek",
            # Pack revision 21 (owner decision 64): the open closing question, always asked last.
            "red_core_anything_else": "başka bir şey yok",
        }
        n = 0
        while state["screen"] == "red_core" and n < 10:
            n += 1
            q = state["question"]
            asked.append(q["item_id"])
            if q["item_id"] == "current_medicines":
                # Told in the story: put as a check of what was said, not asked cold.
                assert q["told"] is not None and q["told"]["value"] == "yes"
            state = await answer(client, sid, q["item_id"], values[q["item_id"]], f"c{n}")
        assert asked == [
            "age_years",
            "sex",
            "allergies",
            "allergy_list",
            "current_medicines",
            "chronic_illness",
            "red_core_anything_else",
        ]  # six slot questions at most; the medicine list told in the story is not asked again (r12 M8);
        # pack revision 21: the closing question follows them as a seventh
        assert state["screen"] == "red" and state["red"]["script_id"]
        handoff = state["red"]["staff_handoff"]
        assert handoff["level"] == "RED" and handoff["core_status"] == "done"
        # Sim review r16 m12: the core ran out of questions, not out of time; the RED-deciding answer is
        # not a core question.
        assert state["red_core"]["closed_reason"] == "done" and state["red_core"]["asked"] == 7
        assert state["red_core"]["max_questions"] == 6  # the slot questions; the closing one is the seventh
        core = {r["item_id"]: r for r in handoff["core"]}
        assert core["allergies"]["value_tr"] == "Evet"
        assert "penisilin" in core["allergy_list"]["value_tr"].lower()
        assert core["age_years"]["status"] == "answered"
        assert core["sex"]["status"] == "answered"
        assert core["medicine_list"]["status"] == "told_unconfirmed"
        assert "aspirin" in core["medicine_list"]["value_tr"].lower()
        assert "pregnancy" not in core  # not eligible (not asked, never a negative)
        # RED never undone; the staff summary carries the same core rows.
        summary = (await client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)).json()
        assert summary["triage"]["level"] == "RED"
        assert summary["handoff"]["core"] == handoff["core"]
        # No more answers once the core is over.
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={"item_id": "sex", "value": "erkek", "mode": "typed", "client_ts": "late"},
        )
        assert r.status_code == 409


async def test_patient_can_stop_and_wait_for_staff(make_app, staff_headers, inference):  # noqa: F811
    async with client_for(make_app()) as client:
        sid, state = await bleeding_to_red(client, staff_headers, inference)
        state = await answer(client, sid, "age_years", 50, "c1")
        assert state["screen"] == "red_core"
        r = await client.post(f"/api/v1/sessions/{sid}/red/core/stop", json={})
        assert r.status_code == 200, r.text
        state = r.json()
        assert state["screen"] == "red" and state["red_core"]["closed_reason"] == "patient_stop"
        handoff = state["red"]["staff_handoff"]
        assert handoff["core_status"] == "patient_stop"
        core = {r["item_id"]: r for r in handoff["core"]}
        assert core["age_years"]["status"] == "answered"
        assert core["allergies"]["value_tr"] == NOT_ASKED and core["allergies"]["status"] == "not_asked"
        # Idempotent on the RED screen.
        again = await client.post(f"/api/v1/sessions/{sid}/red/core/stop", json={})
        assert again.status_code == 200 and again.json()["screen"] == "red"


async def test_staff_taking_over_ends_the_core(make_app, staff_headers, inference, issuer, raw_dsn):  # noqa: F811
    async with client_for(make_app()) as client:
        sid, state = await bleeding_to_red(client, staff_headers, inference)
        assert state["screen"] == "red_core"
        staff = {"X-Staff-Authorization": f"Bearer {issuer.token('staff', 'nurse-1', ['booth_staff'])}"}
        r = await client.post(f"/api/v1/sessions/{sid}/red/acknowledge", headers=staff)
        assert r.status_code == 200, r.text
        assert r.json()["screen"] == "red"
        assert r.json()["red"]["staff_handoff"]["core_status"] == "staff_arrived"
        types = [row["type"] for row in await _rows(raw_dsn, "SELECT type FROM events ORDER BY seq")]
        assert types[-2:] == ["red_core_ended", "red_acknowledged"]


async def test_the_time_limit_ends_the_core(make_app, staff_headers, inference):  # noqa: F811
    async with client_for(make_app(red_core_time_cap_s=0)) as client:
        sid, state = await bleeding_to_red(client, staff_headers, inference)
        assert state["screen"] == "red_core" and state["red_core"]["time_left_s"] == 0
        state = (await client.get(f"/api/v1/sessions/{sid}/state")).json()
        assert state["screen"] == "red" and state["red_core"]["closed_reason"] == "time_limit"
        assert state["red"]["staff_handoff"]["core_status"] == "time_limit"
