"""The in-process appointment lookup double of docs/contracts/onprem-v1.md section 5.2. Tests only: it
is put in place of ``services.lookup.adapter``; no setting can select it in a running service."""

from __future__ import annotations

import datetime as dt
from collections.abc import Mapping
from typing import Any

from onvizit_api.appointments import LookupNoMatch, LookupResult, map_response


class FakeAppointmentLookup:
    """Canonical answers (section 5.1) or an error per identity number. Each answer goes through the
    same mapping as a real one."""

    name = "fake"

    def __init__(self, cases: Mapping[str, Mapping[str, Any] | Exception] | None = None) -> None:
        self.cases: dict[str, Mapping[str, Any] | Exception] = dict(cases or {})
        self.calls = 0

    async def find(self, tc: str, on: dt.date) -> LookupResult:
        self.calls += 1
        case = self.cases.get(tc)
        if case is None:
            raise LookupNoMatch
        if isinstance(case, Exception):
            raise case
        return map_response(case, on, {})
