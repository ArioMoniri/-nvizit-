"""Sim round r12 (panel review on main 93dbe9a): RED-path and staff-view findings.

C2: a medicine list asked as a question and stored as the patient's free text (no list entries), with a
penicillin allergy, still gives the staff-only "Doktor dikkatine: penisilin grubu …" line. M5: an
ambiguous fuzzy medicine name is shown to staff as ambiguous. M8 and M11: the RED core and the staff RED
text. Every quoted reply is a real reply of the r12 transcripts.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from onvizit_api.staff_view import staff_red_text
from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.test_answer_integrity import answer_in_any_order, reply, start_visit, to_question
from tests.test_confirm_redflag import confirm, confirm_all, safe_value
from tests.test_r8_summary import tia_to_red
from tests.test_staff_handoff import answer, at_narrative, say

pytestmark = pytest.mark.integration
make_app = redflag.make_app

MEDICINES_SAID = "ventalini kullanıyorum dedim ya, bi de doktor boğazım için largopen verdi onu içiyorum hâlâ"
ALLERGY_SAID = "penisiline alerjim var kurdesen yapiyo"


async def staff(client, sid: str, staff_headers) -> dict[str, Any]:
    r = await client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)
    assert r.status_code == 200, r.text
    return r.json()


def checks(summary: dict[str, Any]) -> list[str]:
    return [p["text_tr"] for p in summary["handoff"]["prompts"] if p.get("code") == "medicine_check"]


async def test_c2_a_free_text_medicine_answer_with_a_penicillin_allergy_gives_the_staff_flag(
    make_app, staff_headers, inference
):
    """The asthma case: "ventalin" and "largopen" said to the medicines question (no entries), the
    penicillin allergy said to the allergy question; staff see the penicillin-group line. Issue #424: the
    two lists are answered in whichever order the booth asks them (the rules ask the allergy list first)."""
    async with client_for(make_app()) as client:
        sid, state = await start_visit(client, staff_headers, inference)
        said = {
            "medicine_list": (MEDICINES_SAID, MEDICINES_SAID),
            "allergy_list": (ALLERGY_SAID, ALLERGY_SAID),
        }
        state, done = await answer_in_any_order(client, sid, state, said, "c2")
        assert done == set(said), done  # both lists were asked
        summary = await staff(client, sid, staff_headers)
        assert any(
            t.startswith("Doktor dikkatine: penisilin grubu alerjisi bildirildi") and "Largopen" in t
            for t in checks(summary)
        ), summary["handoff"]["prompts"]
        # staff only: never in the patient's own state
        patient = (await client.get(f"/api/v1/sessions/{sid}/state")).json()
        assert "Doktor dikkatine" not in json.dumps(patient, ensure_ascii=False)
        # triage is unchanged by the check (staff only)
        assert state.get("red") is None


async def test_c2_the_allergy_told_in_the_yes_answer_gives_the_flag_before_and_after_the_end_check(
    make_app, staff_headers, inference
):
    """The transcript's own order: the medicines question answered in free text, then "var penisiline
    alerjim var …" to the allergy yes/no (the list told in the yes answer, checked later)."""
    async with client_for(make_app()) as client:
        sid, state = await to_question(client, staff_headers, inference, "current_medicines")
        asked: list[str] = []
        for n in range(80):
            if state["screen"] != "question":
                break
            q = state["question"]
            item = q["item_id"]
            asked.append(item)
            if item == "medicine_list":
                state = await reply(client, sid, item, MEDICINES_SAID, MEDICINES_SAID, f"t{n}")
            elif item == "allergies":
                state = await reply(client, sid, item, "yes", f"var {ALLERGY_SAID}", f"t{n}")
            elif item == "allergy_list":
                state = await reply(client, sid, item, ALLERGY_SAID, ALLERGY_SAID, f"t{n}")
            else:
                value = "yes" if item == "current_medicines" else safe_value(q)
                body = {"item_id": item, "value": value, "mode": "typed", "client_ts": f"t{n}"}
                r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
                assert r.status_code == 200, r.text
                state = r.json()
        assert "medicine_list" in asked
        before = await staff(client, sid, staff_headers)
        assert any("penisilin grubu" in t and "Largopen" in t for t in checks(before)), (
            asked,
            before["handoff"]["prompts"],
        )
        if state["screen"] in ("end_check", "confirm") and state.get("pending_confirmations"):
            r = await confirm(client, sid, confirm_all(state))
            assert r.status_code == 200, r.text
            after = await staff(client, sid, staff_headers)
            assert any("penisilin grubu" in t and "Largopen" in t for t in checks(after))


async def test_m5_an_ambiguous_fuzzy_medicine_is_shown_to_staff_as_ambiguous(
    make_app, staff_headers, inference
):
    """A heard name as close to Delix as to Eliquis ("eelix") to the medicines question: staff read
    "Delix / Eliquis? (doğrulayınız)", never Delix alone. ("glukofen", the round's own case, is the signed
    Glucophage alias since pack revision 13.)"""
    async with client_for(make_app()) as client:
        sid, state = await to_question(client, staff_headers, inference, "medicine_list")
        await reply(client, sid, "medicine_list", "eelix", "eelix", "m5")
        summary = await staff(client, sid, staff_headers)
        lines = next(x for x in summary["handoff"]["lists"] if x["item_id"] == "medicine_list")["entries"]
        assert [x["line_tr"] for x in lines] == ["Delix / Eliquis? (doğrulayınız)"]
        assert "Delix (ramipril)" not in json.dumps(summary, ensure_ascii=False)


async def test_m8_age_and_sex_first_and_a_list_told_in_the_yes_answer_is_not_asked_again(
    make_app, staff_headers, inference
):
    """The 74-year-old's RED core: "penisilin var kizim, kucukken dokuntu yapmisti" to the allergies and
    "var evladim, aspirin kardiyo iciyom her gun, seker ilaci glukofen" to the medicines name the lists;
    the core never asks them again, and age and sex are asked first."""
    async with client_for(make_app()) as client:
        sid = await at_narrative(client, staff_headers, "gastroenteroloji")
        inference.extract_facts = []
        state = await say(client, sid, "gecen hafta iki kere kakam komur gibi kapkara geldi")
        assert state["question"]["item_id"] == "blood_vomit_stool"
        state = await answer(client, sid, "blood_vomit_stool", "yes", "r1")
        assert state["screen"] == "red_core"
        said = {
            "allergies": "penisilin var kizim, kucukken dokuntu yapmisti",
            "current_medicines": "var evladim, aspirin kardiyo iciyom her gun, seker ilaci glukofen",
            "chronic_illness": "seker var",
        }
        values: dict[str, Any] = {"age_years": 74, "sex": "kadin"}
        asked = []
        n = 0
        while state["screen"] == "red_core" and n < 10:
            n += 1
            item = state["question"]["item_id"]
            asked.append(item)
            if item in said:
                state = await reply(client, sid, item, "yes", said[item], f"k{n}")
            else:
                state = await answer(client, sid, item, values.get(item, "no"), f"k{n}")
        assert asked[:2] == ["age_years", "sex"]
        assert "allergy_list" not in asked and "medicine_list" not in asked
        handoff = state["red"]["staff_handoff"]
        core = {r["item_id"]: r for r in handoff["core"]}
        assert core["age_years"]["status"] == core["sex"]["status"] == "answered"
        assert core["allergy_list"]["status"] == "told_unconfirmed"
        assert core["allergy_list"]["value_tr"] == "Hasta anlattı (doğrulanmadı): penisilin"
        assert core["medicine_list"]["status"] == "told_unconfirmed"
        assert "Aspirin" in core["medicine_list"]["value_tr"] and "kızım" not in json.dumps(
            core, ensure_ascii=False
        )


async def test_m8_said_filler_never_stays_in_a_stored_list(make_app, staff_headers, inference):
    """ "penisilin dedim ya kizim, baska yok" to the allergy list: stored and shown without the filler,
    and no junk "penisilin kızım" entry for staff."""
    async with client_for(make_app()) as client:
        sid, state = await to_question(client, staff_headers, inference, "allergy_list")
        text = "penisilin dedim ya kizim, baska yok"
        await reply(client, sid, "allergy_list", text, text, "f1")
        summary = await staff(client, sid, staff_headers)
        lines = next(x for x in summary["handoff"]["lists"] if x["item_id"] == "allergy_list")["entries"]
        assert [x["said"] for x in lines] == ["penisilin"]
        assert "kızım" not in json.dumps(summary["handoff"]["lists"], ensure_ascii=False)


async def test_m11_the_staff_red_text_lists_every_story_red_flag_with_its_episode(
    make_app, staff_headers, inference
):
    """The TIA story (weakness and speech, "15 dakika sürdü sonra geçti"): the staff RED text names both
    red flags with the patient's own clause and the episode, and the onset line carries the episode the
    patient told, for staff to confirm, instead of "hastaya sorun"."""
    async with client_for(make_app()) as client:
        _, state = await tia_to_red(client, staff_headers, inference)
        red = state["red"]
        text = red["staff_text_tr"]
        rows = {r["item_id"]: r for r in red["staff_handoff"]["story_red_flags"]}
        assert {"sudden_one_side_weakness", "sudden_speech_difficulty"} <= set(rows)
        [fired] = [i["item_id"] for i in red["staff_handoff"]["trigger"]["items"]]
        for item_id in ("sudden_one_side_weakness", "sudden_speech_difficulty"):
            row = rows[item_id]
            said = f"Hastanın kendi sözleri: “{row['quote_tr']}” ({row['episode_tr']})"
            assert (said if item_id == fired else f"{row['label_tr']} — {said}") in text
        episode = rows[fired]["episode_tr"]
        assert episode.lower() == "bu sabah · 15 dakika sürdü · geçti"
        assert f"Belirtilerin başlama saati / son normal görülme — Hasta: {episode} (teyit edin)" in text
        assert "hastaya sorun" not in text
        assert red["text_tr"] not in text


def test_m11_staff_red_text_without_an_episode_keeps_the_signed_onset_note() -> None:
    handoff = {
        "trigger": {
            "items": [{"item_id": "sudden_one_side_weakness", "label_tr": "Güçsüzlük", "value_tr": "Evet"}]
        },
        "story_red_flags": [
            {"item_id": "sudden_one_side_weakness", "label_tr": "Güçsüzlük", "quote_tr": "elim tutmadı"}
        ],
        "narrative_alert": [],
        "prompts": [
            {"code": "red_note", "text_tr": "Belirtilerin başlama saati / son normal görülme: hastaya sorun"}
        ],
    }
    assert staff_red_text(handoff) == (
        "Güçsüzlük: Evet. Hastanın kendi sözleri: “elim tutmadı”. "
        "Belirtilerin başlama saati / son normal görülme: hastaya sorun"
    )
