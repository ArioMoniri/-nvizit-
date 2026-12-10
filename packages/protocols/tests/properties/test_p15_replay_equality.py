"""P15: replaying the event log yields identical state, triage and summary; hash chains verify."""

from __future__ import annotations

import json
import random

from hypothesis.stateful import invariant, precondition
from properties.machine import ENGINE, SessionMachine
from properties.settings import MACHINE

from onvizit_protocols import chain_hashes, verify_chain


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
        assert ENGINE.clinician_note(again) == ENGINE.clinician_note(self.state)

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
