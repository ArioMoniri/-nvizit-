"""Clinic-hours schedule, e.g. ``mon-fri 08:00-17:30`` or ``mon,wed,fri 09:00-12:00; sat 09:00-13:00``.

Times are local to the configured zone (Europe/Istanbul by default).
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import datetime, time, timedelta

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_RULE = re.compile(r"^\s*([a-z,\-]+)\s+(\d{2}):(\d{2})-(\d{2}):(\d{2})\s*$")


class ScheduleError(ValueError):
    """The clinic schedule string cannot be parsed."""


@dataclass(frozen=True)
class Window:
    days: frozenset[int]
    start: time
    end: time


def _parse_days(spec: str) -> frozenset[int]:
    out: set[int] = set()
    for part in spec.split(","):
        if "-" in part:
            a, b = part.split("-", 1)
            if a not in DAYS or b not in DAYS:
                raise ScheduleError(f"unknown day range: {part}")
            i, j = DAYS.index(a), DAYS.index(b)
            if j < i:
                raise ScheduleError(f"day range goes backwards: {part}")
            out.update(range(i, j + 1))
        else:
            if part not in DAYS:
                raise ScheduleError(f"unknown day: {part}")
            out.add(DAYS.index(part))
    return frozenset(out)


def parse_schedule(spec: str) -> tuple[Window, ...]:
    windows: list[Window] = []
    for rule in filter(None, (r.strip().lower() for r in spec.split(";"))):
        m = _RULE.match(rule)
        if not m:
            raise ScheduleError(f"bad schedule rule: {rule!r}")
        days, h1, m1, h2, m2 = m.groups()
        start, end = time(int(h1), int(m1)), time(int(h2), int(m2))
        if end <= start:
            raise ScheduleError(f"window must end after it starts: {rule!r}")
        windows.append(Window(_parse_days(days), start, end))
    return tuple(windows)


def in_window(windows: tuple[Window, ...], local: datetime, lead: timedelta = timedelta(0)) -> bool:
    """True when ``local`` (or ``local + lead``) falls in a window on the same day."""
    for w in windows:
        if local.weekday() not in w.days:
            continue
        start = datetime.combine(local.date(), w.start, local.tzinfo) - lead
        end = datetime.combine(local.date(), w.end, local.tzinfo)
        if start <= local < end:
            return True
    return False
