"""Simulation round 24 (rules only), the story and reply readers over the API with the real engine and
content/packs. Each case replays the quoted story turns and replies of the round-24 transcripts.

- S1 (P8): "hamileyim 34 haftalık. sabahtan beri bebek kıpırdamıyo çok korkuyorum": the fear tail no longer
  hides the told red flag: the staff are pre-alerted from the story and the complaint keeps the movement.
- S2 (P7, P2): "kızım" said to the listener keeps the clause's facts (leg swelling, the fall).
- S8 (P2): the hip and the weight bearing told in one clause are both pending.
- R1 (P7): "onu dedim ya başta. bacaklarım şiş işte" to the leg-swelling question is a checked yes, not
  the same question again.

The extraction stub reads nothing unless a case sets it: what reaches the views is the rules'.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import INTERNAL, client_for
from tests.replay_r21 import replay
from tests.test_confirm_redflag import at_narrative, say

pytestmark = pytest.mark.integration
make_app = redflag.make_app

P8 = "hamileyim 34 haftalık. sabahtan beri bebek kıpırdamıyo çok korkuyorum"
P7 = "bacaklarim sisti kizim. iki haftadir. ikisi de"
P2 = "sabah banyoda ayagim kaydi dustum kizim, sag kalcam cok agriyo hic basamiyorum ustune"


def _told(state: dict[str, Any]) -> dict[str, Any]:
    return {f["item_id"]: f["value"] for f in state.get("pending_confirmations") or []}


async def _safety(client, sid: str) -> list[dict[str, Any]]:
    r = await client.get("/internal/ops/safety", headers=INTERNAL)
    assert r.status_code == 200, r.text
    return [f for f in r.json()["story_red_flags_today"] if f["session_id"] == sid]


async def test_s1_the_p8_story_alerts_the_reduced_movements_and_keeps_the_complaint(
    make_app, staff_headers, inference
):
    async with client_for(make_app(decision_model=True)) as client:
        sid, _ = await at_narrative(client, staff_headers, "kadin_dogum")
        state = await say(client, sid, text=P8)
        told = _told(state)
        assert told.get("preg_reduced_movements") == "yes", told
        assert "kıpırdamıyo" in str(told.get("chief_complaint")), told
        alerts = await _safety(client, sid)
        named = {i for a in alerts for i in [a.get("item_id"), *(a.get("item_ids") or [])] if i}
        assert "preg_reduced_movements" in named, alerts


async def test_s2_the_p7_vocative_keeps_the_leg_swelling(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, _ = await at_narrative(client, staff_headers, "kardiyoloji")
        state = await say(client, sid, text=P7)
        assert _told(state).get("leg_swelling") == "yes", _told(state)


async def test_s2_s8_the_p2_turn_keeps_the_fall_the_hip_and_the_weight_bearing(
    make_app, staff_headers, inference
):
    async with client_for(make_app(decision_model=True)) as client:
        sid, _ = await at_narrative(client, staff_headers, "ortopedi")
        state = await say(client, sid, text=P2)
        told = _told(state)
        assert told.get("recent_injury") == "yes", told
        assert told.get("cannot_bear_weight") == "hic", told
        assert "sag_kalca" in (told.get("pain_sites") or []), told


async def test_r1_said_before_with_the_swelling_is_a_checked_yes(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, _ = await at_narrative(client, staff_headers, "kardiyoloji")
        await say(client, sid, text="merdiven cikarken nefesim daraliyo")
        state = await say(client, sid, done=True)
        state, asked = await replay(client, sid, state, {}, stop="leg_swelling")
        assert state["question"]["item_id"] == "leg_swelling", (state.get("screen"), asked)
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers/leg_swelling/interpret",
            json={"text": "onu dedim ya basta. bacaklarim sis iste"},
        )
        assert r.status_code == 200, r.text
        body = r.json()
        assert [c["code"] for c in body["candidates"]] == ["yes"], body
        assert body["abstain"] is None, body
