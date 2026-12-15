"""Simulation round 20 (rules only) over the API with the real engine and content/packs: the reply reader
and the records. Each case replays a quoted reply or edit of the round-20 transcripts.

- C4: "ventolin. 2 saatte bi. pek ise yaramiyo" to the regular-medicine question is a checked yes with the
  named medicine passed on to the medicine list (it was a confident "no", the inhaler lost).
- Major: an end-check edit "Hayir duzenli degil, ara sira minoset iciyom" on "Düzenli ilaç: Evet" applies
  the "no" and keeps the words as the patient's note (it was "noted", the yes kept).
- Major: a confirm request naming an unknown fact is refused with an error naming it; nothing of the
  batch is written (the panel saw no error for a mistyped id).
- Minor: "simdi dedim ya, tansiyon ilaci ile aspirin" never keeps "şimdi" as a medicine.

The extraction stub reads nothing (the GPU warming all round): what reaches the views is the rules'.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.flows import patient_summary
from tests.test_answer_integrity import pending, to_question
from tests.test_r18_endcheck import _p1

pytestmark = pytest.mark.integration
make_app = redflag.make_app


async def _interpret(client, sid: str, item_id: str, text: str) -> dict[str, Any]:
    r = await client.post(f"/api/v1/sessions/{sid}/answers/{item_id}/interpret", json={"text": text})
    assert r.status_code == 200, r.text
    return r.json()


async def test_c4_a_named_reliever_is_a_checked_yes_and_its_name_reaches_the_list(
    make_app, staff_headers, inference
):
    text = "ventolin. 2 saatte bi. pek ise yaramiyo"  # P7, live: a confident "no", Ventolin lost
    async with client_for(make_app()) as client:
        sid, state = await to_question(
            client, staff_headers, inference, "current_medicines", "gogus_hastaliklari"
        )
        body = await _interpret(client, sid, "current_medicines", text)
        assert [(c["code"], c["confidence"]) for c in body["candidates"]] == [("yes", "needs_check")], body
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={
                "item_id": "current_medicines",
                "value": "yes",
                "text": text,
                "mode": "typed",
                "client_ts": "c4",
            },
        )
        assert r.status_code == 200, r.text
        told = pending(r.json()).get("medicine_list")
        assert told is not None and "ventolin" in str(told.get("value")).lower(), pending(r.json())


async def test_an_end_check_edit_starting_with_hayir_applies_no_with_a_note(
    make_app, staff_headers, inference
):
    async with client_for(make_app()) as client:
        sid, state = await _p1(client, staff_headers)
        facts = state["pending_confirmations"]
        assert any(f["item_id"] == "current_medicines" for f in facts), [f["item_id"] for f in facts]
        text = "Hayir duzenli degil, ara sira minoset iciyom"  # P3, live: "noted", Evet kept
        decisions = [
            {"fact_id": f["fact_id"], "decision": "edit", "value": {"text": text}}
            if f["item_id"] == "current_medicines"
            else {"fact_id": f["fact_id"], "decision": "confirm"}
            for f in facts
        ]
        r = await client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
        assert r.status_code == 200, r.text
        results = [e for e in r.json()["edit_results"] if e.get("item_id") == "current_medicines"]
        assert results and results[0]["status"] in ("applied", "noted"), results
        rows = {
            i["item_id"]: i for sec in (await patient_summary(client, sid))["sections"] for i in sec["items"]
        }
        row = rows["current_medicines"]
        assert row["status"] == "answered" and str(row["value_tr"]).startswith("Hayır"), row
        assert "minoset" in str(row["value_tr"]), row  # the patient's words kept as the note


async def test_an_unknown_fact_id_in_a_confirm_request_is_an_error(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, state = await _p1(client, staff_headers)
        facts = state["pending_confirmations"]
        good = facts[0]["fact_id"]
        typo = good[:-1] + ("0" if good[-1] != "0" else "1")
        decisions = [
            {"fact_id": good, "decision": "confirm"},
            {"fact_id": typo, "decision": "edit", "value": {"text": "Sol el bileği"}},
        ]
        r = await client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
        assert r.status_code >= 400, r.text
        assert r.json()["error"]["code"] == "unknown_fact", r.text
        s = await client.get(f"/api/v1/sessions/{sid}/state")
        assert good in [f["fact_id"] for f in s.json()["pending_confirmations"]], (
            "nothing of the batch written"
        )


async def test_simdi_is_never_a_medicine(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await to_question(client, staff_headers, inference, "medicine_list")
        body = await _interpret(client, sid, "medicine_list", "simdi dedim ya, tansiyon ilaci ile aspirin")
        values = [str(c.get("value") or c.get("label")) for c in body["candidates"]]
        assert values and all("şimdi" not in v.lower() and "simdi" not in v.lower() for v in values), body
