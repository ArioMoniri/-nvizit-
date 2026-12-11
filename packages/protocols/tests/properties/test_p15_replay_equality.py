"""P15: replaying the event log yields identical state, triage and summary; hash chains verify."""

from __future__ import annotations

import json
import random

from hypothesis.stateful import invariant, precondition

from onvizit_protocols import chain_hashes, verify_chain
from properties.machine import ENGINE, SessionMachine
from properties.settings import MACHINE


class P15Machine(SessionMachine):
    @precondition(lambda self: self.pack is not None)
    @invariant()
    def replay_is_pure(self) -> None:
        events = json.loads(json.dumps(self.events))
        again = ENGINE.replay(events)
        assert again == self.state
        shuffled = list(events)
        random.Random(len(events)).shuffle(shuffled)
        assert ENGINE.replay(shuffled) == self.state
        assert ENGINE.patient_summary(again) == ENGINE.patient_summary(self.state)
        # The patient's live "collected information" panel is a function of the log too.
        assert ENGINE.collected(again) == ENGINE.collected(self.state)

    @precondition(lambda self: self.pack is not None)
    @invariant()
    def triage_is_language_blind(self) -> None:
        """Triage, flow and answers depend on ids and codes only: the same log in another session
        language yields the same clinical state."""
        for lang in ("en", "ar", "ru"):
            events = json.loads(json.dumps(self.events))
            events[0]["language"] = lang
            other = ENGINE.replay(events)
            assert other.language == lang
            for field in ("screen", "triage", "eligible", "active_items", "answers", "skipped", "stop"):
                assert getattr(other, field) == getattr(self.state, field), (lang, field)
            assert (other.red or {}).get("script_id") == (self.state.red or {}).get("script_id")
            assert (other.question or {}).get("item_id") == (self.state.question or {}).get("item_id")

    @precondition(lambda self: len(self.events) > 1)
    @invariant()
    def chain_detects_tampering(self) -> None:
        hashes = chain_hashes(self.events)
        assert verify_chain(self.events, hashes)
        tampered = [dict(e) for e in self.events]
        victim = len(tampered) // 2
        tampered[victim]["at"] = "1999-01-01T00:00:00Z"
        assert not verify_chain(tampered, hashes)


TestP15Machine = P15Machine.TestCase
TestP15Machine.settings = MACHINE
