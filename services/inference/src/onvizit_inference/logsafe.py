"""Keeps the text of an error out of the web server's own log lines.

A request to this service carries the patient's words and the list of name and protocol strings to
remove. When a request fails with an error nobody handled, the framework answers 500 and raises the
error again; the web server then logs it, message and traceback, through handlers of its own. The
filter here leaves where the error happened and what kind it was, and drops what it said.

The api and metrics services use the filter of the shared observability package for the same purpose.
This service does not install that package, so it carries this small one.
"""

from __future__ import annotations

import logging
import traceback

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
)
APP_LOGGER = "onvizit.inference"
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


def configure_app_logging(level: int = logging.INFO) -> None:
    """The application's own lines (``onvizit.inference.*``: a model call, an endpoint applied) on stderr,
    which ``onvizitctl run`` keeps in var/log/inference.log. uvicorn configures only its own loggers, so
    without this they were never written. Through the redacting filter; added once."""
    logger = logging.getLogger(APP_LOGGER)
    if any(getattr(h, _MARK, False) for h in logger.handlers):
        return
    handler = logging.StreamHandler()
    handler.setFormatter(FieldsFormatter())
    handler.addFilter(ServerLogFilter())
    setattr(handler, _MARK, True)
    logger.addHandler(handler)
    if logger.level == logging.NOTSET or logger.level > level:
        logger.setLevel(level)
