"""Live simulation round 2 (2026-12-11) over the API with the real engine and content/packs:
end-check edits that never make the record worse (R2-M1), "unknown" facts a reply must not invent
(R2-M2) and what the booth already knows from an answer or the story (R2-M7)."""

from __future__ import annotations

from typing import Any

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.flows import give_consent, start
from tests.replay_r21 import replay
from tests.test_confirm_redflag import (
    answer_all,
    at_narrative,
    confirm,
    confirm_all,
    fact,
    safe_value,
    say,
    summary_items,
)

pytestmark = pytest.mark.integration
make_app = redflag.make_app  # the same app fixture (real engine, content/packs)


async def story_to_check(client, sid: str, inference, facts: list[dict[str, Any]]) -> dict[str, Any]:
    inference.extract_facts = facts
    state = await say(client, sid, text="anlattim", done=True)
    state = await answer_all(client, sid, state, "a")
    assert state["screen"] == "confirm", state["screen"]
    return state


def result_for(body: dict[str, Any], item_id: str) -> dict[str, Any]:
    [res] = [r for r in body["edit_results"] if r["item_id"] == item_id]
    return res


# ------------------------------------------------------------------ R2-M1


async def test_a_sites_edit_adds_to_the_fact_and_reports_the_words_it_could_not_map(
    make_app, staff_headers, inference
):
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers)
        state = await story_to_check(
            client, sid, inference, [fact("chief_complaint", "belim ağrıyor"), fact("pain_sites", ["gogus"])]
        )
        r = await confirm(
            client, sid, confirm_all(state, pain_sites={"text": "bel, sag bacak, sol el, kulak"})
        )
        assert r.status_code == 200, r.text
        res = result_for(r.json(), "pain_sites")
        assert res["status"] == "applied"
        # The foot has an option since pack revision 8 (round-4 C4), the hand since pack revision 12.
        assert res["value"] == ["gogus", "bel", "sag_bacak", "sol_el"]
        assert res["value_tr"] == "Göğüs, Bel, Sağ bacak, Sol el ya da el bileği"
        assert res["unmatched"] == ["kulak"] and res["noted"] is True
        await answer_all(client, sid, r.json(), "b")
        items = await summary_items(client, sid)
        # The edit's words read with the answer in the summary and read-back (owner report 2026-12-12:
        # a word with no option, here "kulak", is never dropped).
        assert items["pain_sites"]["value_tr"] == (
            "Göğüs, Bel, Sağ bacak, Sol el ya da el bileği (bel, sağ bacak, sol el, kulak)"
        )
        # The words the reader left unmapped stay with the answer (vaulted note), never lost.
        assert "note" in [e["kind"] for e in items["pain_sites"]["evidence"]]


async def test_a_migraine_features_edit_never_loses_throbbing(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, "noroloji")
        state = await story_to_check(
            client,
            sid,
            inference,
            [fact("chief_complaint", "başım zonkluyor"), fact("headache_features", ["throbbing", "nausea"])],
        )
        edit = {"text": "zonkluyo, midem bulaniyo, isiga bakamiyorum"}
        r = await confirm(client, sid, confirm_all(state, headache_features=edit))
        assert r.status_code == 200, r.text
        res = result_for(r.json(), "headache_features")
        assert {"throbbing", "nausea"} <= set(res["value"])
        # Revision 9 (C3, B21): "ışığa bakamıyorum" is a signed alias of the `light` option.
        assert "light" in res["value"] and res["unmatched"] == []


async def test_an_unreadable_yes_no_edit_holds_only_its_own_fact(make_app, staff_headers, inference):
    """Karadeniz: "su an yok, merdiven cikinca oluyi" is never the keyword "no"; the rest applies."""
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers)
        state = await story_to_check(
            client,
            sid,
            inference,
            [
                fact("chief_complaint", "göğsüm sıkışıyor"),
                fact("pain_present", "yes"),
                # Owner decision 203: the told site keeps "where is the pain" from being asked, so the told
                # pain is not confirmed through an answered site and still waits in the end check.
                fact("pain_sites", ["gogus"]),
                fact("onset", "today"),
            ],
        )
        pain_id = next(f["fact_id"] for f in state["pending_confirmations"] if f["item_id"] == "pain_present")
        edits = {
            "pain_present": {"text": "su an yok, merdiven cikinca oluyi"},
            "onset": {"text": "2 ay önce"},
        }
        r = await confirm(client, sid, confirm_all(state, **edits))
        assert r.status_code == 200, r.text
        body = r.json()
        unclear = result_for(body, "pain_present")
        assert unclear["status"] == "needs_clarification" and unclear["fact_id"] == pain_id
        assert unclear["value"] is None
        assert result_for(body, "onset")["status"] == "applied"
        # Only that fact is still to check; everything else of the batch was recorded.
        assert body["screen"] == "confirm"
        assert [f["fact_id"] for f in body["pending_confirmations"]] == [pain_id]
        # "Şu an yok" beside the pain is a typed abstention (episodic): still to clarify.
        decision = [
            {"fact_id": pain_id, "decision": "edit", "value": {"text": "su an yok, merdivende agriyo"}}
        ]
        r = await confirm(client, sid, decision)
        assert r.status_code == 200, r.text
        assert result_for(r.json(), "pain_present")["status"] == "needs_clarification"
        # The patient says it again with the item's own word: yes, with the words kept.
        decision = [{"fact_id": pain_id, "decision": "edit", "value": {"text": "merdivende agriyo"}}]
        r = await confirm(client, sid, decision)
        assert r.status_code == 200, r.text
        res = result_for(r.json(), "pain_present")
        # "yes" as told: the value is unchanged, so ``noted`` (sim review r7, R7-M6).
        assert res["status"] == "noted" and res["value"] == "yes" and res["noted"] is True
        await answer_all(client, sid, r.json(), "b")
        items = await summary_items(client, sid)
        assert items["pain_present"]["value_tr"] == "Evet (merdivende ağrıyor)"  # the words kept, read back
        assert items["onset"]["value_tr"] == "2 ay önce"  # its amount, read back (r3 M3)


async def test_free_text_on_a_yes_no_item_with_its_term_is_yes_with_a_note(
    make_app, staff_headers, inference
):
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, "noroloji")
        state = await story_to_check(
            client, sid, inference, [fact("chief_complaint", "başım ağrıyor"), fact("vision_change", "no")]
        )
        edit = {"text": "agridan 20 dk once gozumde zigzag simsekler"}
        r = await confirm(client, sid, confirm_all(state, vision_change=edit))
        assert r.status_code == 200, r.text
        res = result_for(r.json(), "vision_change")
        assert res == {
            "fact_id": res["fact_id"],
            "item_id": "vision_change",
            "status": "applied",
            "value": "yes",
            "value_tr": "Evet",
            "unmatched": [],
            "noted": True,
        }


async def test_a_typed_value_that_does_not_fit_is_still_refused(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers)
        state = await story_to_check(
            client,
            sid,
            inference,
            # Owner decision 203: the told site keeps the told pain on the end-check card (see above).
            [
                fact("chief_complaint", "göğsüm ağrıyor"),
                fact("pain_present", "yes"),
                fact("pain_sites", ["gogus"]),
            ],
        )
        assert "pain_present" in {f["item_id"] for f in state["pending_confirmations"]}
        r = await confirm(client, sid, confirm_all(state, pain_present={"value": "belki"}))
        assert r.status_code == 422 and r.json()["error"]["code"] == "edit_not_understood"


# ------------------------------------------------------------------ R2-M2


async def test_a_reply_never_fills_an_item_the_story_told_positively(make_app, staff_headers, inference):
    """Diabetes persona: "tuvalet çok gitmek" in the story, then "bilmiyorum alerji. yok galiba"."""
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, "dahiliye")
        inference.extract_facts = []
        await say(client, sid, text="bir de tuvalet çok gitmek. gece de kalkmak 3 4 defa")
        state = await say(client, sid, done=True)
        assert state["screen"] == "question"
        # Revision 9: polyuria (B6) opens the hyperglycaemia module, so the booth asks it first; the told
        # "yes" is confirmed there, then the reply to the next question must not overwrite it.
        assert state["question"]["item_id"] == "polyuria"
        body = {"item_id": "polyuria", "value": "yes", "mode": "typed", "client_ts": "r0"}
        state = (await client.post(f"/api/v1/sessions/{sid}/answers", json=body)).json()
        inference.extract_facts = [fact("polyuria", "unknown"), fact("previous_surgery", "unknown")]
        q = state["question"]
        body = {
            "item_id": q["item_id"],
            "value": safe_value(q),
            "mode": "typed",
            "client_ts": "r1",
            "text": "bilmiyorum alerji. yok galiba",
        }
        r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
        assert r.status_code == 200, r.text
        deferred = set(r.json()["deferred"])
        # Round 3 (M1): an "unknown" for an item the reply never names is not kept at all.
        assert "previous_surgery" not in deferred
        # The story's own cue fill (api.md "Cue fill") held polyuria (revision 9, B6: passing urine often,
        # split off urination_change) as a pending "yes"; the reply's "unknown" never replaces it.
        told = [f for f in r.json()["pending_confirmations"] if f["item_id"] == "polyuria"]
        assert "polyuria" not in deferred and all(f["value"] == "yes" for f in told)


async def test_none_answered_supersedes_a_pending_diabetes_fact(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, "dahiliye")
        inference.extract_facts = []
        state = await say(client, sid, text="cok su iciyorum", done=True)
        inference.extract_facts = [fact("diabetes", "unknown")]
        q = state["question"]
        body = {
            "item_id": q["item_id"],
            "value": safe_value(q),
            "mode": "typed",
            "client_ts": "r1",
            "text": "x",
        }
        r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
        assert r.status_code == 200, r.text
        inference.extract_facts = []
        state = r.json()
        n = 0
        while state["screen"] == "question":
            n += 1
            q = state["question"]
            value = ["none"] if q["item_id"] == "chronic_conditions" else safe_value(q)
            body = {"item_id": q["item_id"], "value": value, "mode": "typed", "client_ts": f"q{n}"}
            r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
            assert r.status_code == 200, r.text
            state = r.json()
        assert state["screen"] == "confirm"
        diabetes = [f for f in state["pending_confirmations"] if f["item_id"] == "diabetes"]
        assert len(diabetes) == 1
        assert diabetes[0]["value"] == "no" and diabetes[0]["origin"] == "implied"


# ------------------------------------------------------------------ R2-M7


@pytest.mark.parametrize(
    ("text", "sex"), [("oğlumun 3 gündür ateşi var", "erkek"), ("kizim oksuruyo", "kadin")]
)
async def test_a_child_told_as_son_or_daughter_is_a_pending_sex_fact(
    make_app, staff_headers, inference, text, sex
):
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, "pediatri")
        inference.extract_facts = []
        state = await say(client, sid, text=text, done=True)
        pending = {f["item_id"]: f for f in state["pending_confirmations"]}
        assert pending["sex"]["value"] == sex
        # Pack revision 33 (owner decision 160; decision 155): pediatri's `t_child_testis` reads the sex and
        # opens the red flag `child_testicular_pain`, so the told sex is checked at once, first (P10, as every
        # item whose trigger opens a red flag), never held for the end check.
        assert "sex" not in state["deferred"], state["deferred"]
        state, asked = await replay(client, sid, state, {}, stop="sex", limit=6)
        assert state["screen"] == "question" and state["question"]["item_id"] == "sex", (
            asked,
            state["screen"],
        )
        assert state["question"]["confirm_tr"], state["question"]  # the told sex, checked


async def test_no_sex_fact_outside_paediatrics_or_for_two_children(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers)
        inference.extract_facts = []
        state = await say(client, sid, text="oğlum zorla getirdi, belim ağrıyor", done=True)
        assert "sex" not in {f["item_id"] for f in state["pending_confirmations"]}
        sid = await start(client, staff_headers, booked_department="pediatri")
        await give_consent(client, sid)
        await client.post(f"/api/v1/sessions/{sid}/department", json={"code": "pediatri"})
        state = await say(client, sid, text="oğlum ve kızım ikisi de hasta", done=True)
        assert "sex" not in {f["item_id"] for f in state["pending_confirmations"]}
