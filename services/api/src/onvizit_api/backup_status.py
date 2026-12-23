"""The admin panel's backup view (owner decision 186): how the last scheduled database backup went, where its
copy off this server goes, and how that copy went.

``onvizitctl`` takes the backups (``packages/ctl``, ``onvizit_ctl.backups``) and writes how the last round
went to ``var/backups/last.json`` (``ONVIZIT_BACKUP_DIR``). That file holds times, sizes, counts and codes
only; this module passes on the fields it knows, of the types it expects, and nothing else. The copy folder
is the runtime setting ``backup.copy_to``; empty (the default) means no copy: the dumps stay on this server.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from pathlib import Path
from typing import Any

STATE_FILE = "last.json"
COPY_KEY = "backup.copy_to"
_TEXT = {"status", "attempted_at", "ok_at", "file", "copied", "copy_source", "reason"}
_NUMBER = {"bytes", "tables", "kept", "seconds"}
_STAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
_FILE = re.compile(r"^onvizit-\d{8}T\d{6}Z\.dump$")
_COPIED = re.compile(r"^(ok|off|failed:[A-Za-z_]{1,48})$")
_SOURCES = ("settings", "file", "none")


def _clean(doc: Mapping[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for key in _TEXT:
        value = doc.get(key)
        if isinstance(value, str):
            out[key] = value[:200]
    for key in _NUMBER:
        value = doc.get(key)
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            out[key] = value
    if out.get("status") not in ("ok", "failed"):
        return {}
    for key in ("attempted_at", "ok_at"):
        if key in out and not _STAMP.match(out[key]):
            del out[key]
    if "file" in out and not _FILE.match(out["file"]):
        del out["file"]
    if "copied" in out and not _COPIED.match(out["copied"]):
        out["copied"] = "failed:unknown"
    if out.get("copy_source") not in _SOURCES:
        out.pop("copy_source", None)
    return out


def last_round(backup_dir: str) -> dict[str, Any] | None:
    """The last round as ``last.json`` has it, cleaned; None when there is none (yet) or it cannot be read."""
    if not backup_dir:
        return None
    try:
        doc = json.loads((Path(backup_dir) / STATE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(doc, dict):
        return None
    return _clean(doc) or None


def _copy_result(last: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """The last copy: ``ok``, ``failed`` (with the code) or ``off``, and the round it belongs to."""
    if not last or last.get("status") != "ok" or "copied" not in last:
        return None
    copied = str(last["copied"])
    result, _, code = copied.partition(":")
    return {
        "result": result,
        "code": code or None,
        "at": last.get("ok_at"),
        "source": last.get("copy_source"),
    }


def view(backup_dir: str, values: Mapping[str, Any], changed: tuple[str, ...]) -> dict[str, Any]:
    """What the backup view shows. ``values`` and ``changed`` come from the settings snapshot."""
    last = last_round(backup_dir)
    folder = values.get(COPY_KEY, "")
    return {
        "available": bool(backup_dir),
        "last": last,
        "copy_to": {"value": folder if isinstance(folder, str) else "", "set": COPY_KEY in changed},
        "copy": _copy_result(last),
    }
