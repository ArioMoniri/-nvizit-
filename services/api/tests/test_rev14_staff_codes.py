"""Revision 14 ("full lists + codes"): staff see the ATC code of a parsed medicine and the ICD-10 category of
a parsed condition next to the entry; the patient never does (the interpret reply and the patient's entries
carry no codes)."""

from __future__ import annotations

import pytest
from onvizit_protocols.medicines import load_lexicons

from onvizit_api import list_capture
from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.test_answer_integrity import answer_until, to_question
from tests.test_medicine_capture import interpret

make_app = redflag.make_app
LEX = load_lexicons()


def test_rev14_staff_lines_carry_atc_and_icd10_codes() -> None:
    meds = [{"said": "glifor", "name": "Glifor", "ingredient": "metformin", "decision": "confirmed"}]
    [m] = list_capture.staff_lines(meds, LEX, "medicines")
    assert (m["atc"], m["icd10"]) == ("A10BA02", None)
    conds = [{"said": "şeker", "name": "Diyabet", "code": "diabetes", "decision": "confirmed"}]
    [c] = list_capture.staff_lines(conds, LEX, "conditions")
    assert (c["atc"], c["icd10"]) == (None, "E10–E14")
    # a told name the lexicon does not know, an allergy code: no code is made up
    [t] = list_capture.staff_lines(
        [{"said": "yumos", "name": "yumos", "decision": "as_told"}], LEX, "medicines"
    )
    assert (t["atc"], t["icd10"]) == (None, None)
    [a] = list_capture.staff_lines(
        [{"name": "Polen", "code": "pollen", "decision": "typed"}], LEX, "allergies"
    )
    assert a["icd10"] is None
    # the line itself is unchanged (it is also the red-screen handoff's text)
    assert list_capture.staff_lines(meds)[0]["line_tr"] == m["line_tr"]


@pytest.mark.integration
async def test_rev14_codes_reach_staff_never_the_patient(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await to_question(client, staff_headers, inference, "current_medicines")
        body = await interpret(client, sid, "current_medicines", "Glifor")
        assert "A10BA02" not in str(body)
        sid, _ = await to_question(client, staff_headers, inference, "chronic_illness")
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={
                "item_id": "chronic_illness",
                "value": "yes",
                "mode": "typed",
                "client_ts": "d1",
                "text": "astım",
            },
        )
        assert r.status_code == 200, r.text
        await answer_until(client, sid, r.json(), "chronic_illness_list", "d")
        entry = {"said": "astım", "name": "Astım", "code": "asthma", "match": "exact", "decision": "typed"}
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={
                "item_id": "chronic_illness_list",
                "value": "astım",
                "mode": "typed",
                "client_ts": "d2",
                "entries": [entry],
            },
        )
        assert r.status_code == 200, r.text
        assert "J45" not in r.text
        summary = (await client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)).json()
        [lst] = [x for x in summary["handoff"]["lists"] if x["item_id"] == "chronic_illness_list"]
        [line] = lst["entries"]
        assert (line["code"], line["icd10"], line["atc"]) == ("asthma", "J45–J46", None)
