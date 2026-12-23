"""Research reading data (migration 0033): how a research participant listened to and read each spoken line.

The booth keeps a small record of every line it read aloud with the read-along (the text's id and hash,
the timing source, when playback started and ended, pauses, replays, "read again from here" taps, whether
the patient scrolled ahead of the voice) in the page's memory only. It is sent here once the patient has
joined the research, with the withdrawal code just shown (``POST /sessions/{id}/research/readalong``), and
dropped unsent when they decline.

Gate: the ``research`` consent scope (``consent.RESEARCH``), granted on the research screen with the hash of
its signed text (``research.details``: "Görüşmenizin kimliği gizlenmiş bir kopyası araştırma için
saklanır", a de-identified copy of the interview is kept for research). The reading data is part of that
interview record; no other consent lets it be stored, and without an active ``research`` consent nothing is
written. The consent's terms version and text hash are kept on each row.

PHI: no free text is accepted (the body is a closed schema), the patient's own read-back and story carry no
text hash (only counts), and rows are keyed by the research id alone, never the session. They are deleted
with their record: withdrawal and ``research.retention_days``.
"""

from __future__ import annotations

import csv
import io
import json
import re
import uuid
from collections.abc import Iterable, Sequence
from typing import Any, Literal

from onvizit_obs import SafeError
from pydantic import Field, field_validator
from sqlalchemy import Float, Integer, case, cast, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api import consent, research
from onvizit_api.canonical import utcnow
from onvizit_api.codehash import CodeHasher
from onvizit_api.models import ReadalongEvent
from onvizit_api.schemas import Strict

SCREENS = ("question", "readback", "story", "consent", "research", "passage", "intro", "summary", "other")
#: The patient's own words: the text is theirs, so only its counts are kept, never its hash.
OWN_WORDS = frozenset({"readback", "story"})
SOURCES = ("provider", "forced", "estimated", "none")
EVENT_KINDS = ("play", "pause", "resume", "replay", "from_here", "scroll_ahead", "end")
MAX_READINGS = 200  # one request
MAX_PER_RECORD = 2000  # one research record
MAX_EVENTS = 200

Screen = Literal[
    "question", "readback", "story", "consent", "research", "passage", "intro", "summary", "other"
]
EventKind = Literal["play", "pause", "resume", "replay", "from_here", "scroll_ahead", "end"]


#: A line's id names its wording, never the patient: a closed set of kinds, lower-case ids, no long numbers.
WORDING_ID = (
    r"^(item|phrase|consent|research|passage|intro|summary|readback|story|red|line)(:[a-z0-9_.-]{1,56})?$"
)
_LONG_NUMBER = re.compile(r"\d{6,}")


class ReadingIn(Strict):
    """One reading of one line (see the module docstring); every field is a count, an id or a hash."""

    screen: Screen
    #: ``<kind>[:<id>]``: a pack item, a booth phrase, a consent or passage text by its id (lower case).
    wording_id: str | None = Field(default=None, pattern=WORDING_ID)
    text_sha256: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    alignment_source: Literal["provider", "forced", "estimated", "none"]
    text_chars: int = Field(ge=0, le=20_000)
    sentences: int = Field(ge=0, le=500)
    duration_ms: int | None = Field(default=None, ge=0, le=600_000)
    started_ms: int = Field(ge=0, le=86_400_000)
    ended_ms: int = Field(ge=0, le=86_400_000)
    played_ms: int = Field(ge=0, le=3_600_000)
    completed: bool
    pauses: int = Field(default=0, ge=0, le=1000)
    pause_ms: int = Field(default=0, ge=0, le=3_600_000)
    replays: int = Field(default=0, ge=0, le=1000)
    from_here: list[int] = Field(default_factory=list, max_length=100)
    scrolled_ahead: bool = False
    rate: float | None = Field(default=None, ge=0.25, le=4)
    #: ``[kind, t_ms, sentence]`` (sentence or null), at most 200.
    events: list[tuple[EventKind, int, int | None]] = Field(default_factory=list, max_length=MAX_EVENTS)

    @field_validator("wording_id")
    @classmethod
    def _no_numbers(cls, v: str | None) -> str | None:
        # a TC or protocol number is never part of a wording id
        if v is not None and _LONG_NUMBER.search(v):
            raise ValueError("wording_id must not carry a long number")
        return v


class ReadalongBody(Strict):
    withdrawal_code: str = Field(min_length=4, max_length=32)
    readings: list[ReadingIn] = Field(min_length=1, max_length=MAX_READINGS)


def _required() -> SafeError:
    return SafeError("research_consent_required", "Araştırma onayı yok.", status_code=403)


async def store(
    db: AsyncSession, session_id: uuid.UUID, code: str, readings: Sequence[ReadingIn], hasher: CodeHasher
) -> int:
    """Writes the readings under the research record behind ``code``; how many were kept.

    Refused (403 ``research_consent_required``) unless this visit's ``research`` consent is active and the
    code is this visit's own. A record holds at most ``MAX_PER_RECORD`` readings; more are dropped."""
    if consent.RESEARCH not in await consent.current_scopes(db, session_id):
        raise _required()
    if await consent.session_for_withdrawal_code(db, code, hasher) != session_id:
        raise _required()
    row = await research.find_record(db, hasher, code, for_update=True)
    if row is None:
        raise _required()
    granted = await consent.latest(db, session_id, consent.RESEARCH)
    have = (
        await db.execute(select(func.count()).where(ReadalongEvent.research_id == row.research_id))
    ).scalar_one()
    room = max(0, MAX_PER_RECORD - int(have))
    today = utcnow().date()
    kept = 0
    for r in readings[:room]:
        own = r.screen in OWN_WORDS
        db.add(
            ReadalongEvent(
                research_id=row.research_id,
                recorded_on=today,
                language=row.language,
                consent_terms_version=granted.terms_version if granted else None,
                consent_text_sha256=granted.text_sha256 if granted else None,
                screen=r.screen,
                wording_id=r.wording_id,
                text_sha256=None if own else r.text_sha256,
                alignment_source=r.alignment_source,
                text_chars=r.text_chars,
                sentences=r.sentences,
                duration_ms=r.duration_ms,
                started_ms=r.started_ms,
                ended_ms=max(r.started_ms, r.ended_ms),
                played_ms=r.played_ms,
                completed=r.completed,
                pauses=r.pauses,
                pause_ms=r.pause_ms,
                replays=r.replays,
                from_here=[i for i in r.from_here if 0 <= i <= 500],
                scrolled_ahead=r.scrolled_ahead,
                rate=r.rate,
                events=[[k, max(0, t), s] for k, t, s in r.events],
            )
        )
        kept += 1
    return kept


# ---- the admin panel's Araştırma page -------------------------------------------------------------------


async def summary(db: AsyncSession) -> dict[str, Any]:
    """Per line (screen, wording id, text hash): readings, participants, the average time a full reading
    took, replays and "from here" taps per reading, the share that stopped before the end (drop-off), the
    share that scrolled ahead, and the timing sources. Plus the totals."""
    e = ReadalongEvent
    done = case((e.completed, e.ended_ms - e.started_ms), else_=None)
    rows = (
        await db.execute(
            select(
                e.screen,
                e.wording_id,
                e.text_sha256,
                func.count().label("readings"),
                func.count(func.distinct(e.research_id)).label("participants"),
                func.avg(done).label("avg_read_ms"),
                func.avg(e.played_ms).label("avg_played_ms"),
                func.avg(e.replays).label("replays_per_reading"),
                func.avg(func.jsonb_array_length(e.from_here)).label("from_here_per_reading"),
                func.avg(cast(~e.completed, Integer)).label("drop_off"),
                func.avg(cast(e.scrolled_ahead, Integer)).label("scrolled_ahead"),
                func.avg(cast(e.pauses, Float)).label("pauses_per_reading"),
                func.sum(cast(e.alignment_source == "provider", Integer)).label("provider"),
                func.sum(cast(e.alignment_source == "forced", Integer)).label("forced"),
                func.sum(cast(e.alignment_source == "estimated", Integer)).label("estimated"),
                func.sum(cast(e.alignment_source == "none", Integer)).label("no_timing"),
            )
            .group_by(e.screen, e.wording_id, e.text_sha256)
            .order_by(func.count().desc(), e.screen, e.wording_id)
            .limit(500)
        )
    ).all()

    def num(v: Any, digits: int = 2) -> float | None:
        return None if v is None else round(float(v), digits)

    lines = [
        {
            "screen": r.screen,
            "wording_id": r.wording_id,
            "text_sha256": r.text_sha256,
            "readings": int(r.readings),
            "participants": int(r.participants),
            "avg_read_ms": None if r.avg_read_ms is None else round(float(r.avg_read_ms)),
            "avg_played_ms": None if r.avg_played_ms is None else round(float(r.avg_played_ms)),
            "replays_per_reading": num(r.replays_per_reading),
            "from_here_per_reading": num(r.from_here_per_reading),
            "pauses_per_reading": num(r.pauses_per_reading),
            "drop_off": num(r.drop_off, 3),
            "scrolled_ahead": num(r.scrolled_ahead, 3),
            "sources": {
                "provider": int(r.provider or 0),
                "forced": int(r.forced or 0),
                "estimated": int(r.estimated or 0),
                "none": int(r.no_timing or 0),
            },
        }
        for r in rows
    ]
    totals = (
        await db.execute(
            select(
                func.count(), func.count(func.distinct(e.research_id)), func.avg(cast(~e.completed, Integer))
            )
        )
    ).one()
    return {
        "readings": int(totals[0]),
        "participants": int(totals[1]),
        "drop_off": num(totals[2], 3),
        "lines": lines,
    }


CSV_COLUMNS = (
    "research_id",
    "recorded_on",
    "language",
    "consent_terms_version",
    "consent_text_sha256",
    "screen",
    "wording_id",
    "text_sha256",
    "alignment_source",
    "text_chars",
    "sentences",
    "duration_ms",
    "started_ms",
    "ended_ms",
    "played_ms",
    "completed",
    "pauses",
    "pause_ms",
    "replays",
    "from_here",
    "scrolled_ahead",
    "rate",
    "events",
)


async def rows(db: AsyncSession) -> list[ReadalongEvent]:
    e = ReadalongEvent
    query = select(e).order_by(e.recorded_on, e.research_id, e.started_ms, e.seq)
    return list((await db.execute(query)).scalars())


def to_csv(found: Iterable[ReadalongEvent]) -> str:
    """Every reading as one CSV row (UTF-8, comma separated); lists as JSON."""
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")
    w.writerow(CSV_COLUMNS)
    for r in found:
        values: list[Any] = []
        for col in CSV_COLUMNS:
            v = getattr(r, col)
            if col in ("from_here", "events"):
                v = json.dumps(v, separators=(",", ":"))
            elif isinstance(v, bool):
                v = "true" if v else "false"
            elif v is None:
                v = ""
            values.append(v)
        w.writerow(values)
    return out.getvalue()


def research_ids(found: Iterable[ReadalongEvent]) -> list[str]:
    return sorted({str(r.research_id) for r in found})
