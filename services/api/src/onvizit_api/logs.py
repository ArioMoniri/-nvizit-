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


def configure(levels: str = DEFAULT) -> dict[str, str]:
    """Sets the levels and makes sure the root logger writes to stderr through the redacting filter."""
    parsed = {**parse(DEFAULT), **parse(levels)}
    root = logging.getLogger()
    if not root.handlers:
        stream = logging.StreamHandler(sys.stderr)
        stream.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
        setattr(stream, _MARK, True)
        root.addHandler(stream)
    for handler in root.handlers:
        if not any(isinstance(f, PiiLogFilter) for f in handler.filters):
            handler.addFilter(PiiLogFilter())
    for name, level in parsed.items():
        logging.getLogger(name).setLevel(level)
    return parsed
