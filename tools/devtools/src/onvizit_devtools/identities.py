"""Synthetic identities for tests and the simulator.

TC numbers are generated at run time from a seed; none is written in the repository. Each has the
valid check digits and starts with :data:`RESERVED_PREFIX`. That prefix is a project convention, not
an official reserved range, so a generated number may equal one that was really issued. For that
reason a number is only ever paired with role words ("Deneme Hasta-001", "Hekim A"), never with
anything that reads as a person's name.
"""

from __future__ import annotations

import datetime as dt
import random
from dataclasses import dataclass, field
from typing import Any

RESERVED_PREFIX = "990"
SCENARIOS = ("single", "multiple", "none", "with_context", "with_context_text", "no_time", "bare")

# (pack id, display name) pairs; the ids match file names under content/packs.
DEPARTMENTS = (
    ("dahiliye", "Dahiliye"),
    ("kardiyoloji", "Kardiyoloji"),
    ("noroloji", "Nöroloji"),
    ("ortopedi", "Ortopedi"),
    ("dermatoloji", "Dermatoloji"),
    ("gogus_hastaliklari", "Göğüs Hastalıkları"),
)
_DOCTOR_LETTERS = "ABCDEFGH"
_TZ = dt.timezone(dt.timedelta(hours=3))  # Türkiye, no daylight saving


def _check_digits(first_nine: list[int]) -> tuple[int, int]:
    odd = sum(first_nine[0::2])
    even = sum(first_nine[1::2])
    tenth = (odd * 7 - even) % 10
    return tenth, (sum(first_nine) + tenth) % 10


def tc_checksum_ok(tc: str) -> bool:
    """True when ``tc`` has the shape and check digits of a TC identity number."""
    if len(tc) != 11 or not tc.isascii() or not tc.isdigit() or tc[0] == "0":
        return False
    digits = [int(ch) for ch in tc]
    return _check_digits(digits[:9]) == (digits[9], digits[10])


@dataclass(frozen=True)
class SyntheticPerson:
    tc: str
    first_name: str
    last_name: str
    sex: str
    age_years: int
    birth_date: dt.date
    patient_id: str


@dataclass(frozen=True)
class SyntheticAppointment:
    appointment_id: str
    starts_at: dt.datetime | None
    department_code: str
    department_name: str
    doctor_name: str
    doctor_id: str | None
    identifiers: dict[str, str] = field(default_factory=dict)
    previous_context: dict[str, Any] | str | None = None


@dataclass(frozen=True)
class SyntheticCase:
    scenario: str
    person: SyntheticPerson
    appointments: tuple[SyntheticAppointment, ...]


class IdentityGenerator:
    """Seeded source of synthetic people and appointments; the same seed gives the same output."""

    def __init__(self, seed: int) -> None:
        self._rng = random.Random(seed)  # noqa: S311 - test data, not a secret
        self._issued: set[str] = set()
        self._people = 0
        self._appointments = 0

    def tc(self) -> str:
        while True:
            body = [int(ch) for ch in RESERVED_PREFIX] + [self._rng.randrange(10) for _ in range(6)]
            tenth, eleventh = _check_digits(body)
            number = "".join(map(str, body)) + f"{tenth}{eleventh}"
            if number not in self._issued:
                self._issued.add(number)
                return number

    def person(self, *, on: dt.date | None = None) -> SyntheticPerson:
        day = on or dt.date.today()
        self._people += 1
        age = self._rng.randint(0, 95)
        # The latest birth date that still gives ``age`` on ``day`` is the birthday falling on
        # ``day``; up to 364 days earlier the age is the same, so the two fields always agree.
        try:
            latest = day.replace(year=day.year - age)
        except ValueError:  # 29 February in a year that has none
            latest = dt.date(day.year - age, 2, 28)
        birth = latest - dt.timedelta(days=self._rng.randint(0, 364))
        return SyntheticPerson(
            tc=self.tc(),
            first_name="Deneme",
            last_name=f"Hasta-{self._people:03d}",
            sex=self._rng.choice(("F", "M")),
            age_years=age,
            birth_date=birth,
            patient_id=f"P{self._rng.randrange(10**8):08d}",
        )

    def appointment(
        self,
        *,
        on: dt.date | None = None,
        doctor: int = 0,
        with_time: bool = True,
        with_identifiers: bool = True,
        context: dict[str, Any] | str | None = None,
    ) -> SyntheticAppointment:
        day = on or dt.date.today()
        self._appointments += 1
        code, name = DEPARTMENTS[self._rng.randrange(len(DEPARTMENTS))]
        letter = _DOCTOR_LETTERS[doctor % len(_DOCTOR_LETTERS)]
        minutes = 8 * 60 + 15 * self._rng.randrange(36)
        starts = dt.datetime.combine(day, dt.time(minutes // 60, minutes % 60), tzinfo=_TZ)
        number = f"R{self._rng.randrange(10**9):09d}"
        identifiers = {
            "protocol_no": f"PR{self._rng.randrange(10**7):07d}",
            "clinic_room": f"{self._rng.randint(1, 4)}-{self._rng.randint(1, 40):02d}",
            "queue_no": str(self._appointments),
        }
        return SyntheticAppointment(
            appointment_id=number,
            starts_at=starts if with_time else None,
            department_code=code,
            department_name=name,
            doctor_name=f"Hekim {letter}",
            doctor_id=f"D{letter}{self._rng.randrange(10**4):04d}" if with_identifiers else None,
            identifiers=identifiers if with_identifiers else {},
            previous_context=context,
        )

    def _context(self, day: dt.date) -> dict[str, Any]:
        earlier = day - dt.timedelta(days=self._rng.randint(30, 400))
        return {
            "visits": [
                {
                    "date": earlier.isoformat(),
                    "department_code": "dahiliye",
                    "note": "sentetik kayıt: tansiyon yüksekliği, ilaç alerjisi bildirildi",
                }
            ]
        }

    def case(self, scenario: str, *, on: dt.date | None = None) -> SyntheticCase:
        if scenario not in SCENARIOS:
            raise ValueError(f"unknown scenario {scenario!r}; one of {SCENARIOS}")
        day = on or dt.date.today()
        person = self.person(on=day)
        appointments: tuple[SyntheticAppointment, ...]
        if scenario == "none":
            appointments = ()
        elif scenario == "multiple":
            appointments = tuple(self.appointment(on=day, doctor=n) for n in range(3))
        elif scenario == "with_context":
            appointments = (self.appointment(on=day, context=self._context(day)),)
        elif scenario == "with_context_text":
            text = "sentetik kayıt: geçen yıl aynı bölümde görüldü, tansiyon yüksekliği not edildi"
            appointments = (self.appointment(on=day, context=text),)
        elif scenario == "no_time":
            appointments = (self.appointment(on=day, with_time=False),)
        elif scenario == "bare":
            appointments = (self.appointment(on=day, with_identifiers=False),)
        else:
            appointments = (self.appointment(on=day),)
        return SyntheticCase(scenario=scenario, person=person, appointments=appointments)

    def cases(self, count: int, *, on: dt.date | None = None) -> list[SyntheticCase]:
        """``count`` cases cycling through :data:`SCENARIOS` in order."""
        return [self.case(SCENARIOS[n % len(SCENARIOS)], on=on) for n in range(count)]
