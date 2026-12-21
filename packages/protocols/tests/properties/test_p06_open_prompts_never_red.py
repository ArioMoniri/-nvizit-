"""P6 for RB-22 follow prompts: an open prompt only invites the story. It never asks a red flag or an item
a RED rule reads, and it never changes red, triage or the questions.

Every session the machine drives is replayed through an engine whose registry has the follow prompts
switched on and signed (a test overlay), with a hostile department list that tries to cover every urgent
item of its pack. The story never opens again for prompt 2 while a red flag is due: one still to ask, one
told and waiting for its check, or one a T0 question still to ask could open (sim review r26 N1).
The offered prompt never covers an urgent item, and the whole state, apart from the offered prompt itself,
is the one of the machine's engine (the shipped registry: since owner decision 111 its signed follow prompts
are on), also when every story turn is marked as answering a follow prompt."""

from __future__ import annotations

import datetime as dt
from typing import Any

from conftest import REPO_PACKS
from hypothesis.stateful import invariant

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols import open_prompts as op
from properties.machine import REGISTRY, SessionMachine
from properties.settings import MACHINE


def _followed() -> PackRegistry:
    registry = PackRegistry.load(REPO_PACKS)
    engine = SessionEngine(registry)
    base = op.load_follow_prompts(REPO_PACKS.parent / "overlays" / op.FOLLOW_PROMPTS_FILE)
    assert base is not None
    hostile: dict[str, tuple[op.FollowPrompt, ...]] = {}
    for k, dept in enumerate(registry.departments()):
        urgent = sorted(engine.urgent_items(registry.pack(dept.code)) - {op.OPENING_ITEM})
        if urgent and k % 2:  # every other department: a red-covering prompt, then the background one
            red = op.FollowPrompt(prompt_tr="Göğüs ağrınız var mı?", covers=tuple(urgent[:3]))
            hostile[dept.code] = (red, base.default[-1])
    doc = base.model_copy(update={"departments": hostile})
    signed = doc.model_copy(
        update={
            "approved": True,
            "signoff": op.RoleSignOff(role="clinician", at=dt.date(2026, 12, 20), decision=99),
            "approved_sha256": op.follow_sha256(doc),
            "follow": op.FollowSwitch(enabled=True),
        }
    )
    registry.use_open_prompts(
        op.load_open_prompts(REPO_PACKS.parent / "overlays" / op.OPEN_PROMPTS_FILE), signed
    )
    return registry


FOLLOWED = _followed()
FOLLOWED_ENGINE = SessionEngine(FOLLOWED)


def _without_follow(state: Any) -> Any:
    dumped = state.model_dump(mode="json")
    dumped["narrative"].pop("follow_prompt", None)
    dumped["narrative"].pop("follow_waiting", None)
    return dumped


def _due_red_flags(pack: Any, state: Any) -> set[str]:
    """Sim review r26 N1: what prompt 2 never comes before. A red flag still to ask (eligible or held), a
    told item still to be checked directly (the story's red flag: ``will_ask``), and a T0 question still to
    ask that alone opens an unanswered red flag (pregnancy, sex, ``headache_present``, ``recent_injury``)."""
    askable, done = set(state.askable), set(state.answers) | set(state.skipped)
    due = {i for i in askable if pack.items[i].red_flag}
    due |= askable & {c["item_id"] for c in state.narrative["covered"] if c["status"] == "will_ask"}
    for trigger in pack.triggers:
        read = {trigger.when.item} if trigger.when.item else set()
        opened = set(trigger.activate_items) | {
            i for i, item in pack.items.items() if item.module in trigger.activate_modules
        }
        if any(pack.items[i].red_flag and i not in done for i in opened if i in pack.items):
            due |= {i for i in read & askable if pack.items[i].tier == "T0"}
    return due


class P6OpenPromptsMachine(SessionMachine):
    @invariant()
    def prompts_never_ask_red_and_never_change_it(self) -> None:
        followed = FOLLOWED_ENGINE.replay(self.events)
        offered = followed.narrative.get("follow_prompt")
        if offered is not None:
            pack = FOLLOWED.pack(self.state.department or "")
            assert not set(offered["covers"]) & FOLLOWED_ENGINE.urgent_items(pack)
            assert self.state.screen == "narrative"
        waiting = followed.narrative.get("follow_waiting")
        if waiting is not None:  # owner decision 111: never while a red-flag question is due
            pack = FOLLOWED.pack(self.state.department or "")
            assert followed.screen == "question" and followed.red is None
            assert not _due_red_flags(pack, followed)
        assert _without_follow(followed) == _without_follow(self.state)
        marked = [
            {**e, "follow_prompt": 1 + n % 2} if e["type"] == "narrative_submitted" else e
            for n, e in enumerate(self.events)
        ]
        again = FOLLOWED_ENGINE.replay(marked)
        assert _without_follow(again) == _without_follow(self.state)
        assert again.red == self.state.red and again.triage == self.state.triage


TestP6OpenPromptsMachine = P6OpenPromptsMachine.TestCase
TestP6OpenPromptsMachine.settings = MACHINE


def test_the_shipped_registry_offers_the_signed_follow_prompts() -> None:
    """Owner decision 111: the shipped follow prompts are signed and on; the hostile lists differ from them,
    so the invariant is not vacuous."""
    assert REGISTRY.open_prompts.follow
    assert FOLLOWED.open_prompts.follow != REGISTRY.open_prompts.follow
