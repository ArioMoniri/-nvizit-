"""A medicine (allergy, condition) named as the reply to its yes/no question (owner report: "metoklioprit"
to "Her gün ya da düzenli kullandığınız bir ilaç var mı?" was "Sizi tam anlayamadım"): interpret returns
``list_reply`` (yes plus the entries, to confirm), records nothing, keeps denials as they were, and the
list-name lane is asked only when the GPU is warm and only names from the lexicon are shown."""

from __future__ import annotations

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.test_answer_integrity import answer_until, to_question
from tests.test_medicine_capture import interpret

pytestmark = pytest.mark.integration
make_app = redflag.make_app


async def test_a_misspelt_medicine_is_yes_plus_a_suggestion(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, state = await to_question(client, staff_headers, inference, "current_medicines")
        assert state["question"]["item_id"] == "current_medicines"
        body = await interpret(client, sid, "current_medicines", "metoklioprit")
        reply = body["list_reply"]
        assert reply["list_item_id"] == "medicine_list" and reply["kind"] == "medicines"
        assert reply["source"] == "rules" and reply["lexicon_version"].startswith("medicines_tr@")
        [e] = reply["entries"]
        assert (e["name"], e["ingredient"], e["status"], e["suggestions"], e["heard"]) == (
            "metoklopramid",
            "metoklopramid",
            "check",
            ["metoklopramid"],
            "metoklioprit",
        )
        # Never a silent yes: no candidate is taken, nothing is recorded.
        assert all(c["code"] == "yes" for c in body["candidates"])
        state = (await client.get(f"/api/v1/sessions/{sid}/state")).json()
        assert state["question"]["item_id"] == "current_medicines"
        # The model lane was not needed.
        assert "/internal/list-name" not in inference.paths()


@pytest.mark.parametrize("text", ["ilaç yok", "hiç kullanmıyorum", "metformin kullanmıyorum", "parol yok"])
async def test_denials_keep_their_reading(make_app, staff_headers, inference, text):
    async with client_for(make_app()) as client:
        sid, _ = await to_question(client, staff_headers, inference, "current_medicines")
        body = await interpret(client, sid, "current_medicines", text)
        assert body["list_reply"] is None
        assert [c["code"] for c in body["candidates"]] == ["no"]


async def test_occasional_use_is_a_checked_yes_in_revision_15(make_app, staff_headers, inference):
    # Revision 15 (item 24): an as-needed medicine is "yes" with a check, not a denial.
    async with client_for(make_app()) as client:
        sid, _ = await to_question(client, staff_headers, inference, "current_medicines")
        body = await interpret(client, sid, "current_medicines", "ara sıra ağrı kesici")
        assert body["list_reply"] is None
        assert [c["code"] for c in body["candidates"]] == ["yes"]
        assert body["candidates"][0]["confidence"] == "needs_check"


async def test_a_named_yes_with_a_dose_carries_the_dose(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await to_question(client, staff_headers, inference, "current_medicines")
        body = await interpret(client, sid, "current_medicines", "metformin bin günde iki")
        [e] = body["list_reply"]["entries"]
        assert (e["name"], e["dose"], e["frequency"]["times"]) == ("metformin", 1000, 2)
        # low speech-to-text confidence on the name: checked
        words = [{"w": "metformin", "p": 0.3}]
        body = await interpret(client, sid, "current_medicines", "metformin", stt_words=words)
        assert body["list_reply"]["entries"][0]["status"] == "check"


async def test_the_model_names_an_unknown_word_only_from_the_lexicon(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await to_question(client, staff_headers, inference, "current_medicines")
        inference.list_name_out = {"name": "metformin", "looks_like_name": True, "degraded": False}
        body = await interpret(client, sid, "current_medicines", "metfirmanol")
        sent = [b for p, b in inference.calls if p == "/internal/list-name"]
        assert sent and "metformin" in sent[-1]["names"] and sent[-1]["kind"] == "medicines"
        reply = body["list_reply"]
        assert reply["source"] == "llm"
        [e] = reply["entries"]
        assert (e["name"], e["reason"], e["status"]) == ("metformin", "model", "check")

        # A name the guard refuses: the patient's own words, unverified.
        inference.list_name_out = {"name": "metformin", "looks_like_name": True, "degraded": False}
        body = await interpret(client, sid, "current_medicines", "asprinex")
        [e] = body["list_reply"]["entries"]
        assert (e["name"], e["reason"], e["heard"]) == (None, "unverified", "asprinex")

        # Not a medicine name: nothing offered (the reply stays not understood).
        inference.list_name_out = {"name": None, "looks_like_name": False, "degraded": False}
        body = await interpret(client, sid, "current_medicines", "eczane")
        assert body["list_reply"] is None


async def test_with_the_gpu_cold_everything_is_rules_only(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await to_question(client, staff_headers, inference, "current_medicines")
        inference.gpu_state = "cold"
        inference.list_name_out = {"name": "metformin", "looks_like_name": True, "degraded": False}
        before = len([p for p in inference.paths() if p == "/internal/list-name"])
        body = await interpret(client, sid, "current_medicines", "metfirmanol")
        assert body["list_reply"] is None
        assert len([p for p in inference.paths() if p == "/internal/list-name"]) == before
        # The rules still read the live misspelling.
        body = await interpret(client, sid, "current_medicines", "metoklioprit")
        assert body["list_reply"]["entries"][0]["name"] == "metoklopramid"


async def test_answering_yes_then_the_list_with_the_carried_entry(make_app, staff_headers, inference):
    """What the booth posts after "Evet, bu": the yes (with the words), then the list step with the
    entry confirmed, exactly as a typed list answer."""
    async with client_for(make_app()) as client:
        sid, _ = await to_question(client, staff_headers, inference, "current_medicines")
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={
                "item_id": "current_medicines",
                "value": "yes",
                "mode": "typed",
                "client_ts": "2026-12-12T10:00:00Z",
                "text": "metoklioprit",
            },
        )
        assert r.status_code == 200, r.text
        # The list step comes when the planner reaches it (the booth carries the entry until then).
        await answer_until(client, sid, r.json(), "medicine_list", "c")
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={
                "item_id": "medicine_list",
                "value": "metoklioprit",
                "mode": "typed",
                "client_ts": "2026-12-12T10:00:05Z",
                "text": "metoklioprit",
                "entries": [
                    {
                        "said": "metoklioprit",
                        "name": "metoklopramid",
                        "ingredient": "metoklopramid",
                        "match": "fuzzy",
                        "score": 0.75,
                        "decision": "confirmed",
                    }
                ],
            },
        )
        assert r.status_code == 200, r.text
        summary = (await client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)).json()
        [lst] = summary["handoff"]["lists"]
        [line] = lst["entries"]
        assert (line["line_tr"], line["decision_tr"]) == ("metoklopramid", "hasta onayladı")


async def test_icd_codes_and_condition_names_for_the_chronic_illness_question(
    make_app, staff_headers, inference
):
    async with client_for(make_app()) as client:
        sid, state = await to_question(client, staff_headers, inference, "chronic_illness")
        assert state["question"]["item_id"] == "chronic_illness"
        for text, code, icd in [
            ("E11", "diabetes", "E11"),
            ("ı on", "hypertension", "I10"),
            ("astım", "asthma", None),
        ]:
            body = await interpret(client, sid, "chronic_illness", text)
            [e] = body["list_reply"]["entries"]
            assert (e["code"], e["icd"], body["list_reply"]["list_item_id"]) == (
                code,
                icd,
                "chronic_illness_list",
            )
        [e] = (await interpret(client, sid, "chronic_illness", "K58"))["list_reply"]["entries"]
        assert (e["name"], e["icd"], e["reason"]) == (None, "K58", "icd_unmapped")
        body = await interpret(client, sid, "chronic_illness", "şekerim yok")
        assert body["list_reply"] is None


async def test_a_confirmed_icd_code_reaches_staff(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, state = await to_question(client, staff_headers, inference, "chronic_illness")
        body = {
            "item_id": "chronic_illness",
            "value": "yes",
            "mode": "typed",
            "client_ts": "d1",
            "text": "K58",
        }
        r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
        assert r.status_code == 200, r.text
        await answer_until(client, sid, r.json(), "chronic_illness_list", "d")
        entry = {"said": "K58", "name": "K58", "match": "unknown", "icd": "k58", "decision": "typed"}
        body = {
            "item_id": "chronic_illness_list",
            "value": "K58",
            "mode": "typed",
            "client_ts": "d2",
            "entries": [entry],
        }
        r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
        assert r.status_code == 200, r.text
        summary = (await client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)).json()
        [lst] = [x for x in summary["handoff"]["lists"] if x["item_id"] == "chronic_illness_list"]
        [line] = lst["entries"]
        assert line["icd"] == "K58" and line["line_tr"] == "K58 (ICD-10 K58)" and line["code"] is None
