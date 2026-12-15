"""Simulation round 19 (rules only: the GPU warming all round) over the API with the real engine and
content/packs. Each case replays the quoted story turns of the round-19 transcripts.

- M1: a red flag the story tells across its clauses reaches the staff story alert in the story turn that
  told it, before the patient confirms anything: a pregnancy plus spotting ("9 haftalik hamileyim. bu
  sabahtan beri lekelenme oldu") is ``preg_vaginal_bleeding``; an exertional chest pain plus a later
  episode at rest ("bugun sabah otururken de geldi") is ``cp_crescendo``. Triage waits for the check (P2).
- C1: an abdominal story ("karnim agrimaya basladi … kustum") raises no headache item and no alert.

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

P4 = [
    "dun aksam karnim agrimaya basladi gobek etrafi, simdi sag alta kaydi gibi",
    "yururken oksururken daha cok aciyo. bi kere kustum gece, hic istahim yok",
]
P6 = [
    "merhaba, 9 haftalik hamileyim. bu sabahtan beri lekelenme oldu, biraz kanama gibi",
    "bir de altta hafif kasilma var, kramp gibi. cok degil ama korktum",
]
P7 = [
    "gogsumde sikisma var 3 haftadir, yokusu cikarken basliyo, durunca 5 dk da geciyo. acele edin isim var",
    "bugun sabah otururken de geldi bu sefer, 10 dakka kadar surdu. ondan geldim zaten",
]


@pytest.mark.parametrize(
    ("dept", "turns", "at", "flag"),
    [("kadin_dogum", P6, 0, "preg_vaginal_bleeding"), ("kardiyoloji", P7, 1, "cp_crescendo")],
)
async def test_m1_a_cross_clause_story_red_flag_alerts_staff_at_the_story_stage(
    make_app, staff_headers, inference, dept, turns, at, flag
):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await at_narrative(client, staff_headers, dept)
        for k, text in enumerate(turns):
            if state["screen"] != "narrative":
                break  # a told red flag may close the story at once, to be asked first
            state = await say(client, sid, text=text)
            if k < at:
                assert flag not in await _flags(client, sid)
            if k == at:
                assert flag in await _flags(client, sid)  # the turn that told it
                assert state["red"] is None  # triage waits for the patient's check (P2)
        handoff = (await staff(client, sid, staff_headers))["handoff"]
        assert flag in {r["item_id"] for r in handoff["story_red_flags"]}
        if state["screen"] == "narrative":
            state = await say(client, sid, done=True)
        assert state["red"] is None  # still no RED: the told flag is a check, not an answer (P2)


async def test_c1_an_abdominal_story_raises_no_headache_and_no_alert(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await at_narrative(client, staff_headers, "genel_cerrahi")
        for text in P4:
            state = await say(client, sid, text=text)
        assert await _flags(client, sid) == []
        if state["screen"] == "narrative":
            state = await say(client, sid, done=True)
        assert not state["question"]["item_id"].startswith("ha_"), state["question"]
