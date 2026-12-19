"""PII redaction for spans and logs.

Only identifiers and codes leave a process. Attribute keys must be on an allow-list and string
values must look like an id or code; everything else is dropped or replaced by ``[redacted]``.
Free text additionally passes through regexes for TC kimlik numbers, phone numbers, e-mail
addresses and name-like capitalised word sequences.
"""

from __future__ import annotations

import logging
import re
import traceback
from collections.abc import Mapping, Sequence
from types import TracebackType
from typing import Any

from opentelemetry.context import Context
from opentelemetry.sdk.trace import Event, ReadableSpan, Span, SpanProcessor
from opentelemetry.trace import Link, Status

REDACTED = "[redacted]"

_TC_KIMLIK = re.compile(r"(?<![\w-])[1-9]\d{10}(?![\w-])")
_PHONE = re.compile(
    r"(?<![\w-])(?:\+?90[\s.-]?)?\(?0?[2-5]\d{2}\)?[\s.-]?\d{3}[\s.-]?\d{2}[\s.-]?\d{2}(?![\w-])"
)
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_UPPER = "A-ZÇĞİÖŞÜÂÎÛ"
_LOWER = "a-zçğıöşüâîû"
_NAME_LIKE = re.compile(rf"\b[{_UPPER}][{_LOWER}]+(?:\s+[{_UPPER}][{_LOWER}]+)+\b")
_ID_VALUE = re.compile(r"^[A-Za-z0-9_.:/{}\-]{0,128}$")

ALLOWED_KEYS: frozenset[str] = frozenset(
    {
        "session_id",
        "event_id",
        "run_id",
        "item_id",
        "fact_id",
        "recording_id",
        "signed_document_id",
        "error_id",
        "request_id",
        "trace_id",
        "span_id",
        "action_id",
        "key_id",
        "user_id",
        "subject_id",
        "lane",
        "model_id",
        "model_version",
        "provider",
        "screen",
        "department",
        "mode",
        "level",
        "triage_level",
        "status",
        "outcome",
        "kind",
        "type",
        "event_type",
        "code",
        "reason",
        "realm",
        "role",
        "scope",
        "seq",
        "count",
        "latency_ms",
        "duration_ms",
        "chosen_by",
        "schema_valid",
        "fallback",
        "route",
        "method",
        "operation",
        "table",
        "http.method",
        "http.route",
        "http.status_code",
        "http.scheme",
        "http.flavor",
        "http.request.method",
        "http.response.status_code",
        "url.scheme",
        "network.protocol.version",
        "server.port",
        "db.system",
        "db.operation",
        "db.operation.name",
        "db.system.name",
        "rpc.system",
        "rpc.service",
        "rpc.method",
        "exception.type",
        "error.type",
        "service.name",
        "service.version",
        "deployment.environment",
        "otel.status_code",
        "otel.scope.name",
        "otel.scope.version",
        "code.function",
        "code.namespace",
        "code.lineno",
        "thread.id",
        "thread.name",
    }
)
_ALLOWED_SUFFIXES = ("_id", "_code", "_count", "_ms", "_total")


def redact_text(text: str) -> str:
    """Replace identifier-like and name-like substrings in free text."""
    out = _EMAIL.sub(REDACTED, text)
    out = _TC_KIMLIK.sub(REDACTED, out)
    out = _PHONE.sub(REDACTED, out)
    return _NAME_LIKE.sub(REDACTED, out)


def is_allowed_key(key: str) -> bool:
    return key in ALLOWED_KEYS or key.endswith(_ALLOWED_SUFFIXES)


def sanitize_value(value: Any) -> Any:
    if isinstance(value, bool | int | float):
        return value
    if isinstance(value, str):
        return value if _ID_VALUE.match(value) else REDACTED
    if isinstance(value, Sequence) and not isinstance(value, bytes | bytearray):
        return tuple(sanitize_value(v) for v in value)
    return REDACTED


def sanitize_attributes(attributes: Mapping[str, Any] | None) -> dict[str, Any]:
    """Keep allow-listed keys with id/code-like values; drop everything else."""
    if not attributes:
        return {}
    return {k: sanitize_value(v) for k, v in attributes.items() if is_allowed_key(k)}


def safe_traceback(exc_type: type[BaseException] | None, tb: TracebackType | None) -> str:
    """Frame locations and the exception type only; messages and source lines are never included."""
    frames = "".join(
        f'  File "{f.filename}", line {f.lineno}, in {f.name}\n' for f in traceback.extract_tb(tb)
    )
    name = exc_type.__name__ if exc_type is not None else "Exception"
    return f"Traceback (most recent call last):\n{frames}{name}: {REDACTED}"


class RedactingSpanProcessor(SpanProcessor):
    """Wraps a processor and hands it a sanitised copy of every finished span."""

    def __init__(self, delegate: SpanProcessor) -> None:
        self._delegate = delegate

    def on_start(self, span: Span, parent_context: Context | None = None) -> None:
        self._delegate.on_start(span, parent_context=parent_context)

    def on_end(self, span: ReadableSpan) -> None:
        self._delegate.on_end(redact_span(span))

    def shutdown(self) -> None:
        self._delegate.shutdown()

    def force_flush(self, timeout_millis: int = 30000) -> bool:
        return self._delegate.force_flush(timeout_millis)


def redact_span(span: ReadableSpan) -> ReadableSpan:
    events = [Event(redact_text(e.name), sanitize_attributes(e.attributes), e.timestamp) for e in span.events]
    links = [Link(link.context, sanitize_attributes(link.attributes)) for link in span.links]
    status = span.status
    if status.description:
        status = Status(status.status_code, redact_text(status.description))
    return ReadableSpan(
        name=redact_text(span.name),
        context=span.context,
        parent=span.parent,
        resource=span.resource,
        attributes=sanitize_attributes(span.attributes),
        events=events,
        links=links,
        kind=span.kind,
        status=status,
        start_time=span.start_time,
        end_time=span.end_time,
        instrumentation_scope=span.instrumentation_scope,
    )


_STANDARD_RECORD_ATTRS = frozenset(
    vars(logging.LogRecord("x", logging.INFO, "x", 0, "x", None, None)).keys()
) | {"message", "asctime", "taskName", "otelTraceID", "otelSpanID", "otelServiceName", "otelTraceSampled"}


class PiiLogFilter(logging.Filter):
    """Redacts the rendered message, drops non-allow-listed extras and strips exception messages."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except (TypeError, ValueError):
            message = str(record.msg)
        record.msg = redact_text(message)
        record.args = None
        # uvicorn's coloured copy of the message, which its formatter prefers on a terminal.
        vars(record).pop("color_message", None)
        if record.exc_info:
            exc_type, _, tb = record.exc_info
            record.exc_text = safe_traceback(exc_type, tb)
            record.exc_info = None
        elif record.exc_text:
            record.exc_text = redact_text(record.exc_text)
        for key in list(vars(record)):
            if key in _STANDARD_RECORD_ATTRS:
                continue
            value = getattr(record, key)
            setattr(record, key, sanitize_value(value) if is_allowed_key(key) else REDACTED)
        return True
