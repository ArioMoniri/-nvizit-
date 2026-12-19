"""The appointment-lookup stand-in: one test per behaviour."""

from __future__ import annotations

import datetime as dt

import httpx
import pytest
from onvizit_devtools.appointment import LOOKUP_PATH, AppointmentStub
from onvizit_devtools.identities import SCENARIOS, IdentityGenerator
from onvizit_devtools.server import StubServer

DAY = dt.date(2031, 3, 4)


def lookup(server: StubServer, tc: object, timeout: float = 5, **extra: object) -> httpx.Response:
    return httpx.post(f"{server.base_url}{LOOKUP_PATH}", json={"tc": tc, **extra}, timeout=timeout)


def stub_with(*scenarios: str, seed: int = 31) -> tuple[AppointmentStub, list]:
    gen = IdentityGenerator(seed=seed)
    cases = [gen.case(s, on=DAY) for s in scenarios]
    return AppointmentStub(cases=cases), cases


def test_one_appointment_comes_back_with_the_person_and_all_fields() -> None:
    stub, (case,) = stub_with("single")
    with StubServer(stub) as server:
        answer = lookup(server, case.person.tc)
    body = answer.json()
    appt = case.appointments[0]
    assert answer.status_code == 200
    assert body["first_name"] == "Deneme" and body["last_name"] == case.person.last_name
    assert body["sex"] == case.person.sex and body["age_years"] == case.person.age_years
    assert body["birth_date"] == case.person.birth_date.isoformat()
    assert body["patient_id"] == case.person.patient_id
    assert body["appointments"] == [
        {
            "appointment_id": appt.appointment_id,
            "starts_at": appt.starts_at.isoformat(),
            "department_code": appt.department_code,
            "department_name": appt.department_name,
            "doctor_name": appt.doctor_name,
            "doctor_id": appt.doctor_id,
            "identifiers": appt.identifiers,
            "previous_context": None,
        }
    ]


def test_the_answer_never_repeats_the_tc() -> None:
    stub, cases = stub_with(*SCENARIOS)
    with StubServer(stub) as server:
        for case in cases:
            assert case.person.tc not in lookup(server, case.person.tc).text


def test_several_appointments_on_one_day_all_come_back() -> None:
    stub, (case,) = stub_with("multiple")
    with StubServer(stub) as server:
        appointments = lookup(server, case.person.tc).json()["appointments"]
    assert [a["appointment_id"] for a in appointments] == [a.appointment_id for a in case.appointments]
    assert len({a["doctor_name"] for a in appointments}) == 3


def test_known_person_without_an_appointment_gets_an_empty_list() -> None:
    stub, (case,) = stub_with("none")
    with StubServer(stub) as server:
        answer = lookup(server, case.person.tc)
    assert answer.status_code == 200 and answer.json()["appointments"] == []


def test_unknown_tc_is_a_404_no_match() -> None:
    stub, _ = stub_with("single")
    with StubServer(stub) as server:
        answer = lookup(server, IdentityGenerator(seed=999).tc())
    assert answer.status_code == 404
    assert answer.json() == {"error": {"code": "no_match"}}


def test_previous_context_as_an_object_and_as_text() -> None:
    stub, (as_object, as_text) = stub_with("with_context", "with_context_text")
    with StubServer(stub) as server:
        one = lookup(server, as_object.person.tc).json()["appointments"][0]["previous_context"]
        two = lookup(server, as_text.person.tc).json()["appointments"][0]["previous_context"]
    assert isinstance(one, dict) and one == as_object.appointments[0].previous_context
    assert isinstance(two, str) and two


def test_time_and_identifiers_can_be_absent() -> None:
    stub, (no_time, bare) = stub_with("no_time", "bare")
    with StubServer(stub) as server:
        first = lookup(server, no_time.person.tc).json()["appointments"][0]
        second = lookup(server, bare.person.tc).json()["appointments"][0]
    assert first["starts_at"] is None
    assert second["identifiers"] == {} and second["doctor_id"] is None and second["department_code"]


def test_date_in_the_request_filters_to_that_day() -> None:
    stub, (case,) = stub_with("multiple")
    with StubServer(stub) as server:
        same = lookup(server, case.person.tc, date=DAY.isoformat()).json()["appointments"]
        other = lookup(server, case.person.tc, date="2031-03-05").json()["appointments"]
        bad = lookup(server, case.person.tc, date="tomorrow")
    assert len(same) == 3 and other == []
    assert bad.status_code == 400


@pytest.mark.parametrize("tc", ["123", "abcdefghijk", 12345678901, None])
def test_a_tc_that_is_not_an_eleven_digit_string_is_a_400(tc: object) -> None:
    stub, _ = stub_with("single")
    with StubServer(stub) as server:
        answer = lookup(server, tc)
    assert answer.status_code == 400
    assert answer.json() == {"error": {"code": "invalid_request"}}


def test_slow_error_and_malformed() -> None:
    stub, (case,) = stub_with("single")
    stub.faults.slow_s = 0.5
    stub.faults.set("slow", times=1)
    stub.faults.set("error", times=1)
    stub.faults.set("malformed", times=1)
    with StubServer(stub) as server:
        with pytest.raises(httpx.ReadTimeout):
            lookup(server, case.person.tc, timeout=0.1)
        assert lookup(server, case.person.tc).status_code == 503
        broken = lookup(server, case.person.tc)
        assert broken.status_code == 200
        with pytest.raises(ValueError):
            broken.json()


def test_lookups_are_counted_per_person_and_urls_are_recorded() -> None:
    stub, (case,) = stub_with("single")
    with StubServer(stub) as server:
        lookup(server, case.person.tc)
        lookup(server, case.person.tc)
    assert stub.lookups_for(case.person.tc) == 2
    assert stub.lookups_for(IdentityGenerator(seed=5).tc()) == 0
    assert stub.urls == [LOOKUP_PATH, LOOKUP_PATH]


def test_a_get_with_the_tc_in_the_url_is_not_served() -> None:
    stub, (case,) = stub_with("single")
    with StubServer(stub) as server:
        answer = httpx.get(f"{server.base_url}{LOOKUP_PATH}?tc={case.person.tc}", timeout=5)
    assert answer.status_code == 405


def test_seeded_stub_lists_its_cases_over_the_control_route() -> None:
    stub = AppointmentStub.seeded(seed=8, count=len(SCENARIOS), on=DAY)
    with StubServer(stub) as server:
        listed = httpx.get(f"{server.base_url}/_stub/cases", timeout=5).json()["cases"]
        assert [c["scenario"] for c in listed] == list(SCENARIOS)
        single = next(c for c in listed if c["scenario"] == "single")
        assert len(lookup(server, single["tc"]).json()["appointments"]) == 1


def test_registering_the_same_tc_twice_is_refused() -> None:
    stub, (case,) = stub_with("single")
    with pytest.raises(ValueError, match="already"):
        stub.register(case)
