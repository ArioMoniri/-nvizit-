"""Sim review round 7 (2026-12-12) over the API with the real engine and content/packs.

* R7-M1: "ben bilmemek" in an earlier, unread reply to the history question, then a bare "hiçbiri": the
  answer is recorded ``unsure`` (``earlier_text``), so the engine implies no "Diyabet: Hayır" (P2).
* R7-M6: an end-check edit whose words read as the value the fact already held is ``noted``, not
  ``applied``; a changed value stays ``applied``.
* R7-m6: a list's free text is stored without the said-words ("ağrı kesici dedim").
* R7-C1: the interpret response may carry the abstention ``question``.
"""

from __future__ import annotations

from typing import Any

import pytest

from onvizit_api.schemas import EditResult, InterpretResult
from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.test_confirm_redflag import at_narrative as at_story
from tests.test_confirm_redflag import confirm, confirm_all, fact, summary_items
from tests.test_narrative_first import real_app, safe_value, say  # noqa: F401 (fixture)
from tests.test_r6 import at_narrative
from tests.test_safe_edits import result_for, story_to_check

pytest.importorskip("onvizit_protocols")
pytestmark = pytest.mark.integration
make_app = redflag.make_app  # the same app fixture (real engine, content/packs)


async def post_answer(client, sid: str, q: dict[str, Any], value: Any, n: int, **extra: Any) -> Any:
    body: dict[str, Any] = {"item_id": q["item_id"], "value": value, "mode": "typed", "client_ts": f"r7-{n}"}
    body |= extra
    r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
    assert r.status_code == 200, r.text
    return r.json()


async def flow(
    client, staff_headers, inference, answers: dict[str, tuple[Any, dict[str, Any]]]
) -> dict[str, Any]:
    """dahiliye: the story, then every question answered safely, except ``answers`` (item → value, extra
    body fields). Returns the last state and the items asked."""
    sid = await at_narrative(client, staff_headers, "dahiliye")
    inference.extract_facts = []
    state = (await say(client, sid, text="cok su iciyorum, kilo verdim", done=True)).json()
    asked: list[str] = []
    n = 0
    while state["screen"] == "question":
        n += 1
        assert n < 80
        q = state["question"]
        asked.append(q["item_id"])
        value, extra = answers.get(q["item_id"], (safe_value(q), {}))
        state = await post_answer(client, sid, q, value, n, **extra)
    return {"sid": sid, "state": state, "asked": asked}


async def test_r7_m1_none_after_an_unread_not_knowing_implies_nothing(real_app, staff_headers, inference):  # noqa: F811
    async with client_for(real_app) as client:
        got = await flow(
            client,
            staff_headers,
            inference,
            {"chronic_conditions": (["none"], {"text": "hiçbiri", "earlier_text": "ben bilmemek"})},
        )
    asked, state = got["asked"], got["state"]
    assert "chronic_conditions" in asked
    implied = [f for f in state.get("pending_confirmations") or [] if f.get("origin") == "implied"]
    assert implied == []
    # Revision 11 (dahiliye 0.1.3, C12): the signed list covers the diabetes yes/no (not asked again);
    # the unsure "none" still implies no "no" (P9).
    assert "diabetes" not in asked[asked.index("chronic_conditions") :]


async def test_r7_m1_earlier_words_without_not_knowing_still_imply(real_app, staff_headers, inference):  # noqa: F811
    async with client_for(real_app) as client:
        got = await flow(
            client,
            staff_headers,
            inference,
            {"chronic_conditions": (["none"], {"text": "hiçbiri", "earlier_text": "ne demek bu"})},
        )
    pending = {f["item_id"]: f for f in got["state"].get("pending_confirmations") or []}
    assert pending["diabetes"]["value"] == "no" and pending["diabetes"]["origin"] == "implied"


async def test_r7_m6_list_text_is_stored_without_said_words(real_app, staff_headers, inference):  # noqa: F811
    async with client_for(real_app) as client:
        got = await flow(
            client,
            staff_headers,
            inference,
            {
                "current_medicines": ("yes", {}),
                "medicine_list": (
                    "ağrı kesici dedim. adını bilmem",
                    {"text": "agri kesici dedim. adini bilmem"},
                ),
            },
        )
        assert "medicine_list" in got["asked"]
        items = await summary_items(client, got["sid"])
    # Sim review r15 M3: the summary shows the entry and the patient's note; r16 M6: inside the entry.
    assert items["medicine_list"]["value_tr"] == "ağrı kesici (adını bilmem)"


async def test_r7_m6_an_edit_that_keeps_the_value_is_noted(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await at_story(client, staff_headers, "noroloji")
        state = await story_to_check(
            client, sid, inference, [fact("chief_complaint", "başım ağrıyor"), fact("vision_change", "yes")]
        )
        r = await confirm(client, sid, confirm_all(state, vision_change={"text": "evet zikzak ışıklar"}))
        assert r.status_code == 200, r.text
        res = result_for(r.json(), "vision_change")
        assert res["status"] == "noted" and res["value"] == "yes" and res["noted"] is True


async def test_r7_m6_an_edit_that_changes_the_value_is_applied(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await at_story(client, staff_headers, "noroloji")
        state = await story_to_check(
            client, sid, inference, [fact("chief_complaint", "başım ağrıyor"), fact("vision_change", "no")]
        )
        r = await confirm(client, sid, confirm_all(state, vision_change={"text": "evet zikzak ışıklar"}))
        assert r.status_code == 200, r.text
        assert result_for(r.json(), "vision_change")["status"] == "applied"


def test_r7_schemas_carry_the_new_values() -> None:
    assert EditResult(fact_id="f", item_id="i", status="noted").status == "noted"
    assert InterpretResult.model_fields["abstain"].annotation is not None
    assert "question" in str(InterpretResult.model_fields["abstain"].annotation)
