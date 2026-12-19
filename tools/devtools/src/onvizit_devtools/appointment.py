"""Stand-in for the hospital appointment service (``POST /v1/appointments/lookup``).

Body: ``{"tc": "<11 digits>", "date"?: "YYYY-MM-DD"}``. The TC travels in the body only; the route
answers 405 to a GET. Answer for a known person: name, sex, age, birth date, patient id and the list of
appointments (all of them, or those on ``date``); an unknown TC is ``404 {"error": {"code":
"no_match"}}``. The answer never repeats the TC.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import Iterable, Sequence
from typing import Any

from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import BaseRoute, Route

from onvizit_devtools.identities import IdentityGenerator, SyntheticAppointment, SyntheticCase
from onvizit_devtools.server import DEFAULT_CEILING, StubApp, error_body, read_json_object

LOOKUP_PATH = "/v1/appointments/lookup"


def appointment_json(appt: SyntheticAppointment) -> dict[str, Any]:
    return {
        "appointment_id": appt.appointment_id,
        "starts_at": appt.starts_at.isoformat() if appt.starts_at else None,
        "department_code": appt.department_code,
        "department_name": appt.department_name,
        "doctor_name": appt.doctor_name,
        "doctor_id": appt.doctor_id,
        "identifiers": dict(appt.identifiers),
        "previous_context": appt.previous_context,
    }


class AppointmentStub(StubApp):
    kind = "appointment"

    def __init__(self, *, cases: Iterable[SyntheticCase] = (), ceiling: int = DEFAULT_CEILING) -> None:
        self._cases: dict[str, SyntheticCase] = {}
        self._lookups: dict[str, int] = {}
        self.urls: list[str] = []
        super().__init__(ceiling=ceiling)
        for case in cases:
            self.register(case)

    @classmethod
    def seeded(cls, *, seed: int, count: int, on: dt.date | None = None) -> AppointmentStub:
        """A stand-in holding ``count`` generated cases that cycle through every scenario."""
        return cls(cases=IdentityGenerator(seed=seed).cases(count, on=on))

    @property
    def cases(self) -> list[SyntheticCase]:
        return list(self._cases.values())

    def register(self, case: SyntheticCase) -> None:
        if case.person.tc in self._cases:
            raise ValueError("a case for this identity number is already registered")
        self._cases[case.person.tc] = case

    def lookups_for(self, tc: str) -> int:
        return self._lookups.get(tc, 0)

    def routes(self) -> Sequence[BaseRoute]:
        return [
            Route(LOOKUP_PATH, self.guarded(self._lookup), methods=["POST"]),
            Route("/_stub/cases", self._list_cases, methods=["GET"]),
        ]

    def clear(self) -> None:
        self._lookups.clear()
        self.urls.clear()

    async def _list_cases(self, request: Request) -> Response:
        return JSONResponse(
            {"cases": [{"scenario": c.scenario, "tc": c.person.tc} for c in self._cases.values()]}
        )

    async def _lookup(self, request: Request, behaviour: str) -> Response:
        query = f"?{request.url.query}" if request.url.query else ""
        self.urls.append(request.url.path + query)
        body = await read_json_object(request)
        tc = body.get("tc") if body else None
        if not isinstance(tc, str) or len(tc) != 11 or not tc.isdigit():
            return JSONResponse(error_body("invalid_request"), status_code=400)
        day: dt.date | None = None
        if body and body.get("date") is not None:
            try:
                day = dt.date.fromisoformat(str(body["date"]))
            except ValueError:
                return JSONResponse(error_body("invalid_request"), status_code=400)

        self._lookups[tc] = self._lookups.get(tc, 0) + 1
        case = self._cases.get(tc)
        if case is None:
            return JSONResponse(error_body("no_match"), status_code=404)
        person = case.person
        wanted = [
            a for a in case.appointments if day is None or a.starts_at is None or a.starts_at.date() == day
        ]
        return JSONResponse(
            {
                "first_name": person.first_name,
                "last_name": person.last_name,
                "sex": person.sex,
                "age_years": person.age_years,
                "birth_date": person.birth_date.isoformat(),
                "patient_id": person.patient_id,
                "appointments": [appointment_json(a) for a in wanted],
            }
        )
