"""Simulation round 20 (rules only: the GPU warming all round) over the API with the real engine and
content/packs. Each case replays the quoted story turns of the round-20 transcripts.

- C1: "7 haftalik gebeyim, bu sabahtan beri kanamam var" tells the pregnancy bleeding red flag in the turn
  that said it: the staff story alert fires before any check; triage waits for the check (P2).
- C2: "merdiven cikarken de nefesim kesiliyo" says the kardiyoloji table's chest-pain alert cue only: the
  story stays open, so the next turn's orthopnoea is read as story; the told chest-pain fact is still
  asked first. A chest pain told with the cue still closes the story.
- C7: a daughter writing for her mother ("annem icin yaziyorum"): the fall ("dusmus") is the patient's
  recent injury, her age the patient's, and staff see a proxy informant.

The extraction stub reads nothing: what reaches the views is the rules'.
"""

from __future__ import annotations

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.test_confirm_redflag import at_narrative, say
from tests.test_medicine_clarify_api import staff
from tests.test_r15_flow import _flags

pytestmark = pytest.mark.integration
make_app = redflag.make_app

P_PREG = [
    "7 haftalik gebeyim, bu sabahtan beri kanamam var kirmizi kirmizi, pıhtı da geliyo",
    "karnim da kasiliyo regl sancisi gibi ama daha kotu. ayaga kalkinca basim donuyo",
]
P_HF = [
    "merhaba kızım. bi ay buçuktur ayak bileklerim sisiyo aksamlari ayakkabiyi zor giyiyom. "
    "merdiven cikarken de nefesim kesiliyo",
    "geceleri de 3 yastikla yatiyom duz yatamiyom. bazen gece bogulur gibi uyaniyom, kalkip pencereyi aciyom",
]
P_FALL = [
    "merhaba annem icin yaziyorum, annem 83 yasinda. bu sabah mutfakta dusmus, sol bilegi cok agriyor "
    "sislik var",
    "kalp ritim bozuklugu var o yuzden kumadin kullaniyor. bayilmadi, ayagi kaymis galiba",
]


def _told(state: dict) -> dict:
    return {f["item_id"]: f["value"] for f in state.get("pending_confirmations") or []}


async def test_c1_kanamam_var_alerts_staff_in_the_turn_that_told_it(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, _ = await at_narrative(client, staff_headers, "kadin_dogum")
        state = await say(client, sid, text=P_PREG[0])
        assert "preg_vaginal_bleeding" in await _flags(client, sid)
        assert state["red"] is None  # triage waits for the patient's check (P2)
        handoff = (await staff(client, sid, staff_headers))["handoff"]
        assert "preg_vaginal_bleeding" in {r["item_id"] for r in handoff["story_red_flags"]}
        # A told red flag closes the story.
        assert state["narrative"]["closed_reason"] == "red_flag"


async def test_c2_a_table_cue_alone_keeps_the_story_open(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, _ = await at_narrative(client, staff_headers, "kardiyoloji")
        state = await say(client, sid, text=P_HF[0])
        assert state["screen"] == "narrative", state.get("narrative")
        assert (state["narrative"] or {}).get("closed_reason") is None
        # Pack revision 17 (item 3): "nefesim kesil" is no longer a chest-pain alert cue, so the story
        # tells no chest pain.
        assert "chest_pain_present" not in _told(state), _told(state)
        state = await say(client, sid, text=P_HF[1])
        assert state["screen"] == "narrative"
        assert _told(state).get("orthopnea") == "yes", _told(state)
        state = await say(client, sid, done=True)
        assert state["narrative"]["closed_reason"] == "patient_done"
        assert state["screen"] == "question"
        assert state["red"] is None


async def test_c2_a_told_chest_pain_with_the_cue_still_closes_the_story(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, _ = await at_narrative(client, staff_headers, "kardiyoloji")
        # A chest pain told with a cue the table keeps ("soğuk ter"; revision 17 item 3 removed
        # "nefesim kesil").
        state = await say(
            client, sid, text="gogsum sikisiyo soguk ter dokuyorum, merdiven cikarken nefesim kesiliyo"
        )
        assert state["narrative"]["closed_reason"] == "red_flag"
        assert state["question"]["item_id"] == "chest_pain_present"


async def test_c7_a_daughters_story_is_the_mothers(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, _ = await at_narrative(client, staff_headers, "ortopedi")
        state = await say(client, sid, text=P_FALL[0])
        state = await say(client, sid, text=P_FALL[1])
        told = _told(state)
        assert told.get("recent_injury") == "yes", told
        assert told.get("age_years") == 83, told
        assert told.get("fall_fainted") == "no", told
        body = await staff(client, sid, staff_headers)
        assert body["informant"] == "proxy"
