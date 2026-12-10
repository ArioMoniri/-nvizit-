from __future__ import annotations

from eventlog import Log

from onvizit_protocols import chain_hashes, verify_chain


def test_chain_verifies_and_detects_tampering() -> None:
    events = Log().start().answer("severity", 3).events
    hashes = chain_hashes(events)
    assert len(hashes) == len(events) and len(set(hashes)) == len(hashes)
    assert verify_chain(events, hashes)
    tampered = [dict(e) for e in events]
    tampered[-1]["value"] = 9
    assert not verify_chain(tampered, hashes)
    assert not verify_chain(events[:-1], hashes)
    assert not verify_chain(list(reversed(events)), hashes)


def test_chain_is_key_order_independent_and_seeded() -> None:
    events = Log().start().events
    reordered = [dict(reversed(list(e.items()))) for e in events]
    assert chain_hashes(reordered) == chain_hashes(events)
    assert chain_hashes(events, genesis="x" * 64) != chain_hashes(events)
