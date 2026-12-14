"""Simulation round 14 (rules only) over the API with the real engine and content/packs: the reader
findings the booth carries.

- M7: the two-part red flag "Aşırı uyku hâli ya da kafa karışıklığı" answered with one part affirmed and
  the other denied abstains (``mixed_parts``) at the question: the keyword reader never turns the "yok"
  into a "Hayır" (it did, and the end-check edit then read the same words as "Evet", and a RED).
- M8: a hedged answer ("alerji? bilmiyorum. yok galiba") is kept as said with ``uncertain`` and also
  waits in the end check (origin ``answer_check``).

The extraction stub reads nothing: what reaches the views is the rules'.
"""

from __future__ import annotations

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.test_medicine_capture import events, interpret
from tests.test_r12_told import answer_rest, post_answer
from tests.test_r13_flow import origins, thirst_story

pytestmark = pytest.mark.integration
make_app = redflag.make_app


async def test_m7_a_mixed_two_part_red_flag_reply_abstains_at_the_question(
    make_app, staff_headers, inference
):
    app = make_app()
    async with client_for(app) as client:
        sid, state = await thirst_story(client, staff_headers)
        n = 0
        while state["screen"] == "question" and state["question"]["item_id"] != "drowsy_confused":
            n += 1
            assert n < 80
            q = state["question"]
            # the thirst and the urination asked "yes": the hyperglycaemia module, with its warning signs
            value = "yes" if q["item_id"] in {"polydipsia", "polyuria"} else redflag.safe_value(q)
            body = {"item_id": q["item_id"], "value": value, "mode": "typed", "client_ts": f"d{n}"}
            state = await post_answer(client, sid, body)
        assert state["question"]["item_id"] == "drowsy_confused"
        text = "uykulu biraz evet, yorgun oldugu icin. kafa karismak yok"  # P8, as typed
        read = await interpret(client, sid, "drowsy_confused", text)
        assert read["candidates"] == [] and read["abstain"] == "mixed_parts", read


async def test_m8_a_hedged_no_is_uncertain_and_waits_in_the_end_check(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, state = await thirst_story(client, staff_headers)
        text = "alerji? bilmiyorum. yok galiba"
        state = await answer_rest(client, sid, state, {"allergies": ("no", text)})
        assert state["screen"] == "confirm"
        recorded = [
            e
            for e in await events(app, sid)
            if e.type == "answer_recorded" and e.payload.get("item_id") == "allergies"
        ]
        assert recorded and recorded[-1].payload.get("uncertain") is True, recorded
        assert recorded[-1].payload.get("check") is True
        assert origins(state).get("allergies") == "answer_check", origins(state)
