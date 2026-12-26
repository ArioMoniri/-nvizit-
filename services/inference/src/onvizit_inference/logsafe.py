"""Keeps the text of an error out of the web server's own log lines.

A request to this service carries the patient's words and the list of name and protocol strings to
remove. When a request fails with an error nobody handled, the framework answers 500 and raises the
error again; the web server then logs it, message and traceback, through handlers of its own. The
filter here leaves where the error happened and what kind it was, and drops what it said.

The api and metrics services use the filter of the shared observability package for the same purpose.
This service does not install that package, so it carries this small one.
"""

from __future__ import annotations

import contextlib
import logging
import sys
import traceback
from typing import Any

from onvizit_inference.pii import scrub

REMOVED = "[REDACTED]"

# Loggers of the web server that keep handlers of their own. Not "uvicorn.access": the access log is
# off in every launch command (scripts/tests/test_access_logs.py).
SERVER_LOGGERS = ("uvicorn", "uvicorn.error")


def _chain(exc: BaseException | None) -> list[BaseException]:
    """The error and the errors it came from, oldest first."""
    out: list[BaseException] = []
    seen: set[int] = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        out.append(exc)
        exc = exc.__cause__ or (None if exc.__suppress_context__ else exc.__context__)
    return out[::-1]


def safe_traceback(exc: BaseException | None) -> str:
    """Frame locations and error types only; messages and source lines are never included."""
    parts = []
    for one in _chain(exc):
        frames = "".join(
            f'  File "{f.filename}", line {f.lineno}, in {f.name}\n'
            for f in traceback.extract_tb(one.__traceback__)
        )
        parts.append(f"Traceback (most recent call last):\n{frames}{type(one).__name__}: {REMOVED}")
    return "\n\n".join(parts) or f"Exception: {REMOVED}"


class ServerLogFilter(logging.Filter):
    """Redacts the rendered message and replaces an error's text with its type and frames."""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except (TypeError, ValueError):
            message = str(record.msg)
        record.msg = scrub(message).text
        record.args = None
        # The server's coloured copy of the message, which its formatter prefers on a terminal.
        vars(record).pop("color_message", None)
        if record.exc_info:
            exc = record.exc_info[1] if isinstance(record.exc_info, tuple) else None
            record.exc_text = safe_traceback(exc)
            record.exc_info = None
        elif record.exc_text:
            record.exc_text = f"Exception: {REMOVED}"
        if record.stack_info:
            record.stack_info = None
        return True


def filter_server_logs() -> None:
    """Put the filter on the web server's own handlers. Safe to call more than once."""
    for name in SERVER_LOGGERS:
        for handler in logging.getLogger(name).handlers:
            if not any(isinstance(f, ServerLogFilter) for f in handler.filters):
                handler.addFilter(ServerLogFilter())


#: The structured fields an application log line may carry (closed words and numbers, never text).
FIELDS = (
    "lane",
    "json_mode",
    "from_mode",
    "to_mode",
    "http_status",
    "error",
    "latency_ms",
    "attempts",
    "outcome",
    "pointer",
    "keyword",
    "codes",
    "file",
    "path",
    "exception",
    "kept",
    "total",
    "late",
    "chunks",
    "keys",
    "side",
    "kind",
    "deleted",
    "visits",
    "completion_tokens",
    "finish_reason",
    "max_tokens",
    "count",
    "window_s",
    "provider",
    "target",
)
APP_LOGGER = "onvizit.inference"
#: The modules' own loggers (``logging.getLogger(__name__)``: runtime settings, connections, media, ops
#: sync, provider keys, …). Outside ``onvizit.inference``, their lines used to reach Python's last-resort
#: handler: warnings only, with no time, level or fields and no redacting filter, and INFO never.
MODULE_LOGGER = "onvizit_inference"
LOGGERS = (APP_LOGGER, MODULE_LOGGER)
_MARK = "_onvizit_inference_handler"


class FieldsFormatter(logging.Formatter):
    """``time LEVEL logger event key=value …`` with the :data:`FIELDS` a record carries."""

    def __init__(self) -> None:
        super().__init__("%(asctime)s %(levelname)s %(name)s %(message)s")

    def format(self, record: logging.LogRecord) -> str:
        line = super().format(record)
        extra = " ".join(
            f"{name}={getattr(record, name)}" for name in FIELDS if getattr(record, name, None) is not None
        )
        return f"{line} {extra}" if extra else line


class AppLogHandler(logging.StreamHandler):  # type: ignore[type-arg]
    """stderr as it is when a line is written (never a stream kept from start), through
    :class:`ServerLogFilter` applied to a copy of each record, so other handlers (a capture, the PHI canary
    gate) get the record as the code wrote it. A line that cannot be written is dropped with a fixed notice:
    logging's own error report prints the exception being handled, message and all."""

    def __init__(self) -> None:
        super().__init__(sys.stderr)
        self.setFormatter(FieldsFormatter())
        self.addFilter(ServerLogFilter())

    @property  # type: ignore[override]
    def stream(self) -> Any:
        return sys.stderr

    @stream.setter
    def stream(self, _value: Any) -> None:
        return

    def handle(self, record: logging.LogRecord) -> bool:
        return super().handle(logging.makeLogRecord(dict(vars(record))))

    def handleError(self, record: logging.LogRecord) -> None:  # noqa: N802 - the logging hook
        # A failed write must never re-raise, and never print the record (it can hold the patient's words).
        with contextlib.suppress(Exception):
            sys.stderr.write(f"logging error: a line of {record.name} was not written\n")


def configure_app_logging(level: int = logging.INFO) -> None:
    """The application's own lines (``onvizit.inference.*`` and the modules' ``onvizit_inference.*``: a model
    call, a render, an endpoint applied) on stderr,
    which ``onvizitctl run`` keeps in var/log/inference.log. uvicorn configures only its own loggers, so
    without this they were never written. Through the redacting filter, on a copy; added once."""
    for name in LOGGERS:
        logger = logging.getLogger(name)
        if any(getattr(h, _MARK, False) for h in logger.handlers):
            continue
        handler = AppLogHandler()
        setattr(handler, _MARK, True)
        logger.addHandler(handler)
        if logger.level == logging.NOTSET or logger.level > level:
            logger.setLevel(level)
