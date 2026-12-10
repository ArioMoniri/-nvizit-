"""Range handling: day, week, month, 6m, aligned to the query step."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from zoneinfo import ZoneInfo

RANGES = ("day", "week", "month", "6m")
_STEP = {"day": 3600, "week": 3600, "month": 6 * 3600, "6m": 86400}
_SPAN_DAYS = {"week": 7, "month": 30, "6m": 182}


@dataclass(frozen=True)
class Window:
    name: str
    start: datetime
    end: datetime
    step_s: int

    @property
    def range_s(self) -> int:
        return max(self.step_s, int((self.end - self.start).total_seconds()))

    @property
    def range_expr(self) -> str:
        return f"{self.range_s}s"

    @property
    def step_expr(self) -> str:
        return f"{self.step_s}s"

    def timestamps(self) -> list[int]:
        s, e = int(self.start.timestamp()), int(self.end.timestamp())
        return list(range(s, e + 1, self.step_s))


def _floor(ts: datetime, step: int) -> datetime:
    epoch = int(ts.timestamp())
    return datetime.fromtimestamp(epoch - epoch % step, tz=UTC)


def window(name: str, now: datetime, tz: ZoneInfo) -> Window:
    if name not in RANGES:
        raise ValueError(name)
    step = _STEP[name]
    end = _floor(now, step)
    if name == "day":
        local_midnight = now.astimezone(tz).replace(hour=0, minute=0, second=0, microsecond=0)
        start = _floor(local_midnight.astimezone(UTC), step) + timedelta(seconds=step)
        start = min(start, end)
    else:
        start = _floor(end - timedelta(days=_SPAN_DAYS[name]), step)
    return Window(name, start, end, step)


def today_window(now: datetime, tz: ZoneInfo) -> Window:
    return window("day", now, tz)


def iso(ts: int | float | datetime) -> str:
    if isinstance(ts, datetime):
        dt = ts.astimezone(UTC)
    else:
        dt = datetime.fromtimestamp(ts, tz=UTC)
    return dt.isoformat().replace("+00:00", "Z")
