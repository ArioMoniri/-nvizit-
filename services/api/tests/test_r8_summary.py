"""Simulation round 8 (main 0f7d2aa) over the API with the real engine and content/packs:

- F2: a fact told in the story but never confirmed is never "Sorulmadı" on the patient's summary (on a
  RED there is no end check); the staff handoff lists every story red-flag "yes" as its own row.
- F3: the S4 bleeding-risk staff line also reads the told (unconfirmed) medicine text on a RED.
- F11: a free-text medicine list is one value, never alternatives.
- F15: the read-back does not repeat what another line says.
- F16: an end-check edit result reads as the summary does.
- F17: a number said as a bound is checked, and the words are kept with the answer.
- F19: a neurological red flag's row carries the patient's sentences with their time words.

The extraction stub stands in for the model; what reaches the summary and the handoff is the API's own work.
"""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.flows import patient_summary
from tests.test_answer_integrity import check_with_edit, reply, to_question
from tests.test_confirm_redflag import at_narrative, fact, say

pytestmark = pytest.mark.integration
make_app = redflag.make_app

PATIENT_TOLD = "Anlattınız, kontrol edilmedi"
STAFF_TOLD = "Hasta anlattı (doğrulanmadı)"
MEDS = "her gün aspirin bi de ağrı kesici içiyorum, şekerim de var metformin kullanıyom"
MELENA = "dışkım kömür gibi kapkaraydı"
TIA = "bu sabah sağ elim tutmadı, konuşamadım. 15 dakika sürdü sonra geçti"


def spanned(item_id: str, value: Any, text: str, words: str) -> dict[str, Any]:
    start = text.index(words)
    return {**fact(item_id, value), "spans": [{"start": start, "end": start + len(words)}]}


async def answer(client, sid: str, item_id: str, value: Any, tag: str) -> dict[str, Any]:
    body = {"item_id": item_id, "value": value, "mode": "typed", "client_ts": tag}
    r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
    assert r.status_code == 200, r.text
    return r.json()


async def summary(client, sid: str) -> dict[str, Any]:
    return await patient_summary(client, sid)


def items_of(body: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {i["item_id"]: i for s in body["sections"] for i in s["items"]}


async def melena_to_red(client, staff_headers, inference, medicine_list: str) -> tuple[str, dict[str, Any]]:
    sid, _ = await at_narrative(client, staff_headers, "gastroenteroloji")
    inference.extract_facts = [
        fact("current_medicines", "yes"),
        fact("medicine_list", medicine_list),
        fact("diabetes", "yes"),
    ]
    state = await say(client, sid, text=MEDS)
    assert state["screen"] == "narrative"
    inference.extract_facts = []
    state = await say(client, sid, text=MELENA)
    assert state["question"]["item_id"] == "blood_vomit_stool"
    state = await answer(client, sid, "blood_vomit_stool", "yes", "r1")
    assert state["screen"] == "red_core"
    return sid, state


async def tia_to_red(client, staff_headers, inference) -> tuple[str, dict[str, Any]]:
    sid, _ = await at_narrative(client, staff_headers, "noroloji")
    inference.extract_facts = [
        spanned("sudden_one_side_weakness", "yes", TIA, "sağ elim tutmadı"),
        spanned("sudden_speech_difficulty", "yes", TIA, "konuşamadım"),
        spanned("hypertension", "yes", TIA, "bu sabah"),
    ]
    state = await say(client, sid, text=TIA)
    assert state["narrative"]["closed_reason"] == "red_flag"
    q = state["question"]["item_id"]
    assert q in {"sudden_one_side_weakness", "sudden_speech_difficulty"}
    state = await answer(client, sid, q, "yes", "t1")
    assert state["screen"] == "red_core"
    return sid, state


# ------------------------------------------------------------------ F2: told facts on the patient summary


async def test_p6_the_second_red_flag_is_not_not_asked(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, state = await tia_to_red(client, staff_headers, inference)
        body = await summary(client, sid)
        items = items_of(body)
        asked = state["red"]["staff_handoff"]["trigger"]["items"][0]["item_id"]
        other = ({"sudden_one_side_weakness", "sudden_speech_difficulty"} - {asked}).pop()
        assert items[other]["status"] == "told_unconfirmed"
        assert items[other]["value_tr"] == f"{PATIENT_TOLD}: Evet"
        assert items["hypertension"]["status"] == "told_unconfirmed"
        # Never read back, never the staff marker, no evidence of a confirmed answer.
        assert items[other]["evidence"] == [] and "source" not in items[other]
        assert f"{items[other]['label_tr']}:" not in body["readback_text_tr"]
        assert STAFF_TOLD not in json.dumps(body, ensure_ascii=False)
        assert other in body["unconfirmed"]
        # No told item ever reads "Sorulmadı".
        for item_id in body["unconfirmed"]:
            if item_id in items:
                assert items[item_id]["status"] == "told_unconfirmed"


async def test_p6_the_handoff_lists_each_story_red_flag_with_its_time_words(
    make_app, staff_headers, inference
):
    async with client_for(make_app()) as client:
        sid, state = await tia_to_red(client, staff_headers, inference)
        handoff = state["red"]["staff_handoff"]
        rows = {r["item_id"]: r for r in handoff["story_red_flags"]}
        assert set(rows) == {"sudden_one_side_weakness", "sudden_speech_difficulty"}
        for row in rows.values():
            said = row["said_tr"].lower()
            assert "bu sabah" in said and "15 dakika" in said
        r = await client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)
        assert r.status_code == 200, r.text
        assert r.json()["handoff"] == handoff
        # Staff rows only: never on the patient's summary.
        assert "said_tr" not in json.dumps(await summary(client, sid), ensure_ascii=False)


async def test_a_red_flag_answered_no_is_not_a_story_red_flag_row(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=False)) as client:
        sid, _ = await at_narrative(client, staff_headers, "noroloji")
        inference.extract_facts = [fact("sudden_one_side_weakness", "yes")]
        state = await say(client, sid, text="sol tarafim bir garip oldu")
        assert state["question"]["item_id"] == "sudden_one_side_weakness"
        await answer(client, sid, "sudden_one_side_weakness", "no", "t1")
        body = (await client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)).json()
        assert body["handoff"]["story_red_flags"] == []
        assert [c["item_id"] for c in body["handoff"]["conflicts"]] == ["sudden_one_side_weakness"]
        # Revision 30 (TOLD_GATE_KEPT, owner-signed; C-MED #271): a red flag the story told and the patient
        # then denied reaches staff as a «Çelişki» line, not as a bare negative, and never in the patient's
        # second-person text.
        story = body["story_text_tr"]
        assert "Çelişki: Tek tarafta ani güçsüzlük veya uyuşma" in story, story
        assert "hikâyede “Evet” anlattı; soruda “Hayır” dedi." in story, story
        assert "belirttiniz" not in story
        patient = (await summary(client, sid))["readback_text_tr"]
        assert "olmadığını" not in patient and "doğrulanmadı" not in patient


async def test_a_red_flag_the_story_did_not_tell_answered_no_is_a_staff_negative(
    make_app, staff_headers, inference
):
    # C-MED (#271): the other case of the test above. A red flag the story did not tell, asked and answered
    # «no», still reaches the staff story as «…olmadığını belirtiyor.»; its loss would be a staff-story loss.
    async with client_for(make_app(decision_model=False)) as client:
        sid, _ = await at_narrative(client, staff_headers, "noroloji")
        inference.extract_facts = []
        state = await say(client, sid, text="bir suredir basim donuyor", done=True)
        denied = []
        for n in range(12):
            q = state.get("question")
            if not q or q["kind"] != "yes_no":
                break
            denied.append(q["item_id"])
            state = await answer(client, sid, q["item_id"], "no", f"n{n}")
        assert denied, state
        body = (await client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)).json()
        assert body["handoff"]["story_red_flags"] == []
        story = body["story_text_tr"]
        assert "olmadığını belirtiyor." in story and "Çelişki" not in story, (denied, story)


# ------------------------------------------------------------------ F3: bleeding risk from told medicines


async def test_p4_bleeding_risk_reads_the_told_medicines(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        _, state = await melena_to_red(client, staff_headers, inference, "aspirin, ağrı kesici, metformin")
        prompts = {p["code"]: p["text_tr"] for p in state["red"]["staff_handoff"]["prompts"]}
        line = prompts["bleeding_risk"]
        assert line.startswith("Kanama riskini artırabilecek ilaç (doğrulanmadı): ")
        assert "Aspirin" in line and "ağrı kesici" in line
        assert "metformin" not in line.lower()


async def test_no_bleeding_line_without_such_a_medicine(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        _, state = await melena_to_red(client, staff_headers, inference, "metformin, parol")
        codes = [p["code"] for p in state["red"]["staff_handoff"]["prompts"]]
        assert "bleeding_risk" not in codes


def test_told_bleeding_names_unit() -> None:
    from onvizit_api.staff_view import told_bleeding_names

    assert told_bleeding_names("her gün coraspin, bir de kan sulandırıcı ve majezik") == [
        "Coraspin",
        "kan sulandırıcı",
        "Majezik",
    ]
    # A named analgesic is not an NSAID; the class word "ağrı kesici" may be one.
    assert told_bleeding_names("parol içiyorum") == []
    assert told_bleeding_names("ağrı kesici içiyorum") == ["ağrı kesici"]


def test_told_span_text_unit() -> None:
    from onvizit_api.staff_view import told_span_text

    start = TIA.index("konuşamadım")
    said = told_span_text(TIA, [(start, start + len("konuşamadım"))])
    assert said is not None and "bu sabah" in said and "15 dakika" in said
    assert told_span_text("elim tutmadı", []) is None
    assert told_span_text("elim tutmadı", [(0, 4)]) == "elim tutmadı"


# ------------------------------------------------------------------ F11: one list value


async def test_a_medicine_list_is_one_value_not_alternatives(make_app, staff_headers, inference):
    text = "tansiyon hapı dedim… bi de ağrı kesici içiyom arada"
    async with client_for(make_app()) as client:
        sid, _ = await to_question(client, staff_headers, inference, "medicine_list")
        inference.interpret_out = {
            "candidates": [
                {"value": "tansiyon hapı", "quote": "tansiyon hapı", "confidence": "needs_check"},
                {"value": "ağrı kesici", "quote": "ağrı kesici", "confidence": "needs_check"},
            ]
        }
        r = await client.post(f"/api/v1/sessions/{sid}/answers/medicine_list/interpret", json={"text": text})
        assert r.status_code == 200, r.text
        body = r.json()
        [only] = body["candidates"]
        assert "tansiyon hapı" in only["value"] and "ağrı kesici" in only["value"]
        assert only["confidence"] == "needs_check"
        assert len(body["entries"]) == 2


def test_one_list_candidate_unit() -> None:
    from onvizit_api.booth_service import BoothService

    svc = SimpleNamespace(lexicons=None)
    one = BoothService.one_list_candidate(svc, [{"value": "aspirin", "quote": "aspirin"}], "aspirin")  # type: ignore[arg-type]
    assert one == [
        {
            "value": "aspirin",
            "quote": "aspirin",
            "confirm_explicitly": False,
            "confidence": None,
            "related": [],
        }
    ]
    joined = BoothService.one_list_candidate(  # type: ignore[arg-type]
        svc,
        [
            {"value": "aspirin", "quote": "aspirin", "confidence": "confident"},
            {"value": "aspirin ve parol", "quote": "aspirin ve parol", "confidence": "confident"},
        ],
        "aspirin ve parol",
    )
    assert [c["value"] for c in joined] == ["aspirin ve parol"]
    assert joined[0]["confidence"] == "needs_check"
    assert BoothService.one_list_candidate(svc, [], "x") == []  # type: ignore[arg-type]


# ------------------------------------------------------------------ F15: read-back duplicates


def test_deterministic_readback_folds_duplicates() -> None:
    from onvizit_api.booth_service import deterministic_readback

    def row(item_id: str, label: str, value: str, status: str = "answered") -> dict[str, str]:
        return {"item_id": item_id, "label_tr": label, "value_tr": value, "status": status}

    text = deterministic_readback(
        {
            "sections": [
                {
                    "items": [
                        row("onset", "Başlangıç", "3 gün önce"),
                        row("onset_unit", "Süre birimi", "Gün"),
                        row("onset_amount", "Geçen süre", "3 gün önce"),
                        row("pain_location", "Ağrının yeri", "Diz"),
                        row("pain_sites", "Ağrının yeri", "Bel"),
                        row("x", "Konuşma", f"{PATIENT_TOLD}: Evet", "told_unconfirmed"),
                    ]
                }
            ]
        }
    )
    assert text == "Başlangıç: 3 gün önce. Ağrının yeri: Bel, Diz."


# ------------------------------------------------------------------ F16: edit result agrees with the summary


async def test_an_onset_edit_in_the_same_bucket_reads_its_amount(make_app, staff_headers, inference):
    """P5: the edit "3 gün önce" on a told "Birkaç gün önce" returned noted/"Birkaç gün önce" while the
    summary showed "3 gün önce"."""
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers)
        story = [fact("chief_complaint", "halsizim"), fact("onset", "few_days")]
        body, res = await check_with_edit(client, sid, inference, story, "onset", "3 gün önce")
        assert res["status"] == "applied" and res["value"] == "few_days"
        assert res["value_tr"] == "3 gün önce"
        await redflag.answer_all(client, sid, body, "b")
        assert items_of(await summary(client, sid))["onset"]["value_tr"] == res["value_tr"]


# ------------------------------------------------------------------ F17: a bound is not an exact number


async def test_a_number_said_as_a_bound_is_checked_and_keeps_the_words(make_app, staff_headers, inference):
    words = "en az 40, tam bilmiyorum"
    async with client_for(make_app()) as client:
        sid, _ = await to_question(client, staff_headers, inference, "age_years")
        r = await client.post(f"/api/v1/sessions/{sid}/answers/age_years/interpret", json={"text": words})
        assert r.status_code == 200, r.text
        assert all(c["confidence"] == "needs_check" for c in r.json()["candidates"])
        await reply(client, sid, "age_years", 40, words, "n1")
        staff = await client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)
        items = items_of(staff.json())
        assert "en az 40" in items["age_years"]["value_tr"]
        assert "note" in [e["kind"] for e in items_of(await summary(client, sid))["age_years"]["evidence"]]


async def test_a_plain_number_keeps_no_note(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await to_question(client, staff_headers, inference, "age_years")
        await reply(client, sid, "age_years", 40, "40", "n1")
        items = items_of(await summary(client, sid))
        assert [e["kind"] for e in items["age_years"]["evidence"]] == ["answer"]
