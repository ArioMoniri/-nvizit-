"""The simulator log (``onvizit.sim-log/2``): what the booth asked, what the persona did, what the row showed.

A log holds no TC number, appointment id, session id or cookie: each is replaced by a short reference
that is stable inside one run only. Prompt and reply texts of the synthetic persona stay in the log for
the review panel; reports are built from numbers alone.

Event kinds (field ``k``):

========== =========================================================================================
lookup     ``status``, ``appointments`` (count)
payload    one patient-facing answer: ``endpoint``, ``keys`` (sorted key paths), ``tc_echoed``,
           ``context_echoed``
verify     ``shown`` (field names on the verification screen), ``accepted``
reject     the persona said "this is not me"
session    ``session``, ``appointment``, ``department_code``, ``on_existing``
screen     ``session``, ``screen``
prompt     ``session``, ``item_id``, ``source`` (signed | followup), ``kind``, ``text``, ``told``
           (None | story | followup | context | edit), ``replay`` (the patient asked to hear it again)
reply      ``session``, ``item_id``, ``value``, ``via`` (tap | typed | voice), ``intent``, ``text``
rows       ``session``, ``scope`` (own | rejected_identity), ``rows``: the pre-visit rows of the typed
           number for today, each ``appointment``, ``session``, ``status``, ``revision``, ``red``,
           ``fp``; ``rows`` is None when no row reader is configured
followups  ``session``, ``budget``, ``rejected``, ``items``: ``id``, ``guard``, ``stored``, ``ordinal``
confirm    the end check of told facts: ``session``, ``facts``, ``rejected``
story      ``session``, ``sentences``, ``uncited``, ``planted``, ``caught``, ``approved``
done       ``session``, ``marked``
error      ``where``, ``status``, ``code``
========== =========================================================================================
"""

from __future__ import annotations

import hashlib
import secrets
import threading
from typing import Any

SCHEMA = "onvizit.sim-log/2"


def key_paths(payload: Any, prefix: str = "") -> list[str]:
    """Sorted key paths of a JSON value; list positions collapse to ``[]`` and values are dropped."""
    found: set[str] = set()

    def walk(node: Any, path: str) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                child = f"{path}.{key}" if path else str(key)
                if isinstance(value, dict | list) and value:
                    walk(value, child)
                else:
                    found.add(child + ("[]" if isinstance(value, list) else ""))
        elif isinstance(node, list):
            leaf = True
            for value in node:
                if isinstance(value, dict | list):
                    leaf = False
                    walk(value, path + "[]")
            if leaf:
                found.add(path + "[]")

    walk(payload, prefix)
    return sorted(found)


def strings(payload: Any) -> list[str]:
    """Every string value (and key) in a JSON value."""
    if isinstance(payload, str):
        return [payload]
    if isinstance(payload, dict):
        return [s for k, v in payload.items() for s in (str(k), *strings(v))]
    if isinstance(payload, list):
        return [s for v in payload for s in strings(v)]
    return []


class Refs:
    """Short references for identifiers that must not be written down. Salted per run."""

    def __init__(self, salt: bytes | None = None) -> None:
        self.salt = salt or secrets.token_bytes(16)

    def ref(self, prefix: str, value: str | None) -> str | None:
        if value is None:
            return None
        return f"{prefix}-{hashlib.sha256(self.salt + value.encode()).hexdigest()[:10]}"


class LogWriter:
    """Collects the events of one persona run."""

    def __init__(
        self, *, persona: str, mode: str, round_id: str, followup_budget: int, flow: int = 2
    ) -> None:
        self.refs = Refs()
        self._lock = threading.Lock()
        self.doc: dict[str, Any] = {
            "schema": SCHEMA,
            "flow": flow,
            "persona": persona,
            "mode": mode,
            "round": round_id,
            "followup_budget": followup_budget,
            "events": [],
        }

    @classmethod
    def resume(cls, doc: dict[str, Any], salt: bytes) -> LogWriter:
        """Continue a log between two ``simctl agent`` steps."""
        writer = cls(persona=doc["persona"], mode=doc["mode"], round_id=doc["round"], followup_budget=0)
        writer.refs = Refs(salt)
        writer.doc = doc
        return writer

    def add(self, k: str, /, **fields: Any) -> dict[str, Any]:
        event = {"k": k, **fields}
        with self._lock:
            self.doc["events"].append(event)
        return event
