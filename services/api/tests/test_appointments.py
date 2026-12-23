"""RB-19: the appointment lookup adapter (docs/contracts/onprem-v1.md section 5.1 and 5.2).

Every identity number here is generated at run time by the wave-1 devtools; none is written in this file.
"""

from __future__ import annotations

import datetime as dt
import json
import logging
import re
from typing import Any

import httpx
import pytest
from onvizit_devtools.appointment import LOOKUP_PATH, AppointmentStub
from onvizit_devtools.contracts.appointment import AppointmentAdapterContract
from onvizit_devtools.identities import IdentityGenerator

from onvizit_api import appointments as ap
from onvizit_api.appointments import (
    STUB_FIELD_MAP,
    HttpAppointmentLookup,
    LookupNoMatch,
    LookupUnavailable,
    identifiers_document,
    map_response,
    validate_field_map,
)
from tests.appointment_double import FakeAppointmentLookup

DAY = dt.date(2031, 3, 4)
URL = "http://127.0.0.1:9" + LOOKUP_PATH  # never dialled: every test below answers in process


def _tc(seed: int = 19) -> str:
    return IdentityGenerator(seed=seed).tc()


def canonical(day: dt.date = DAY) -> dict[str, Any]:
    """The canonical answer of section 5.1 with two appointments, role words for names."""
    return {
        "patient": {
            "first_name": "Deneme",
            "last_name": "Hasta-001",
            "sex": "F",
            "age_years": 47,
            "patient_id": "P-000001",
        },
        "appointments": [
            {
                "appointment_id": "RV-0000000001",
                "date": day.isoformat(),
                "time": "10:30",
                "department": {"name": "Kardiyoloji", "code": "kardiyoloji"},
                "doctor": {"name": "Hekim A", "id": "D-0001"},
                "identifiers": {"protocol_no": "PR-000001"},
            },
            {
                "appointment_id": "RV-0000000002",
                "date": day.isoformat(),
                "time": "14:00",
                "department": {"name": "Dahiliye", "code": "dahiliye"},
                "doctor": {"name": "Hekim B", "id": "D-0002"},
                "identifiers": {},
            },
        ],
    }


# ---------------------------------------------------------------------------------------------------------
# the wave-1 contract kit, against the stand-in server
# ---------------------------------------------------------------------------------------------------------


class _KitAppointment:
    def __init__(self, appt: ap.Appointment) -> None:
        self.appointment_id = appt.appointment_id
        self.starts_at = appt.starts_at
        self.department_name = appt.department_name
        self.doctor_name = appt.doctor_name
        self.identifiers = appt.identifiers
        self.previous_context = appt.previous_context


class _KitReply:
    def __init__(self, result: ap.LookupResult) -> None:
        self.first_name = result.patient.first_name
        self.last_name = result.patient.last_name
        self.sex = result.patient.sex
        self.age_years = result.patient.age_years
        self.appointments = [_KitAppointment(a) for a in result.appointments]


class TestHttpAdapterContract(AppointmentAdapterContract):
    async def find(self, url: str, *, tc: str, on: dt.date, timeout_s: float) -> Any:
        adapter = HttpAppointmentLookup(url, timeout_s=timeout_s, field_map=STUB_FIELD_MAP)
        return _KitReply(await adapter.find(tc, on))

    def outcome(self, exc: BaseException) -> str:
        if isinstance(exc, LookupNoMatch):
            return "no_match"
        if isinstance(exc, LookupUnavailable):
            return "unavailable"
        raise exc


# ---------------------------------------------------------------------------------------------------------
# mapping
# ---------------------------------------------------------------------------------------------------------


def test_the_canonical_answer_needs_no_field_map():
    result = map_response(canonical(), DAY, {})
    assert (result.patient.first_name, result.patient.last_name) == ("Deneme", "Hasta-001")
    assert (result.patient.sex, result.patient.age_years, result.patient.patient_id) == ("F", 47, "P-000001")
    first, second = result.appointments
    assert (first.appointment_id, first.date, first.time) == ("RV-0000000001", DAY, dt.time(10, 30))
    assert (first.department_name, first.department_code) == ("Kardiyoloji", "kardiyoloji")
    assert (first.doctor_name, first.doctor_id) == ("Hekim A", "D-0001")
    assert first.identifiers == {"protocol_no": "PR-000001"}
    assert (second.appointment_id, second.time, second.identifiers) == ("RV-0000000002", dt.time(14, 0), {})


def test_a_field_map_renames_the_services_own_fields():
    payload = {
        "hasta": {"ad": "Deneme", "soyad": "Hasta-002", "cinsiyet": "E", "dogum": "04.03.2001"},
        "sonuc": {
            "randevular": [
                {
                    "no": 4411,
                    "tarih": DAY.isoformat(),
                    "saat": "09:15:00",
                    "bolum": "Nöroloji",
                    "hekim": {"adi": "Hekim C"},
                    "sira": 7,
                }
            ]
        },
        "kurum": "K-01",
    }
    field_map = {
        "patient.first_name": "hasta.ad",
        "patient.last_name": "hasta.soyad",
        "patient.sex": "hasta.cinsiyet",
        "patient.birth_date": "hasta.dogum",
        "appointments": "sonuc.randevular",
        "appointments[].appointment_id": "no",
        "appointments[].date": "tarih",
        "appointments[].time": "saat",
        "appointments[].department.name": "bolum",
        "appointments[].doctor.name": "hekim.adi",
    }
    result = map_response(payload, DAY, field_map)
    assert result.patient.sex == "M"  # K/E are read as F/M
    assert result.patient.birth_date == dt.date(2001, 3, 4)
    assert result.patient.age_years == 30  # worked out from the birth date on the day of the visit
    (appt,) = result.appointments
    assert (appt.appointment_id, appt.time, appt.department_name) == ("4411", dt.time(9, 15), "Nöroloji")
    assert (appt.department_code, appt.doctor_id) == (None, None)
    # nothing the service sent is lost: unknown keys are kept, at both levels
    assert appt.extra == {"sira": 7}
    assert result.extra == {"kurum": "K-01"}


def test_the_department_id_is_mapped_apart_from_the_department_code():
    """The service may send its numeric department id beside the service code; the two overlap ("33" is
    one department's code and another's id), so each has a field of its own."""
    item = {"no": "RV-1", "tarih": DAY.isoformat(), "bolum": "Örnek Bölüm", "kod": "33", "numara": 7140}
    payload = {"ad": "Deneme", "soyad": "Hasta-003", "randevular": [item]}
    field_map = {
        "patient.first_name": "ad",
        "patient.last_name": "soyad",
        "appointments": "randevular",
        "appointments[].appointment_id": "no",
        "appointments[].date": "tarih",
        "appointments[].department.name": "bolum",
        "appointments[].department.code": "kod",
        "appointments[].department.id": "numara",
        "appointments[].doctor.name": "hekim",
    }
    item["hekim"] = "Hekim D"
    result = map_response(payload, DAY, field_map)
    (appt,) = result.appointments
    assert (appt.department_code, appt.department_id) == ("33", "7140")
    assert identifiers_document(result, appt)["department"] == {
        "name": "Örnek Bölüm",
        "code": "33",
        "id": "7140",
    }
    without = map_response(canonical(), DAY, {})
    assert "id" not in identifiers_document(without, without.appointments[0])["department"]


def test_the_identifiers_document_keeps_every_identifier_and_matches_the_contract():
    payload = canonical()
    payload["appointments"][0]["queue_no"] = "12"
    payload["site"] = "S-1"
    result = map_response(payload, DAY, {})
    doc = identifiers_document(result, result.appointments[0])
    assert doc == {
        "schema": "onvizit.identifiers/1",
        "appointment_id": "RV-0000000001",
        "patient": {
            "first_name": "Deneme",
            "last_name": "Hasta-001",
            "sex": "F",
            "age_years": 47,
            "birth_date": None,
            "patient_id": "P-000001",
        },
        "department": {"name": "Kardiyoloji", "code": "kardiyoloji"},
        "doctor": {"name": "Hekim A", "id": "D-0001"},
        "appointment": {
            "date": DAY.isoformat(),
            "time": "10:30",
            "slot": None,
            "branch_code": None,
            "facility": None,
        },
        "extra": {"site": "S-1", "queue_no": "12", "protocol_no": "PR-000001"},
    }
    json.dumps(doc)  # goes into a jsonb column as it is


@pytest.mark.parametrize(
    "change",
    [
        lambda p: p["appointments"][0].pop("appointment_id"),
        lambda p: p["appointments"][0].update(appointment_id=""),
        lambda p: p["appointments"][0].update(date=(DAY + dt.timedelta(days=1)).isoformat()),
        lambda p: p["appointments"][0].update(date="yarın"),
        lambda p: p["appointments"][0].update(time="25:99"),
        lambda p: p["patient"].pop("first_name"),
        lambda p: p["appointments"][0]["doctor"].pop("name"),
        lambda p: p["appointments"][0].pop("department"),
        lambda p: p.update(appointments={"not": "a list"}),
        lambda p: p.pop("appointments"),
    ],
)
def test_a_missing_required_field_or_a_wrong_date_is_a_bad_response(change):
    payload = canonical()
    change(payload)
    with pytest.raises(LookupUnavailable) as caught:
        map_response(payload, DAY, {})
    assert caught.value.reason == "bad_response"


def test_an_empty_list_is_no_match_and_a_missing_time_stays_empty():
    payload = canonical()
    payload["appointments"] = []
    with pytest.raises(LookupNoMatch):
        map_response(payload, DAY, {})
    payload = canonical()
    del payload["appointments"][0]["time"], payload["appointments"][0]["date"]
    result = map_response(payload, DAY, {})
    assert (result.appointments[0].date, result.appointments[0].time) == (DAY, None)


def test_a_field_map_is_checked_before_it_is_used():
    assert validate_field_map({"patient.first_name": "hasta.ad"}) == {"patient.first_name": "hasta.ad"}
    assert validate_field_map(STUB_FIELD_MAP) == STUB_FIELD_MAP
    for bad in (
        {"patient.shoe_size": "x"},
        {"patient.first_name": ""},
        {"patient.first_name": "a..b"},
        {"patient.first_name": 7},
        {f"k{n}": "v" for n in range(65)},
        ["patient.first_name"],
    ):
        with pytest.raises(ValueError):
            validate_field_map(bad)  # type: ignore[arg-type]


# ---------------------------------------------------------------------------------------------------------
# HTTP behaviour, answered in process
# ---------------------------------------------------------------------------------------------------------


class Service:
    """A recorded transport: each call takes the next answer (or raises it)."""

    def __init__(self, *answers: Any) -> None:
        self.answers = list(answers)
        self.requests: list[httpx.Request] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        answer = self.answers.pop(0) if len(self.answers) > 1 else self.answers[0]
        if isinstance(answer, Exception):
            raise answer
        return answer


def _adapter(service: Service, **kw: Any) -> HttpAppointmentLookup:
    client = httpx.AsyncClient(transport=httpx.MockTransport(service))
    return HttpAppointmentLookup(URL, client=client, **kw)


async def test_the_request_is_the_contracts_request():
    tc = _tc()
    service = Service(httpx.Response(200, json=canonical()))
    result = await _adapter(service, api_key="k-test").find(tc, DAY)
    assert len(result.appointments) == 2
    (request,) = service.requests
    assert request.method == "POST" and str(request.url) == URL
    assert json.loads(request.content) == {"tc": tc, "date": DAY.isoformat()}
    assert request.headers["content-type"] == "application/json"
    assert request.headers["authorization"] == "Bearer k-test"


async def test_no_authorization_header_without_a_key():
    service = Service(httpx.Response(200, json=canonical()))
    await _adapter(service).find(_tc(), DAY)
    assert "authorization" not in service.requests[0].headers


@pytest.mark.parametrize(
    ("status", "reason"),
    [(401, "unauthorized"), (403, "unauthorized"), (429, "unavailable"), (500, "unavailable"),
     (503, "unavailable"), (302, "bad_response"), (400, "request_rejected"), (405, "request_rejected"),
     (415, "request_rejected"), (422, "request_rejected"), (409, "bad_response")],
)  # fmt: skip
async def test_statuses_map_to_the_contracts_outcomes(status, reason):
    service = Service(httpx.Response(status, json={"error": {"code": "x"}}))
    with pytest.raises(LookupUnavailable) as caught:
        await _adapter(service).find(_tc(), DAY)
    assert caught.value.reason == reason
    assert len(service.requests) == 1  # no retry on an answer


async def test_404_is_no_match():
    with pytest.raises(LookupNoMatch):
        await _adapter(Service(httpx.Response(404, json={}))).find(_tc(), DAY)


async def test_not_json_and_not_an_object_are_bad_responses():
    for body in (b"<html>", b"[1, 2]", b'"text"'):
        with pytest.raises(LookupUnavailable) as caught:
            await _adapter(Service(httpx.Response(200, content=body))).find(_tc(), DAY)
        assert caught.value.reason == "bad_response"


async def test_one_retry_on_a_connect_error_only():
    service = Service(httpx.ConnectError("refused"), httpx.Response(200, json=canonical()))
    assert len((await _adapter(service).find(_tc(), DAY)).appointments) == 2
    assert len(service.requests) == 2

    always_down = Service(httpx.ConnectError("refused"))
    with pytest.raises(LookupUnavailable):
        await _adapter(always_down).find(_tc(), DAY)
    assert len(always_down.requests) == 2

    slow = Service(httpx.ReadTimeout("slow"))
    with pytest.raises(LookupUnavailable):
        await _adapter(slow).find(_tc(), DAY)
    assert len(slow.requests) == 1  # a timeout is not retried


async def test_the_number_is_never_logged_or_carried_by_an_error(caplog):
    caplog.set_level(logging.DEBUG)
    tc = _tc()
    echo = {"error": {"code": "no", "detail": tc}}  # a service that repeats the number in its answer
    for service in (
        Service(httpx.Response(200, json=canonical())),
        Service(httpx.Response(500, json=echo)),
        Service(httpx.Response(404, json=echo)),
        Service(httpx.Response(200, content=tc.encode())),
        Service(httpx.ConnectError(f"cannot reach host for {tc}")),
        Service(httpx.ReadTimeout(tc)),
    ):
        try:
            await _adapter(service).find(tc, DAY)
        except (LookupNoMatch, LookupUnavailable) as exc:
            seen, current = [], exc
            while current is not None:
                seen += [str(current), repr(current.args)]
                current = current.__cause__ or current.__context__
            assert tc not in "\n".join(seen)
    assert not re.search(r"\d{11}", caplog.text)


# ---------------------------------------------------------------------------------------------------------
# the in-process fake
# ---------------------------------------------------------------------------------------------------------


async def test_the_fake_returns_each_case_through_the_same_mapping():
    gen = IdentityGenerator(seed=77)
    one, several, down, unknown = gen.tc(), gen.tc(), gen.tc(), gen.tc()
    single = canonical()
    single["appointments"] = single["appointments"][:1]
    fake = FakeAppointmentLookup({one: single, several: canonical(), down: LookupUnavailable("unavailable")})
    assert len((await fake.find(one, DAY)).appointments) == 1
    assert len((await fake.find(several, DAY)).appointments) == 2
    with pytest.raises(LookupUnavailable):
        await fake.find(down, DAY)
    with pytest.raises(LookupNoMatch):
        await fake.find(unknown, DAY)
    with pytest.raises(LookupUnavailable):  # another day's appointments are not today's
        await fake.find(one, DAY + dt.timedelta(days=1))
    assert fake.calls == 5


async def test_the_stub_answer_maps_with_the_shipped_stub_field_map():
    stub = AppointmentStub.seeded(seed=5, count=7, on=DAY)
    case = next(c for c in stub.cases if c.scenario == "multiple")
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=stub.asgi), base_url="http://stub.invalid")
    adapter = HttpAppointmentLookup(
        "http://stub.invalid" + LOOKUP_PATH, client=client, field_map=STUB_FIELD_MAP
    )
    result = await adapter.find(case.person.tc, DAY)
    assert result.patient.birth_date == case.person.birth_date
    assert result.patient.patient_id == case.person.patient_id
    assert [a.department_code for a in result.appointments] == [a.department_code for a in case.appointments]
    assert [a.doctor_id for a in result.appointments] == [a.doctor_id for a in case.appointments]
    assert [a.time for a in result.appointments] == [a.starts_at.time() for a in case.appointments]
    assert all(a.extra == {} for a in result.appointments) and result.extra == {}
    assert stub.lookups_for(case.person.tc) == 1
