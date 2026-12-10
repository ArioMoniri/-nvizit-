"""Hash chain over an event log (P15): each link is sha256(previous link + canonical event JSON)."""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from typing import Any

__all__ = ["GENESIS", "chain_hashes", "verify_chain"]

GENESIS = "0" * 64


def _canonical(event: Mapping[str, Any]) -> bytes:
    return json.dumps(event, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str).encode(
        "utf-8"
    )


def chain_hashes(events: Sequence[Mapping[str, Any]], genesis: str = GENESIS) -> list[str]:
    out: list[str] = []
    prev = genesis
    for e in events:
        prev = hashlib.sha256(prev.encode("ascii") + _canonical(e)).hexdigest()
        out.append(prev)
    return out


def verify_chain(events: Sequence[Mapping[str, Any]], hashes: Sequence[str], genesis: str = GENESIS) -> bool:
    return len(events) == len(hashes) and chain_hashes(events, genesis) == list(hashes)
