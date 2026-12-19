"""Simulation round 22 (rules only) over the API with the real engine, content/packs and decision tables:
the story reader's cue matching.

- C1: a son writing for his 88-year-old mother "2 gundur sacmaliyo, bizi tanimiyo gibi bazen" (P8). The
  signed dahiliye confusion cues ("sacmaliyor", "tanimiyor") match the spoken forms: staff are alerted in
  the story turn, the story closes on the red flag and its question comes first. Triage waits (P2).

The extraction stub reads nothing: what reaches the views is the rules'.
"""

from __future__ import annotations

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.test_confirm_redflag import at_narrative, say
from tests.test_r21_flow import _alerts

pytestmark = pytest.mark.integration
make_app = redflag.make_app

P8 = [
    "annem icin yaziyorum, 88 yasinda. 2 gundur sacmaliyo, bizi tanimiyo gibi bazen, anlamsiz seyler "
    "konusuyo",
    "atesi de var dun aksam olctuk 38.4 cikti. bi de tuvalete cok gidiyo yaniyo diyo idrar yaparken",
]


async def test_c1_the_r22_dialect_confusion_pre_alerts_staff_in_the_story_turn(
    make_app, staff_headers, inference
):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await at_narrative(client, staff_headers, "dahiliye")
        state = await say(client, sid, text=P8[0])
        flags = await _alerts(client, sid)
        # Live: story_red_flags [] on all three turns; RED only after the GI-bleed and breathing questions.
        assert [f["item_id"] for f in flags] == ["drowsy_confused"], flags
        assert state["red"] is None  # triage waits for the patient's check (P2)
        if state["screen"] == "narrative":
            state = await say(client, sid, text=P8[1])
        if state["screen"] == "narrative":
            state = await say(client, sid, done=True)
        assert state["question"]["item_id"] == "drowsy_confused", state["question"]
        assert len(await _alerts(client, sid)) == 1  # once
