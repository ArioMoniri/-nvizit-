"""Simulation round 23 (rules only) over the API with the real engine and content/packs: what the booth
hands the reply reader and the end-check edit reader.

- M5: in a story written for a relative ("dedem için yazıyorum") that relative is the patient at every
  question: "dedemde var" is read (a checked yes), where a patient's own session sets it aside as someone
  else's (``other_person``).
- M4: the told value a question checks reaches the reader (``ItemTerms.told_value``).
- C4: a red flag whose alert cue the story itself affirmed ("kanama durmuyor") takes a "no" only from a
  bare no word (checked); another denial is asked again. A cue the story denied is no alert.
- C3: an end-check edit the reader abstains on never leaves a red flag's recorded "no" standing: it reads
  "unknown" with the words kept; a fact that was not "no", and words with no reading at all, stay as they
  were (asked again).

The extraction stub reads nothing: what reaches the views is the rules'.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest

from onvizit_api.booth_service import BoothService, item_terms_of
from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.test_confirm_redflag import at_narrative, say
from tests.test_medicine_capture import interpret
from tests.test_r12_told import post_answer

pytestmark = pytest.mark.integration
make_app = redflag.make_app

PROXY = "merhaba dedem icin yaziyorum, 84 yasinda. iki gundur cok halsiz, istahi da yok"
OWN = "iki gundur cok halsizim, istahim da yok"


async def _to_item(client, sid: str, state: dict[str, Any], item_id: str) -> dict[str, Any]:
    n = 0
    while state["screen"] == "question" and state["question"]["item_id"] != item_id:
        n += 1
        assert n < 80
        q = state["question"]
        body = {
            "item_id": q["item_id"],
            "value": redflag.safe_value(q),
            "mode": "typed",
            "client_ts": f"p{n}",
        }
        state = await post_answer(client, sid, body)
    assert state["screen"] == "question", state["screen"]
    return state


@pytest.mark.parametrize(("story", "proxy"), [(PROXY, True), (OWN, False)])
async def test_m5_the_relative_a_story_is_written_for_is_the_patient(
    make_app, staff_headers, inference, story, proxy
):
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, "dahiliye")
        state = await say(client, sid, text=story, done=True)
        state = await _to_item(client, sid, state, "allergies")
        read = await interpret(client, sid, "allergies", "dedemde var")
        if proxy:
            assert [(c["code"], c["confidence"]) for c in read["candidates"]] == [("yes", "needs_check")], (
                read
            )
        else:
            assert read["candidates"] == [] and read["abstain"] == "other_person", read


async def test_c4_a_no_against_the_storys_own_alert_is_asked_again(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, _ = await at_narrative(client, staff_headers, "dahiliye")
        state = await say(client, sid, text="elimi kestim, kanama durmuyor bir saattir", done=True)
        state = await _to_item(client, sid, state, "severe_bleeding")
        read = await interpret(client, sid, "severe_bleeding", "yok kanama durdu, öyle bir şey yok")
        assert read["candidates"] == [] and read["abstain"] == "episodic", read
        bare = await interpret(client, sid, "severe_bleeding", "hayır")  # the explicit no is still offered
        assert [(c["code"], c["confidence"]) for c in bare["candidates"]] == [("no", "needs_check")], bare


@pytest.mark.parametrize(
    ("story", "alert"),
    [
        ("elimi kestim, kanama durmuyor bir saattir", True),  # the story's own alert cue, affirmed
        ("iki gundur basim agriyor. kanama durmuyor degil, durdu", False),  # said and denied: no alert
        ("iki gundur basim agriyor", False),
    ],
)
async def test_c4_only_an_alert_the_story_affirms_counts(make_app, staff_headers, inference, story, alert):
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "dahiliye")
        await say(client, sid, text=story, done=True)
    svc = BoothService(app.state.services)
    async with app.state.services.sessionmaker() as db:
        loaded = await svc.load_open(db, uuid.UUID(sid))
        terms = svc.reader_terms(loaded, svc.item_spec(loaded, "severe_bleeding"))
        got = await svc.story_terms(db, loaded, terms)
    assert got.story_alert is alert and got.proxy == ""


def test_m4_the_told_value_reaches_the_reader():
    label = "Kurtarıcı sprey kullanımı (haftada)"
    spec = {"item_id": "reliever_per_week", "kind": "number", "label_tr": label}
    told = {"label_tr": label, "value_tr": "56 kez", "value": 56, "fact_id": "f"}
    assert item_terms_of(spec, {"told": told}).told_value == 56
    assert item_terms_of(spec, {}).told_value is None
    assert item_terms_of({**spec, "kind": "yes_no"}, {"told": {**told, "value": "yes"}}).told_yes is True


async def test_c3_an_abstained_edit_never_leaves_a_red_flag_no(make_app, staff_headers, inference):
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "kadin_dogum")
        await say(client, sid, text="34 haftalik hamileyim, kontrole geldim", done=True)
    svc = BoothService(app.state.services)
    async with app.state.services.sessionmaker() as db:
        loaded = await svc.load_open(db, uuid.UUID(sid))
    spec = svc.item_spec(loaded, "preg_reduced_movements")
    assert spec.get("red_flag")
    # P8's edit on "Bebek hareketlerinde azalma: Hayır" (live: needs_clarification, the "Hayır" stayed).
    yes = svc.read_edit(loaded, spec, "no", "evet, sabahtan beri bebek hic kipirdamiyo")
    assert yes.value == "yes"
    held = svc.read_edit(loaded, spec, "no", "şimdi yok ama sabah vardı")
    assert (held.value, held.noted) == ("unknown", True)
    assert svc.read_edit(loaded, spec, "yes", "şimdi yok ama sabah vardı").value is None
    assert svc.read_edit(loaded, spec, "no", "mavi bulut").value is None
    plain = svc.item_spec(loaded, "allergies")
    assert svc.read_edit(loaded, plain, "no", "eşim öyle diyor").value is None
