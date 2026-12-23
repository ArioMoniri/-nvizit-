# ruff: noqa: F811 (the app_and_inference fixture is imported from test_interpret)
"""Simulation round 27 over the API (real engine and content/packs, rules only).

D1 (P13 headache, P30 abdomen): after Vela's check (owner decision 105) is answered "yes, no pain now" on
a red-flag question, the earlier yes stays for the red flags, but:

- a premise denial on an ordinary item that takes that pain for granted passes it over (``premise_gone``,
  never a "no", P9);
- the same red flag is asked at most twice: then its answer buttons are offered (``offer_answers``);
- "… başladığından beri" takes the pain for granted: "aslında ağrım yok ki" there is a premise denial,
  never a confident "no" over a told "bir kere kustum".
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.conftest import client_for
from tests.test_decision_gate import events
from tests.test_interpret import app_and_inference, interpret  # noqa: F401 (fixture)
from tests.test_languages import answer, safe_value
from tests.test_premise_denial import correct, to_item

pytest.importorskip("onvizit_protocols")
pytestmark = pytest.mark.integration


async def _on(client, sid: str, item: str) -> dict[str, Any]:
    r = await client.post(
        f"/api/v1/sessions/{sid}/answers",
        json={"item_id": item, "value": "yes", "mode": "typed", "client_ts": f"{item}-yes"},
    )
    assert r.status_code == 200, r.text
    return r.json()


async def _until(client, sid: str, state: dict[str, Any], targets: set[str]) -> dict[str, Any]:
    n = 100
    while state["question"]["item_id"] not in targets:
        n += 1
        assert n < 180 and state["screen"] == "question", state.get("screen")
        state = (await answer(client, sid, state["question"], safe_value(state["question"]), n)).json()
    return state


async def _red_flag_then_check(app, client, sid: str, item: str, denial: str) -> dict[str, Any]:
    """The first denial on the red flag: Vela's check; "Evet" (no pain now): the red flag again, then the
    second denial offers its answer buttons (asked at most twice), never a second check, never a "no"."""
    state = (await correct(client, sid, item, denial)).json()
    check = state["question"]["item_id"]
    assert check.startswith("pc-"), state["question"]
    state = await _on(client, sid, check)
    assert state["question"]["item_id"] == item
    assert not state["question"].get("offer_answers")
    state = (await correct(client, sid, item, denial, ts="p2")).json()
    assert state["question"]["item_id"] == item and state["question"]["offer_answers"] is True
    recorded = [p for _, p in await events(app, sid, "answer_recorded") if p["item_id"] == item]
    assert all(p.get("value") != "no" for p in recorded)
    return state


async def _passed_over(app, client, sid: str, item: str, denial: str, gone: bool = True) -> dict[str, Any]:
    body = await interpret(client, sid, item, denial)
    assert body["intent"] == "premise_denied" and body["candidates"] == [], body
    assert body["premise"]["skip"] is True and not body["premise"].get("confirm")
    state = (await correct(client, sid, item, denial, ts=f"{item}-p")).json()
    assert state["question"] is None or state["question"]["item_id"] != item
    [recorded] = [p for _, p in await events(app, sid, "answer_recorded") if p["item_id"] == item]
    assert recorded["skipped"] is True and recorded["value"] is None
    # P13: the premise item ("Baş ağrısı") is still "yes"; the check said it is gone now.
    assert recorded.get("premise_gone", False) is gone
    return state


async def test_d1_p13_headache_after_the_check_red_flags_twice_ordinary_items_passed_over(
    app_and_inference, staff_headers
) -> None:
    app, _ = app_and_inference
    async with client_for(app) as client:
        sid, _ = await to_item(
            client, staff_headers, "noroloji", "worst_headache", "başım ağrıyor", {"headache_present": "yes"}
        )
        state = await _red_flag_then_check(app, client, sid, "worst_headache", "başım ağrımıyor ki aslında")
        state = (await answer(client, sid, state["question"], "no", 90)).json()
        ordinary = {"aura_present", "ha_progressive", "ha_valsalva", "ha_positional", "ha_wakes_from_sleep"}
        state = await _until(client, sid, state, ordinary)
        item = state["question"]["item_id"]
        state = await _passed_over(app, client, sid, item, "başım ağrımıyor ki aslında")
        assert not await events(app, sid, "summary_edited")  # the earlier yes stays (decision 105)


async def test_d1_p30_abdomen_since_the_pain_began_is_a_premise_never_a_confident_no(
    app_and_inference, staff_headers
) -> None:
    app, _ = app_and_inference
    async with client_for(app) as client:
        sid, _ = await to_item(
            client,
            staff_headers,
            "gastroenteroloji",
            "abd_faint",
            "karnım ağrıyor, bir kere kustum",
            {"abdominal_pain": "yes"},
        )
        state = await _red_flag_then_check(app, client, sid, "abd_faint", "aslında ağrım yok ki")
        state = (await answer(client, sid, state["question"], "no", 90)).json()
        state = await _until(client, sid, state, {"abd_vomiting", "abd_no_stool_gas"})
        item = state["question"]["item_id"]
        # The pain itself is denied. Owner decision 203: the told "a pain now" was confirmed through the
        # "Evet" to the abdominal pain (restated), so it is the patient's own yes: the denial on this
        # ordinary item is decision 105's one check of it (never a pass-over of that yes, never a "no").
        body = await interpret(client, sid, item, "aslında ağrım yok ki")
        assert body["intent"] == "premise_denied" and body["candidates"] == [], body
        assert body["premise"]["skip"] is False and body["premise"]["confirm"] is True
        state = (await correct(client, sid, item, "aslında ağrım yok ki", ts=f"{item}-p")).json()
        check = state["question"]["item_id"]
        assert check.startswith("pc-"), state["question"]
        assert not [p for _, p in await events(app, sid, "summary_edited") if p["item_id"] == "pain_present"]
        state = await _on(client, sid, check)  # "Evet": no pain now
        assert state["question"] is None or not state["question"]["item_id"].startswith("pc-")
        [edited] = [p for _, p in await events(app, sid, "summary_edited") if p["item_id"] == "pain_present"]
        assert edited["value"] == "no" and edited["via"] == "premise_check"  # audited, the patient's own
        recorded = [
            p for _, p in await events(app, sid, "answer_recorded") if p["item_id"] in {"abd_vomiting", item}
        ]
        assert all(p.get("value") != "no" for p in recorded)
