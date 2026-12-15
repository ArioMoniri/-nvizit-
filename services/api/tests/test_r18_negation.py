"""Simulation round 18 (rules only) over the API with the real engine and content/packs: the negation
defects of the round's review, as staff see them.

- M2: a story red flag said only in a denied clause ("bayılma falan da olmadı") raises no told fact and,
  answered "no", no "Hikâyede anlattı, soruya Hayır dedi" conflict; an affirmed one still does.
- C1: medicines told in the story beside a "no" to the regular-medicine question is a staff conflict.

The extraction stub reads nothing: what reaches the views is the rules'.
"""

from __future__ import annotations

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.test_confirm_redflag import at_narrative, say
from tests.test_medicine_clarify_api import staff
from tests.test_r12_told import post_answer, told
from tests.test_r13_flow import until

pytestmark = pytest.mark.integration
make_app = redflag.make_app


async def _answer(client, sid: str, item_id: str, value: str, tag: str):
    body = {"item_id": item_id, "value": value, "mode": "typed", "client_ts": tag}
    return await post_answer(client, sid, body)


async def test_m2_a_denied_fainting_in_the_story_is_no_conflict(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, "kardiyoloji")
        state = await say(
            client, sid, text="kalbim cok carpiyo, bayılma falan da olmadı çok şükür", done=True
        )
        assert "syncope" not in told(state)
        state = await until(client, sid, state, "syncope")
        assert state["question"]["item_id"] == "syncope"
        await _answer(client, sid, "syncope", "no", "s1")
        body = await staff(client, sid, staff_headers)
        assert [c for c in body["handoff"]["conflicts"] if c["item_id"] == "syncope"] == []


async def test_m2_an_affirmed_fainting_answered_no_is_still_a_conflict(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, "kardiyoloji")
        state = await say(client, sid, text="kalbim cok carpiyo, dun bayildim", done=True)
        assert told(state).get("syncope") == "yes"
        state = await until(client, sid, state, "syncope")
        await _answer(client, sid, "syncope", "no", "s1")
        body = await staff(client, sid, staff_headers)
        assert [c["said"] for c in body["handoff"]["conflicts"] if c["item_id"] == "syncope"] == ["alert"]


async def test_c1_told_medicines_beside_a_no_to_regular_use_is_a_conflict(make_app, staff_headers, inference):
    """The story tells the medicine ("kalp için coumadin içiyorum"); at the end check the patient turns the
    told regular-medicine "yes" into "no". The list is dropped (sim review r16 M4); staff see the conflict."""
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, "ortopedi")
        state = await say(client, sid, text="dizim agriyor, dustum. kalp icin coumadin iciyorum", done=True)
        assert told(state).get("current_medicines") == "yes" and told(state).get("medicine_list")
        state = await until(client, sid, state, "__end__")
        assert state["screen"] == "confirm"
        decisions = [
            {"fact_id": f["fact_id"], "decision": "edit", "value": {"value": "no"}}
            if f["item_id"] == "current_medicines"
            else {"fact_id": f["fact_id"], "decision": "confirm"}
            for f in state["pending_confirmations"]
        ]
        r = await client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
        assert r.status_code == 200, r.text
        body = await staff(client, sid, staff_headers)
        conflicts = [c for c in body["handoff"]["conflicts"] if c["item_id"] == "current_medicines"]
        assert [c["said"] for c in conflicts] == ["story_list"]


def test_c2_the_blood_thinner_marker_reads_only_kept_entries() -> None:
    from onvizit_protocols.medicines import load_lexicons

    from onvizit_api.booth_service import _kept_ingredients

    lex = load_lexicons()
    assert _kept_ingredients(None, lex) is None  # an older booth: the answer's own words are read
    kept = _kept_ingredients(
        [
            {"name": "Glifor", "decision": "confirmed"},
            {"name": "Coraspin", "decision": "unconfirmed"},
            {"said": "coumadin", "decision": "typed"},
        ],
        lex,
    )
    assert kept is not None and "asetilsalisilik asit" not in kept
    assert {"metformin", "varfarin"} <= kept
