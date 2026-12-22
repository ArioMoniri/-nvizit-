"""The pre-visit query of the hospital's systems (docs/contracts/onprem-v1.md section 17) and the
appointment service's ``data`` list answer (section 5.1). On Postgres; every identity number is generated
at run time, every name, number and code is made up.

The appointment service here is a stand-in on an in-process transport that answers in the shape of the
owner's example (``tests/fixtures/appointment_data_list.json``): a ``data`` list, the patient in each
element, ``app_date`` ``DD-MM-YYYY``, a doctor staff code and no doctor name, no appointment number and
no branch code unless a test adds them.
"""

from __future__ import annotations

import copy
import datetime as dt
import json
import os
import uuid
from pathlib import Path
from typing import Any

import asyncpg
import httpx
import jsonschema
import pytest
from onvizit_devtools.identities import IdentityGenerator

from onvizit_api.appointments import (
    HttpAppointmentLookup,
    Wire,
    identifiers_document,
    map_response,
    synthesized_id,
)
from onvizit_api.previsit_query import QUERY_KEY
from tests.pod import SCHEMAS, PodInference, safe_value, today

FIXTURE = Path(__file__).parent / "fixtures" / "appointment_data_list.json"
EXAMPLE_V2 = Path(__file__).parent / "fixtures" / "previsit_query_v2_example.json"
TOKEN = "q-" + "deneme-sorgu-anahtari-0123456789"  # made up, 32+ characters
AUTH = {"Authorization": f"Bearer {TOKEN}"}
SITE_URL = "http://site.invalid/randevu"
FIELD_MAP = {
    "appointments": "data",
    "patient.patient_id": "patient_number",
    "patient.first_name": "patient_name",
    "patient.last_name": "patient_surname",
    "patient.sex": "cinsiyet",
    "patient.age_years": "yas",
    "appointments[].appointment_id": "pas_no",
    "appointments[].branch_code": "sube_kodu",
    "appointments[].cancelled": "iptal",
    "appointments[].date": "app_date",
    "appointments[].time": "randevu_saati",
    "appointments[].slot": "start_time",
    "appointments[].department.name": "specialty_name",
    "appointments[].doctor.id": "doctor_id",
    "appointments[].facility": "facility_name",
}
WIRE = Wire(
    patient_scope="appointment",
    date_formats=("%d-%m-%Y", "iso"),
    doctor_optional=True,
    synthesize_id=True,
)
GYN = "Kadın Hastalıkları ve Doğum"


def _tc(seed: int) -> str:
    return IdentityGenerator(seed=seed).tc()


def sample() -> dict[str, Any]:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------------------------------------
# the owner's example answer
# ---------------------------------------------------------------------------------------------------------


def test_the_owners_example_answer_is_read_by_the_settings() -> None:
    day = dt.date(2026, 12, 22)
    tc = _tc(3)
    result = map_response(sample(), day, FIELD_MAP, WIRE, tc)
    (appointment,) = result.appointments
    patient = result.patient
    assert (patient.first_name, patient.last_name, patient.sex, patient.age_years, patient.patient_id) == (
        "Test",
        "Hasta",
        "F",
        29,
        "TEST-0001",
    )
    assert appointment.date == day and appointment.time == dt.time(10, 30)
    assert (appointment.department_name, appointment.department_code) == (GYN, None)
    assert (appointment.doctor_id, appointment.doctor_name, appointment.slot) == ("123", None, "126")
    assert (appointment.facility, appointment.branch_code) == ("Örnek Hastane", None)
    # No PAS number in the answer: the stable synthesised id, named as such.
    assert appointment.appointment_id == synthesized_id(tc, day, dt.time(10, 30), GYN)
    assert appointment.synthesized
    doc = identifiers_document(result, appointment)
    jsonschema.validate(doc, json.loads((SCHEMAS / "previsit-identifiers.schema.json").read_text()))
    assert doc["appointment"] == {
        "date": "2026-12-22",
        "time": "10:30",
        "slot": "126",
        "branch_code": None,
        "facility": "Örnek Hastane",
    }
    # The identity number again and the phone are never kept, whatever their value.
    text = json.dumps(doc, ensure_ascii=False)
    assert "tckimlik" not in text and "cell_phone" not in text and "00000000000" not in text
    assert doc["extra"] == {"count": 1, "onvizit_synthesized_id": True}


def test_a_pas_number_a_branch_and_a_cancel_flag_are_read_when_sent() -> None:
    day = dt.date(2026, 12, 22)
    body = sample()
    first = body["data"][0]
    second = {**first, "randevu_saati": "11:00", "pas_no": "PAS-77", "sube_kodu": "S01", "start_time": 132}
    gone = {**first, "randevu_saati": "12:00", "iptal": "E"}
    body["data"] = [{**first, "pas_no": 555001, "sube_kodu": "S01"}, second, gone]
    result = map_response(body, day, FIELD_MAP, WIRE, _tc(3))
    assert [(a.appointment_id, a.branch_code, a.synthesized) for a in result.appointments] == [
        ("555001", "S01", False),
        ("PAS-77", "S01", False),
    ]
    body["data"] = [gone]
    with pytest.raises(Exception, match="no_match"):
        map_response(body, day, FIELD_MAP, WIRE, _tc(3))


def test_the_value_of_the_number_is_dropped_under_any_name() -> None:
    tc = _tc(5)
    body = sample()
    body["data"][0] |= {"kimlik": tc, "musteri_ref": tc, "gsm_no": "05000000000", "not": "x"}
    doc = identifiers_document(*_one(map_response(body, dt.date(2026, 12, 22), FIELD_MAP, WIRE, tc)))
    assert tc not in json.dumps(doc) and "05000000000" not in json.dumps(doc)
    assert doc["extra"]["not"] == "x"


def _one(result: Any) -> tuple[Any, Any]:
    return result, result.appointments[0]


# ---------------------------------------------------------------------------------------------------------
# a stand-in appointment service in the owner's shape
# ---------------------------------------------------------------------------------------------------------


class Site:
    """Answers ``{"count", "data"}`` for (tc, day) from what a test put in ``days``; ``down`` answers 503."""

    def __init__(self) -> None:
        self.days: dict[tuple[str, str], list[dict[str, Any]]] = {}
        self.down = False
        self.calls: list[tuple[str, str]] = []

    def put(self, tc: str, day: dt.date, *items: dict[str, Any]) -> None:
        self.days[(tc, day.isoformat())] = [copy.deepcopy(i) for i in items]

    async def handle(self, request: httpx.Request) -> httpx.Response:
        if self.down:
            return httpx.Response(503, json={})
        body = json.loads(request.content)
        self.calls.append((body["tc"], body["date"]))
        data = self.days.get((body["tc"], body["date"]))
        if not data:
            return httpx.Response(404, json={})
        return httpx.Response(200, json={"count": len(data), "data": data})


def item(
    day: dt.date,
    time: str = "10:30",
    *,
    patient: str = "TEST-0001",
    doctor: int | str = 123,
    slot: int = 126,
    specialty: str = GYN,
    **more: Any,
) -> dict[str, Any]:
    return {
        "patient_number": patient,
        "patient_name": "Test",
        "patient_surname": "Hasta",
        "app_date": day.strftime("%d-%m-%Y"),
        "start_time": slot,
        "doctor_id": doctor,
        "facility_name": "Örnek Hastane",
        "specialty_name": specialty,
        "randevu_saati": time,
        "cinsiyet": "K",
        "yas": 29,
        **more,
    }


@pytest.fixture
def site() -> Site:
    return Site()


@pytest.fixture
def pod(pod_factory, site: Site):
    made = pod_factory(inference=PodInference(texts="lane"))
    wire = httpx.AsyncClient(transport=httpx.MockTransport(site.handle))
    made.services.lookup.adapter = HttpAppointmentLookup(
        SITE_URL, client=wire, field_map=FIELD_MAP, wire=WIRE
    )
    made.services.secrets.fallback[QUERY_KEY] = TOKEN
    return made


async def query(pod: Any, day: dt.date | str, doctor: str = "123", patient: str = "TEST-0001", **more: str):
    params = {"patient_number": patient, "doctor_code": doctor, "date": str(day), **more}
    return await pod.client.get("/api/v1/previsit", params=params, headers=AUTH)


async def plant(
    pod: Any,
    tc: str,
    day: dt.date,
    *,
    appointment_id: str | None = None,
    time: str = "10:30",
    doctor: str = "123",
    slot: str = "126",
    approved: bool = True,
    written: dt.datetime | None = None,
    story: str = "Öykü metni.",
    revision: int = 1,
    red: bool = False,
    branch: str | None = None,
) -> uuid.UUID:
    """A filled row as the booth writes it, with the made-up content of one revision."""
    hhmm = dt.time.fromisoformat(time)
    appointment_id = appointment_id or synthesized_id(tc, day, hhmm, GYN)
    identifiers = {
        "schema": "onvizit.identifiers/1",
        "appointment_id": appointment_id,
        "patient": {
            "first_name": "Test",
            "last_name": "Hasta",
            "sex": "F",
            "age_years": 29,
            "birth_date": None,
            "patient_id": "TEST-0001",
        },
        "department": {"name": GYN, "code": None},
        "doctor": {"name": None, "id": doctor},
        "appointment": {
            "date": day.isoformat(),
            "time": time,
            "slot": slot,
            "branch_code": branch,
            "facility": "Örnek Hastane",
        },
        "extra": {"onvizit_synthesized_id": True} if appointment_id.startswith("OV1-") else {},
    }
    content = {
        "schema": "onvizit.previsit/1",
        "form_map_version": "muayene-1",
        "frmnewcomplaint": {"complaintdefination": "Kasık ağrısı", "9900_TC": story},
        "ExaminationNoteForm": {"281008_LS": "0"},
        "_onvizit": {
            "red": {"value": red, "at": None, "sources": []},
            "important": [
                {"kind": "allergy", "item_id": "allergies", "label_tr": "Alerji", "value_tr": "Evet"}
            ],
            "respondent": {"kind": "patient"},
            "unfilled_required": [],
            "icd_suggestions": {"status": "disabled", "kind": "suggestion", "items": []},
        },
    }
    written = written or dt.datetime.now(dt.UTC)
    conn = await asyncpg.connect(pod.dsn)
    try:
        return await conn.fetchval(
            "INSERT INTO previsit_record (tc, appointment_id, identifiers, visit_date, appointment_time,"
            " department, department_code, status, revision, session_id, content_json, html, patient_story,"
            " patient_story_approved_at, red, red_at, written_on, written_at, completion, patient_number,"
            " doctor_code, branch_code, clinical_severity)"
            " VALUES ($1, $2, $3::jsonb, $4, $5, $6, 'kadin_dogum', 'filled', $7, $8, $9::jsonb,"
            " '<html></html>', $10, $11, $12, $13, $14, $15, 'complete', 'TEST-0001', $16, $17, $18)"
            " RETURNING id",
            tc,
            appointment_id,
            json.dumps(identifiers),
            day,
            hhmm,
            GYN,
            revision,
            uuid.uuid4(),
            json.dumps(content),
            story,
            written if approved else None,
            red,
            written if red else None,
            written.date(),
            written,
            doctor,
            branch,
            "red" if red else "non_red",
        )
    finally:
        await conn.close()


async def audit_actions(pod: Any) -> list[str]:
    rows = await pod.fetch("SELECT action FROM audit_log WHERE action LIKE 'previsit.%' ORDER BY id")
    return [r["action"] for r in rows]


def stories(body: dict[str, Any]) -> list[str]:
    return [r["form"]["frmnewcomplaint"]["9900_TC"] for r in body["records"]]


# ---------------------------------------------------------------------------------------------------------
# the rules
# ---------------------------------------------------------------------------------------------------------


async def test_the_query_needs_the_token_and_the_hospital_network(pod, site) -> None:
    params = {"patient_number": "TEST-0001", "doctor_code": "123", "date": today().isoformat()}
    r = await pod.client.get("/api/v1/previsit", params=params)
    assert (r.status_code, r.json()["error"]["code"]) == (401, "unauthorized")
    r = await pod.client.get("/api/v1/previsit", params=params, headers={"Authorization": "Bearer yanlis"})
    assert (r.status_code, r.json()["error"]["code"]) == (401, "unauthorized")
    # Through the gateway from a public address: refused before the token is even read.
    outside = {**AUTH, "X-Forwarded-For": "9.9.9.9"}
    r = await pod.client.get("/api/v1/previsit", params=params, headers=outside)
    assert (r.status_code, r.json()["error"]["code"]) == (403, "forbidden_network")
    inside = {**AUTH, "X-Forwarded-For": "10.20.30.40"}
    assert (await pod.client.get("/api/v1/previsit", params=params, headers=inside)).status_code == 200
    pod.services.secrets.fallback.pop(QUERY_KEY)
    r = await pod.client.get("/api/v1/previsit", params=params, headers=AUTH)
    assert (r.status_code, r.json()["error"]["code"]) == (503, "query_not_configured")
    assert site.calls == []


async def test_no_record_is_an_explicit_kayit_yok(pod, site) -> None:
    r = await query(pod, today())
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert r.json() == {
        "schema": "onvizit.previsit/2",
        "status": "kayit_yok",
        "verified": True,
        "records": [],
    }
    assert site.calls == []  # nothing stored for that patient: the service is not asked
    for bad in ({"date": "22/12/2026"}, {"patient": ""}, {"doctor": "a b"}, {"schema": "3"}):
        day = bad.pop("date", today().isoformat())
        r = await query(pod, day, **bad)
        assert (r.status_code, r.json()["error"]["code"]) == (422, "invalid_field"), bad


async def test_several_appointments_of_the_day_are_answered_one_by_one(pod, site) -> None:
    tc, day = _tc(11), today()
    await plant(pod, tc, day, appointment_id="PAS-1", time="09:00", story="Birinci.")
    await plant(pod, tc, day, appointment_id="PAS-2", time="14:00", story="İkinci.", slot="140")
    await plant(pod, tc, day, appointment_id="PAS-3", time="15:00", story="Başka hekim.", doctor="999")
    site.put(
        tc,
        day,
        item(day, "14:00", pas_no="PAS-2", slot=140),
        item(day, "09:00", pas_no="PAS-1"),
        item(day, "15:00", pas_no="PAS-3", doctor=999),
    )
    body = (await query(pod, day.strftime("%d.%m.%Y"))).json()
    assert body["status"] == "ok" and body["verified"] is True
    assert stories(body) == ["Birinci.", "İkinci."]
    assert [(r["appointmentNo"], r["appointmentNoSource"], r["time"]) for r in body["records"]] == [
        ("PAS-1", "PAS", "09:00"),
        ("PAS-2", "PAS", "14:00"),
    ]
    assert {r["doctorCode"] for r in body["records"]} == {"123"}
    assert {r["clinicalSeverity"] for r in body["records"]} == {"non_red"}
    assert all(r["summary"]["redReasons"] == [] for r in body["records"])


async def test_only_the_latest_form_of_an_appointment_is_answered(pod, site) -> None:
    tc, day = _tc(12), today()
    now = dt.datetime.now(dt.UTC)
    await plant(pod, tc, day, appointment_id="PAS-5", story="İkinci sürüm.", revision=2)
    site.put(tc, day, item(day, pas_no="PAS-5"))
    body = (await query(pod, day)).json()
    assert stories(body) == ["İkinci sürüm."] and body["records"][0]["revision"] == 2
    # Two forms for one appointment without a PAS number: the earlier row of a moved appointment and
    # the one filled again on the new day. The one written last is answered.
    other = _tc(13)
    before = day - dt.timedelta(days=2)
    await plant(pod, other, before, story="Eski form.", written=now - dt.timedelta(days=3))
    await plant(pod, other, day, story="Yeni form.", written=now)
    site.put(other, day, item(day))
    body = (await query(pod, day)).json()
    assert stories(body) == ["İkinci sürüm.", "Yeni form."] or stories(body) == [
        "Yeni form.",
        "İkinci sürüm.",
    ]


async def test_a_moved_date_and_doctor_follow_the_pas_number_and_the_link_is_updated(pod, site) -> None:
    tc, day = _tc(14), today()
    old = day - dt.timedelta(days=3)
    row = await plant(pod, tc, old, appointment_id="PAS-9", story="Taşınan randevu.")
    site.put(tc, day, item(day, "11:00", pas_no="PAS-9", doctor=456, sube_kodu="S02"))
    body = (await query(pod, day, doctor="456")).json()
    assert stories(body) == ["Taşınan randevu."]
    record = body["records"][0]
    assert (record["date"], record["time"], record["doctorCode"], record["branchCode"]) == (
        day.strftime("%d.%m.%Y"),
        "11:00",
        "456",
        "S02",
    )
    (stored,) = await pod.fetch("SELECT * FROM previsit_record WHERE id = $1", row)
    assert (
        stored["visit_date"],
        stored["appointment_time"],
        stored["doctor_code"],
        stored["branch_code"],
    ) == (
        day,
        dt.time(11, 0),
        "456",
        "S02",
    )
    (audited,) = await pod.fetch(
        "SELECT details FROM audit_log WHERE action = 'previsit.link_updated' AND target_id = $1", str(row)
    )
    details = json.loads(audited["details"])
    assert set(details["fields"]) >= {"visit_date", "appointment_time", "doctor_code", "branch_code"}
    assert "TEST-0001" not in audited["details"] and tc not in audited["details"]
    # The old day and the old doctor no longer answer it.
    assert (await query(pod, old)).json()["status"] == "kayit_yok"
    assert (await query(pod, day, doctor="123")).json()["status"] == "kayit_yok"


async def test_without_a_pas_number_a_move_is_found_by_department_and_slot(pod, site) -> None:
    tc, day = _tc(15), today()
    old = day - dt.timedelta(days=7)
    row = await plant(pod, tc, old, time="10:30", slot="126", story="Slot ile bulunan.")
    site.put(tc, day, item(day, "10:30", slot=126))  # the old day is no longer listed
    body = (await query(pod, day)).json()
    assert stories(body) == ["Slot ile bulunan."]
    assert body["records"][0]["appointmentNoSource"] == "Önvizit"
    (stored,) = await pod.fetch("SELECT visit_date, appointment_id FROM previsit_record WHERE id = $1", row)
    assert stored["visit_date"] == day
    assert stored["appointment_id"] == synthesized_id(tc, day, dt.time(10, 30), GYN)
    # A last-week visit at the same slot that is still listed on its own day is another visit.
    again = _tc(16)
    await plant(pod, again, old, story="Geçen haftanın ziyareti.")
    site.put(again, old, item(old))
    site.put(again, day, item(day))
    assert stories((await query(pod, day)).json()) == ["Slot ile bulunan."]


async def test_a_cancelled_appointment_does_not_return_its_record(pod, site) -> None:
    tc, day = _tc(17), today()
    row = await plant(pod, tc, day, appointment_id="PAS-20", story="İptal edilen.")
    site.put(tc, day, item(day, "16:00", pas_no="PAS-21", slot=160))
    assert (await query(pod, day)).json()["status"] == "kayit_yok"
    (stored,) = await pod.fetch("SELECT link_cancelled_at FROM previsit_record WHERE id = $1", row)
    assert stored["link_cancelled_at"] is not None
    assert "previsit.link_cancelled" in await audit_actions(pod)
    # Known as cancelled: not answered from the stored link either when the service is down.
    site.down = True
    body = (await query(pod, day)).json()
    assert body == {"schema": "onvizit.previsit/2", "status": "kayit_yok", "verified": False, "records": []}
    # The service's own cancel flag works the same way.
    site.down = False
    other = _tc(18)
    await plant(pod, other, day, appointment_id="PAS-30")
    site.put(other, day, item(day, pas_no="PAS-30", iptal=True))
    assert (await query(pod, day)).json()["status"] == "kayit_yok"


async def test_with_the_service_down_the_stored_link_answers_unverified(pod, site) -> None:
    tc, day = _tc(19), today()
    await plant(pod, tc, day, appointment_id="PAS-40", story="Kayıtlı bağlantı.")
    site.down = True
    body = (await query(pod, day)).json()
    assert body["status"] == "ok" and body["verified"] is False
    assert stories(body) == ["Kayıtlı bağlantı."] and body["records"][0]["verified"] is False
    assert (await query(pod, day, doctor="456")).json()["status"] == "kayit_yok"
    v1 = (await query(pod, day, schema="1")).json()
    assert v1["schema"] == "onvizit.previsit-query/1" and v1["items"][0]["verified"] is False


async def test_a_story_that_was_not_approved_is_not_returned(pod, site) -> None:
    tc, day = _tc(20), today()
    await plant(pod, tc, day, appointment_id="PAS-50", approved=False)
    site.put(tc, day, item(day, pas_no="PAS-50"))
    assert (await query(pod, day)).json()["status"] == "kayit_yok"
    site.down = True
    assert (await query(pod, day)).json()["status"] == "kayit_yok"


async def test_the_first_shape_stays_available(pod, site) -> None:
    tc, day = _tc(21), today()
    await plant(pod, tc, day, appointment_id="PAS-60", red=True)
    site.put(tc, day, item(day, pas_no="PAS-60"))
    body = (await query(pod, day, schema="1")).json()
    (one,) = body["items"]
    assert one["appointment_id"] == "PAS-60" and one["appointment_id_source"] == "service"
    assert one["clinical_severity"] == "red" and "triage" not in one
    assert one["content_json"]["_onvizit"]["red"]["value"] is True
    assert one["html"] == "<html></html>" and one["patient_number"] == "TEST-0001"


async def test_the_panel_warns_when_the_service_never_sends_a_pas_number(pod, site) -> None:
    tc, day = _tc(22), today()
    await plant(pod, tc, day)
    site.put(tc, day, item(day))
    await query(pod, day)
    profile = (await pod.client.get("/healthz/profile")).json()
    assert profile["appointments_warning"] == "pas_missing"
    site.put(tc, day, item(day, pas_no="PAS-70"))
    await query(pod, day)
    assert (await pod.client.get("/healthz/profile")).json()["appointments_warning"] == "none"


# ---------------------------------------------------------------------------------------------------------
# end to end: a made-up obstetric visit through the booth, approved, then queried
# ---------------------------------------------------------------------------------------------------------

ANSWERS: dict[str, Any] = {
    "pregnancy": "yes",
    "preg_vaginal_bleeding": "yes",
    "allergies": "yes",
    "allergy_list": "penisilin (kaşıntı ve kızarıklık)",
    "current_medicines": "yes",
    "medicine_list": "folik asit 400 mcg günde 1 tablet",
}
COMPLAINT = (
    "İki gündür kasıklarımda kramp gibi ağrı var, dün akşamdan beri de hafif lekelenme şeklinde kanamam oldu."
)


async def _interview(pod: Any, tc: str) -> str:
    sid, state = await pod.begin(tc)
    state = await pod.narrate(sid, COMPLAINT)
    n = 0
    for _ in range(200):
        if state["screen"] == "confirm":
            decisions = [
                {"fact_id": f["fact_id"], "decision": "confirm"} for f in state["pending_confirmations"]
            ]
            r = await pod.client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
            assert r.status_code == 200, r.text
            state = r.json()
            continue
        if state["screen"] != "question":
            break
        question = state["question"]
        n += 1
        wanted = ANSWERS.get(question["item_id"])
        r = await pod.client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={
                "item_id": question["item_id"],
                "value": wanted if wanted is not None else safe_value(question),
                "mode": "typed",
                "client_ts": f"t{n}",
            },
        )
        if r.status_code != 200 and wanted is not None:
            r = await pod.client.post(
                f"/api/v1/sessions/{sid}/answers",
                json={
                    "item_id": question["item_id"],
                    "value": safe_value(question),
                    "mode": "typed",
                    "client_ts": f"t{n}b",
                },
            )
        assert r.status_code == 200, r.text
        state = r.json()
    assert state["screen"] == "story", state["screen"]
    return sid


async def test_an_obstetric_visit_from_the_booth_is_answered_in_the_second_shape(pod, site) -> None:
    tc, day = _tc(31), today()
    site.put(tc, day, item(day))
    await pod.enable_icd()
    sid = await _interview(pod, tc)
    story = (await pod.story(sid)).json()
    assert (await pod.decide(sid, story["story_sha256"])).status_code == 200
    await pod.settle()
    row = await pod.row(tc)
    # The department came by name only and reached its own pack; the identity is on the row.
    assert row["department_code"] == "kadin_dogum"
    assert (row["patient_number"], row["doctor_code"], row["branch_code"]) == ("TEST-0001", "123", None)
    identifiers = json.loads(row["identifiers"])
    assert identifiers["appointment"]["slot"] == "126" and identifiers["patient"]["age_years"] == 29

    r = await query(pod, day)
    assert r.status_code == 200, r.text
    body = r.json()
    schema = json.loads((SCHEMAS / "previsit-query-v2.schema.json").read_text(encoding="utf-8"))
    jsonschema.validate(body, schema)
    (record,) = body["records"]
    assert record["appointmentNo"] == row["appointment_id"] and record["appointmentNoSource"] == "Önvizit"
    assert (record["patientNo"], record["doctorCode"], record["branchCode"]) == ("TEST-0001", "123", "")
    assert record["department"] == {"code": "kadin_dogum", "name": GYN}
    content = json.loads(row["content_json"])
    for part in ("frmnewcomplaint", "ExaminationNoteForm", "other", "diagnosisPopup_TaniEkle"):
        assert record["form"][part] == content[part], part
    assert record["form"]["frmnewcomplaint"]["9900_TC"] == content["frmnewcomplaint"]["9900_TC"]
    text = json.dumps(record, ensure_ascii=False)
    for internal in ("_onvizit", "sources", "text_sha256", "story_sha256", "run_id", "uri", "validator", tc):
        assert internal not in text, internal
    summary = record["summary"]
    assert summary["storyApprovedAt"] is not None and summary["respondent"] == "hasta"
    assert record["clinicalSeverity"] == row["clinical_severity"] and "triage" not in summary
    assert (summary["redReasons"] != []) == (row["clinical_severity"] == "red")
    assert not {"SARI", "YEŞİL", "yellow", "green"} & set(json.dumps(record, ensure_ascii=False).split('"'))
    assert all(set(e) == {"type", "label", "value"} for e in summary["important"])
    out = os.environ.get("ONVIZIT_QUERY_EXAMPLE_OUT")
    if out:  # the example the owner asked for: the actual answer of this run
        Path(out).write_text(json.dumps(body, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def test_the_committed_example_matches_the_schema() -> None:
    schema = json.loads((SCHEMAS / "previsit-query-v2.schema.json").read_text(encoding="utf-8"))
    jsonschema.validate(json.loads(EXAMPLE_V2.read_text(encoding="utf-8")), schema)


def test_a_reply_that_tells_nothing_is_no_chip_and_an_allergy_item_is_an_allergy() -> None:
    from onvizit_api.previsit_query import _important

    chips = [
        {"kind": "allergy", "item_id": "allergy_list", "label_tr": "Alerjiler", "value_tr": "penisilin"},
        {
            "kind": "medicine",
            "item_id": "allergy_more",
            "label_tr": "Başka alerjiler",
            "value_tr": "Ek bilgim yok.",
        },
        {"kind": "medicine", "item_id": "allergy_more", "label_tr": "Başka alerjiler", "value_tr": "Hayır"},
        {"kind": "medicine", "item_id": "allergy_more", "label_tr": "Başka alerjiler", "value_tr": "Lateks"},
        {"kind": "medicine", "item_id": "medicine_list", "label_tr": "Kullanılan ilaçlar", "value_tr": "Yok"},
        {
            "kind": "medicine",
            "item_id": "medicine_list",
            "label_tr": "Kullanılan ilaçlar",
            "value_tr": "folik asit",
        },
    ]
    assert _important(chips) == [
        {"type": "Alerji", "label": "Alerjiler", "value": "penisilin"},
        {"type": "Alerji", "label": "Başka alerjiler", "value": "Lateks"},
        {"type": "İlaç", "label": "Kullanılan ilaçlar", "value": "folik asit"},
    ]


def test_red_reasons_carry_the_label_and_the_answer_of_each_source() -> None:
    from onvizit_api.previsit_query import _red_reasons

    sources = [
        {
            "kind": "rule",
            "rule_id": "r_preg_vaginal_bleeding",
            "item_id": "preg_vaginal_bleeding",
            "label": "Gebelikte vajinal kanama",
            "label_tr": "Gebelikte vajinal kanama",
            "answer": "Evet",
        },
        {"kind": "rule", "rule_id": "r_old", "label_tr": "Eski kayıt"},
        {
            "kind": "rule",
            "rule_id": "r_preg_vaginal_bleeding",
            "label": "Gebelikte vajinal kanama",
            "answer": "Evet",
        },
    ]
    extras = {"red": {"value": True, "sources": sources}}
    red = _row_with(clinical_severity="red", red=True)
    assert _red_reasons(red, extras) == ["Gebelikte vajinal kanama: Evet", "Eski kayıt"]
    # A legacy row backfilled to red by 0027a with no labelled source still says why.
    assert _red_reasons(_row_with(clinical_severity="red", red=False), {}) == ["Kırmızı bayrak"]
    assert _red_reasons(_row_with(clinical_severity="non_red", red=False), extras) == []


def _row_with(**values: Any) -> Any:
    from onvizit_api.previsit_store import PrevisitRow

    now = dt.datetime.now(dt.UTC)
    base: dict[str, Any] = dict(
        id=uuid.uuid4(),
        tc="0" * 11,
        appointment_id="PAS-1",
        identifiers={},
        visit_date=now.date(),
        appointment_time=None,
        department=None,
        department_code=None,
        doctor=None,
        previous_context=None,
        previous_context_at=None,
        status="filled",
        revision=1,
        session_id=None,
        content_json={},
        html="",
        patient_story=None,
        patient_story_approved_at=now,
        red=False,
        red_at=None,
        research_refs=None,
        created_at=now,
        updated_at=now,
        written_on=now.date(),
        written_at=now,
        erased=False,
    )
    return PrevisitRow(**{**base, **values})
