"""Application logging of the api process: the ``onvizit.*`` loggers at INFO (``ONVIZIT_LOG_LEVELS``).

uvicorn configures its own loggers only, so without this the application's INFO lines (why a sign-in step
failed, for example) never reached ``var/log/api.log`` under ``onvizitctl run``. Every line goes through
the redacting filter (no codes, secrets or patient data are logged in the first place).
``ONVIZIT_LOG_LEVELS`` is ``logger=LEVEL`` pairs, comma separated (``onvizit=INFO,onvizit.local_auth=DEBUG``);
on the pod it is ``[logging] levels`` of the bootstrap file, set with ``onvizitctl log-level``.
"""

from __future__ import annotations

import logging
import re
import sys

from onvizit_obs.redaction import PiiLogFilter

DEFAULT = "onvizit=INFO"
LEVELS = ("DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL")
_NAME = re.compile(r"^[a-z][a-z0-9_]*(\.[a-z0-9_]+)*$")
_MARK = "_onvizit_app_handler"


def parse(text: str) -> dict[str, str]:
    """``logger=LEVEL`` pairs; a bad pair raises ValueError (names are ``onvizit`` and below)."""
    found: dict[str, str] = {}
    for part in (p.strip() for p in (text or "").split(",")):
        if not part:
            continue
        name, _, level = part.partition("=")
        name, level = name.strip(), level.strip().upper()
        if (
            not _NAME.match(name)
            or not (name == "onvizit" or name.startswith("onvizit."))
            or level not in LEVELS
        ):
            raise ValueError(f"log level {part!r}: expected onvizit[.name]=DEBUG|INFO|WARNING|ERROR|CRITICAL")
        found[name] = level
    return found


class RedactingHandler(logging.StreamHandler):  # type: ignore[type-arg]
    """stderr through the redacting filter, applied to a copy of each record: the record other handlers
    get (a capture, the PHI canary gate) stays as the code wrote it."""

    def __init__(self) -> None:
        super().__init__(sys.stderr)
        self.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
        self.addFilter(PiiLogFilter())

    def handle(self, record: logging.LogRecord) -> bool:
        return super().handle(logging.makeLogRecord(dict(vars(record))))


def configure(levels: str = DEFAULT, *, force: bool = False) -> dict[str, str]:
    """In a server process whose root logger has no handler yet (uvicorn configures only its own): adds
    the redacting stderr handler and sets the ``onvizit.*`` levels. Where handlers are there already (a
    test run, a capture) nothing is replaced, filtered or made quieter, unless ``force``."""
    parsed = {**parse(DEFAULT), **parse(levels)}
    root = logging.getLogger()
    if any(getattr(h, _MARK, False) for h in root.handlers):
        installed = True
    elif not root.handlers:
        handler = RedactingHandler()
        setattr(handler, _MARK, True)
        root.addHandler(handler)
        installed = True
    else:
        installed = False
    if installed or force:
        for name, level in parsed.items():
            logging.getLogger(name).setLevel(level)
    return parsed
