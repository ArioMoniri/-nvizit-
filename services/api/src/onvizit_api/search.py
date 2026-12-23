"""The admin panel's global search (owner request 13): one query over the sources of
:mod:`onvizit_api.search_sources`, grouped, counted, limited to what the caller's roles may open.

- Text is matched folded (``onvizit_fold``: ``gogus`` finds ``Göğüs``, ``sigara`` finds ``Sigara``), by word
  prefix on the full-text indexes and, where ``pg_trgm`` is installed, by infix on the trigram indexes.
- Pre-visit rows and traces are found only by an id (a UUID or its first characters), an appointment id
  (records), a day, and the filters (department, red or not red, completion). A word never reaches them, so
  a name finds no row; an eleven-digit number is refused outright (it may be a T.C. number) and is not
  searched anywhere, not written to any log and not kept.
- A search that reads patient data (records, traces) is one ``data_access.v1`` audit row: which sources,
  what kind of keys and filters and how many rows were found, never the query text.
- :class:`SearchIndex` keeps ``search_doc`` (questions, ICD codes) in step with the signed packs, the
  approved wording and the active ICD tables, by fingerprint, from a background task.

Everything runs on the pod's own PostgreSQL; no external service is asked.
"""

from __future__ import annotations

import asyncio
import csv
import datetime as dt
import io
import logging
import re
import time
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from onvizit_protocols.overlay import parse_key
from sqlalchemy import (
    ColumnElement,
    DateTime,
    Text,
    and_,
    any_,
    cast,
    column,
    false,
    func,
    literal,
    literal_column,
    not_,
    or_,
    select,
    table,
    text,
    true,
)
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api import audit, icd_admin
from onvizit_api import search_sources as reg
from onvizit_api.auth import Principal
from onvizit_api.canonical import iso, sha256_hex, utcnow

logger = logging.getLogger("onvizit.search")

MAX_QUERY = 200
MAX_WORDS = 8
GROUP_LIMIT, SINGLE_LIMIT, COUNT_CAP = 5, 25, 100
#: Matches a text source ranks before it keeps its first rows (a word found everywhere stays fast).
CANDIDATES = 500
SEVERITIES = ("red", "non_red")
COMPLETIONS = ("complete", "incomplete")
#: The pod's clock zone for day filters on timestamps (Turkey keeps UTC+3 all year).
TZ = dt.timezone(dt.timedelta(hours=3))
REFRESH_INTERVAL_S = 60.0

_UUID_CHARS = re.compile(r"[0-9a-f]{6,32}")
_APPOINTMENT = re.compile(r"[A-Za-z0-9][A-Za-z0-9._/-]{2,63}")
_ISO_DAY = re.compile(r"(\d{4})-(\d{2})-(\d{2})")
_TR_DAY = re.compile(r"(\d{1,2})[./](\d{1,2})[./](\d{4})")
_SPLIT = re.compile(r"[^a-z0-9._]+")
_ELEVEN_DIGITS = re.compile(r"\d{11}")


class BadFilter(ValueError):
    """A filter value the search does not take; ``name`` names the filter, never its value."""

    def __init__(self, name: str) -> None:
        super().__init__(name)
        self.name = name


# --- the query --------------------------------------------------------------------------------------------


@dataclass(frozen=True)
class Query:
    words: tuple[str, ...] = ()
    full: str = ""
    #: (low, high) UUID bounds of each id or id prefix typed.
    ids: tuple[tuple[str, str], ...] = ()
    appointments: tuple[str, ...] = ()
    days: tuple[dt.date, ...] = ()
    #: An eleven-digit number was typed: it may be a T.C. number, so it was dropped and nothing searched it.
    tc_refused: bool = False

    @property
    def has_keys(self) -> bool:
        return bool(self.ids or self.appointments or self.days)


@dataclass(frozen=True)
class Filters:
    types: tuple[str, ...] = ()
    department: str | None = None
    date_from: dt.date | None = None
    date_to: dt.date | None = None
    severity: str | None = None
    completion: str | None = None

    def public(self) -> dict[str, Any]:
        return {
            "types": list(self.types),
            "department": self.department,
            "from": self.date_from.isoformat() if self.date_from else None,
            "to": self.date_to.isoformat() if self.date_to else None,
            "severity": self.severity,
            "completion": self.completion,
        }


def _uuid_bounds(token: str) -> tuple[str, str] | None:
    raw = token.lower().replace("-", "")
    if not _UUID_CHARS.fullmatch(raw):
        return None
    # A plain word of hex letters ("facade") is a word, not an id: an id prefix has a digit or a dash.
    if len(raw) < 32 and "-" not in token and not any(ch.isdigit() for ch in raw):
        return None

    def as_uuid(hex32: str) -> str:
        return f"{hex32[:8]}-{hex32[8:12]}-{hex32[12:16]}-{hex32[16:20]}-{hex32[20:]}"

    return as_uuid(raw.ljust(32, "0")), as_uuid(raw.ljust(32, "f"))


def _day(token: str) -> dt.date | None:
    try:
        if m := _ISO_DAY.fullmatch(token):
            return dt.date(int(m[1]), int(m[2]), int(m[3]))
        if m := _TR_DAY.fullmatch(token):
            return dt.date(int(m[3]), int(m[2]), int(m[1]))
    except ValueError:
        return None
    return None


def _numbers_like_a_tc(tokens: list[str]) -> set[int]:
    """Positions of the tokens that may spell a T.C. number: eleven digits in one token (with or without
    separators), or in a run of number-only tokens typed apart ("100 000 001 46")."""
    out: set[int] = set()
    run: list[int] = []

    def close() -> None:
        if sum(len(re.sub(r"\D", "", tokens[i])) for i in run) >= len("12345678901"):
            out.update(run)
        run.clear()

    for n, token in enumerate(tokens):
        digits = re.sub(r"[.\-/]", "", token)
        if _ELEVEN_DIGITS.search(digits):
            out.add(n)
        if digits.isdigit() and _day(token) is None:
            run.append(n)
        else:
            close()
    close()
    return out


def parse(raw: str) -> Query:
    """Split what was typed into folded words and the keys pre-visit rows and traces may be found by."""
    words: list[str] = []
    ids: list[tuple[str, str]] = []
    appointments: list[str] = []
    days: list[dt.date] = []
    tokens = raw[:MAX_QUERY].split()
    dropped = _numbers_like_a_tc(tokens)
    refused = bool(dropped)
    for n, token in enumerate(tokens):
        if n in dropped:
            continue
        if (day := _day(token)) is not None:
            days.append(day)
            continue
        if (bounds := _uuid_bounds(token)) is not None:
            ids.append(bounds)
        if _APPOINTMENT.fullmatch(token) and any(ch.isdigit() for ch in token):
            appointments.append(token)
        for part in _SPLIT.split(reg.fold(token)):
            part = part.strip(".")
            if part and re.search(r"[a-z0-9]", part) and part not in words:
                words.append(part)
    words = words[:MAX_WORDS]
    return Query(
        words=tuple(words),
        full=" ".join(words),
        ids=tuple(ids[:MAX_WORDS]),
        appointments=tuple(appointments[:MAX_WORDS]),
        days=tuple(days[:4]),
        tc_refused=refused,
    )


def _date(raw: str | None, name: str) -> dt.date | None:
    if not raw:
        return None
    try:
        return dt.date.fromisoformat(raw)
    except ValueError:
        raise BadFilter(name) from None


def filters(
    *,
    types: str | None = None,
    department: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    severity: str | None = None,
    completion: str | None = None,
) -> Filters:
    chosen = tuple(t for t in (types or "").split(",") if t)
    if any(t not in reg.BY_ID for t in chosen):
        raise BadFilter("type")
    first, last = _date(date_from, "from"), _date(date_to, "to")
    if first and last and first > last:
        raise BadFilter("to")
    if severity not in (None, "", *SEVERITIES):
        raise BadFilter("severity")
    if completion not in (None, "", *COMPLETIONS):
        raise BadFilter("completion")
    dept = (department or "").strip()[:64] or None
    return Filters(chosen, dept, first, last, severity or None, completion or None)


# --- SQL pieces --------------------------------------------------------------------------------------------


def _like(word: str) -> str:
    return "%" + word.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


Cond = ColumnElement[Any]


def _expr(fixed: str) -> Cond:
    """A fixed SQL fragment of this module or the registry (a column, or the folded text an index is built
    on), never a value: values are bound (:meth:`_Sql.bind`)."""
    return literal_column(fixed)


def _cols(names: str) -> list[Cond]:
    return [column(n.strip()) for n in names.split(",")]


def _order(fixed: str) -> list[Cond]:
    """``"visit_date DESC, id"``: the fixed order of a source, as columns."""
    out: list[Cond] = []
    for part in fixed.split(","):
        name, _, way = part.strip().partition(" ")
        out.append(column(name).desc() if way.upper() == "DESC" else column(name))
    return out


def _tsquery(expr: str, value: Cond) -> Cond:
    # The full-text indexes are built on to_tsvector('simple', <expr>): the same configuration, spelled
    # the same way, so the planner can use them.
    simple = literal_column("'simple'")
    return func.to_tsvector(simple, _expr(expr)).op("@@")(func.to_tsquery(simple, value))


class _Sql:
    """Where-conditions (SQLAlchemy expressions) of one source; every value in them is bound."""

    def __init__(self, prefix: str) -> None:
        self.prefix = prefix
        self.where: list[Cond] = []

    @staticmethod
    def bind(value: Any, type_: Any = None) -> Cond:
        if type_ is None and isinstance(value, dt.datetime):
            type_ = DateTime(timezone=True)
        return literal(value, type_)

    @staticmethod
    def texts(values: list[str]) -> Cond:
        return cast(literal(values, ARRAY(Text)), ARRAY(Text))

    def words(
        self,
        expr: str,
        words: Iterable[str],
        trigram: bool,
        extra: Callable[[str], Cond | None] = lambda _: None,
    ) -> Cond:
        """Every word must match: as a word prefix (full-text index) or, with ``pg_trgm``, anywhere."""
        parts = []
        for word in words:
            # With pg_trgm a word of three letters or more is matched anywhere (it covers the prefix too);
            # a shorter word, or any word without pg_trgm, as a word prefix on the full-text index.
            if trigram and len(word) >= 3:
                alts = [_expr(expr).like(self.bind(_like(word)))]
            else:
                alts = [_tsquery(expr, self.bind(word + ":*"))]
            if (more := extra(word)) is not None:
                alts.append(more)
            parts.append(or_(*alts))
        return and_(*parts) if parts else true()

    def ids(self, columns: Iterable[str], bounds: Iterable[tuple[str, str]]) -> Cond | None:
        alts = [
            column(col).between(cast(self.bind(lo), UUID), cast(self.bind(hi), UUID))
            for lo, hi in bounds
            for col in columns
        ]
        return or_(*alts) if alts else None


def _day_range(sql: _Sql, name: str, timestamp: bool, first: dt.date | None, last: dt.date | None) -> None:
    col = column(name)
    if timestamp:
        if first:
            sql.where.append(col >= sql.bind(dt.datetime.combine(first, dt.time(), TZ)))
        if last:
            sql.where.append(col < sql.bind(dt.datetime.combine(last + dt.timedelta(days=1), dt.time(), TZ)))
        return
    if first:
        sql.where.append(col >= sql.bind(first))
    if last:
        sql.where.append(col <= sql.bind(last))


def _days(sql: _Sql, name: str, timestamp: bool, days: tuple[dt.date, ...]) -> None:
    if not days:
        return
    col = column(name)
    if timestamp:
        alts = [
            and_(
                col >= sql.bind(dt.datetime.combine(d, dt.time(), TZ)),
                col < sql.bind(dt.datetime.combine(d + dt.timedelta(days=1), dt.time(), TZ)),
            )
            for d in days
        ]
        sql.where.append(or_(*alts))
    else:
        sql.where.append(or_(*(col == sql.bind(d) for d in days)))


# --- the sources ------------------------------------------------------------------------------------------


@dataclass
class Group:
    source: str
    count: int
    results: list[dict[str, Any]]

    def public(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "count": min(self.count, COUNT_CAP),
            "more": self.count > COUNT_CAP,
            "results": self.results,
        }


@dataclass
class _Ctx:
    db: AsyncSession
    roles: frozenset[str]
    query: Query
    filters: Filters
    trigram: bool
    limit: int
    ran_patient: list[str] = field(default_factory=list)


def _result(source: str, ref: str, title: str, detail: str, href: str | None, **extra: Any) -> dict[str, Any]:
    return {"source": source, "ref": ref, "title": title, "detail": detail, "href": href, **extra}


def _href(page: str, roles: frozenset[str], query: str = "") -> str | None:
    return f"/{page}/{query}" if reg.may_open(page, roles) else None


async def _run(
    ctx: _Ctx,
    source_table: str,
    sql: _Sql,
    columns: list[Cond],
    order: list[Cond],
    exact: Cond | None = None,
    key: str = "",
) -> tuple[int, list[Any]]:
    """The capped count and the first rows. With ``exact`` (a condition: the code is one of the words) the
    rows that meet it come first, and the others are ranked among the first :data:`CANDIDATES` matches
    only, so a word found everywhere stays fast; ``key`` names the column that tells two rows apart."""
    src = table(source_table)
    where = sql.where or [true()]
    hits = select(literal_column("1")).select_from(src).where(*where).limit(COUNT_CAP + 1).subquery("hits")
    count = (await ctx.db.execute(select(func.count()).select_from(hits))).scalar_one()
    if not count:
        return 0, []
    if exact is None:
        page = select(*columns).select_from(src).where(*where).order_by(*order).limit(ctx.limit)
        return int(count), list((await ctx.db.execute(page)).mappings())
    first = select(*columns).select_from(src).where(*where, exact).limit(ctx.limit)
    found = (
        select(literal_column("*")).select_from(src).where(*where).limit(CANDIDATES).cte("hits")
    ).prefix_with("MATERIALIZED")
    ranked = select(*columns).select_from(found).order_by(*order).limit(ctx.limit)
    rows = list((await ctx.db.execute(first)).mappings())
    seen = {r[key] for r in rows}
    rows += [r for r in (await ctx.db.execute(ranked)).mappings() if r[key] not in seen]
    return int(count), rows[: ctx.limit]


def _excluded(src: reg.Source, f: Filters) -> bool:
    """A filter the source has no column for leaves it out (a department filter keeps no ICD code)."""
    if f.department and src.department is None:
        return True
    if (f.date_from or f.date_to) and src.day is None:
        return True
    if f.severity and src.id not in ("record", "trace"):
        return True
    return bool(f.completion and src.id != "record")


def _rank(ctx: _Ctx, sql: _Sql, expr: str, code: str, tail: str) -> tuple[Cond, list[Cond]]:
    """(exact, order): the condition of a code that is one of the words (``I20``), and the order of the
    rest: a code that starts with a word, then the closest text (trigram similarity, else the shortest)."""
    words = list(ctx.query.words)
    exact = _expr(code) == any_(sql.texts(words))
    prefix = _expr(code).like(any_(sql.texts([_like(w)[1:] for w in words]))).desc()
    if ctx.trigram and ctx.query.full:
        closest = func.similarity(_expr(expr), sql.bind(ctx.query.full)).desc()
    else:
        closest = func.length(_expr(expr))
    return exact, [prefix, closest, *_order(tail)]


async def _docs(ctx: _Ctx, src: reg.Source) -> Group | None:
    if not ctx.query.words:
        return None
    sql = _Sql("d")
    sql.where.append(column("source") == sql.bind(src.id))
    sql.where.append(sql.words(reg.DOC_EXPR, ctx.query.words, ctx.trigram))
    if ctx.filters.department:
        sql.where.append(column("department") == sql.bind(ctx.filters.department))
    exact, order = _rank(ctx, sql, reg.DOC_EXPR, "code", "title")
    cols = _cols("ref, code, title, detail, department, href")
    count, rows = await _run(ctx, "search_doc", sql, cols, order, exact, "ref")
    page_ok = reg.may_open(src.page, ctx.roles)
    results = [
        _result(
            src.id,
            r["ref"],
            r["title"],
            r["detail"],
            r["href"] if page_ok else None,
            department=r["department"],
        )
        for r in rows
    ]
    return Group(src.id, count, results)


async def _forms(ctx: _Ctx, src: reg.Source) -> Group | None:
    if not ctx.query.words:
        return None
    sql = _Sql("f")
    sql.where.append(sql.words(reg.FORM_EXPR, ctx.query.words, ctx.trigram))
    if ctx.filters.department:
        sql.where.append(column("department") == sql.bind(ctx.filters.department))
    exact, order = _rank(ctx, sql, reg.FORM_EXPR, "lower(service_code)", "service_code")
    cols = _cols("service_code, service_name, service_id, department, form_code")
    count, rows = await _run(ctx, "department_form_routes", sql, cols, order, exact, "service_code")
    results = []
    for r in rows:
        detail = " · ".join(
            x
            for x in (
                r["service_code"],
                f"medicalServiceId {r['service_id']}" if r["service_id"] else "",
                f"paket {r['department']}",
                f"form {r['form_code']}" if r["form_code"] else "",
            )
            if x
        )
        href = _href("formlar", ctx.roles, f"?hl=form:{r['service_code']}")
        results.append(
            _result(src.id, r["service_code"], r["service_name"], detail, href, department=r["department"])
        )
    return Group(src.id, count, results)


async def _prompts(ctx: _Ctx, src: reg.Source) -> Group | None:
    if not ctx.query.words:
        return None
    sql = _Sql("p")
    sql.where.append(sql.words(reg.PROMPT_EXPR, ctx.query.words, ctx.trigram))
    exact, order = _rank(ctx, sql, reg.PROMPT_EXPR, "lower(prompt_id)", "version DESC")
    cols = _cols("id, prompt_id, version, status, note")
    count, rows = await _run(ctx, "prompt_version", sql, cols, order, exact, "id")
    results = [
        _result(
            src.id,
            str(r["id"]),
            f"{r['prompt_id']} v{r['version']}",
            " · ".join(x for x in (r["status"], r["note"]) if x),
            _href("istemler", ctx.roles, f"?hl=prompt:{r['prompt_id']}"),
        )
        for r in rows
    ]
    return Group(src.id, count, results)


def _severity(sql: _Sql, f: Filters) -> None:
    if f.severity:
        sql.where.append(column("red") if f.severity == "red" else not_(column("red")))


def _patient_gate(ctx: _Ctx, src: reg.Source, keys: bool) -> bool:
    """Patient sources answer to keys (ids, appointment ids, days) or, with nothing typed, to filters the
    caller chose for them. A word alone never reaches them."""
    if keys:
        return True
    if ctx.query.words or ctx.query.tc_refused:
        return False
    f = ctx.filters
    return src.id in f.types or bool(f.severity or (f.completion and src.id == "record"))


async def _records(ctx: _Ctx, src: reg.Source) -> Group | None:
    q, f = ctx.query, ctx.filters
    if not _patient_gate(ctx, src, bool(q.ids or q.appointments or q.days)):
        return None
    if q.words and not (q.ids or q.appointments):
        return None  # words with a day: a word never narrows the rows, so the rows are not searched
    sql = _Sql("r")
    sql.where.append(not_(column("is_test")))  # acceptance test patients are never mixed with real rows
    keys = [k for k in (sql.ids(("id", "session_id"), q.ids),) if k is not None]
    keys += [column("appointment_id") == sql.bind(a) for a in q.appointments]
    if keys:
        sql.where.append(or_(*keys))
    _days(sql, "visit_date", False, q.days)
    _day_range(sql, "visit_date", False, f.date_from, f.date_to)
    if f.department:
        sql.where.append(column("department_code") == sql.bind(f.department))
    _severity(sql, f)
    if f.completion:
        sql.where.append(column("completion") == sql.bind(f.completion))
    ctx.ran_patient.append(src.id)
    cols = _cols("id, visit_date, department, department_code, red, completion, status")
    order = _order("visit_date DESC, updated_at DESC, id")
    count, rows = await _run(ctx, "previsit_record", sql, cols, order)
    results = []
    for r in rows:
        severity = "red" if r["red"] else "non_red"
        detail = " · ".join(
            x for x in (r["visit_date"].isoformat(), r["department"] or r["department_code"] or "") if x
        )
        results.append(
            _result(
                src.id,
                str(r["id"]),
                str(r["id"])[:8],
                detail,
                _href("kayitlar", ctx.roles, f"?id={r['id']}"),
                date=r["visit_date"].isoformat(),
                department=r["department_code"],
                clinical_severity=severity,
                completion=r["completion"],
                status=r["status"],
            )
        )
    return Group(src.id, count, results)


async def _traces(ctx: _Ctx, src: reg.Source) -> Group | None:
    q, f = ctx.query, ctx.filters
    if not _patient_gate(ctx, src, bool(q.ids or q.days)):
        return None
    sql = _Sql("t")
    if q.ids:
        by_id = sql.ids(("id",), q.ids)
        sql.where.append(false() if by_id is None else by_id)
    elif q.words or q.appointments:
        return None  # an appointment id names no trace: a trace has no link to the visit
    _days(sql, "started_on", False, q.days)
    _day_range(sql, "started_on", False, f.date_from, f.date_to)
    if f.department:
        sql.where.append(column("department") == sql.bind(f.department))
    _severity(sql, f)
    ctx.ran_patient.append(src.id)
    cols = _cols("id, started_on, department, red, closed, end_reason")
    count, rows = await _run(ctx, "conversation_trace", sql, cols, _order("started_on DESC, id"))
    results = [
        _result(
            src.id,
            str(r["id"]),
            str(r["id"])[:8],
            " · ".join(
                x for x in (r["started_on"].isoformat(), r["department"] or "", r["end_reason"] or "") if x
            ),
            _href("izler", ctx.roles, f"?id={r['id']}"),
            date=r["started_on"].isoformat(),
            department=r["department"],
            clinical_severity="red" if r["red"] else "non_red",
        )
        for r in rows
    ]
    return Group(src.id, count, results)


def _text_or_id(ctx: _Ctx, sql: _Sql, expr: str, id_columns: tuple[str, ...]) -> bool:
    """Words over the folded text, or one of the typed ids. False when nothing was typed to match."""
    q = ctx.query
    alts: list[Cond] = []
    if q.words:
        alts.append(sql.words(expr, q.words, ctx.trigram))
    if q.ids and (by_id := sql.ids(id_columns, q.ids)) is not None:
        alts.append(by_id)
    if not alts:
        return False
    sql.where.append(or_(*alts))
    return True


async def _line_reports(ctx: _Ctx, src: reg.Source) -> Group | None:
    sql = _Sql("l")
    if not _text_or_id(ctx, sql, reg.LINE_REPORT_EXPR, ("id", "trace_id")):
        return None
    _days(sql, "reported_on", False, ctx.query.days)
    _day_range(sql, "reported_on", False, ctx.filters.date_from, ctx.filters.date_to)
    if ctx.filters.department:
        sql.where.append(column("department") == sql.bind(ctx.filters.department))
    cols = _cols("id, reported_on, category, department, item_id, handled_at")
    count, rows = await _run(ctx, "line_report", sql, cols, _order("reported_on DESC, id"))
    results = [
        _result(
            src.id,
            str(r["id"]),
            f"{r['category']} · {r['item_id'] or '—'}",
            " · ".join(
                x
                for x in (
                    r["reported_on"].isoformat(),
                    r["department"] or "",
                    "işlendi" if r["handled_at"] else "",
                )
                if x
            ),
            _href("bildirimler", ctx.roles, f"?hl=line_report:{r['id']}"),
            date=r["reported_on"].isoformat(),
            department=r["department"],
        )
        for r in rows
    ]
    return Group(src.id, count, results)


async def _media_jobs(ctx: _Ctx, src: reg.Source) -> Group | None:
    sql = _Sql("m")
    if not _text_or_id(ctx, sql, reg.MEDIA_JOB_EXPR, ("id",)):
        return None
    _days(sql, "created_at", True, ctx.query.days)
    _day_range(sql, "created_at", True, ctx.filters.date_from, ctx.filters.date_to)
    cols = _cols("id, kind, provider, status, failure_reason, item_count, done_count, created_at")
    count, rows = await _run(ctx, "media_job", sql, cols, _order("created_at DESC, id"))
    results = [
        _result(
            src.id,
            str(r["id"]),
            f"{r['kind']} · {r['provider']} · {r['status']}",
            " · ".join(
                x
                for x in (
                    iso(r["created_at"]),
                    f"{r['done_count']}/{r['item_count']}",
                    r["failure_reason"] or "",
                )
                if x
            ),
            _href("sorular", ctx.roles, f"?hl=media_job:{r['id']}"),
            date=r["created_at"].astimezone(TZ).date().isoformat(),
        )
        for r in rows
    ]
    return Group(src.id, count, results)


#: Where an audit row's target is shown in the panel.
AUDIT_TARGETS: Mapping[str, tuple[str, str | None]] = {
    "admin_user": ("hesaplar", "account"),
    "runtime_setting": ("ayarlar", "setting"),
    "runtime_secret": ("ayarlar", None),
    "provider_key": ("ayarlar", None),
    "previsit": ("kayitlar", "id"),
    "previsit_record": ("kayitlar", "id"),
    "conversation_trace": ("izler", "id"),
    "line_report": ("bildirimler", "line_report"),
    "prompt": ("istemler", None),
    "media_job": ("sorular", "media_job"),
    "clip_kit": ("soru-yonetimi", None),
    "question_text": ("sorular", None),
    "question_structure": ("soru-yonetimi", None),
    "icd_table_version": ("icd", None),
    "department_route_alias": ("formlar", None),
    "department_service_import": ("formlar", None),
    "acceptance_patient": ("test-hastalari", None),
    "research_record": ("arastirma", None),
}
_UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")


def _audit_href(roles: frozenset[str], target_type: str, target_id: str) -> str | None:
    page, anchor = AUDIT_TARGETS.get(target_type, (None, None))
    if page is None:
        return None
    if anchor == "id":
        return _href(page, roles, f"?id={target_id}" if _UUID.fullmatch(target_id) else "")
    return _href(page, roles, f"?hl={anchor}:{target_id}" if anchor else "")


async def _audits(ctx: _Ctx, src: reg.Source) -> Group | None:
    if not ctx.query.words:
        return None
    sql = _Sql("a")
    sql.where.append(sql.words(reg.AUDIT_EXPR, ctx.query.words, ctx.trigram))
    _days(sql, "at", True, ctx.query.days)
    _day_range(sql, "at", True, ctx.filters.date_from, ctx.filters.date_to)
    count, rows = await _run(
        ctx, "audit_log", sql, _cols("id, stream, action, target_type, target_id, at"), _order("id DESC")
    )
    results = [
        _result(
            src.id,
            str(r["id"]),
            r["action"],
            f"{r['target_type']} {r['target_id'][:36]} · {iso(r['at'])}",
            _audit_href(ctx.roles, r["target_type"], r["target_id"]),
            date=r["at"].astimezone(TZ).date().isoformat(),
            stream=r["stream"],
        )
        for r in rows
    ]
    return Group(src.id, count, results)


async def _accounts(ctx: _Ctx, src: reg.Source) -> Group | None:
    if not ctx.query.words:
        return None
    sql = _Sql("u")

    def by_role(word: str) -> Cond | None:
        roles = [r for r, labels in reg.ROLE_LABELS.items() if any(word in reg.fold(x) for x in labels)]
        return column("roles").op("?|")(sql.texts(roles)) if roles else None

    sql.where.append(sql.words(reg.ACCOUNT_EXPR, ctx.query.words, ctx.trigram, by_role))
    exact, order = _rank(ctx, sql, reg.ACCOUNT_EXPR, "username", "username")
    cols = _cols("id, username, roles, disabled_at")
    count, rows = await _run(ctx, "admin_users", sql, cols, order, exact, "id")
    results = [
        _result(
            src.id,
            str(r["id"]),
            r["username"],
            ", ".join(r["roles"]) + (" · kapalı" if r["disabled_at"] else ""),
            _href("hesaplar", ctx.roles, f"?hl=account:{r['id']}"),
            roles=list(r["roles"]),
        )
        for r in rows
    ]
    return Group(src.id, count, results)


_RUNNERS: Mapping[str, Callable[[_Ctx, reg.Source], Awaitable[Group | None]]] = {
    "question": _docs,
    "icd": _docs,
    "form": _forms,
    "prompt": _prompts,
    "record": _records,
    "trace": _traces,
    "line_report": _line_reports,
    "media_job": _media_jobs,
    "audit": _audits,
    "account": _accounts,
}


async def has_trigram(db: AsyncSession) -> bool:
    return bool(
        (
            await db.execute(text("SELECT EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'pg_trgm')"))
        ).scalar_one()
    )


async def run(
    db: AsyncSession, who: Principal, raw: str, f: Filters, *, trigram: bool | None = None
) -> dict[str, Any]:
    """One search: every source the caller may see, in registry order; empty groups are left out."""
    started = time.perf_counter()
    query = parse(raw)
    roles = frozenset(who.roles)
    sources = [s for s in reg.allowed(roles) if (not f.types or s.id in f.types) and not _excluded(s, f)]
    single = len(f.types) == 1
    ctx = _Ctx(
        db=db,
        roles=roles,
        query=query,
        filters=f,
        trigram=await has_trigram(db) if trigram is None else trigram,
        limit=SINGLE_LIMIT if single else GROUP_LIMIT,
    )
    # The queries are small and indexed; compiling them (JIT) would cost more than running them.
    await db.execute(text("SET LOCAL jit = off"))
    groups: list[Group] = []
    for src in sources:
        group = await _RUNNERS[src.id](ctx, src)
        if group is not None and group.count:
            groups.append(group)
    audited = False
    if ctx.ran_patient:
        found = {g.source: g.count for g in groups if g.source in ctx.ran_patient}
        await audit.write(
            db,
            audit.DATA_ACCESS,
            actor_sub=who.sub,
            actor_realm=who.realm,
            action="search.patient_data",
            target_type="admin_search",
            target_id="query",
            details={
                "roles": sorted(roles),
                "sources": ctx.ran_patient,
                "keys": {
                    "ids": len(query.ids),
                    "appointment_ids": len(query.appointments),
                    "days": len(query.days),
                },
                "filters": f.public(),
                "found": found,
            },
        )
        audited = True
    return {
        "groups": [g.public() for g in groups],
        "total": sum(min(g.count, COUNT_CAP) for g in groups),
        "refused": "tc_not_searchable" if query.tc_refused else None,
        "audited": audited,
        "filters": f.public(),
        "took_ms": round((time.perf_counter() - started) * 1000, 1),
    }


# --- the index of questions and ICD codes -----------------------------------------------------------------


@dataclass(frozen=True)
class Doc:
    ref: str
    code: str
    title: str
    detail: str
    department: str | None
    href: str
    body: str


def _wording_id(value: str) -> str:
    return sha256_hex(value.encode("utf-8"))[:16]


def question_docs(catalogue: Any) -> list[Doc]:
    """Every asked question of every department: its id, label, Turkish wording, wording ids, department."""
    if catalogue is None or not catalogue.enabled:
        return []
    registry = catalogue.registry
    docs: list[Doc] = []
    for info in registry.departments():
        pack = registry.pack(info.code)
        texts = catalogue.texts(info.code, "tr")
        by_item: dict[str, list[tuple[str, str]]] = {}
        for key, (_signed, active) in texts.items():
            parsed = parse_key(key)
            if parsed is not None:
                by_item.setdefault(parsed.item_id, []).append((parsed.field, active.text))
        for item_id in pack.item_order:
            lines = by_item.get(item_id)
            if not lines:
                continue  # a derived item is never asked
            item = pack.items[item_id]
            main = next((t for fld, t in lines if fld == "text"), lines[0][1])
            words = [t for _, t in lines]
            body = " ".join(
                [
                    item_id,
                    item_id.replace("_", " "),
                    item.label_tr,
                    info.code,
                    info.name_tr,
                    *words,
                    *map(_wording_id, words),
                ]
            )
            docs.append(
                Doc(
                    ref=f"{info.code}:{item_id}",
                    code=item_id,
                    title=item.label_tr,
                    detail=f"{info.name_tr} · {main}"[:300],
                    department=info.code,
                    href=f"/sorular/?department={info.code}&item={item_id}",
                    body=body,
                )
            )
    return docs


def question_fingerprint(catalogue: Any) -> str:
    if catalogue is None or not catalogue.enabled:
        return "none"
    registry = catalogue.registry
    packs = sorted((d.code, registry.pack(d.code).hash) for d in registry.departments())
    return sha256_hex(repr((packs, sorted(catalogue.overlay_clips))).encode())


def icd_docs(files: Mapping[str, bytes]) -> list[Doc]:
    """Every code of the ICD-10 and ICD-11 lists of a table set: code, Turkish and English title."""
    docs: list[Doc] = []
    for edition in ("icd10", "icd11"):
        data = files.get(f"{edition}.tsv")
        if not data:
            continue
        label = "ICD-10" if edition == "icd10" else "ICD-11"
        for row in csv.DictReader(io.StringIO(data.decode("utf-8")), delimiter="\t"):
            code = (row.get("code") or "").strip()
            if not code:
                continue
            title = (row.get("title_tr") or row.get("title_en") or "").strip()
            body = " ".join(
                [
                    "icd",
                    label,
                    edition,
                    code,
                    code.replace(".", ""),
                    title,
                    (row.get("title_en") or "").strip(),
                ]
            )
            docs.append(
                Doc(
                    ref=f"{edition}:{code}",
                    code=code.lower(),
                    title=f"{code} {title}".strip(),
                    detail=label,
                    department=None,
                    href=f"/icd/?hl=icd:{edition}:{code}",
                    body=body,
                )
            )
    return docs


async def store(db: AsyncSession, source: str, fingerprint: str, docs: list[Doc]) -> bool:
    """Replace one source's documents when its fingerprint changed. True when it did."""
    await db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:k))"), {"k": f"search_doc:{source}"})
    current = (
        await db.execute(text("SELECT fingerprint FROM search_source_state WHERE source = :s"), {"s": source})
    ).scalar_one_or_none()
    if current == fingerprint:
        return False
    await db.execute(text("DELETE FROM search_doc WHERE source = :s"), {"s": source})
    if docs:
        await db.execute(
            text(
                "INSERT INTO search_doc (source, ref, code, title, detail, department, href, body)"
                " SELECT :s, * FROM unnest(CAST(:ref AS text[]), CAST(:code AS text[]),"
                " CAST(:title AS text[]), CAST(:detail AS text[]), CAST(:dept AS text[]),"
                " CAST(:href AS text[]), CAST(:body AS text[]))"
                " ON CONFLICT (source, ref) DO NOTHING"
            ),
            {
                "s": source,
                "ref": [d.ref for d in docs],
                "code": [d.code[:64] for d in docs],
                "title": [d.title for d in docs],
                "detail": [d.detail for d in docs],
                "dept": [d.department for d in docs],
                "href": [d.href for d in docs],
                "body": [d.body for d in docs],
            },
        )
    await db.execute(
        text(
            "INSERT INTO search_source_state (source, fingerprint, rows, refreshed_at)"
            " VALUES (:s, :f, :n, :at)"
            " ON CONFLICT (source) DO UPDATE SET fingerprint = :f, rows = :n, refreshed_at = :at"
        ),
        {"s": source, "f": fingerprint, "n": len(docs), "at": utcnow()},
    )
    return True


class SearchIndex:
    """Keeps ``search_doc`` in step with the catalogue and the active ICD tables (by fingerprint)."""

    def __init__(self, services: Any) -> None:
        self.services = services

    async def refresh(self) -> dict[str, bool]:
        svc = self.services
        changed: dict[str, bool] = {}
        catalogue = getattr(svc, "catalogue", None)
        async with svc.sessionmaker() as db, db.begin():
            fp = question_fingerprint(catalogue)
            changed["question"] = await store(
                db, "question", fp, question_docs(catalogue) if fp != "none" else []
            )
        async with svc.sessionmaker() as db, db.begin():
            version = await icd_admin.active_version(db, svc.settings)
            current = (
                await db.execute(text("SELECT fingerprint FROM search_source_state WHERE source = 'icd'"))
            ).scalar_one_or_none()
            fp = f"icd:{version}"
            if version == icd_admin.BUILTIN and (shipped := icd_admin.builtin(svc.settings)) is not None:
                fp += f":{shipped.summary.get('manifest_sha256', '')}"
            if current != fp:
                files = await icd_admin.files_of(db, svc.settings, version) if version else {}
                docs = await asyncio.to_thread(icd_docs, files)
                changed["icd"] = await store(db, "icd", fp, docs)
            else:
                changed["icd"] = False
        return changed

    async def _quiet_refresh(self) -> None:
        try:
            await self.refresh()
        except Exception as exc:  # noqa: BLE001 - a failed refresh keeps the documents there are
            logger.warning("search_refresh_failed", extra={"error_type": type(exc).__name__})

    async def keep_fresh(
        self,
        interval_s: float = REFRESH_INTERVAL_S,
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
    ) -> None:
        while True:
            await self._quiet_refresh()
            await sleep(interval_s)


def index_of(app_state: Any, services: Any) -> SearchIndex:
    found = getattr(app_state, "search_index", None)
    if found is None:
        found = SearchIndex(services)
        app_state.search_index = found
    return found
