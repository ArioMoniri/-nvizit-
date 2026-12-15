"""Simulation round 19 (rules only) over the API with the real engine and content/packs: the reply reader
and the records. Each case replays a quoted reply or edit of the round-19 transcripts.

- M6: "kalp var tansiyon var" to the chronic-illness question failed the interpret response (the vague
  "kalp" entry's reason ``vague`` was not in the response model): the booth read nothing three times. It
  is a checked yes with both conditions now; "dizlerum kireçlenmiş dediler, başka bişey bilmeyrum" is a
  yes, never "Bilmiyorum".
- M2: "yok ama nefesim daralıyo" to the chest-pain question is a checked no that waits in the end check;
  the words the answer did not use reach staff ("Hastanın sözleri").
- m2: the end-check severity edit "simdi 6, sabahlari 8" is 6 for now and 8 at its worst, never 8 with a
  note.
- M7: the end-check pain-site edit "Sol bel, böğrün arkası" keeps "Bel" and never adds "Göğüs"; the
  words stay the patient's note.

The extraction stub reads nothing (the GPU warming all round): what reaches the views is the rules'.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.test_answer_integrity import to_question
from tests.test_confirm_redflag import at_narrative, say
from tests.test_medicine_clarify_api import staff
from tests.test_r11_brief import answer_until, staff_rows
from tests.test_r13_flow import origins
from tests.test_r15_records import _reader, _spec, _terms

make_app = redflag.make_app


async def _interpret(client, sid: str, item_id: str, text: str) -> dict[str, Any]:
    r = await client.post(f"/api/v1/sessions/{sid}/answers/{item_id}/interpret", json={"text": text})
    assert r.status_code == 200, r.text
    return r.json()


# ------------------------------------------------------------------ M6


@pytest.mark.integration
async def test_m6_heart_and_blood_pressure_named_read_as_a_yes_with_both(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await to_question(client, staff_headers, inference, "chronic_illness", "ortopedi")
        for text in ("kalp var tansiyon var", "var. kalp ile tansiyon"):  # P2, live: read nothing twice
            body = await _interpret(client, sid, "chronic_illness", text)
            assert [c["code"] for c in body["candidates"]] == ["yes"], body
            codes = [e["code"] for e in (body["list_reply"] or {}).get("entries") or []]
            assert codes == ["heart", "hypertension"], body["list_reply"]
            vague = [e for e in body["list_reply"]["entries"] if e["code"] == "heart"]
            assert vague[0]["status"] == "check" and vague[0]["reason"] == "vague", vague


@pytest.mark.integration
async def test_m6_a_named_condition_with_a_baska_bilmiyorum_tail_is_a_yes(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await to_question(client, staff_headers, inference, "chronic_illness", "ortopedi")
        body = await _interpret(
            client, sid, "chronic_illness", "dizlerum kireçlenmiş dediler, başka bişey bilmeyrum"
        )
        assert [(c["code"], c["confidence"]) for c in body["candidates"]] == [("yes", "needs_check")], body


# ------------------------------------------------------------------ M2


@pytest.mark.integration
async def test_m2_a_no_beside_breathlessness_is_a_checked_no_and_the_words_reach_staff(
    make_app, staff_headers, inference
):
    reply = "yok ama nefesim daralıyo"  # P5, live: abstained and asked again
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, "kardiyoloji")
        state = await say(client, sid, text="bir aydır ayaklarım şişiyo", done=True)
        state = await answer_until(client, sid, state, {}, stop="chest_pain_present")
        assert state["question"]["item_id"] == "chest_pain_present", state["question"]
        body = await _interpret(client, sid, "chest_pain_present", reply)
        assert [(c["code"], c["confidence"]) for c in body["candidates"]] == [("no", "needs_check")], body
        assert body["abstain"] is None, body
        state = await answer_until(client, sid, state, {}, texts={"chest_pain_present": ("no", reply)})
        assert state["screen"] == "confirm", state["screen"]
        assert origins(state).get("chest_pain_present") == "answer_check", origins(state)
        row = staff_rows(await staff(client, sid, staff_headers))["chest_pain_present"]
        assert "nefesim daralıyo" in str(row.get("residue_tr")), row


# ------------------------------------------------------------------ m2 (unit, no database)


@pytest.mark.parametrize("text", ["simdi 6, sabahlari 8", "şimdi 6, sabahları 8"])
def test_m2_the_severity_edit_takes_the_number_for_now(text: str) -> None:
    reading = _reader().read_edit(None, _spec("noroloji", "severity"), 8, text)  # type: ignore[arg-type]
    assert reading.value == 6, reading


# ------------------------------------------------------------------ M7 (unit, no database)


def test_m7_the_flank_edit_keeps_the_low_back_and_never_adds_the_chest() -> None:
    spec = _spec("uroloji", "pain_sites")
    reader = _reader()
    # The pack's own terms, with the signed aliases ("boğrum" is an alias of Göğüs).
    reader.reader_terms = lambda loaded, spec, question=None: _terms("uroloji", "pain_sites")  # type: ignore[method-assign]
    reading = reader.read_edit(None, spec, ["bel"], "Sol bel, böğrün arkası")  # type: ignore[arg-type]
    assert reading.value == ["bel"], reading
    assert reading.noted and "böğrün arkası" in reading.unmatched, reading
