# ruff: noqa: F811 (the gate_app fixture is imported from test_decision_gate)
"""Sim review round 8 (2026-12-12), F6 over the API with the real engine and content/packs.

P7 typed "uyku mafi. hep yorgun ben" and the story closed as a red flag after two of four turns: the
extraction read sleeplessness and fatigue as ``drowsy_confused`` "yes". A "yes" on it needs a real cue
("uykulu", "kafam karışık", ``item_vocab.YES_CUES``); a fact without one is dropped before the turn's
``facts_extracted`` (P15) and never closes the story. A real cue still does (P6).
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.conftest import client_for
from tests.test_decision_gate import events, gate_app  # noqa: F401 (fixture)
from tests.test_r7_rules_fill import at_narrative, say

pytest.importorskip("onvizit_protocols")
pytestmark = pytest.mark.integration


def fact(item_id: str, value: Any, text: str, quote: str) -> dict[str, Any]:
    start = text.index(quote)
    return {"item_id": item_id, "value": value, "spans": [{"start": start, "end": start + len(quote)}]}


P7 = "uyku mafi. hep yorgun ben"


async def test_r8_f6_sleeplessness_never_closes_the_story(gate_app, staff_headers, inference):
    app = gate_app()
    inference.extract_facts = []
    async with client_for(app) as client:
        sid = await at_narrative(client, staff_headers, "dahiliye")
        await say(client, sid, "şekerim var, çok su içiyorum")
        inference.extract_facts = [
            fact("drowsy_confused", "yes", P7, "uyku mafi"),
            fact("fatigue", "yes", P7, "hep yorgun ben"),
        ]
        state = await say(client, sid, P7)
        assert state["screen"] == "narrative", state.get("narrative")
        assert (state["narrative"] or {}).get("closed_reason") != "red_flag"
        extracted = [p for _, p in await events(app, sid, "facts_extracted")]
    told = {f["item_id"]: f["value"] for p in extracted for f in p["facts"]}
    assert "drowsy_confused" not in told
    assert told.get("fatigue") == "yes"
    assert not await events(app, sid, "narrative_finished")


async def test_r8_f6_a_real_drowsiness_cue_still_closes_the_story(gate_app, staff_headers, inference):
    text = "dünden beri çok uykulu, kafam karışık"
    app = gate_app()
    inference.extract_facts = []
    async with client_for(app) as client:
        sid = await at_narrative(client, staff_headers, "dahiliye")
        await say(client, sid, "şekerim var, çok su içiyorum")
        inference.extract_facts = [fact("drowsy_confused", "yes", text, "çok uykulu")]
        state = await say(client, sid, text)
        assert state["narrative"]["closed_reason"] == "red_flag"
        extracted = [p for _, p in await events(app, sid, "facts_extracted")]
    # Pack revision 16 (item 5): the told diabetes also implies the history list (chronic_conditions), its
    # own facts_extracted event; the cue's fact is the last one naming drowsy_confused.
    cue = [p for p in extracted if any(f["item_id"] == "drowsy_confused" for f in p["facts"])][-1]
    assert {f["item_id"]: f["value"] for f in cue["facts"]}.get("drowsy_confused") == "yes"
