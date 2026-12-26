"""Step tracer: which step of a visit an error began at (docs/handoff/error-localisation-research.md).

One ``step_id`` taxonomy covers the whole visit, from the booth screen to the database write::

    booth.<screen> -> gateway.* -> api.route -> engine.<stage> -> lane.<name> -> adapter.<kind> -> db.write

A *span* is one step of one request. It records the step, its parent, its status, its length, the class
and code of an error, the first verifier (:mod:`onvizit_obs.verifiers`) that failed in it and a fingerprint.
Nothing else: every string is a closed token (``[A-Za-z0-9_.:/{}-]``, at most 96 characters) or is replaced
by ``redacted``, so no patient word, name or number can reach a span. Exception messages are never kept.

The trace id and the caller's step cross every hop in the W3C ``traceparent`` header and an ``onvizit``
entry of ``tracestate`` (``s:<step>``); inside a process they follow ``contextvars``. The first failing
verifier of a trace, or else the deepest step an exception surfaced in first, is the trace's *origin*;
every later error of the trace links to it (span links). Spans a service records while it answers a
request go back to the caller in the ``onvizit-steps`` response header, so the api keeps the whole trace.

Always on, cheap (tens of microseconds a step) and never in the way: a sink that fails is ignored.
"""

from __future__ import annotations

import base64
import contextlib
import functools
import hashlib
import json
import logging
import os
import re
import threading
import time
from collections import deque
from collections.abc import Callable, Iterable, Mapping
from contextvars import ContextVar, Token
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger("onvizit.steps")

#: Steps with a fixed id and what they are (Turkish, the admin panel's words).
STEPS: dict[str, str] = {
    "gateway.static": "Ağ geçidi: kiosk sayfası",
    "gateway.proxy": "Ağ geçidi: API'ye aktarma",
    "api.route": "API: istek",
    "engine.frontier": "Motor: sıradaki soru",
    "engine.planner": "Motor: planlayıcı",
    "engine.extraction": "Motor: bilgi çıkarımı",
    "engine.judge": "Motor: denetleyici",
    "engine.merge": "Motor: birleştirme ve kabul",
    "engine.projection": "Motor: görünüm (projeksiyon)",
    "engine.note": "Motor: hekim notu",
    "engine.story": "Motor: öykü",
    "adapter.model": "Bağdaştırıcı: dil modeli",
    "adapter.stt": "Bağdaştırıcı: konuşmadan metne",
    "adapter.tts": "Bağdaştırıcı: seslendirme",
    "adapter.appointments": "Bağdaştırıcı: randevu servisi",
    "db.write": "Veritabanı: yazma",
    "log.write": "Günlük: satır yazma",
}
#: Step families: ``<prefix>.<name>`` with a closed name (a booth screen, an inference lane, a hop).
FAMILIES: dict[str, str] = {
    "booth": "Kiosk ekranı",
    "lane": "Çıkarım hattı",
    "call": "Servis çağrısı",
}
#: The order of the layers in a visit, outermost first (the panel draws them in this order).
LAYERS = ("booth", "gateway", "api", "engine", "call", "lane", "adapter", "db", "log")

_FAMILY = re.compile(r"^(booth|lane|call)\.[a-z0-9_]{1,40}$")
_TOKEN = re.compile(r"^[A-Za-z0-9_.:/{}\-]{1,96}$")
#: Five digits in a row are never a token: an identity or phone number must not pass as one.
_LONG_DIGITS = re.compile(r"\d{5,}")
_HEX32 = re.compile(r"^[0-9a-f]{32}$")
_HEX16 = re.compile(r"^[0-9a-f]{16}$")
_TRACEPARENT = re.compile(r"^([0-9a-f]{2})-([0-9a-f]{32})-([0-9a-f]{16})-([0-9a-f]{2})$")
REDACTED = "redacted"
#: Attributes a span may carry; anything else is dropped. Values: closed tokens or small integers.
ATTRS = frozenset(
    {
        "route", "method", "status_code", "lane", "endpoint", "wire", "adapter", "configured", "event",
        "reason", "offered", "accepted", "rejected", "fields", "outcome", "bytes", "mime", "logger",
        "checks", "value",
    }
)  # fmt: skip
HEADER = "onvizit-steps"
#: Most spans and bytes one response hands back to its caller.
HEADER_MAX_SPANS = 48
HEADER_MAX_BYTES = 12_000


def valid_step(step: str) -> bool:
    return step in STEPS or _FAMILY.match(step) is not None


def layer_of(step: str) -> str:
    return step.split(".", 1)[0]


def label_of(step: str) -> str:
    if step in STEPS:
        return STEPS[step]
    family = FAMILIES.get(layer_of(step))
    return f"{family}: {step.split('.', 1)[1]}" if family else step


def token(value: Any, default: str | None = REDACTED) -> str | None:
    """``value`` when it is a closed token, else ``default``: free text never reaches a span."""
    if value is None:
        return None
    text = str(value)
    return text if _TOKEN.match(text) and not _LONG_DIGITS.search(text) else default


def step_token(step: Any) -> str:
    text = str(step or "")
    return text if valid_step(text) else "api.route" if text == "" else REDACTED


def _attr_value(value: Any) -> str | int | None:
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return max(-(2**31), min(2**31 - 1, value))
    return token(value, None)


def clean_attrs(attrs: Mapping[str, Any]) -> dict[str, str | int]:
    out: dict[str, str | int] = {}
    for key, value in attrs.items():
        if key in ATTRS and (v := _attr_value(value)) is not None:
            out[key] = v
    return out


# ── fingerprints ────────────────────────────────────────────────────────────────────────────────────

_NUMBERISH = re.compile(r"\d+")
_CODE = re.compile(r"^[a-z][a-zN0-9_.:\-]{0,63}$")


def normalise_message(message: Any) -> str:
    """A message as the fingerprint groups it: digits folded to ``N`` and kept only when the result is a
    closed code (``http_N``, ``invalid_transition``, ``model_call``); free text gives ``""``, so a patient's
    words never shape (or leak through) a group."""
    text = _NUMBERISH.sub("N", str(message or "").strip().lower())
    return text if _CODE.match(text) else ""


def error_code(exc: BaseException) -> str | None:
    """A closed code an exception carries: its ``code`` attribute (SafeError, adapter and model errors), an
    HTTP status, or its first argument when that is already a code. Never the message text otherwise."""
    code = getattr(exc, "code", None)
    if isinstance(code, str) and (norm := normalise_message(code)):
        return norm
    status = getattr(exc, "status_code", None)
    if isinstance(status, int):
        return f"http_{status}"
    args = getattr(exc, "args", ())
    if args and isinstance(args[0], str):
        return normalise_message(args[0]) or None
    return None


def fingerprint(step: str, error_class: str | None, check: str | None, code: str | None) -> str:
    """Error group key: origin step + error class + failing check + normalised code (16 hex)."""
    parts = (step, error_class or "-", check or "-", normalise_message(code) or "-")
    return hashlib.sha256("|".join(parts).encode()).hexdigest()[:16]


# ── span records ────────────────────────────────────────────────────────────────────────────────────


def _new_id(n: int) -> str:
    return os.urandom(n).hex()


@dataclass
class SpanRecord:
    trace_id: str
    span_id: str
    parent_id: str | None
    service: str
    step: str
    started_at: float
    duration_ms: float = 0.0
    status: str = "ok"
    error_class: str | None = None
    error_code: str | None = None
    check: str | None = None
    check_at: float | None = None
    origin_step: str | None = None
    origin: bool = False
    fingerprint: str | None = None
    links: list[str] = field(default_factory=list)
    attrs: dict[str, str | int] = field(default_factory=dict)

    @property
    def failed(self) -> bool:
        return self.status == "error" or self.check is not None

    def as_dict(self) -> dict[str, Any]:
        out = {
            "trace_id": self.trace_id,
            "span_id": self.span_id,
            "parent_id": self.parent_id,
            "service": self.service,
            "step": self.step,
            "started_at": round(self.started_at, 6),
            "duration_ms": round(self.duration_ms, 3),
            "status": self.status,
            "error_class": self.error_class,
            "error_code": self.error_code,
            "check": self.check,
            "check_at": None if self.check_at is None else round(self.check_at, 6),
            "origin_step": self.origin_step,
            "origin": self.origin,
            "fingerprint": self.fingerprint,
            "links": list(self.links),
            "attrs": dict(self.attrs),
        }
        return out

    @classmethod
    def from_dict(cls, raw: Mapping[str, Any]) -> SpanRecord | None:
        """A record received from another process (header, database, file), checked field by field: a
        malformed one gives None; free text in any field becomes ``redacted``."""
        try:
            trace_id, span_id = str(raw["trace_id"]), str(raw["span_id"])
            if not _HEX32.match(trace_id) or not _HEX16.match(span_id):
                return None
            parent = raw.get("parent_id")
            parent_id = str(parent) if parent and _HEX16.match(str(parent)) else None
            check_at = raw.get("check_at")
            links = [str(x) for x in raw.get("links") or [] if _HEX16.match(str(x))][:8]
            attrs = raw.get("attrs") if isinstance(raw.get("attrs"), Mapping) else {}
            origin_step = raw.get("origin_step")
            return cls(
                trace_id=trace_id,
                span_id=span_id,
                parent_id=parent_id,
                service=token(raw.get("service")) or "unknown",
                step=step_token(raw.get("step")),
                started_at=float(raw["started_at"]),
                duration_ms=max(0.0, float(raw.get("duration_ms") or 0.0)),
                status="error" if raw.get("status") == "error" else "ok",
                error_class=token(raw.get("error_class")),
                error_code=token(raw.get("error_code")),
                check=token(raw.get("check")),
                check_at=None if check_at is None else float(check_at),
                origin_step=None if origin_step is None else step_token(origin_step),
                origin=bool(raw.get("origin")),
                fingerprint=str(raw["fingerprint"]) if _HEX16.match(str(raw.get("fingerprint"))) else None,
                links=links,
                attrs=clean_attrs(attrs or {}),
            )
        except (KeyError, TypeError, ValueError):
            return None


# ── the recorder ────────────────────────────────────────────────────────────────────────────────────

Sink = Callable[[SpanRecord], None]


class StepRecorder:
    """Keeps the latest spans in memory (a ring) and hands each finished one to the sinks."""

    def __init__(self, service: str = "unknown", ring: int = 4000) -> None:
        self.service = token(service) or "unknown"
        self._ring: deque[SpanRecord] = deque(maxlen=ring)
        self._sinks: list[Sink] = []
        self._lock = threading.Lock()

    def add_sink(self, sink: Sink) -> None:
        self._sinks.append(sink)

    def sinks(self) -> list[Sink]:
        return list(self._sinks)

    def remove_sink(self, sink: Sink) -> None:
        if sink in self._sinks:
            self._sinks.remove(sink)

    def emit(self, record: SpanRecord) -> None:
        with self._lock:
            self._ring.append(record)
        bucket = _collector.get()
        if bucket is not None:
            bucket.append(record)
        for sink in list(self._sinks):
            try:
                sink(record)
            except Exception as exc:  # noqa: BLE001 - a sink never costs the patient's request
                logger.warning("step_sink_failed error=%s", type(exc).__name__)

    def trace(self, trace_id: str) -> list[SpanRecord]:
        """The trace's spans in the ring, each once (a span handed back by a callee may arrive twice)."""
        with self._lock:
            return list({r.span_id: r for r in self._ring if r.trace_id == trace_id}.values())

    def recent(self) -> list[SpanRecord]:
        with self._lock:
            return list(self._ring)

    def clear(self) -> None:
        with self._lock:
            self._ring.clear()


_recorder = StepRecorder()


def recorder() -> StepRecorder:
    return _recorder


def configure(service: str) -> StepRecorder:
    """Name the process's service (the default of spans recorded outside a request middleware). The
    recorder and its sinks stay: one per process."""
    _recorder.service = token(service) or "unknown"
    return _recorder


# ── context ─────────────────────────────────────────────────────────────────────────────────────────


class _TraceState:
    """What one process knows of one trace while it works on it: its origin span, once found."""

    __slots__ = ("origin",)

    def __init__(self) -> None:
        self.origin: SpanRecord | None = None


@dataclass
class Incoming:
    """The caller's context of a request (from ``traceparent`` / ``tracestate``)."""

    trace_id: str
    parent_id: str | None
    caller_step: str | None
    service: str | None = None


@dataclass
class _Active:
    record: SpanRecord
    state: _TraceState
    caller_step: str | None
    started: float
    service: str | None = None


_current: ContextVar[_Active | None] = ContextVar("onvizit_step", default=None)
_incoming: ContextVar[tuple[Incoming, _TraceState] | None] = ContextVar("onvizit_incoming", default=None)
_collector: ContextVar[list[SpanRecord] | None] = ContextVar("onvizit_step_collector", default=None)
_EXC_SPAN = "_onvizit_span"


def current() -> SpanRecord | None:
    active = _current.get()
    return None if active is None else active.record


def current_trace_id() -> str | None:
    active = _current.get()
    if active is not None:
        return active.record.trace_id
    incoming = _incoming.get()
    return None if incoming is None else incoming[0].trace_id


def caller_step() -> str | None:
    """The step that called this process (``tracestate``), e.g. the booth screen."""
    active = _current.get()
    if active is not None and active.caller_step:
        return active.caller_step
    incoming = _incoming.get()
    return None if incoming is None else incoming[0].caller_step


def parse_traceparent(value: str | None) -> tuple[str, str] | None:
    match = _TRACEPARENT.match((value or "").strip().lower())
    if match is None or match.group(1) == "ff":
        return None
    trace_id, parent_id = match.group(2), match.group(3)
    if trace_id == "0" * 32 or parent_id == "0" * 16:
        return None
    return trace_id, parent_id


def format_traceparent(trace_id: str, span_id: str) -> str:
    return f"00-{trace_id}-{span_id}-01"


def parse_tracestate(value: str | None) -> str | None:
    """The caller's step from the ``onvizit`` member of ``tracestate`` (``onvizit=s:booth.question``)."""
    for member in (value or "").split(","):
        key, _, val = member.strip().partition("=")
        if key == "onvizit" and val.startswith("s:") and valid_step(val[2:]):
            return val[2:]
    return None


def format_tracestate(step: str, upstream: str | None = None) -> str:
    """Our member first; the caller's other members kept (W3C: at most 32)."""
    others = [
        m.strip() for m in (upstream or "").split(",") if m.strip() and not m.strip().startswith("onvizit=")
    ]
    return ",".join([f"onvizit=s:{step}", *others[:31]])


def incoming_from_headers(headers: Mapping[str, str]) -> Incoming | None:
    parsed = parse_traceparent(headers.get("traceparent"))
    if parsed is None:
        return None
    return Incoming(parsed[0], parsed[1], parse_tracestate(headers.get("tracestate")))


@dataclass
class _Scope:
    token_incoming: Token[Any]
    token_collector: Token[Any] | None
    token_current: Token[Any]


def enter_request(incoming: Incoming | None, *, collect: bool = False, service: str | None = None) -> _Scope:
    """Start a request's trace context (the caller's when it sent one, else a new trace) for ``service``
    (default: the recorder's). With ``collect`` the spans recorded while it runs are gathered for
    :func:`collected_header`."""
    inc = incoming or Incoming(_new_id(16), None, None)
    inc.service = token(service, None) if service else None
    tok = _incoming.set((inc, _TraceState()))
    col = _collector.set([]) if collect else None
    # A request starts with no open span of its own (a caller in the same task keeps its own).
    return _Scope(tok, col, _current.set(None))


def leave_request(scope: _Scope) -> None:
    _current.reset(scope.token_current)
    _incoming.reset(scope.token_incoming)
    if scope.token_collector is not None:
        _collector.reset(scope.token_collector)


def outgoing_headers() -> dict[str, str]:
    """``traceparent`` / ``tracestate`` for a call made from the current span (empty outside a trace)."""
    active = _current.get()
    if active is None:
        return {}
    record = active.record
    return {
        "traceparent": format_traceparent(record.trace_id, record.span_id),
        "tracestate": format_tracestate(record.step),
    }


class Handle:
    """An open span: :meth:`end` records it, :meth:`detach` takes it out of the context. Kept apart for
    the request middleware, which records the request's own span when the response starts (so it can go
    back in the response header) and leaves the context only when the request is over."""

    __slots__ = ("active", "token", "ended")

    def __init__(self, active: _Active, tok: Token[Any]) -> None:
        self.active, self.token, self.ended = active, tok, False

    @property
    def record(self) -> SpanRecord:
        return self.active.record

    def end(self, exc: BaseException | None = None) -> None:
        if self.ended:
            return
        self.ended = True
        record = self.active.record
        record.duration_ms = (time.perf_counter() - self.active.started) * 1000
        if exc is not None:
            mark_error(record, self.active.state, exc)
        finish(record)

    def error_status(self, code: str) -> None:
        """An error that is no exception (an HTTP status an upstream answered)."""
        if self.active.record.status != "error":
            mark_error(self.active.record, self.active.state, None, code)

    def detach(self) -> None:
        _current.reset(self.token)


def begin(step_id: str, **attrs: Any) -> Handle:
    """Open a span of ``step_id`` under the current one (or the request's caller, or a new trace)."""
    parent = _current.get()
    if parent is not None:
        trace_id, parent_id = parent.record.trace_id, parent.record.span_id
        state, caller, service = parent.state, parent.caller_step, parent.service
    else:
        incoming = _incoming.get()
        if incoming is None:
            inc, state = Incoming(_new_id(16), None, None), _TraceState()
        else:
            inc, state = incoming
        trace_id, parent_id, caller, service = inc.trace_id, inc.parent_id, inc.caller_step, inc.service
    record = SpanRecord(
        trace_id=trace_id,
        span_id=_new_id(8),
        parent_id=parent_id,
        service=service or _recorder.service,
        step=step_id if valid_step(step_id) else REDACTED,
        started_at=time.time(),
        attrs=clean_attrs(attrs) if attrs else {},
    )
    active = _Active(record, state, caller, time.perf_counter(), service)
    return Handle(active, _current.set(active))


class step:  # noqa: N801 - used as ``with step(...)`` and ``@step(...)``
    """One step of the visit. ``with step("engine.extraction", lane="extract") as span:``; or as a
    decorator of a function or coroutine function. An exception passes through, recorded."""

    __slots__ = ("_id", "_attrs", "_handle")

    def __init__(self, step_id: str, **attrs: Any) -> None:
        self._id = step_id
        self._attrs = attrs
        self._handle: Handle | None = None

    def __enter__(self) -> SpanRecord:
        self._handle = begin(self._id, **self._attrs)
        return self._handle.record

    def __exit__(self, exc_type: Any, exc: BaseException | None, _tb: Any) -> None:
        handle = self._handle
        assert handle is not None
        handle.detach()
        handle.end(exc)

    async def __aenter__(self) -> SpanRecord:
        return self.__enter__()

    async def __aexit__(self, exc_type: Any, exc: BaseException | None, tb: Any) -> None:
        self.__exit__(exc_type, exc, tb)

    def __call__(self, fn: Callable[..., Any]) -> Callable[..., Any]:
        step_id, attrs = self._id, self._attrs
        if _is_coroutine_function(fn):

            @functools.wraps(fn)
            async def run_async(*args: Any, **kwargs: Any) -> Any:
                with step(step_id, **attrs):
                    return await fn(*args, **kwargs)

            return run_async

        @functools.wraps(fn)
        def run(*args: Any, **kwargs: Any) -> Any:
            with step(step_id, **attrs):
                return fn(*args, **kwargs)

        return run


def _is_coroutine_function(fn: Any) -> bool:
    import inspect

    return inspect.iscoroutinefunction(fn)


def set_attrs(**attrs: Any) -> None:
    """Add attributes to the current span (closed tokens and integers only)."""
    record = current()
    if record is not None:
        record.attrs.update(clean_attrs(attrs))


def record_exception(exc: BaseException) -> None:
    """An exception the current step caught and handled (an optional step that fell back): recorded on
    the step as its error, the request goes on."""
    active = _current.get()
    if active is not None:
        mark_error(active.record, active.state, exc)


def mark_status(code: str) -> None:
    """The current step ended in an error that is no exception (an HTTP status its upstream answered)."""
    active = _current.get()
    if active is not None and active.record.status != "error":
        mark_error(active.record, active.state, None, code)


def mark_error(
    record: SpanRecord, state: _TraceState | None, exc: BaseException | None, code: str | None = None
) -> None:
    """Record an error on ``record``. The first span an exception passes through is where it surfaced;
    when the trace already has an origin (an earlier failing check), the error links to it instead."""
    record.status = "error"
    if exc is not None:
        record.error_class = token(type(exc).__name__)
        record.error_code = error_code(exc)
        seen = getattr(exc, _EXC_SPAN, None)
        if seen is not None and seen != record.span_id:
            if seen not in record.links:
                record.links.append(seen)
            return
        with contextlib.suppress(AttributeError, TypeError):  # every exception class takes an attribute
            setattr(exc, _EXC_SPAN, record.span_id)
    else:
        record.error_code = token(code)
    _claim_origin(record, state)


def _claim_origin(record: SpanRecord, state: _TraceState | None) -> None:
    if state is None:
        return
    if state.origin is None:
        state.origin = record
        record.origin = True
        if record.origin_step is None:
            record.origin_step = record.step
    elif state.origin is not record and state.origin.span_id not in record.links:
        record.links.append(state.origin.span_id)


def fail_check(check: str, *, blame: str | None = None, **attrs: Any) -> SpanRecord | None:
    """A verifier failed in the current step: the first failing check of a span is kept, and the first of
    the trace makes this span its origin (``blame`` names another step to hold responsible, such as the
    caller that sent a request the contract does not know)."""
    active = _current.get()
    if active is None:
        return None
    record = active.record
    if record.check is None:
        record.check = token(check)
        record.check_at = time.time()
        if blame is not None and valid_step(blame):
            record.origin_step = blame
    if attrs:
        record.attrs.update(clean_attrs(attrs))
    _claim_origin(record, active.state)
    logger.warning(
        "step_check_failed step=%s check=%s blame=%s trace_id=%s",
        record.step,
        record.check,
        record.origin_step or record.step,
        record.trace_id,
    )
    return record


def note_passed() -> None:
    record = current()
    if record is not None:
        record.attrs["checks"] = int(record.attrs.get("checks", 0)) + 1


def finish(record: SpanRecord) -> None:
    if record.failed and record.fingerprint is None:
        record.fingerprint = fingerprint(
            record.origin_step or record.step, record.error_class, record.check, record.error_code
        )
    _recorder.emit(record)


def ingest(records: Iterable[SpanRecord]) -> int:
    """Spans another process recorded for this trace (its response header): emitted here, and an origin
    among them becomes the trace's origin when this process has none yet."""
    active = _current.get()
    state = active.state if active is not None else None
    n = 0
    for record in records:
        if state is not None:
            if record.origin and state.origin is None:
                state.origin = record
            elif record.origin and state.origin is not record:
                record.origin = False
                record.links.append(state.origin.span_id)  # type: ignore[union-attr]
        _recorder.emit(record)
        n += 1
    return n


# ── the response header (spans back to the caller) ──────────────────────────────────────────────────


def encode_header(records: Iterable[SpanRecord]) -> str:
    """At most :data:`HEADER_MAX_SPANS` spans in at most :data:`HEADER_MAX_BYTES` bytes: the failed ones
    first, then the rest newest last. base64url JSON (header values are ASCII)."""
    items = list(records)
    failed = [r for r in items if r.failed]
    kept = (failed + [r for r in items if not r.failed])[:HEADER_MAX_SPANS]
    order = {id(r): i for i, r in enumerate(items)}
    kept.sort(key=lambda r: order[id(r)])
    while kept:
        raw = json.dumps([r.as_dict() for r in kept], separators=(",", ":")).encode()
        text = base64.urlsafe_b64encode(raw).decode().rstrip("=")
        if len(text) <= HEADER_MAX_BYTES:
            return text
        ok = [r for r in kept if not r.failed]
        kept.remove(ok[0] if ok else kept[0])
    return ""


def decode_header(value: str | None) -> list[SpanRecord]:
    if not value or len(value) > HEADER_MAX_BYTES:
        return []
    try:
        raw = json.loads(base64.urlsafe_b64decode(value + "=" * (-len(value) % 4)))
    except (ValueError, TypeError):
        return []
    if not isinstance(raw, list):
        return []
    out = [SpanRecord.from_dict(item) for item in raw[:HEADER_MAX_SPANS] if isinstance(item, Mapping)]
    return [r for r in out if r is not None]


def collected_header() -> str:
    bucket = _collector.get()
    return encode_header(bucket) if bucket else ""
