"""Pack revision 41 (owner decision 214; #445): the children questions on one screen, over the API. The
gate's question carries the page of the two counts; after "Evet" the booth sends each count as its own answer
when its question comes up, and "Hayır" leaves both unasked."""

from __future__ import annotations

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.test_confirm_redflag import confirm, confirm_all, safe_value
from tests.test_r29_flow import _story

pytestmark = pytest.mark.integration
make_app = redflag.make_app
COUNTS = ("children_daughters", "children_sons")
STORY = ["iki haftadır kasık ağrım var"]


#: An adult woman: the children questions open from age 18 (``t_children_core``).
ADULT = {"age_years": 34, "sex": "kadin"}


async def _until(client, sid: str, state, stop: str | None, limit: int = 80):
    """Answer safely (an adult woman; the end check confirmed) until ``stop`` is on screen."""
    asked: list[str] = []
    for n in range(limit):
        if state.get("screen") == "confirm" and state.get("pending_confirmations"):
            r = await confirm(client, sid, confirm_all(state))
            assert r.status_code == 200, r.text
            state = r.json()
            continue
        if state.get("screen") not in ("question", "red_core") or not state.get("question"):
            break
        q = state["question"]
        if q["item_id"] == stop:
            break
        asked.append(q["item_id"])
        state = await _answer(client, sid, q["item_id"], ADULT.get(q["item_id"], safe_value(q)), f"u{n}")
    return state, asked


async def _at_gate(client, staff_headers):
    sid, state = await _story(client, staff_headers, "kadin_dogum", STORY)
    state, _ = await _until(client, sid, state, "children_any")
    assert state["screen"] == "question" and state["question"]["item_id"] == "children_any", state["screen"]
    return sid, state


async def _answer(client, sid: str, item: str, value, ts: str):
    body = {"item_id": item, "value": value, "mode": "typed", "client_ts": ts}
    r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
    assert r.status_code == 200, r.text
    return r.json()


async def test_the_gate_carries_the_page_and_each_count_is_its_own_answer(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _at_gate(client, staff_headers)
        page = state["question"]["page"]
        assert page["id"] == "p_children" and page["text_tr"] == "Kaç kız, kaç erkek?"
        assert [(i["item_id"], i["label_tr"]) for i in page["items"]] == [
            ("children_daughters", "Kız"),
            ("children_sons", "Erkek"),
        ]
        assert page["help_tr"] == "Yoksa sıfır diyebilirsiniz."
        state = await _answer(client, sid, "children_any", "yes", "c0")
        for n, (item, count) in enumerate((("children_daughters", 2), ("children_sons", 1))):
            state, _ = await _until(client, sid, state, item, 40)
            assert state.get("question", {}).get("item_id") == item, state.get("screen")
            assert state["question"]["item_id"] == item and state["question"].get("page") is None
            state = await _answer(client, sid, item, count, f"k{n}")
        rows = {i["item_id"]: i for s in state["collected"]["sections"] for i in s["items"]}
        assert all(rows[i].get("status") == "done" for i in COUNTS), {i: rows.get(i) for i in COUNTS}


async def test_hayir_leaves_the_counts_unasked(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _at_gate(client, staff_headers)
        state = await _answer(client, sid, "children_any", "no", "h0")
        _, asked = await _until(client, sid, state, None)
        assert not set(asked) & set(COUNTS), asked


async def test_zero_and_zero_after_evet_is_recorded_as_not_answered(make_app, staff_headers, inference):
    """The booth sends "Tamam" with both counters at 0 as "unknown" for each count (pageCounts.ts): the
    record keeps "has children: yes" and never says 0 daughters and 0 sons."""
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _at_gate(client, staff_headers)
        state = await _answer(client, sid, "children_any", "yes", "z0")
        for n, item in enumerate(COUNTS):
            state, _ = await _until(client, sid, state, item, 40)
            assert state.get("question", {}).get("item_id") == item, state.get("screen")
            state = await _answer(client, sid, item, "unknown", f"z{n + 1}")
        rows = {i["item_id"]: i for s in state["collected"]["sections"] for i in s["items"]}
        assert rows["children_any"].get("status") == "done"
        for item in COUNTS:  # not answered ("Bilmiyorum"), never "0"
            assert rows[item]["value_tr"] == "Bilmiyorum", rows[item]
