"""The browser's clock for ``onvizitctl auth clock-offset --from-browser`` (a server without NTP).

The command writes ``{"token_sha256", "expires_at"}`` to ``var/run/clock-probe.json`` and prints a link
to the admin panel's sign-in page that carries the token. The page posts the browser's UTC time once;
this module checks the token against its hash, refuses an expired or used one, and adds
``{"browser_time_ms", "server_time_ms"}`` to the same file for the command to read. Nothing is applied
here: root confirms the measured offset at the terminal.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
from datetime import datetime
from pathlib import Path


def record(path: str, token: str, browser_time_ms: int, now: datetime) -> bool:
    """True when ``token`` was the open probe's and the times are now written; False otherwise."""
    if not path:
        return False
    target = Path(path)
    try:
        doc = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(doc, dict) or "browser_time_ms" in doc:
        return False  # used once already
    expected = doc.get("token_sha256")
    expires = doc.get("expires_at")
    if not isinstance(expected, str) or not isinstance(expires, int | float):
        return False
    if not hmac.compare_digest(hashlib.sha256(token.encode()).hexdigest(), expected):
        return False
    server_ms = int(now.timestamp() * 1000)
    if server_ms > int(expires * 1000):
        return False
    doc.update({"browser_time_ms": browser_time_ms, "server_time_ms": server_ms})
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(json.dumps(doc), encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, target)
    return True
