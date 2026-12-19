"""Contract kit for the appointment-lookup adapter.

Against a real service the kit sends nothing unless ``ONVIZIT_TEST_APPOINTMENT_TC`` names a test
patient agreed with the hospital: a generated number could belong to a real person, so it only ever goes
to the stand-in.
"""

from __future__ import annotations

import datetime as dt
import os
import re
from typing import Any

import pytest

from onvizit_devtools.appointment import LOOKUP_PATH, AppointmentStub
from onvizit_devtools.contracts import (
    LOOKUP_OUTCOMES,
    ContractKit,
    ContractNotWired,
    Target,
    assert_no_payload,
    closed_port_url,
    run,
)
from onvizit_devtools.identities import SCENARIOS, IdentityGenerator, SyntheticCase

DAY = dt.date(2031, 3, 4)
SEED = 4107


class AppointmentAdapterContract(ContractKit):
    """Subclass as ``Test…`` and implement :meth:`find` and :meth:`outcome`."""

    url_env = "ONVIZIT_TEST_APPOINTMENT_URL"
    tc_env = "ONVIZIT_TEST_APPOINTMENT_TC"
    path = LOOKUP_PATH

    # ── hooks ───────────────────────────────────────────────────────────────────────────────────────

    def find(self, url: str, *, tc: str, on: dt.date, timeout_s: float) -> Any:
        """Look up one identity number for one day.

        Returns an object with ``first_name``, ``last_name``, ``sex``, ``age_years`` and
        ``appointments``; each appointment has ``appointment_id``, ``starts_at``, ``department_name``,
        ``doctor_name``, ``identifiers`` and ``previous_context``. An unknown number and a person with
        no appointment that day both raise the adapter's "no match" error.
        """
        raise ContractNotWired("implement find()")

    def outcome(self, exc: BaseException) -> str:
        """``"no_match"`` or ``"unavailable"`` for an error raised by :meth:`find`."""
        raise ContractNotWired("implement outcome()")

    # ── plumbing ────────────────────────────────────────────────────────────────────────────────────

    def make_stub(self) -> AppointmentStub:
        gen = IdentityGenerator(seed=SEED)
        return AppointmentStub(cases=[gen.case(scenario, on=DAY) for scenario in SCENARIOS])

    def case(self, target: Target, scenario: str) -> SyntheticCase:
        stub = target.require_stub()
        return next(c for c in stub.cases if c.scenario == scenario)

    def lookup(self, target: Target, scenario: str) -> tuple[SyntheticCase, Any]:
        case = self.case(target, scenario)
        return case, run(self.find(target.url, tc=case.person.tc, on=DAY, timeout_s=self.timeout_s))

    def outcome_of(self, url: str, tc: str, *, timeout_s: float | None = None) -> str:
        exc = self.failure(lambda: self.find(url, tc=tc, on=DAY, timeout_s=timeout_s or self.timeout_s))
        outcome = self.outcome(exc)
        assert outcome in LOOKUP_OUTCOMES, f"outcome {outcome!r} is neither no_match nor unavailable"
        assert_no_payload(exc, tc)
        return outcome

    # ── any endpoint ────────────────────────────────────────────────────────────────────────────────

    def test_lookup_answers_with_identity_and_appointments(self, target: Target) -> None:
        if target.stub is None:
            tc = os.environ.get(self.tc_env, "").strip()
            if not tc:
                pytest.skip(f"set {self.tc_env} to a test patient agreed with the hospital")
            reply = run(self.find(target.url, tc=tc, on=dt.date.today(), timeout_s=self.timeout_s))
        else:
            _, reply = self.lookup(target, "single")
        assert reply.first_name and reply.last_name
        assert len(reply.appointments) >= 1
        for appt in reply.appointments:
            assert appt.appointment_id and appt.department_name and appt.doctor_name

    def test_closed_port_is_unavailable(self, target: Target) -> None:
        tc = IdentityGenerator(seed=SEED + 1).tc()  # goes nowhere: nothing listens on the port
        assert self.outcome_of(closed_port_url(self.path), tc, timeout_s=2) == "unavailable"

    # ── stand-in only ───────────────────────────────────────────────────────────────────────────────

    def test_person_fields_are_mapped(self, target: Target) -> None:
        case, reply = self.lookup(target, "single")
        person, appt = case.person, case.appointments[0]
        assert (reply.first_name, reply.last_name) == (person.first_name, person.last_name)
        assert reply.sex == person.sex and reply.age_years == person.age_years
        got = reply.appointments[0]
        assert got.appointment_id == appt.appointment_id
        assert got.starts_at == appt.starts_at
        assert got.department_name == appt.department_name and got.doctor_name == appt.doctor_name

    def test_all_appointments_of_the_day_come_back_in_order(self, target: Target) -> None:
        case, reply = self.lookup(target, "multiple")
        assert [a.appointment_id for a in reply.appointments] == [a.appointment_id for a in case.appointments]
        assert [a.doctor_name for a in reply.appointments] == [a.doctor_name for a in case.appointments]

    def test_identifiers_are_kept_whole(self, target: Target) -> None:
        case, reply = self.lookup(target, "single")
        assert dict(reply.appointments[0].identifiers) == case.appointments[0].identifiers

    def test_missing_time_and_identifiers_are_empty_not_invented(self, target: Target) -> None:
        _, no_time = self.lookup(target, "no_time")
        _, bare = self.lookup(target, "bare")
        assert no_time.appointments[0].starts_at is None
        assert dict(bare.appointments[0].identifiers) == {}

    def test_previous_context_is_passed_through_or_none(self, target: Target) -> None:
        with_object, reply_object = self.lookup(target, "with_context")
        with_text, reply_text = self.lookup(target, "with_context_text")
        _, reply_none = self.lookup(target, "single")
        assert reply_object.appointments[0].previous_context == with_object.appointments[0].previous_context
        assert reply_text.appointments[0].previous_context == with_text.appointments[0].previous_context
        assert reply_none.appointments[0].previous_context is None

    def test_person_without_an_appointment_is_no_match(self, target: Target) -> None:
        case = self.case(target, "none")
        assert self.outcome_of(target.url, case.person.tc) == "no_match"

    def test_unknown_number_is_no_match(self, target: Target) -> None:
        target.require_stub()
        assert self.outcome_of(target.url, IdentityGenerator(seed=SEED + 2).tc()) == "no_match"

    def test_the_number_travels_in_the_body_only(self, target: Target) -> None:
        stub = target.require_stub()
        case = self.case(target, "single")
        self.attempt(lambda: self.find(target.url, tc=case.person.tc, on=DAY, timeout_s=self.timeout_s))
        assert stub.urls, "no request reached the endpoint"
        assert not any(re.search(r"\d{11}", url) for url in stub.urls), "identity number in a URL"

    def test_server_error_is_unavailable(self, target: Target) -> None:
        case = self.case(target, "single")
        target.require_stub().faults.set("error")
        assert self.outcome_of(target.url, case.person.tc) == "unavailable"

    def test_slow_service_is_unavailable(self, target: Target) -> None:
        case = self.case(target, "single")
        stub = target.require_stub()
        stub.faults.slow_s = 1.5
        stub.faults.set("slow")
        assert self.outcome_of(target.url, case.person.tc, timeout_s=0.2) == "unavailable"

    def test_malformed_body_is_unavailable(self, target: Target) -> None:
        case = self.case(target, "single")
        target.require_stub().faults.set("malformed")
        assert self.outcome_of(target.url, case.person.tc) == "unavailable"

    def test_over_ceiling_answer_is_unavailable(self, target: Target) -> None:
        case = self.case(target, "single")
        target.require_stub().faults.set("over_ceiling")
        assert self.outcome_of(target.url, case.person.tc) == "unavailable"
