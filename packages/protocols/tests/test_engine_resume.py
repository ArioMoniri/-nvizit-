"""Issue 15 (the 10-kiosk load test): a replay resumed from the end of an earlier replay of the same events
gives exactly what a replay from the first event gives (P15), whatever order the logs come in."""

from __future__ import annotations

import copy
from typing import Any

from eventlog import Log
from test_engine import GREEN_PATH

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols import engine as engine_mod


def _visit(engine: SessionEngine) -> list[dict[str, Any]]:
    """A whole visit's log, answered from GREEN_PATH as the engine asks, with a told fact and its check."""
    values = dict(GREEN_PATH)
    log = Log().start()
    state = engine.replay(log.events)
    while state.screen == "question":
        item = engine.static_next(state)
        assert item is not None
        log.answer(item, values[item])
        state = engine.replay(log.events)
    return log.events


def test_every_prefix_resumed_is_the_replay_from_the_start(registry: PackRegistry) -> None:
    events = _visit(SessionEngine(registry))
    shared = SessionEngine(registry)
    for n in range(len(events) + 1):
        assert shared.replay(events[:n]) == SessionEngine(registry).replay(events[:n]), n
    # The same log again, and an earlier prefix after the whole log, are answered alike.
    assert shared.replay(events) == SessionEngine(registry).replay(events)
    assert shared.replay(events[:7]) == SessionEngine(registry).replay(events[:7])


def test_a_log_that_differs_in_one_event_is_not_resumed_from_the_other(registry: PackRegistry) -> None:
    events = _visit(SessionEngine(registry))
    shared = SessionEngine(registry)
    shared.replay(events)
    changed = copy.deepcopy(events)
    last = next(e for e in reversed(changed) if e["type"] == "answer_recorded")
    last["value"] = "yes" if last["value"] != "yes" else "no"
    assert shared.replay(changed) == SessionEngine(registry).replay(changed)
    # Two visits that share their opening events: each is its own.
    other = Log().start()
    other.answer("severe_bleeding", "yes")
    assert shared.replay(other.events) == SessionEngine(registry).replay(other.events)
    assert shared.replay(events) == SessionEngine(registry).replay(events)


def test_a_reloaded_pack_starts_the_replay_again(registry: PackRegistry, monkeypatch) -> None:
    events = _visit(SessionEngine(registry))
    shared = SessionEngine(registry)
    shared.replay(events[:-2])
    assert len(shared._resumes) == 1
    tokens = iter(range(1000))
    monkeypatch.setattr(SessionEngine, "_token", lambda self, acc: ("reloaded", next(tokens)))
    calls: list[int] = []
    real = SessionEngine._apply

    def counted(self: SessionEngine, acc: Any, e: Any) -> Any:
        calls.append(e.seq)
        return real(self, acc, e)

    monkeypatch.setattr(SessionEngine, "_apply", counted)
    shared.replay(events)
    assert calls[0] == 1 and len(calls) == len(events)


def test_the_kept_replays_are_bounded(registry: PackRegistry, monkeypatch) -> None:
    monkeypatch.setattr(engine_mod, "RESUME_KEEP", 3)
    events = _visit(SessionEngine(registry))
    shared = SessionEngine(registry)
    for n in range(1, 8):
        shared.replay(events[:n])
    assert len(shared._resumes) == 3
