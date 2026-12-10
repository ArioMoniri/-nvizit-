"""Test helper that builds API-shaped event dicts with monotone seq and `at` values."""

from __future__ import annotations

import datetime as dt
from typing import Any

T0 = dt.datetime(2026, 12, 10, 9, 0, 0, tzinfo=dt.UTC)


class Log:
    def __init__(self, step_s: float = 5.0) -> None:
        self.events: list[dict[str, Any]] = []
        self.step_s = step_s
        self.clock = T0

    def add(self, type_: str, advance_s: float | None = None, **fields: Any) -> Log:
        self.clock += dt.timedelta(seconds=self.step_s if advance_s is None else advance_s)
        self.events.append(
            {
                "type": type_,
                "seq": len(self.events) + 1,
                "at": self.clock.isoformat().replace("+00:00", "Z"),
                **fields,
            }
        )
        return self

    def start(self, department: str = "test_kardiyo") -> Log:
        self.add("session_started", department_booked=department, language="tr")
        self.add("consent_given", scopes=["care"], terms_version="v1")
        self.add("department_set", code=department)
        self.add("narrative_submitted", text_ref="narr-1", source="typed")
        self.add("facts_extracted", facts=[], yellow_review=[])
        return self

    def answer(self, item_id: str, value: Any, skipped: bool = False, chosen_by: str = "static") -> Log:
        self.add("question_presented", item_id=item_id, chosen_by=chosen_by)
        self.add("answer_recorded", item_id=item_id, value=value, skipped=skipped)
        return self
