"""Signed limits of the opening narrative (``content/interview/narrative.yaml``).

The narrative ends when the patient says they are done, after ``max_turns`` turns or after
``time_cap_s`` seconds, whichever comes first. Both numbers are :class:`~.dsl.Signed` values like the
pack budgets; their sign-off record is ``content/interview/SIGNOFF.md`` (same table format as the
pack record, key ``narrative``). The API writes the limits in force into the first
``narrative_submitted`` event, so a log replays the same whatever the file says later (P15).
"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import yaml
from pydantic import field_validator

from .dsl import Signed, _Strict
from .signoff import read_signoff_record

__all__ = ["POLICY_KEY", "NarrativePolicy", "PolicySignoff", "load_narrative_policy", "read_policy_signoff"]

#: Row key of the policy in its SIGNOFF.md tables.
POLICY_KEY = "narrative"


class NarrativePolicy(_Strict):
    max_turns: Signed
    time_cap_s: Signed

    @field_validator("max_turns", "time_cap_s")
    @classmethod
    def _positive_whole(cls, v: Signed) -> Signed:
        if not isinstance(v.value, int) or isinstance(v.value, bool) or v.value < 1:
            raise ValueError("narrative limits are whole numbers of at least 1")
        return v

    @property
    def signed(self) -> bool:
        return self.max_turns.signed and self.time_cap_s.signed

    def limits(self) -> dict[str, int]:
        """The values written into the first ``narrative_submitted`` event."""
        return {"max_turns": int(self.max_turns.value), "time_cap_s": int(self.time_cap_s.value)}

    @property
    def hash(self) -> str:
        """SHA-256 of the numbers (not of the sign-off record), as listed in SIGNOFF.md."""
        body = json.dumps(self.limits(), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(body.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class PolicySignoff:
    signed: frozenset[str]
    pending: frozenset[str]


def load_narrative_policy(path: Path) -> NarrativePolicy:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"{path.name}: expected a mapping")
    return NarrativePolicy.model_validate(data)


def read_policy_signoff(path: Path) -> PolicySignoff:
    record = read_signoff_record(path)
    return PolicySignoff(
        signed=record.signed.get(POLICY_KEY, frozenset()),
        pending=record.pending.get(POLICY_KEY, frozenset()),
    )
