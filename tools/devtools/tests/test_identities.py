"""Synthetic identities: valid checksum, reserved prefix, same output for the same seed."""

from __future__ import annotations

import datetime as dt
import random

import pytest
from onvizit_devtools.identities import (
    RESERVED_PREFIX,
    SCENARIOS,
    IdentityGenerator,
    tc_checksum_ok,
)

DAY = dt.date(2031, 3, 4)


def _checksum_holds(tc: str) -> bool:
    """The published rule, written out here so the generator is not checked against itself."""
    d = [int(ch) for ch in tc]
    tenth = (7 * (d[0] + d[2] + d[4] + d[6] + d[8]) - (d[1] + d[3] + d[5] + d[7])) % 10
    eleventh = sum(d[:10]) % 10
    return d[9] == tenth and d[10] == eleventh


def _age_on(day: dt.date, birth: dt.date) -> int:
    return day.year - birth.year - ((day.month, day.day) < (birth.month, birth.day))


def test_tc_numbers_are_eleven_digits_with_a_valid_checksum_and_the_reserved_prefix() -> None:
    gen = IdentityGenerator(seed=7)
    numbers = [gen.tc() for _ in range(200)]
    assert len(set(numbers)) == 200
    for tc in numbers:
        assert len(tc) == 11 and tc.isdigit()
        assert tc.startswith(RESERVED_PREFIX)
        assert tc_checksum_ok(tc)


@pytest.mark.parametrize("seed", range(40))
def test_generated_numbers_satisfy_the_rule_written_out_independently(seed: int) -> None:
    gen = IdentityGenerator(seed=seed)
    for _ in range(50):
        tc = gen.tc()
        assert len(tc) == 11 and tc.isdigit() and tc[0] != "0"
        assert _checksum_holds(tc)
        assert tc_checksum_ok(tc)


def test_checker_agrees_with_the_independent_rule_on_arbitrary_digit_strings() -> None:
    rng = random.Random(99)  # noqa: S311 - test data
    accepted = 0
    for _ in range(20000):
        candidate = str(rng.randrange(1, 10)) + "".join(str(rng.randrange(10)) for _ in range(10))
        assert tc_checksum_ok(candidate) == _checksum_holds(candidate)
        accepted += tc_checksum_ok(candidate)
    assert accepted > 0


@pytest.mark.parametrize(
    "day",
    [DAY, dt.date(2032, 2, 29), dt.date(2031, 1, 1), dt.date(2031, 12, 31), dt.date(2033, 3, 1)],
)
def test_age_agrees_with_the_birth_date_on_the_reference_day(day: dt.date) -> None:
    ages = set()
    for seed in range(60):
        for case in IdentityGenerator(seed=seed).cases(len(SCENARIOS) * 2, on=day):
            person = case.person
            assert person.birth_date <= day
            assert _age_on(day, person.birth_date) == person.age_years
            ages.add(person.age_years)
    assert min(ages) == 0 and max(ages) == 95


def test_birthdays_fall_on_both_sides_of_the_reference_day() -> None:
    people = [IdentityGenerator(seed=s).person(on=DAY) for s in range(200)]
    passed = sum((p.birth_date.month, p.birth_date.day) <= (DAY.month, DAY.day) for p in people)
    assert 0 < passed < len(people)


def test_same_seed_gives_the_same_numbers_and_another_seed_does_not() -> None:
    first = [IdentityGenerator(seed=11).tc() for _ in range(1)]
    a, b, c = IdentityGenerator(seed=11), IdentityGenerator(seed=11), IdentityGenerator(seed=12)
    run_a, run_b, run_c = ([g.tc() for _ in range(20)] for g in (a, b, c))
    assert run_a == run_b
    assert run_a[0] == first[0]
    assert run_a != run_c


def test_checksum_rejects_a_changed_digit_and_bad_shapes() -> None:
    tc = IdentityGenerator(seed=1).tc()
    last = "0" if tc[-1] != "0" else "1"
    assert not tc_checksum_ok(tc[:-1] + last)
    assert not tc_checksum_ok(tc[:-1])
    assert not tc_checksum_ok("0" + tc[1:])
    assert not tc_checksum_ok("abcdefghijk")


def test_names_are_role_words_never_person_names() -> None:
    gen = IdentityGenerator(seed=3)
    for case in gen.cases(12, on=DAY):
        assert case.person.first_name == "Deneme"
        assert case.person.last_name.startswith("Hasta-")
        assert case.person.sex in ("F", "M")
        assert 0 <= case.person.age_years <= 95
        for appt in case.appointments:
            assert appt.doctor_name.startswith("Hekim ")


@pytest.mark.parametrize("scenario", SCENARIOS)
def test_every_scenario_builds(scenario: str) -> None:
    case = IdentityGenerator(seed=5).case(scenario, on=DAY)
    assert case.scenario == scenario
    counts = {"none": 0, "multiple": 3}
    assert len(case.appointments) == counts.get(scenario, 1)
    for appt in case.appointments:
        assert appt.appointment_id
        assert appt.department_name and appt.department_code
        if scenario == "no_time":
            assert appt.starts_at is None
        else:
            assert appt.starts_at is not None and appt.starts_at.date() == DAY
        if scenario == "with_context":
            assert isinstance(appt.previous_context, dict) and appt.previous_context
        elif scenario == "with_context_text":
            assert isinstance(appt.previous_context, str) and appt.previous_context
        else:
            assert appt.previous_context is None
        if scenario == "bare":
            assert appt.identifiers == {} and appt.doctor_id is None
        else:
            assert appt.identifiers


def test_several_appointments_have_different_doctors_and_ids() -> None:
    case = IdentityGenerator(seed=9).case("multiple", on=DAY)
    assert len({a.appointment_id for a in case.appointments}) == 3
    assert len({a.doctor_name for a in case.appointments}) == 3


def test_cases_cycle_through_the_scenarios_and_are_repeatable() -> None:
    one = IdentityGenerator(seed=21).cases(len(SCENARIOS) * 2, on=DAY)
    two = IdentityGenerator(seed=21).cases(len(SCENARIOS) * 2, on=DAY)
    assert one == two
    assert [c.scenario for c in one] == list(SCENARIOS) * 2
    assert len({c.person.tc for c in one}) == len(one)


def test_unknown_scenario_is_refused() -> None:
    with pytest.raises(ValueError, match="scenario"):
        IdentityGenerator(seed=1).case("emergency", on=DAY)
