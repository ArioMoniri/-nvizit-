"""The PHI canary: planted values, the closed list of places they may be, and one scan per surface.

Used by ``test_phi_canary.py`` (CI job ``phi-canary``). Later issues that add a surface (a new table, a
new process, a new file tree) run their own visit through :class:`CanaryScan`; a place that is not in
:data:`ALLOWED_COLUMNS` is a finding by default, so nothing has to be registered for the gate to see it.

A finding names the surface, the place and the kind of value. It never repeats the value.
"""

from __future__ import annotations

import asyncio
import base64
import contextlib
import json
import logging
import logging.config
import os
import random
import re
import secrets
import traceback
import uuid
from collections.abc import AsyncIterator, Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import asyncpg
import uvicorn
import uvicorn.config
from onvizit_devtools.identities import IdentityGenerator
from onvizit_obs import error_tracking
from onvizit_obs.redaction import PiiLogFilter, RedactingSpanProcessor
from opentelemetry import trace
from opentelemetry.sdk.trace import ReadableSpan, TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

ROOT = Path(__file__).resolve().parents[3]
CONTRACT = ROOT / "docs" / "contracts" / "onprem-v1.md"

KINDS = ("tc", "name", "phrase")

SURFACES = (
    "log",
    "process_output",
    "metric",
    "trace",
    "error_report",
    "usage_row",
    "audit_detail",
    "event_payload",
    "url_path",
    "file_name",
    "pg_log",
    "model_request",
    "database",
)

# The closed list (docs/contracts/onprem-v1.md, sections 3, 4 and 16). A column that is not here may hold
# none of the three values. Changing this list needs a change of the contract first; the TC number has
# exactly two homes.
ALLOWED_COLUMNS: dict[tuple[str, str], frozenset[str]] = {
    ("previsit_record", "tc"): frozenset({"tc"}),
    ("previsit_record", "identifiers"): frozenset({"name"}),
    ("previsit_record", "previous_context"): frozenset({"phrase"}),
    ("previsit_record", "content_json"): frozenset({"name", "phrase"}),
    ("previsit_record", "html"): frozenset({"phrase"}),  # no identity on the card (owner decision 118)
    ("previsit_record", "patient_story"): frozenset({"phrase"}),
    ("previsit_revision", "content_json"): frozenset({"name", "phrase"}),
    ("previsit_revision", "html"): frozenset({"phrase"}),  # no identity on the card (owner decision 118)
    ("previsit_revision", "patient_story"): frozenset({"phrase"}),
    ("lookup_ticket", "tc"): frozenset({"tc"}),
    ("lookup_ticket", "result"): frozenset({"name"}),
    # RB-50 (section 16): the patient's clinical words, de-identified, in a trace with no link to the visit.
    ("conversation_trace_event", "data"): frozenset({"phrase"}),
}

# Today's flow (flow 1) seals the name, the protocol number and the patient's words (vault and sealed
# event payloads), so no column of its tables may show any of the three. The list is empty and stays
# empty: flow 2 adds nothing to it.
FLOW1_COLUMNS: dict[tuple[str, str], frozenset[str]] = {}

# Flow 1 sends the patient's name and protocol number to the in-house inference service in this one
# field, as the list of strings that service removes from the text before any model sees it. The field
# is not scanned in a request to that service; a request to a model endpoint has no such exception.
SCRUB_LIST_FIELDS = ("identifiers",)

# Tables whose rows are a named surface of the gate; every other table reports as "database".
TABLE_SURFACE = {
    "events": "event_payload",
    "audit_log": "audit_detail",
    "audit_checkpoints": "audit_detail",
    "audit_checkpoint_timestamps": "audit_detail",
    "usage_event": "usage_row",
    "gpu_usage": "usage_row",
    "medlog": "usage_row",
    "medlog_pending_judgements": "usage_row",
}

_CONSONANTS = "bcdfghjkmnprstvz"  # no vowels: the tokens are not words and have one upper and lower form
_TC_SEPARATOR = r"[\s.\-_/]?"


@dataclass(frozen=True)
class Canary:
    """Three planted values. ``name_token`` and ``phrase_token`` are the unique parts that are searched."""

    seed: int
    tc: str
    first_name: str
    last_name: str
    name_token: str
    phrase: str
    phrase_token: str
    _patterns: dict[str, re.Pattern[str]] = field(default_factory=dict, compare=False, repr=False)

    def __post_init__(self) -> None:
        self._patterns.update(
            tc=_pattern(self.tc, _TC_SEPARATOR.join(re.escape(d) for d in self.tc)),
            name=_pattern(self.name_token),
            phrase=_pattern(self.phrase_token),
        )

    def kinds_in(self, text: str) -> set[str]:
        """Which of the three values ``text`` holds, in any spelling the gate knows."""
        return {kind for kind, pattern in self._patterns.items() if pattern.search(text)}

    def mask(self, text: str) -> str:
        """``text`` with every canary value replaced by ``<kind>``; safe to print."""
        for kind, pattern in self._patterns.items():
            text = pattern.sub(f"<{kind}>", text)
        return text


def _pattern(token: str, plain: str | None = None) -> re.Pattern[str]:
    """The token in any letter case, and its base64 and hex spellings (also inside a longer value)."""
    spellings = {plain or re.escape(token)}
    for form in {token, token.lower(), token.upper()}:
        raw = form.encode()
        spellings.add(raw.hex())
        spellings.update(re.escape(fragment) for fragment in _base64_fragments(raw))
    return re.compile("|".join(sorted(spellings, key=len, reverse=True)), re.IGNORECASE)


def _base64_fragments(raw: bytes) -> set[str]:
    """What ``raw`` looks like in base64 at each of the three byte alignments, without the characters
    that also depend on the neighbouring bytes."""
    out = set()
    for offset in range(3):
        for encode in (base64.b64encode, base64.urlsafe_b64encode):
            text = encode(b"\0" * offset + raw).decode().rstrip("=")
            if (offset + len(raw)) % 3:
                text = text[:-1]
            out.add(text[(0, 2, 3)[offset] :])
    return out


def _token(rng: random.Random, length: int = 12) -> str:
    """Random consonants, never one letter three times in a row.

    The booth writes the patient's words in their standard form (``normalise_tr``, the story and the
    staff quote): a letter typed three times is a stretch and is shortened ("evettt" → "evet",
    ``collapse_repeats``). A token with such a run ("…vbbbd", about 1 seed in 27) is written as another
    token ("…vbbd"), so the scan would not see it where it belongs, nor where it leaks. Every token is
    one the normaliser keeps as it is (``test_canary_tokens_are_kept_by_the_patient_text_normaliser``).
    """
    out: list[str] = []
    while len(out) < length:
        letter = rng.choice(_CONSONANTS)
        if out[-2:] != [letter, letter]:
            out.append(letter)
    return "".join(out)


def make_canary(seed: int | None = None) -> Canary:
    """A fresh canary; ``ONVIZIT_CANARY_SEED`` or ``seed`` repeats one."""
    if seed is None:
        env = os.environ.get("ONVIZIT_CANARY_SEED", "")
        seed = int(env) if env else secrets.randbits(31)
    tc = IdentityGenerator(seed).tc()
    rng = random.Random(seed ^ 0x5EED)  # noqa: S311 - test data, not a secret
    name_token, phrase_token = _token(rng), _token(rng)
    return Canary(
        seed=seed,
        tc=tc,
        first_name="Deneme",
        last_name=f"Kanarya{name_token}",
        name_token=name_token,
        phrase=f"Göğsümde {phrase_token} gibi bir baskı var.",
        phrase_token=phrase_token,
    )


@dataclass(frozen=True)
class Finding:
    surface: str
    where: str
    kind: str


@dataclass(frozen=True)
class LogCapture:
    name: str
    message: str
    extras: str
    exception: str | None  # as a handler without the redacting filter would print it; None when filtered


class CanaryScan:
    """Collects findings. ``allowed_hits`` lists the (table, column, kind) places where a value was
    found and is allowed, so a test can prove the scan did read the rows."""

    def __init__(self, canary: Canary) -> None:
        self.canary = canary
        self.findings: list[Finding] = []
        self.allowed_hits: set[tuple[str, str, str]] = set()

    def text(self, surface: str, where: str, text: str, *, allowed: Iterable[str] = ()) -> None:
        assert surface in SURFACES, surface
        for kind in sorted(self.canary.kinds_in(text) - set(allowed)):
            finding = Finding(surface, self.canary.mask(where), kind)
            if finding not in self.findings:
                self.findings.append(finding)

    # -- one method per surface -------------------------------------------------------------------

    def logs(self, records: Iterable[LogCapture]) -> None:
        for rec in records:
            self.text("log", f"{rec.name}: {rec.message[:60]}", f"{rec.message}\n{rec.extras}")
            if rec.exception:
                self.text("log", f"{rec.name}: exception text", rec.exception)

    def process_output(self, out: str, err: str) -> None:
        for stream, text in (("stdout", out), ("stderr", err)):
            for line in text.splitlines():
                self.text("process_output", f"{stream}: {line[:60]}", line)

    def metrics(self, exposition: str) -> None:
        for line in exposition.splitlines():
            self.text(
                "metric", re.split(r"[{ ]", line.removeprefix("# HELP ").removeprefix("# TYPE "))[0], line
            )

    def spans(self, spans: Iterable[ReadableSpan]) -> None:
        for span in spans:
            self.text("trace", f"span {span.name}", span.to_json())

    def error_reports(self, reports: Iterable[Any]) -> None:
        for n, report in enumerate(reports):
            self.text("error_report", f"report {n}", json.dumps(report, default=str, ensure_ascii=False))

    def urls(self, urls: Iterable[str]) -> None:
        for url in urls:
            self.text("url_path", _template(url), url)

    def file_names(self, root: Path) -> None:
        for path in sorted(root.rglob("*")):
            rel = path.relative_to(root).as_posix()
            self.text("file_name", rel, rel)

    def model_requests(self, calls: Iterable[tuple[str, Any]], *, scrub_list: Iterable[str] = ()) -> None:
        """The patient's words are what the model works on; the TC number and the name never go.

        ``scrub_list`` names top-level fields that carry the remove-these-strings list of flow 1.
        """
        skip = set(scrub_list)
        for path, body in calls:
            if isinstance(body, dict):
                body = {k: v for k, v in body.items() if k not in skip}
            self.text(
                "model_request", path, json.dumps(body, default=str, ensure_ascii=False), allowed={"phrase"}
            )

    def pg_log(self, text: str) -> None:
        for line in text.splitlines():
            self.text("pg_log", line[:60], line)

    async def database(self, conn: asyncpg.Connection) -> None:
        """Every column of every table of the ``public`` schema, read as text."""
        columns = await conn.fetch(
            "SELECT table_name, column_name, data_type FROM information_schema.columns"
            " WHERE table_schema = 'public' ORDER BY table_name, ordinal_position"
        )
        for row in columns:
            table, column, data_type = row["table_name"], row["column_name"], row["data_type"]
            expr = (
                f"encode({_ident(column)}, 'escape')" if data_type == "bytea" else f"{_ident(column)}::text"
            )
            values = await conn.fetch(
                f"SELECT {expr} AS v FROM {_ident(table)} WHERE {_ident(column)} IS NOT NULL"  # noqa: S608
            )
            allowed = (
                ALLOWED_COLUMNS.get((table, column)) or FLOW1_COLUMNS.get((table, column)) or frozenset()
            )
            surface = TABLE_SURFACE.get(table, "database")
            for value in values:
                found = self.canary.kinds_in(value["v"])
                self.allowed_hits |= {(table, column, kind) for kind in found & allowed}
                self.text(surface, f"{table}.{column}", value["v"], allowed=allowed)

    # -- result -----------------------------------------------------------------------------------

    def render(self) -> str:
        lines = [f"  {f.surface}: {f.kind} canary at {f.where}" for f in self.findings]
        return "PHI canary found outside the allowed places:\n" + "\n".join(lines)

    def assert_clean(self) -> None:
        assert not self.findings, self.render()


def _ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _template(url: str) -> str:
    """The URL with ids and numbers replaced, for the finding's place."""
    path = url.split("?", 1)[0]
    path = re.sub(r"[0-9a-fA-F]{8}-[0-9a-fA-F-]{27}", "{id}", path)
    return re.sub(r"\d{5,}", "{n}", path) + ("?…" if "?" in url else "")


# --------------------------------------------------------------------------------------------------
# Captures
# --------------------------------------------------------------------------------------------------


class _Capture(logging.Handler):
    def __init__(self) -> None:
        super().__init__(level=logging.NOTSET)
        self.records: list[LogCapture] = []

    def emit(self, record: logging.LogRecord) -> None:
        try:
            message = record.getMessage()
        except (TypeError, ValueError):
            message = f"{record.msg!r} {record.args!r}"
        standard = vars(logging.LogRecord("x", logging.INFO, "x", 0, "x", None, None)).keys()
        extras = {
            k: v for k, v in vars(record).items() if k not in standard and k not in ("message", "asctime")
        }
        exception = None
        if record.exc_info and not _exceptions_are_redacted(record.name):
            exception = "".join(traceback.format_exception(*record.exc_info))
        elif record.exc_text and not _exceptions_are_redacted(record.name):
            exception = record.exc_text
        self.records.append(LogCapture(record.name, message, repr(extras) if extras else "", exception))


def _handlers_for(name: str) -> list[logging.Handler]:
    out: list[logging.Handler] = []
    logger: logging.Logger | None = logging.getLogger(name)
    while logger is not None:
        out.extend(h for h in logger.handlers if not isinstance(h, _Capture))
        if not logger.propagate:
            break
        logger = logger.parent
    return out


def _exceptions_are_redacted(name: str) -> bool:
    """True when every handler that prints this logger's records carries the redacting filter.

    Records that reach the root logger are printed by the handlers ``onvizit_obs`` filters in every
    service; a logger that keeps its own handlers (a web server's error logger) is only safe when
    those handlers carry the filter too.
    """
    logger: logging.Logger | None = logging.getLogger(name)
    while logger is not None and logger.propagate and logger.parent is not None:
        logger = logger.parent
    if logger is logging.getLogger():
        return True
    handlers = _handlers_for(name)
    return bool(handlers) and all(any(isinstance(f, PiiLogFilter) for f in h.filters) for h in handlers)


@contextlib.contextmanager
def capture_logs() -> Iterator[list[LogCapture]]:
    """Every record of every logger at every level, as the code wrote it (before any redaction)."""
    handler = _Capture()
    root = logging.getLogger()
    islands = [
        lg
        for lg in logging.root.manager.loggerDict.values()
        if isinstance(lg, logging.Logger) and not lg.propagate
    ]
    levels = {lg: lg.level for lg in [root, *islands]}
    for lg in [root, *islands]:
        lg.addHandler(handler)
        lg.setLevel(logging.DEBUG)
    try:
        yield handler.records
    finally:
        for lg, level in levels.items():
            lg.removeHandler(handler)
            lg.setLevel(level)


@contextlib.contextmanager
def capture_spans(*, redact: bool = True) -> Iterator[list[ReadableSpan]]:
    """Finished spans as they would be exported; ``redact=False`` skips the services' span redaction."""
    exporter = InMemorySpanExporter()
    provider = TracerProvider()
    processor = SimpleSpanProcessor(exporter)
    provider.add_span_processor(RedactingSpanProcessor(processor) if redact else processor)
    spans: list[ReadableSpan] = []
    previous = trace._TRACER_PROVIDER  # noqa: SLF001 - the global can be set once; a test swaps it
    trace._TRACER_PROVIDER = provider  # noqa: SLF001
    try:
        yield spans
    finally:
        trace._TRACER_PROVIDER = previous  # noqa: SLF001
        spans.extend(exporter.get_finished_spans())
        provider.shutdown()


@contextlib.contextmanager
def capture_error_reports(*, scrub: bool = True) -> Iterator[list[Any]]:
    """Error reports as they would leave the process. With ``scrub`` the services' own set-up runs
    (``onvizit_obs.error_tracking``); without it a bare client stands in for a mis-configured one."""
    import sentry_sdk
    from sentry_sdk.transport import Transport

    reports: list[Any] = []

    class Collect(Transport):
        def capture_envelope(self, envelope: Any) -> None:
            for item in envelope.items:
                payload = item.payload
                reports.append(payload.json if payload.json is not None else repr(payload.bytes))

    os.environ.setdefault("SENTRY_AGENT_HINTS", "0")  # no set-up advice printed at exit
    dsn = "http://canary@127.0.0.1:9/1"  # never contacted: the transport above replaces the network
    before = os.environ.get("SENTRY_DSN")
    real_init = error_tracking._init  # noqa: SLF001
    try:
        if scrub:
            os.environ["SENTRY_DSN"] = dsn
            error_tracking._init = lambda **options: real_init(transport=Collect, **options)  # noqa: SLF001
            assert error_tracking.setup_error_tracking("api", release="canary", environment="test")
        else:
            sentry_sdk.init(
                dsn=dsn, transport=Collect, default_integrations=False, auto_enabling_integrations=False
            )
        yield reports
    finally:
        error_tracking._init = real_init  # noqa: SLF001
        if before is None:
            os.environ.pop("SENTRY_DSN", None)
        else:
            os.environ["SENTRY_DSN"] = before
        sentry_sdk.get_client().close()
        # An inactive client again; the two flags keep the SDK from patching HTTP and database clients.
        sentry_sdk.init(dsn="", default_integrations=False, auto_enabling_integrations=False)


@contextlib.asynccontextmanager
async def serve(app: Any) -> AsyncIterator[str]:
    """``app`` behind the real web server on a loopback port, started the way the launch commands start
    it (default log configuration, access log off). Yields the base URL."""
    logging.config.dictConfig(uvicorn.config.LOGGING_CONFIG)  # fresh handlers bound to the current stderr
    config = uvicorn.Config(app, host="127.0.0.1", port=0, lifespan="off", access_log=False)
    server = uvicorn.Server(config)
    task = asyncio.create_task(server.serve())
    try:
        for _ in range(500):
            if server.started:
                break
            await asyncio.sleep(0.01)
        assert server.started, "the web server did not start"
        port = server.servers[0].sockets[0].getsockname()[1]
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        await task
        for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
            logger = logging.getLogger(name)
            for handler in list(logger.handlers):
                logger.removeHandler(handler)


# --------------------------------------------------------------------------------------------------
# The rebuild's tables, from the contract
# --------------------------------------------------------------------------------------------------

_DDL_BLOCK = re.compile(r"<!-- sql: ddl -->\s*```sql\n(.*?)```", re.S)
_CREATE = re.compile(r"CREATE TABLE (\w+) \(\n(.*?)\n\);", re.S)
_COLUMN = re.compile(r"^  ([a-z_]+)\s+[a-z]", re.M)


def _ddl_blocks() -> list[tuple[str, str]]:
    """(table, DDL block) for each table of the contract, in document order."""
    out = []
    for block in _DDL_BLOCK.findall(CONTRACT.read_text(encoding="utf-8")):
        m = _CREATE.search(block)
        if m:
            out.append((m.group(1), block))
    return out


def contract_columns() -> dict[str, set[str]]:
    """Column names of each table the contract defines."""
    return {
        table: set(_COLUMN.findall(_CREATE.search(block).group(2)))  # type: ignore[union-attr]
        for table, block in _ddl_blocks()
    }


async def create_contract_tables(conn: asyncpg.Connection) -> None:
    """Create the contract's tables where the migrations have not yet (RB-17 adds them)."""
    for table, block in _ddl_blocks():
        if await conn.fetchval("SELECT to_regclass($1)", f"public.{table}") is None:
            await conn.execute(block)


async def plant_allowed_rows(conn: asyncpg.Connection, canary: Canary) -> None:
    """One pre-visit row, one revision and one lookup ticket with each value where it is allowed."""
    identifiers = {
        "schema": "onvizit.identifiers/1",
        "appointment_id": "RV-0000000001",
        "patient": {"first_name": canary.first_name, "last_name": canary.last_name},
    }
    content = {"_onvizit": {"patient": canary.last_name}, "frmnewcomplaint": {"story": canary.phrase}}
    # The hover card: the patient's words, never the name (owner decision 118).
    html = f"<html><body><p>{canary.phrase}</p></body></html>"
    previsit_id = await conn.fetchval(
        "INSERT INTO previsit_record (tc, appointment_id, identifiers, visit_date, department,"
        " department_code, doctor, previous_context, status, revision, session_id, content_json, html,"
        " patient_story, written_on, written_at)"
        " VALUES ($1, 'RV-0000000001', $2::jsonb, current_date, 'Kardiyoloji', 'kardiyoloji',"
        " 'Dr. Deneme Hekim', $3::jsonb, 'filled', 1, $4, $5::jsonb, $6, $7, current_date, now())"
        " RETURNING id",
        canary.tc,
        json.dumps(identifiers),
        json.dumps({"note": canary.phrase}),
        uuid.uuid4(),
        json.dumps(content),
        html,
        canary.phrase,
    )
    await conn.execute(
        "INSERT INTO previsit_revision (previsit_id, revision, session_id, change_kind, content_json, html,"
        " patient_story, red, content_sha256, written_on, written_at)"
        " VALUES ($1, 1, $2, 'initial', $3::jsonb, $4, $5, false, $6, current_date, now())",
        previsit_id,
        uuid.uuid4(),
        json.dumps(content),
        html,
        canary.phrase,
        "0" * 64,
    )
    await conn.execute(
        "INSERT INTO lookup_ticket (id, kiosk_id, tc, result, expires_at)"
        " VALUES ($1, 'kiosk-1', $2, $3::jsonb, now() + interval '5 minutes')",
        uuid.uuid4(),
        canary.tc,
        json.dumps({"appointments": [{"display_name": f"{canary.first_name} {canary.last_name}"}]}),
    )


# --------------------------------------------------------------------------------------------------
# The PostgreSQL log
# --------------------------------------------------------------------------------------------------


_PG_LOG: dict[str, Path | None] = {}


async def find_pg_log(dsn: str) -> Path | None:
    """The server log of the test database, or None when it cannot be read from here.

    ``ONVIZIT_TEST_PG_LOG`` names it (CI follows the service container's log into a file). Without it
    the packaged default location is tried, and used only if a statement of this run shows up in it:
    a machine can have a log file of some other server.
    """
    if dsn in _PG_LOG:
        return _PG_LOG[dsn]
    env = os.environ.get("ONVIZIT_TEST_PG_LOG", "")
    if env:
        found: Path | None = Path(env) if os.access(env, os.R_OK) else None
    else:
        found = None
        candidates = [
            p for p in Path("/var/log/postgresql").glob("postgresql-*.log") if os.access(p, os.R_OK)
        ]
        conn = await asyncpg.connect(dsn)
        try:
            for path in sorted(candidates, key=lambda p: p.stat().st_mtime, reverse=True):
                start = path.stat().st_size
                marker = await write_pg_log_marker(conn)
                with contextlib.suppress(AssertionError):
                    await read_pg_log_since(path, start, marker, timeout_s=3.0)
                    found = path
                    break
        finally:
            await conn.close()
    _PG_LOG[dsn] = found
    return found


async def write_pg_log_marker(conn: asyncpg.Connection) -> str:
    """Make the server log one line that only this run can have written, and return its text."""
    marker = f"onvizit_canary_marker_{uuid.uuid4().hex}"
    with contextlib.suppress(asyncpg.PostgresError):
        await conn.execute(f"SELECT {marker}()")
    return marker


async def read_pg_log_since(path: Path, start: int, marker: str, timeout_s: float = 15.0) -> str:
    """The log written since ``start``, read once the marker is in it (so the read is not early and
    the file is the right one)."""
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout_s
    while True:
        size = path.stat().st_size
        with path.open("rb") as fh:
            fh.seek(start if size >= start else 0)
            text = fh.read().decode("utf-8", "replace")
        if marker in text:
            return text
        if loop.time() > deadline:
            raise AssertionError(
                f"{path.name} does not show this run's statements:"
                " wrong file, or failed statements are not logged"
            )
        await asyncio.sleep(0.2)
