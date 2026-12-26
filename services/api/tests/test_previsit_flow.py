"""The pod's flow, end to end at the API (docs/contracts/onprem-v1.md, sections 3, 5.4, 10, 11):
lookup with the stand-in appointment server → session from the ticket → the whole interview with the
real engine and the signed packs → the story decision → the pre-visit row as the owner's service
reads it with SQL.

Every identity is generated at run time. The tests compare codes, booleans, counts and digests."""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import re
import uuid
from typing import Any

import jsonschema
import pytest
import referencing
from onvizit_devtools.identities import IdentityGenerator
from onvizit_protocols import PackRegistry, SessionEngine, form_schema
from onvizit_protocols.form_maps import FormMapRegistry
from onvizit_protocols.icd_import import WHO_CITATION
from onvizit_protocols.story import readback_closing

from onvizit_api import previsit_flow, previsit_output
from onvizit_api.app import create_app
from onvizit_api.canonical import canonical_json, sha256_hex, utcnow
from onvizit_api.consent import AI_CROSS_BORDER, HEALTH_DATA
from tests import flows
from tests.conftest import client_for, make_settings
from tests.pod import PACKS, ROOT, SCHEMAS, TEXT_HASH, PodInference, case, today
from tests.stubs import network

pytestmark = pytest.mark.integration

ELEVEN = re.compile(r"\d{11}")
#: A random UUID can hold 11 digits in a row (its last group is 12 hex digits): taken out before the search.
UUID = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b")


def has_eleven(text: str) -> bool:
    """An 11-digit number (the TC number's shape) anywhere in ``text`` outside a UUID."""
    return ELEVEN.search(UUID.sub("", text)) is not None


RED_ITEM = "blood_vomit_stool"  # a red-flag question every dahiliye interview asks


def gen() -> IdentityGenerator:
    return IdentityGenerator(seed=1907)


def validator(version: str) -> jsonschema.Draft202012Validator:
    resources = [
        (schema["$id"], referencing.Resource.from_contents(schema))
        for schema in (json.loads(path.read_text(encoding="utf-8")) for path in SCHEMAS.glob("*.json"))
    ]
    maps = FormMapRegistry.load(ROOT / "content" / "forms")
    return jsonschema.Draft202012Validator(
        form_schema.content_schema(maps.by_version(version)),
        registry=referencing.Registry().with_resources(resources),
        format_checker=jsonschema.Draft202012Validator.FORMAT_CHECKER,
    )


def content_of(row: Any) -> dict[str, Any]:
    return json.loads(row["content_json"])


# ── 1. a session from a lookup ticket ───────────────────────────────────────────────────────────────


async def test_the_session_is_bound_to_the_chosen_appointment_and_asks_nothing_the_appointment_gave(
    pod_factory,
) -> None:
    one = case(gen(), "dahiliye", age=47, sex="F")
    pod = pod_factory(one)
    found = await pod.lookup(one.person.tc)
    r = await pod.session(found["lookup_id"])
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["resumed"] is False and body["state"]["screen"] == "consent"
    assert not has_eleven(r.text) and one.person.last_name not in r.text
    sid = body["session_id"]
    row = await pod.row(one.person.tc)
    assert (row["status"], row["revision"], str(row["session_id"])) == ("in_progress", 0, sid)
    assert (row["department_code"], row["department"], row["doctor"]) == (
        "dahiliye",
        "Dahiliye",
        one.appointments[0].doctor_name,
    )
    assert row["appointment_id"] == one.appointments[0].appointment_id and row["visit_date"] == today()
    identifiers = json.loads(row["identifiers"])
    assert identifiers["patient"]["age_years"] == 47 and identifiers["patient"]["sex"] == "F"

    state = await pod.consent(sid)
    # The department is the appointment's: no department screen, and age and sex are already answers.
    assert state["screen"] == "narrative" and state["department"]["code"] == "dahiliye"
    state = await pod.drive(sid, await pod.narrate(sid))
    assert state["screen"] == "story"
    assert not {"age_years", "sex"} & set(pod.asked)
    # Nothing the patient is shown holds a red or a level.
    assert state["red"] is None and state["red_core"] is None

    events = await pod.fetch("SELECT type, payload::text AS p FROM events WHERE session_id = $1", sid)
    start = json.loads(next(e["p"] for e in events if e["type"] == "session_started"))
    assert start["flow"] == 2 and start["previsit_id"] == str(row["id"])
    assert start["department_booked"] == "dahiliye" and "identity_ref" not in start
    for e in events:
        assert one.person.tc not in e["p"] and one.person.last_name not in e["p"]
        assert one.appointments[0].appointment_id not in e["p"]
    vault = await pod.fetch("SELECT kind FROM pii_vault WHERE session_id = $1", sid)
    assert "identity" not in {v["kind"] for v in vault}


async def test_a_department_without_a_pack_uses_the_general_pack_and_keeps_the_requested_code(
    pod_factory,
) -> None:
    from tests.pod import appointment, person

    g = gen()
    odd = type(case(g, "dahiliye"))(
        scenario="single",
        person=person(g, age=52, sex="M"),
        appointments=(appointment(g, "algoloji", "Algoloji"),),
    )
    pod = pod_factory(odd)
    sid, state = await pod.interview(odd.person.tc)
    assert state["screen"] == "story"
    row = await pod.row(odd.person.tc)
    assert (row["department_code"], row["department"]) == ("genel", "Algoloji")
    assert content_of(row)["_onvizit"]["pack"]["requested"] == "algoloji"


async def test_two_appointments_of_one_day_are_two_rows_and_two_sessions(pod_factory) -> None:
    two = case(gen(), "dahiliye", "kadin_dogum", age=33, sex="F")
    pod = pod_factory(two)
    found = await pod.lookup(two.person.tc)
    assert [a["choice_id"] for a in found["appointments"]] == ["c1", "c2"]
    first = (await pod.session(found["lookup_id"], "c1")).json()["session_id"]
    second = (await pod.session(found["lookup_id"], "c2")).json()["session_id"]
    assert first != second
    rows = await pod.fetch("SELECT session_id::text AS s, department_code FROM previsit_record ORDER BY 2")
    assert [(r["s"], r["department_code"]) for r in rows] == [(first, "dahiliye"), (second, "kadin_dogum")]


async def test_the_same_booth_gets_its_session_back_and_another_booth_goes_on_with_it(pod_factory) -> None:
    """Owner decision of 24 Dec 2026 (was: another booth refused with ``previsit_busy``): the patient who
    verified at another booth goes on there with the same session."""
    one = case(gen(), "dahiliye")
    pod = pod_factory(one)
    found = await pod.lookup(one.person.tc)
    first = (await pod.session(found["lookup_id"])).json()
    again = await pod.session(found["lookup_id"])
    assert again.status_code == 201 and again.json()["resumed"] is True
    assert again.json()["session_id"] == first["session_id"]
    # Another kiosk: its own lookup, then the same appointment while the first session is live.
    other = {"X-Forwarded-For": "10.0.0.7"}
    r = await pod.client.post("/api/v1/booth/lookup", json={"tc": one.person.tc}, headers=other)
    assert r.status_code == 200
    r = await pod.client.post(
        "/api/v1/booth/sessions",
        json={"lookup_id": r.json()["lookup_id"], "choice_id": "c1", "confirmed": True},
        headers=other,
    )
    assert r.status_code == 201 and r.json()["resumed"] is True, r.text
    assert r.json()["session_id"] == first["session_id"]
    assert len(await pod.fetch("SELECT 1 FROM previsit_record")) == 1


async def test_a_ticket_of_another_kiosk_an_unknown_choice_and_an_unconfirmed_screen_are_refused(
    pod_factory, staff_headers
) -> None:
    one = case(gen(), "dahiliye")
    pod = pod_factory(one)
    found = await pod.lookup(one.person.tc)
    url, ticket = "/api/v1/booth/sessions", {"lookup_id": found["lookup_id"]}
    r = await pod.client.post(url, json=ticket | {"choice_id": "c1", "confirmed": False})
    assert r.status_code == 422
    r = await pod.client.post(url, json=ticket | {"choice_id": "c1", "confirmed": True, "extra": 1})
    assert r.status_code == 422 and "c1" not in r.text
    # A body without a ticket is the staff-started session, as in the cloud profile: it asks for the
    # staff token, and with one it starts flow 1 (the fallback when the appointment service is down).
    staff_body = {"first_name": "Deneme", "last_name": "Hasta", "protocol_no": "P-000001"}
    assert (await pod.client.post(url, json=staff_body)).status_code == 401
    assert (await pod.client.post(url, json={"first_name": "Deneme"})).status_code == 422
    r = await pod.client.post(url, json=staff_body, headers=staff_headers)
    assert r.status_code == 201, r.text
    started = await pod.fetch("SELECT payload::text AS p FROM events WHERE type = 'session_started'")
    assert len(started) == 1 and "flow" not in json.loads(started[0]["p"])
    r = await pod.client.post(url, json=ticket | {"choice_id": "c9", "confirmed": True})
    assert r.status_code == 422 and r.json()["error"]["code"] == "choice_unknown"
    r = await pod.client.post(
        url, json=ticket | {"choice_id": "c1", "confirmed": True}, headers={"X-Forwarded-For": "10.0.0.9"}
    )
    assert r.status_code == 410 and r.json()["error"]["code"] == "lookup_expired"
    assert await pod.fetch("SELECT 1 FROM previsit_record") == []
    assert len(await pod.fetch("SELECT DISTINCT session_id FROM events")) == 1  # the staff-started one


async def test_a_completed_row_is_said_done_and_redo_writes_a_new_revision(
    pod_factory,
) -> None:
    """Owner decision of 24 Dec 2026 (was: refused, restart or not, until an admin reopened it): a
    completed row is answered ``previsit_done`` (finish or redo at the booth); a redo is a new revision."""
    one = case(gen(), "dahiliye")
    pod = pod_factory(one)
    sid, state = await pod.interview(one.person.tc)
    row = await pod.row(one.person.tc)
    assert row["revision"] == 1
    found = await pod.lookup(one.person.tc)
    existing = found["appointments"][0]["existing"]
    assert (existing["status"], existing["state"]) == ("filled", "complete")
    for body in ({}, {"on_existing": "resume"}):
        r = await pod.session(found["lookup_id"], **body)
        assert r.status_code == 409 and r.json()["error"]["code"] == "previsit_done"
    sid2, state = await pod.interview(one.person.tc, on_existing="restart")
    assert sid2 != sid and state["screen"] == "story"
    kinds = [
        (r["revision"], r["change_kind"], str(r["session_id"])) for r in await pod.revisions(one.person.tc)
    ]
    assert kinds == [(1, "initial", sid), (2, "restart", sid2)]


async def test_the_cloud_profile_has_no_session_from_a_ticket(app_factory, staff_headers) -> None:
    app = app_factory()
    async with client_for(app) as client:
        # A ticket body is not a way in: the path is the staff-started one, with its own body and token.
        ticket = {"lookup_id": "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0c", "choice_id": "c1", "confirmed": True}
        staff_body = {"first_name": "Deneme", "last_name": "Hasta", "protocol_no": "P-000001"}
        assert (await client.post("/api/v1/booth/sessions", json=ticket)).status_code == 422
        r = await client.post("/api/v1/booth/sessions", json=ticket, headers=staff_headers)
        assert r.status_code == 422
        assert (await client.post("/api/v1/booth/sessions", json=staff_body)).status_code == 401
        paths = (await client.get("/openapi.json")).json()["paths"]
        assert not [p for p in paths if p.endswith("/story") or p.endswith("/story/decision")]
        start = paths["/api/v1/booth/sessions"]["post"]["requestBody"]["content"]["application/json"]
        assert start["schema"]["$ref"].endswith("/StartSession")
        # Today's start is as it was: staff sign-in, the staff-started flow, no pre-visit row.
        sid = await flows.start(client, staff_headers)
        state = await flows.give_consent(client, sid)
        assert state["screen"] == "department"
        r = await client.get(f"/api/v1/sessions/{sid}/story")
        assert r.status_code == 404


# ── 2. red ──────────────────────────────────────────────────────────────────────────────────────────


async def test_red_is_latched_with_the_answer_and_the_interview_goes_on(pod_factory, caplog) -> None:
    one = case(gen(), "dahiliye", age=61, sex="M")
    pod = pod_factory(one)
    sid, state = await pod.begin(one.person.tc)
    state = await pod.drive(sid, await pod.narrate(sid), until=RED_ITEM)
    assert state["question"]["item_id"] == RED_ITEM
    assert (await pod.row(one.person.tc))["red"] is False
    state = await pod.answer(sid, RED_ITEM, "yes", 900)
    # The row is red at once, in the transaction of that answer; nothing written yet.
    row = await pod.row(one.person.tc)
    assert row["red"] is True and row["red_at"] is not None and row["status"] == "in_progress"
    # The patient's screen is the next question: no RED screen, no notice, no stop.
    assert state["screen"] == "question" and state["red"] is None and state["red_core"] is None
    assert "staff_call" not in state and state["can_finish_early"] in (True, False)
    before = len(pod.asked)
    state = await pod.drive(sid, state)
    assert state["screen"] == "story" and len(pod.asked) > before
    # No staff alert of any kind was written.
    alerts = await pod.fetch(
        "SELECT 1 FROM events WHERE session_id = $1 AND type IN"
        " ('story_red_flag_alerted', 'red_core_started', 'staff_called', 'red_acknowledged')",
        sid,
    )
    assert alerts == []
    assert await pod.fetch("SELECT 1 FROM medlog WHERE session_id = $1 AND lane = 'triage'", sid) == []
    row = await pod.row(one.person.tc)
    content = content_of(row)
    red = content["_onvizit"]["red"]
    assert row["status"] == "filled" and row["red"] is True and red["value"] is True
    assert [s["kind"] for s in red["sources"]] == ["rule"] * len(red["sources"]) and red["sources"]
    assert all(s["rule_id"] and s["label_tr"] for s in red["sources"])
    assert 'data-red="true"' in row["html"]
    # Corrected afterwards: red stays, in the column, in the JSON and on the page.
    r = await pod.client.put(
        f"/api/v1/sessions/{sid}/answers/{RED_ITEM}", json={"value": "no", "mode": "typed", "client_ts": "c1"}
    )
    assert r.status_code == 200, r.text
    row = await pod.row(one.person.tc)
    assert row["red"] is True and content_of(row)["_onvizit"]["red"]["value"] is True
    assert row["revision"] == 2 and 'data-red="true"' in row["html"]


async def test_red_latched_by_a_session_that_left_stays_on_the_row_the_next_session_writes(
    pod_factory,
) -> None:
    one = case(gen(), "dahiliye", age=61, sex="M")
    pod = pod_factory(one)
    # Partial saves off (they are on at install, decision 126): the session that left writes nothing.
    await pod.execute(
        "INSERT INTO runtime_settings (key, value, version, updated_at, updated_by)"
        " VALUES ('previsit.save_incomplete', 'false'::jsonb, 1, now(), 'test')",
    )
    pod.services.live._values = None
    sid, state = await pod.begin(one.person.tc)
    state = await pod.drive(sid, await pod.narrate(sid), until=RED_ITEM)
    await pod.answer(sid, RED_ITEM, "yes", 900)
    assert (await pod.client.get(f"/api/v1/sessions/{sid}/done")).status_code == 200  # the patient left
    row = await pod.row(one.person.tc)
    assert (row["status"], row["red"], row["revision"]) == ("empty", True, 0)
    # The next session answers "no" to everything: the row is written, and it is still red.
    sid2, state = await pod.interview(one.person.tc)
    assert state["screen"] == "story"
    row = await pod.row(one.person.tc)
    red = content_of(row)["_onvizit"]["red"]
    assert (row["status"], row["red"], red["value"]) == ("filled", True, True)
    assert [s["rule_id"] for s in red["sources"]] == ["earlier_session"]
    assert 'data-red="true"' in row["html"]
    assert sorted(e.message for e in validator("muayene-2").iter_errors(content_of(row))) == []


@pytest.mark.parametrize("ending", ["abandoned", "timeout"])
async def test_red_of_a_session_that_left_is_written_with_its_rule_and_kept_by_the_next_session(
    pod_factory, ending: str
) -> None:
    """Partial saves on (the install default, decision 126): the session that left writes an incomplete
    row that is red with the rule that fired, and the doctor's card shows it; the next session keeps it."""
    one = case(gen(), "dahiliye", age=61, sex="M")
    pod = pod_factory(one)
    sid, state = await pod.begin(one.person.tc)
    state = await pod.drive(sid, await pod.narrate(sid), until=RED_ITEM)
    await pod.answer(sid, RED_ITEM, "yes", 900)
    if ending == "abandoned":
        assert (await pod.client.get(f"/api/v1/sessions/{sid}/done")).status_code == 200  # the patient left
    else:
        later = utcnow() + dt.timedelta(minutes=pod.services.settings.idle_minutes + 1)
        assert await pod.services.previsit.sweep_idle(now=later) == 1  # gone quiet
    row = await pod.row(one.person.tc)
    written = (row["status"], row["red"], row["revision"], row["completion"])
    assert written == ("filled", True, 1, "incomplete")
    stopped = row["stopped_at"]
    assert (json.loads(stopped) if isinstance(stopped, str) else stopped)["reason"] == ending
    red = content_of(row)["_onvizit"]["red"]
    rules = [s["rule_id"] for s in red["sources"]]
    assert red["value"] is True and rules and "earlier_session" not in rules
    # Decision 221: the stopped visit's status row (left or timed out: "Yarıda kaldı").
    assert 'data-red="true"' in row["html"] and 'data-completion="abandoned"' in row["html"]
    found = await pod.lookup(one.person.tc)
    shown = dict.fromkeys((HEALTH_DATA, AI_CROSS_BORDER), TEXT_HASH)  # the consent texts are unchanged
    r = await pod.session(found["lookup_id"], "c1", consent_sha256=shown)
    if ending == "abandoned":
        # The session was closed: never a dead end (owner decision of 24 Dec 2026, was "previsit_exists"),
        # a new interview takes the row at once.
        assert r.status_code == 201 and r.json()["resumed"] is False and r.json()["session_id"] != sid, r.text
        # The next session answers "no" to everything: a complete revision, still red, the same rule kept.
        sid2, state = await pod.interview(one.person.tc)
    else:
        # Gone quiet, never closed: the same session is given back where it stopped (one per appointment).
        assert r.status_code == 201 and r.json()["resumed"] is True and r.json()["session_id"] == sid, r.text
        state = await pod.drive(sid, r.json()["state"])
    assert state["screen"] == "story"
    row = await pod.row(one.person.tc)
    red = content_of(row)["_onvizit"]["red"]
    assert (row["status"], row["red"], row["revision"], row["completion"]) == ("filled", True, 2, "complete")
    assert red["value"] is True and [s["rule_id"] for s in red["sources"]] == rules
    assert 'data-red="true"' in row["html"] and "Tamamlanmadı" not in row["html"]
    assert [r["red"] for r in await pod.revisions(one.person.tc)] == [True, True]
    assert sorted(e.message for e in validator("muayene-2").iter_errors(content_of(row))) == []


async def test_the_same_answer_ends_the_questions_in_the_cloud_profile(
    db_url, tmp_path, issuer, inference, staff_headers
) -> None:
    registry = PackRegistry.load(PACKS)
    net = network(issuer, inference)
    app = create_app(
        make_settings(db_url, tmp_path, packs_dir=str(PACKS), decision_model=False),
        engine=SessionEngine(registry),
        registry=registry,
        http_client=net,
        telemetry=False,
    )
    app.state.test_inference = inference
    try:
        async with client_for(app) as client:
            sid = await flows.start(client, staff_headers)
            await flows.give_consent(client, sid)
            await client.post(f"/api/v1/sessions/{sid}/department", json={"code": "dahiliye"})
            r = await client.post(
                f"/api/v1/sessions/{sid}/narrative",
                json={"text": "Ağrım var.", "source": "typed", "done": True},
            )
            from tests.pod import drive

            state = await drive(client, sid, r.json(), until=RED_ITEM)
            assert state["question"]["item_id"] == RED_ITEM
            r = await client.post(
                f"/api/v1/sessions/{sid}/answers",
                json={"item_id": RED_ITEM, "value": "yes", "mode": "typed", "client_ts": "red"},
            )
            state = r.json()
            assert state["screen"] in ("red", "red_core") and state["red"] is not None
        async with app.state.services.sessionmaker() as db:
            from sqlalchemy import text

            assert (await db.execute(text("SELECT count(*) FROM previsit_record"))).scalar_one() == 0
    finally:
        await app.state.services.db_engine.dispose()
        await net.aclose()


# ── 3, 5, 8. the row, for three departments ─────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("department", "age", "sex", "red"),
    [("dahiliye", 58, "M", True), ("kadin_dogum", 31, "F", False), ("pediatri", 8, "F", False)],
)
async def test_a_finished_interview_is_the_row_the_contract_describes(
    pod_factory, department: str, age: int, sex: str, red: bool
) -> None:
    one = case(gen(), department, age=age, sex=sex)
    pod = pod_factory(one, inference=PodInference(texts="lane"))
    await pod.enable_icd()
    sid, state = await pod.interview(one.person.tc, answers={RED_ITEM: "yes"} if red else None)
    assert state["screen"] == "story"
    assert not {"age_years", "sex"} & set(pod.asked)
    story = (await pod.story(sid)).json()
    r = await pod.decide(sid, story["story_sha256"])
    assert r.status_code == 200 and r.json()["screen"] == "done"
    await pod.settle()
    assert (await pod.client.get(f"/api/v1/sessions/{sid}/done")).status_code == 200

    row = await pod.row(one.person.tc)
    content = content_of(row)
    assert (row["status"], row["department_code"], row["red"]) == ("filled", department, red)
    assert row["written_on"] == today() and row["written_at"] is not None
    assert content["form_map_version"] == "muayene-2"
    assert sorted(e.message for e in validator("muayene-2").iter_errors(content)) == []
    extras = content["_onvizit"]
    assert extras["pack"]["department"] == department and "requested" not in extras["pack"]
    assert extras["red"]["value"] is red and bool(extras["red"]["sources"]) is red
    assert extras["note"]["prompt"] == "note.v1"  # the model lane's text, not the API's fallback
    assert extras["used_previous_context"] is False and extras["language"] == "tr"
    assert content["frmnewcomplaint"]["complaintdefination"] and content["frmnewcomplaint"]["9900_TC"]
    # The diagnosis block of the form is never filled: the suggestions stay in ``_onvizit``.
    assert content["diagnosisPopup_TaniEkle"]["rows"] == []
    assert content["diagnosisPopup_TaniEkle"]["hdnPatientDiagnosisCode"] == ""

    # The patient story and its approval.
    assert row["patient_story"] == story["text"] and row["patient_story_approved_at"] is not None
    assert extras["approval"] == {
        "story_approved": True,
        "approved_at": row["patient_story_approved_at"].isoformat(),
        "story_sha256": story["story_sha256"],
        "language": "tr",
        "note_sha256": hashlib.sha256(content["frmnewcomplaint"]["9900_TC"].encode("utf-8")).hexdigest(),
        "fact_ids": sorted({i for s in story["sentences"] for i in s["fact_ids"]}),
    }

    # ICD: both systems, from the synthetic tables, as suggestions, in the JSON (the hover card leaves
    # them there, owner decision 115).
    icd = extras["icd_suggestions"]
    assert (icd["status"], icd["kind"]) == ("ok", "suggestion")
    assert set(icd["tables"]) == {"icd10", "icd11"}
    item = icd["items"][0]
    assert item["mapped"] is True and item["icd10"]["code"] == "R07.4"
    assert item["icd11"]["uri"].startswith("http://id.who.int/icd/") and item["icd11"]["title"]
    html = row["html"]
    assert 'data-block="icd"' not in html and "data-code" not in html and WHO_CITATION not in html
    assert item["icd11"]["uri"] not in html and "://" not in html
    assert ('data-red="true"' in html) is red
    # The page is of this content and never shows the TC, nor what the appointment service passes
    # (name, age, sex, appointment time: in the EHR already, owner decision 118).
    assert previsit_output.page_content_sha256(html) == sha256_hex(canonical_json(content))
    assert (
        one.person.last_name not in html
        and one.person.tc not in html
        and one.person.tc not in row["content_json"]
    )
    assert "data-header" not in html and "<header" not in html and " yaş<" not in html

    # The history: every revision whole, the head equal to the last one.
    revisions = await pod.revisions(one.person.tc)
    assert [r["revision"] for r in revisions] == list(range(1, len(revisions) + 1)) and len(revisions) >= 2
    assert revisions[0]["change_kind"] == "initial" and row["revision"] == revisions[-1]["revision"]
    assert revisions[-1]["content_sha256"].strip() == sha256_hex(canonical_json(content))
    # What the lane was asked: confirmed facts with neutral ids, the settings, never a name or the TC.
    asked = pod.inference.icd_requests[-1]
    assert asked["enabled"] is True and (asked["seats"], asked["quorum"]) == (3, 2)
    assert (asked["age_years"], asked["sex"]) == (age, sex)
    assert all(f["status"] == "confirmed" and f["origin"] == "visit" for f in asked["facts"])
    assert one.person.tc not in json.dumps(asked) and "age_years" not in [
        f["id"] for f in asked["facts"] if f["role"] == "complaint"
    ]
    # The owner's read of section 3.5 works on the row.
    read = await pod.fetch(
        "SELECT red, content_json -> 'frmnewcomplaint' ->> 'complaintdefination' AS yakinma,"
        " content_json -> '_onvizit' -> 'icd_suggestions' -> 'items' AS icd, html"
        " FROM previsit_record WHERE tc = $1 AND appointment_id = $2",
        one.person.tc,
        one.appointments[0].appointment_id,
    )
    assert read[0]["red"] is red and read[0]["yakinma"] and json.loads(read[0]["icd"])


async def test_icd11_only_tables_give_icd11_entries_only(pod_factory) -> None:
    one = case(gen(), "dahiliye")
    pod = pod_factory(one, inference=PodInference(icd="icd11"))
    await pod.enable_icd()
    await pod.interview(one.person.tc)
    await pod.settle()
    row = await pod.row(one.person.tc)
    icd = content_of(row)["_onvizit"]["icd_suggestions"]
    assert set(icd["tables"]) == {"icd11"}
    assert [(i["icd10"], i["mapped"]) for i in icd["items"]] == [(None, False)]
    assert "data-system" not in row["html"] and WHO_CITATION not in row["html"]  # JSON only (decision 115)


@pytest.mark.parametrize("mode", ["switched_off", "off", "bad", "no_ai_consent"])
async def test_icd_off_or_unavailable_is_no_section_and_no_error(pod_factory, mode: str) -> None:
    one = case(gen(), "dahiliye")
    pod = pod_factory(
        one, inference=PodInference(icd="paired" if mode in ("switched_off", "no_ai_consent") else mode)
    )
    if mode != "switched_off":
        await pod.enable_icd()
    scopes = [HEALTH_DATA] if mode == "no_ai_consent" else None
    sid, state = await pod.interview(one.person.tc, scopes=scopes)
    assert state["screen"] == "story"
    await pod.settle()
    row = await pod.row(one.person.tc)
    icd = content_of(row)["_onvizit"]["icd_suggestions"]
    assert icd == {
        "status": "disabled" if mode == "switched_off" else "unavailable",
        "kind": "suggestion",
        "items": [],
    }
    assert 'data-block="icd"' not in row["html"] and row["status"] == "filled"
    assert bool(pod.inference.icd_requests) is (mode in ("off", "bad"))
    assert sorted(e.message for e in validator("muayene-2").iter_errors(content_of(row))) == []


# ── 3. texts within the deadline, retries ───────────────────────────────────────────────────────────


async def test_a_slow_or_absent_model_never_keeps_the_patient_waiting(pod_factory, caplog) -> None:
    import logging

    one = case(gen(), "dahiliye")
    slow = PodInference(texts="slow", text_delay_s=5.0)
    pod = pod_factory(one, inference=slow, previsit_text_deadline_s=0.2)
    with caplog.at_level(logging.INFO, logger="onvizit.api.inference"):
        sid, state = await pod.interview(one.person.tc)
        await pod.services.previsit.drain_writes()  # the end texts are made in the background
    # The cut call is in api.log (site retest: 3 of 9 visits had no line for the note, cut here).
    cut = [r.getMessage() for r in caplog.records if "detail=previsit_deadline" in r.getMessage()]
    assert {m.split()[1] for m in cut} == {"lane=note", "lane=story"} and all(
        "deadline_ms=200" in m for m in cut
    )
    assert state["screen"] == "story"
    note = content_of(await pod.row(one.person.tc))["_onvizit"]["note"]
    assert (note["mode"], note["prompt"]) == ("template", "none")
    assert (await pod.story(sid)).json()["text"]


async def test_without_ai_consent_no_text_lane_is_called(pod_factory) -> None:
    one = case(gen(), "dahiliye")
    pod = pod_factory(one, inference=PodInference(texts="lane"))
    await pod.interview(one.person.tc, scopes=[HEALTH_DATA])
    assert not {"/internal/note", "/internal/story", "/internal/icd"} & set(pod.inference.paths())
    assert content_of(await pod.row(one.person.tc))["_onvizit"]["note"]["prompt"] == "none"


async def test_the_same_request_again_writes_no_second_revision(pod_factory) -> None:
    one = case(gen(), "dahiliye")
    pod = pod_factory(one)
    sid, _ = await pod.interview(one.person.tc)
    for _ in range(3):
        assert (await pod.client.get(f"/api/v1/sessions/{sid}/state")).status_code == 200
        assert (await pod.story(sid)).status_code == 200
    assert await pod.services.previsit.retry_pending() == 0
    assert [r["revision"] for r in await pod.revisions(one.person.tc)] == [1]


async def test_a_correction_and_a_background_write_at_once_do_not_block_each_other(pod_factory) -> None:
    """A request (the session's log, then the row) and a background write (the ICD suggestions arriving,
    a retry) take their locks in the same order: neither is refused, and nothing is left to retry."""
    import asyncio

    from onvizit_api.booth_service import BoothService

    one = case(gen(), "dahiliye")
    # One revision per correction: the texts are made in the request (``wait``). In the background mode a
    # correction made while the texts are being made is written with the next pass (test_latency_sim.py).
    pod = pod_factory(one, previsit_texts="wait")
    await pod.enable_icd()
    sid, _ = await pod.interview(one.person.tc)
    flow, svc = pod.services.previsit, BoothService(pod.services)

    async def background() -> None:
        async with pod.services.sessionmaker() as db, db.begin():
            loaded = await svc.load(db, uuid.UUID(sid))
            await flow.checkpoint(svc, db, loaded)

    for n in range(6):
        put = pod.client.put(
            f"/api/v1/sessions/{sid}/answers/chief_complaint",
            json={"value": f"Düzeltme {n}: sırtım ağrıyor.", "mode": "typed", "client_ts": f"fix-{n}"},
        )
        answers = await asyncio.gather(put, background(), background())
        assert answers[0].status_code == 200, answers[0].text
    await pod.settle()
    assert await pod.fetch("SELECT 1 FROM events WHERE type = 'previsit_write_failed'") == []
    health = (await pod.client.get("/healthz/profile")).json()
    assert (health["previsit_write"], health["previsit_pending"]) == ("ok", "0")
    row = await pod.row(one.person.tc)
    revisions = await pod.revisions(one.person.tc)
    assert row["revision"] == len(revisions) >= 7
    assert "Düzeltme 5" in content_of(row)["frmnewcomplaint"]["complaintdefination"]
    assert content_of(row)["_onvizit"]["icd_suggestions"]["status"] == "ok"


async def test_a_failed_write_keeps_the_session_and_is_written_by_the_retry(
    pod_factory, monkeypatch, caplog
) -> None:
    one = case(gen(), "dahiliye")
    pod = pod_factory(one)
    real = previsit_output.write_output

    async def broken(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError(f"disk full while writing {one.person.tc} {one.person.last_name}")

    monkeypatch.setattr(previsit_output, "write_output", broken)
    with caplog.at_level(logging.INFO):
        sid, state = await pod.interview(one.person.tc)
    # The patient's session is where it would be: the story is ready to be read back.
    assert state["screen"] == "story" and (await pod.story(sid)).status_code == 200
    row = await pod.row(one.person.tc)
    assert (row["status"], row["revision"], row["content_json"]) == ("in_progress", 0, None)
    health = (await pod.client.get("/healthz/profile")).json()
    assert (health["previsit_write"], health["previsit_pending"], health["previsit_last"]) == (
        "pending",
        "1",
        "write_error",
    )
    assert health["form_map"] == "muayene-2"
    for record in caplog.records:
        assert one.person.tc not in record.getMessage() and one.person.last_name not in record.getMessage()
    failed = await pod.fetch(
        "SELECT payload::text AS p FROM events WHERE session_id = $1 AND type = 'previsit_write_failed'", sid
    )
    assert failed and all(json.loads(f["p"]) == {"code": "write_error"} for f in failed)

    monkeypatch.setattr(previsit_output, "write_output", real)
    assert await pod.services.previsit.retry_pending() == 1
    row = await pod.row(one.person.tc)
    assert (row["status"], row["revision"]) == ("filled", 1)
    health = (await pod.client.get("/healthz/profile")).json()
    assert (health["previsit_write"], health["previsit_pending"]) == ("ok", "0")
    assert await pod.services.previsit.retry_pending() == 0
    metrics = (await pod.client.get("/metrics")).text
    assert 'onvizit_api_previsit_writes_total{outcome="write_error"}' in metrics
    assert 'onvizit_api_previsit_writes_total{outcome="ok"}' in metrics
    assert one.person.tc not in metrics and one.person.last_name not in metrics
    labels = set(re.findall(r"onvizit_api_previsit_[a-z_]+\{([^}]*)\}", metrics))
    assert all(re.fullmatch(r'[a-z]+="[a-z0-9_]+"', label) for label in labels), labels


# ── 4. the story: read back, corrected, approved ────────────────────────────────────────────────────


async def test_the_story_is_read_back_only_when_ready_and_holds_no_note_code_or_red(pod_factory) -> None:
    one = case(gen(), "dahiliye", age=58, sex="M")
    pod = pod_factory(one)
    await pod.enable_icd()
    sid, state = await pod.begin(one.person.tc)
    r = await pod.story(sid)
    assert r.status_code == 409 and r.json()["error"]["code"] == "story_not_ready"
    state = await pod.drive(sid, await pod.narrate(sid), {RED_ITEM: "yes"})
    await pod.settle()
    r = await pod.story(sid)
    assert r.status_code == 200
    story = r.json()
    assert set(story) == {
        "session_id",
        "language",
        "story_sha256",
        "text",
        "sentences",
        "decision",
        "can_decide",
        "patient_questions",
    }
    # The read-back's facts are the stored story; the owner's closing line (2026-12-24) is said once at the
    # end, a booth line with no facts.
    told = [s for s in story["sentences"] if s["fact_ids"]]
    closing = readback_closing(story["language"])
    assert [s["text"] for s in story["sentences"]].count(closing) == 1
    assert story["sentences"][-1]["text"] == closing and story["sentences"][-1]["fact_ids"] == []
    assert len(told) == len(story["sentences"]) - 1
    assert story["text"] == " ".join(s["text"] for s in told)
    assert story["story_sha256"] == sha256_hex(story["text"].encode())
    assert story["decision"] is None and story["can_decide"] is True
    assert all(s["fact_ids"] for s in told)
    row = await pod.row(one.person.tc)
    assert row["patient_story"] == story["text"] and row["patient_story_approved_at"] is None
    note = content_of(row)["frmnewcomplaint"]["9900_TC"]
    assert note not in r.text and "R07.4" not in r.text and "red" not in r.text.lower().replace("story", "")
    for response in (state, story):
        assert "icd" not in json.dumps(response).lower()


async def test_an_approval_is_of_the_story_the_patient_heard(pod_factory) -> None:
    one = case(gen(), "dahiliye")
    pod = pod_factory(one)
    sid, state = await pod.interview(one.person.tc)
    heard = (await pod.story(sid)).json()
    r = await pod.decide(sid, "0" * 64)
    assert r.status_code == 409 and r.json()["error"]["code"] == "story_changed"
    # A fact corrected through the answer-correction path: the story is written again.
    item = next(i for i in pod.asked if i == "chief_complaint" or i.endswith("_present") or i == "smoking")
    sentence_items = {i for s in heard["sentences"] for i in s["fact_ids"]}
    assert "chief_complaint" in sentence_items
    r = await pod.client.put(
        f"/api/v1/sessions/{sid}/answers/chief_complaint",
        json={"value": "Aslında sırtım ağrıyor.", "mode": "typed", "client_ts": "fix-1"},
    )
    assert r.status_code == 200 and r.json()["screen"] == "story", r.text
    assert item
    now = (await pod.story(sid)).json()
    assert now["story_sha256"] != heard["story_sha256"] and "sırtım" in now["text"]
    # The story the patient heard before the correction can no longer be approved.
    r = await pod.decide(sid, heard["story_sha256"])
    assert r.status_code == 409 and r.json()["error"]["code"] == "story_changed"
    row = await pod.row(one.person.tc)
    assert row["patient_story_approved_at"] is None and row["patient_story"] == now["text"]
    assert content_of(row)["_onvizit"]["approval"]["story_approved"] is False
    r = await pod.decide(sid, now["story_sha256"])
    assert r.status_code == 200 and r.json()["screen"] == "done"
    assert (await pod.decide(sid, now["story_sha256"])).status_code == 200  # the same decision again
    row = await pod.row(one.person.tc)
    assert row["patient_story_approved_at"] is not None
    approval = content_of(row)["_onvizit"]["approval"]
    assert approval["story_approved"] is True and approval["story_sha256"] == now["story_sha256"]
    # The page is rendered again from the approved content (the approval itself stays in the JSON).
    assert previsit_output.page_content_sha256(row["html"]) == sha256_hex(canonical_json(content_of(row)))
    assert (await pod.story(sid)).json()["decision"] == "approved"
    # The decision event holds the hashes, the language and the decision, nothing of the text: the story
    # the patient heard (their language) and the doctor's Turkish text written from the same facts.
    decided = await pod.fetch(
        "SELECT payload::text AS p FROM events WHERE session_id = $1 AND type = 'story_decided'", sid
    )
    [payload] = [json.loads(d["p"]) for d in decided]
    assert re.fullmatch(r"[0-9a-f]{64}", payload.pop("note_sha256"))
    assert payload == {"decision": "approved", "story_sha256": now["story_sha256"], "language": "tr"}


async def test_finishing_without_approving_still_writes_the_row(pod_factory) -> None:
    one = case(gen(), "dahiliye")
    pod = pod_factory(one)
    sid, _ = await pod.interview(one.person.tc)
    story = (await pod.story(sid)).json()
    r = await pod.decide(sid, story["story_sha256"], "not_approved")
    assert r.status_code == 200 and r.json()["screen"] == "done"
    row = await pod.row(one.person.tc)
    assert row["status"] == "filled" and row["patient_story_approved_at"] is None
    assert row["patient_story"] == story["text"]
    assert content_of(row)["_onvizit"]["approval"]["story_approved"] is False
    # The page is rendered again from the content of the decision (which stays in the JSON).
    assert previsit_output.page_content_sha256(row["html"]) == sha256_hex(canonical_json(content_of(row)))


async def test_a_session_that_ends_before_its_questions_frees_the_row(pod_factory) -> None:
    one = case(gen(), "dahiliye")
    pod = pod_factory(one)
    sid, _ = await pod.begin(one.person.tc)
    assert (await pod.client.get(f"/api/v1/sessions/{sid}/done")).status_code == 200
    row = await pod.row(one.person.tc)
    assert (row["status"], row["session_id"], row["revision"]) == ("empty", None, 0)
    sid2, state = await pod.interview(one.person.tc)
    assert sid2 != sid and state["screen"] == "story"


def test_flow_helpers_read_the_start_event() -> None:
    from onvizit_api.booth_service import Loaded
    from onvizit_api.eventstore import StoredEvent

    assert previsit_flow.FLOW == 2
    assert previsit_flow.icd_facts({"facts": [], "templates": []}) == []
    assert Loaded is not None and StoredEvent is not None
