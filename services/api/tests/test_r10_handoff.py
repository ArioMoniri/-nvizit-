"""Simulation round 10 (main 682864e) over the API with the real engine and content/packs:

- C3: a penicillin allergy and a Largopen medicine give the staff-only "Doktor dikkatine: penisilin
  grubu …" line whichever way each reached the record (an answer, a told fact confirmed at the end
  check, an end-check edit, a summary edit) and never reach the patient's views.
- M4: the RED handoff rows carry the patient's own clause ("Hastanın kendi sözleri"), the episode's
  time, duration and course, and the side and body part: staff only.
- m9: the staff RED text is built from the rule's items, that clause and the staff note, never a copy of
  the patient's script.
- M3: a possible stroke told in the story is a high-priority staff alert before the patient confirms
  it; the patient's triage still waits for the answer (P2).
- M2: a red flag asked again after a denied premise keeps the denied premise in its event; its answer
  is labelled for staff and the Turkish summary only behind ``ONVIZIT_PREMISE_NOTE`` (draft wording).

The extraction stub stands in for the model; what reaches the views is the API's own work.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.flows import patient_summary
from tests.test_confirm_redflag import at_narrative, confirm, confirm_all, fact, safe_value, say
from tests.test_medicine_clarify_api import answer_list, staff
from tests.test_r8_summary import TIA, spanned, summary, tia_to_red

pytestmark = pytest.mark.integration
make_app = redflag.make_app

FLAG = "Doktor dikkatine: penisilin grubu alerjisi bildirildi"


async def answer(client, sid: str, q: dict[str, Any], value: Any, tag: str) -> dict[str, Any]:
    body = {"item_id": q["item_id"], "value": value, "mode": "typed", "client_ts": tag}
    r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
    assert r.status_code == 200, r.text
    return r.json()


async def answer_through(
    client, sid: str, state: dict[str, Any], lists: dict[str, tuple[str, list[dict[str, Any]]]], tag: str
) -> dict[str, Any]:
    """Answer every question: the list items in ``lists`` with their words and entries, the yes/no
    that opens them "yes", a told check its told value, every other question its safe value."""
    opens = {"current_medicines": "medicine_list", "allergies": "allergy_list"}
    n = 0
    while state["screen"] == "question":
        n += 1
        assert n < 80
        q = state["question"]
        item = q["item_id"]
        if item in lists:
            text, entries = lists[item]
            state = await answer_list(client, sid, text, entries, f"{tag}{n}", item=item)
            continue
        if q.get("told"):  # a told item put as a check (RB-22 ask-direct: a told allergy): confirm it
            value = q["told"]["value"]
        else:
            value = "yes" if opens.get(item) in lists else safe_value(q)
        state = await answer(client, sid, q, value, f"{tag}{n}")
    return state


def flags(body: dict[str, Any]) -> list[str]:
    return [p["text_tr"] for p in body["handoff"]["prompts"] if p["code"] == "medicine_check"]


async def assert_patient_never_sees_it(client, sid: str) -> None:
    state = (await client.get(f"/api/v1/sessions/{sid}/state")).json()
    assert "Doktor dikkatine" not in json.dumps(state, ensure_ascii=False)
    assert "Doktor dikkatine" not in json.dumps(await patient_summary(client, sid), ensure_ascii=False)
    r = await client.get(f"/api/v1/sessions/{sid}/collected")
    if r.status_code == 200:
        assert "Doktor dikkatine" not in json.dumps(r.json(), ensure_ascii=False)


PENICILLIN = (
    "penisilin",
    [{"said": "penisilin", "name": "penisilin", "ingredient": "penisilin", "decision": "confirmed"}],
)


# ------------------------------------------------------------------ C3


async def test_c3_told_allergy_and_told_medicine_confirmed_at_the_end_check(
    make_app, staff_headers, inference
):
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers)
        inference.extract_facts = [
            fact("allergies", "yes"),
            fact("allergy_list", "penisilin alerjim var, kurdeşen yaptı"),
            fact("current_medicines", "yes"),
            fact("medicine_list", "Largopen içiyorum"),
        ]
        state = await say(client, sid, text="penisilin alerjim var, şimdi largopen içiyorum", done=True)
        state = await answer_through(client, sid, state, {}, "a")
        assert state["screen"] == "confirm"
        r = await confirm(client, sid, confirm_all(state))
        assert r.status_code == 200, r.text
        body = await staff(client, sid, staff_headers)
        assert any(f.startswith(FLAG) and "Largopen" in f for f in flags(body)), flags(body)
        await assert_patient_never_sees_it(client, sid)


async def test_c3_largopen_added_by_an_end_check_edit(make_app, staff_headers, inference):
    # A told medicine the reader settles (Ventolin): since sim review r11b M7 a vague one ("astım
    # spreyi") is clarified during the questions, so the list would no longer wait for the end check.
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers)
        inference.extract_facts = [
            fact("allergies", "yes"),
            fact("allergy_list", "penisilin"),
            fact("current_medicines", "yes"),
            fact("medicine_list", "ventolin"),
        ]
        state = await say(client, sid, text="penisilin alerjim var, ventolin kullanıyorum", done=True)
        state = await answer_through(client, sid, state, {}, "a")
        assert state["screen"] == "confirm"
        decisions = confirm_all(state, medicine_list={"text": "ventolin bi de largopen"})
        r = await confirm(client, sid, decisions)
        assert r.status_code == 200, r.text
        body = await staff(client, sid, staff_headers)
        assert any(f.startswith(FLAG) and "Largopen" in f for f in flags(body)), flags(body)
        # the server's own reading of the edit: staff see it marked unverified
        [meds] = [x for x in body["handoff"]["lists"] if x["item_id"] == "medicine_list"]
        assert any(e["name"] == "Largopen" and e["decision"] == "unconfirmed" for e in meds["entries"])
        await assert_patient_never_sees_it(client, sid)


async def test_c3_an_end_check_edit_may_carry_its_confirmed_entries(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers)
        inference.extract_facts = [fact("current_medicines", "yes"), fact("medicine_list", "ventolin")]
        state = await say(client, sid, text="ventolin kullanıyorum", done=True)
        state = await answer_through(client, sid, state, {"allergy_list": PENICILLIN}, "a")
        assert state["screen"] == "confirm"
        entries = [
            {"said": "largopen", "name": "Largopen", "ingredient": "amoksisilin", "decision": "confirmed"}
        ]
        decisions = confirm_all(state, medicine_list={"text": "largopen", "entries": entries})
        r = await confirm(client, sid, decisions)
        assert r.status_code == 200, r.text
        body = await staff(client, sid, staff_headers)
        line = f"{FLAG} (penisilin); kullandığı ilaç aynı grupta: Largopen"
        assert line in flags(body)  # both confirmed: no "doğrulanmadı"
        bad = confirm_all(state, medicine_list={"text": "largopen", "entries": [{"decision": "maybe"}]})
        assert (await confirm(client, sid, bad)).status_code in (409, 422)
        await assert_patient_never_sees_it(client, sid)


async def test_c3_largopen_typed_as_a_summary_edit(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers)
        state = await say(client, sid, text="öksürüğüm var", done=True)
        state = await answer_through(client, sid, state, {"allergy_list": PENICILLIN}, "a")
        if state["screen"] == "confirm":
            r = await confirm(client, sid, confirm_all(state))
            assert r.status_code == 200, r.text
            state = r.json()
        assert state["screen"] == "summary"
        assert not flags(await staff(client, sid, staff_headers))
        r = await client.post(
            f"/api/v1/sessions/{sid}/summary/edits", json={"item_id": "medicine_list", "value": "Largopen"}
        )
        assert r.status_code == 200, r.text
        assert "Doktor dikkatine" not in json.dumps(r.json(), ensure_ascii=False)
        body = await staff(client, sid, staff_headers)
        assert any(f.startswith(FLAG) and "Largopen" in f for f in flags(body)), flags(body)
        await assert_patient_never_sees_it(client, sid)


async def test_c3_told_allergy_and_answered_medicine(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers)
        inference.extract_facts = [fact("allergies", "yes"), fact("allergy_list", "penisilin")]
        state = await say(client, sid, text="penisilin alerjim var", done=True)
        largopen = (
            "Largopen",
            [{"said": "Largopen", "name": "Largopen", "ingredient": "amoksisilin", "decision": "confirmed"}],
        )
        state = await answer_through(client, sid, state, {"medicine_list": largopen}, "a")
        body = await staff(client, sid, staff_headers)
        assert any(f.startswith(FLAG) and "Largopen" in f for f in flags(body)), flags(body)
        await assert_patient_never_sees_it(client, sid)


# ------------------------------------------------------------------ M4, m9, M3


async def test_m4_the_red_handoff_carries_the_clause_the_episode_and_the_side(
    make_app, staff_headers, inference
):
    async with client_for(make_app()) as client:
        sid, state = await tia_to_red(client, staff_headers, inference)
        handoff = state["red"]["staff_handoff"]
        rows = {r["item_id"]: r for r in handoff["story_red_flags"]}
        weak = rows["sudden_one_side_weakness"]
        assert weak["quote_tr"].lower() == "bu sabah sağ elim tutmadı"
        assert weak["side_tr"].lower() == "sağ elim"
        assert weak["episode_tr"].lower() == "bu sabah · 15 dakika sürdü · geçti"
        assert rows["sudden_speech_difficulty"]["quote_tr"].lower() == "konuşamadım"
        assert all(r["priority"] == "high" for r in rows.values()) and handoff["priority"] == "high"
        r = await client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)
        assert r.json()["handoff"] == handoff
        patient = json.dumps(await summary(client, sid), ensure_ascii=False)
        for key in ("quote_tr", "episode_tr", "side_tr", "Hastanın kendi sözleri"):
            assert key not in patient


async def test_m9_the_staff_red_text_is_not_the_patient_script(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        _, state = await tia_to_red(client, staff_headers, inference)
        red = state["red"]
        assert red["staff_text_tr"] != red["text_tr"]
        staff_text = red["staff_text_tr"]
        trigger = red["staff_handoff"]["trigger"]["items"][0]
        assert staff_text.startswith(f"{trigger['label_tr']}: Evet")
        assert "Hastanın kendi sözleri: “" in staff_text
        # Sim review r12 M11: the episode the patient told stands in for "hastaya sorun", to confirm.
        assert "Belirtilerin başlama saati / son normal görülme — Hasta: " in staff_text
        assert "(teyit edin)" in staff_text
        assert red["text_tr"] not in staff_text


async def test_m3_a_told_stroke_is_a_high_priority_staff_alert_before_the_patient_confirms(
    make_app, staff_headers, inference
):
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, "noroloji")
        inference.extract_facts = [spanned("sudden_one_side_weakness", "yes", TIA, "sağ elim tutmadı")]
        state = await say(client, sid, text=TIA)
        # the patient still answers the red flag first (P2): no RED yet
        assert state["screen"] == "question" and state["red"] is None
        body = await staff(client, sid, staff_headers)
        assert body["triage"]["level"] != "RED"
        handoff = body["handoff"]
        assert handoff["priority"] == "high"
        [row] = [r for r in handoff["story_red_flags"] if r["item_id"] == "sudden_one_side_weakness"]
        assert row["priority"] == "high" and row["side_tr"].lower() == "sağ elim"
        assert "priority" not in json.dumps(state, ensure_ascii=False).replace('"priority": null', "")


async def test_a_non_stroke_story_red_flag_has_no_priority(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, "gastroenteroloji")
        text = "dışkım kömür gibi kapkaraydı"
        inference.extract_facts = [spanned("blood_vomit_stool", "yes", text, "dışkım kömür gibi kapkaraydı")]
        await say(client, sid, text=text)
        handoff = (await staff(client, sid, staff_headers))["handoff"]
        [row] = handoff["story_red_flags"]
        assert row["quote_tr"].lower() == "dışkım kömür gibi kapkaraydı"
        assert "priority" not in row and handoff["priority"] is None


# ------------------------------------------------------------------ M2


async def premise_then_no(client, staff_headers) -> tuple[str, dict[str, Any]]:
    from tests.test_premise_denial import BACK, correct, to_item

    # Pack revision 11 ("only with back pain"): the red flag opens once the back pain is answered.
    sid, _ = await to_item(
        client, staff_headers, "beyin_cerrahisi", "bladder_bowel_change", "basim catliyo", BACK
    )
    r = await correct(client, sid, "bladder_bowel_change", "basim agriyo dedim belim degil")
    assert r.status_code == 200, r.text
    state = r.json()
    assert state["question"]["item_id"] == "bladder_bowel_change"  # asked again (P6), never a "no" (P9)
    state = await answer(client, sid, state["question"], "no", "after")
    state = await redflag.answer_all(client, sid, state, "z")
    if state["screen"] == "confirm":
        r = await confirm(client, sid, confirm_all(state))
        assert r.status_code == 200, r.text
        state = r.json()
    assert state["screen"] == "summary"
    return sid, state


def _row(body: dict[str, Any], item_id: str) -> dict[str, Any]:
    return next(i for s in body["sections"] for i in s["items"] if i["item_id"] == item_id)


async def test_m2_the_denied_premise_is_kept_with_the_re_ask(make_app, staff_headers):
    from tests.test_premise_denial import events_of

    # Pack revision 15 (item 32): the note is signed and on by default; switched off, nothing is added.
    app = make_app(premise_note=False)
    async with client_for(app) as client:
        sid, _ = await premise_then_no(client, staff_headers)
        asked = [
            a for a in await events_of(app, sid, "answer_recorded") if a["item_id"] == "bladder_bowel_change"
        ]
        assert asked[0]["value"] == "not_understood" and asked[0]["premise_denied"] == "bel"
        assert asked[-1]["value"] == "no"
        # flag off: nothing changes. Checked by the note
        # itself: the story brief's own sentences say "… belirttiniz" too.
        assert "(hasta " not in json.dumps(await summary(client, sid), ensure_ascii=False)
        assert "(hasta " not in json.dumps(await staff(client, sid, staff_headers), ensure_ascii=False)
        assert _row(await summary(client, sid), "bladder_bowel_change")["value_tr"] == "Hayır"


async def test_m2_behind_the_flag_the_answer_says_what_the_patient_denied(make_app, staff_headers):
    app = make_app(premise_note=True)
    async with client_for(app) as client:
        sid, _ = await premise_then_no(client, staff_headers)
        note = "(hasta bel ağrısı olmadığını belirtti)"
        row = _row(await summary(client, sid), "bladder_bowel_change")
        assert row["value_tr"].endswith(f"Hayır {note}")
        assert _row(await staff(client, sid, staff_headers), "bladder_bowel_change")["value_tr"].endswith(
            note
        )
