"""The clinical sign-off record of the pack wording (content/packs/SIGNOFF.md).

Two tables matter: *Signed pack hashes* (``| `pack` | `sha256` |``) and *Pending re-signoff*
(``| `pack` | `sha256` | pending |``). A shipped pack is ``signed`` when its hash is in the first,
``pending`` when only in the second, else ``unsigned``. Production serves signed packs only.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path

__all__ = ["SignoffRecord", "read_signoff_record", "wording_status"]

_ROW = re.compile(r"^\| `([a-z_]+)` \| `([0-9a-f]{64})` \|")
_HEADING = re.compile(r"^##\s+(.*)$")


@dataclass(frozen=True)
class SignoffRecord:
    signed: Mapping[str, frozenset[str]] = field(default_factory=dict)
    pending: Mapping[str, frozenset[str]] = field(default_factory=dict)


def read_signoff_record(path: Path) -> SignoffRecord:
    """Parse SIGNOFF.md; a missing file is an empty record (nothing signed)."""
    if not path.is_file():
        return SignoffRecord()
    signed: dict[str, set[str]] = {}
    pending: dict[str, set[str]] = {}
    target: dict[str, set[str]] | None = None
    for line in path.read_text(encoding="utf-8").splitlines():
        heading = _HEADING.match(line)
        if heading:
            title = heading.group(1).strip().lower()
            target = {"signed": signed, "pending": pending}.get(title.split()[0] if title else "")
            continue
        row = _ROW.match(line)
        if row and target is not None:
            target.setdefault(row.group(1), set()).add(row.group(2))
    return SignoffRecord(
        signed={k: frozenset(v) for k, v in signed.items()},
        pending={k: frozenset(v) for k, v in pending.items()},
    )


def wording_status(hashes: Mapping[str, str], record: SignoffRecord) -> dict[str, str]:
    """Department code → ``signed`` | ``pending`` | ``unsigned`` for the shipped pack hashes."""
    out: dict[str, str] = {}
    for code, digest in sorted(hashes.items()):
        if digest in record.signed.get(code, frozenset()):
            out[code] = "signed"
        elif digest in record.pending.get(code, frozenset()):
            out[code] = "pending"
        else:
            out[code] = "unsigned"
    return out
