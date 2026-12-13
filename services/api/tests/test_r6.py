"""Sim review round 6 (2026-12-11) over the API with the real engine and content/packs.

* R6-M5: a "Hiçbiri" said with not knowing ("ben bilmiyorum, hiç doktor yok. hiçbiri yani") is recorded
  ``unsure``; the engine implies no "Diyabet: Hayır" from it, so diabetes is asked (P2).
* R6-M7: "sağ bacağa iniyo" in a later story turn names the leg once an earlier turn named pain.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests.conftest import client_for
from tests.flows import give_consent, start
from tests.test_narrative_first import real_app, safe_value, say  # noqa: F401 (fixture)

pytest.importorskip("onvizit_protocols")
pytestmark = pytest.mark.integration

P7 = "babam seker var. ben bilmiyorum, hic doktor yok. hicbiri yani"


async def at_narrative(client, staff_headers, dept: str) -> str:
    sid = await start(client, staff_headers, booked_department=dept)
    await give_consent(client, sid)
    r = await client.post(f"/api/v1/sessions/{sid}/department", json={"code": dept})
    assert r.json()["screen"] == "narrative"
    return sid


async def post_answer(
    client, sid: str, q: dict[str, Any], value: Any, n: int, text: str | None = None
) -> Any:
    body: dict[str, Any] = {"item_id": q["item_id"], "value": value, "mode": "typed", "client_ts": f"r6-{n}"}
    if text is not None:
        body["text"] = text
    r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
    assert r.status_code == 200, r.text
    return r.json()


async def history_flow(client, staff_headers, inference, text: str) -> tuple[list[str], dict[str, Any]]:
    """dahiliye: the story, then every question answered safely; ``chronic_conditions`` is answered
    "Hiçbiri" with ``text``. Returns the items asked after it and the last state."""
    sid = await at_narrative(client, staff_headers, "dahiliye")
    inference.extract_facts = []
    state = (await say(client, sid, text="cok su iciyorum, kilo verdim", done=True)).json()
    asked_after: list[str] = []
    answered_history = False
    n = 0
    while state["screen"] == "question":
        n += 1
        assert n < 80
        q = state["question"]
        if answered_history:
            asked_after.append(q["item_id"])
        if q["item_id"] == "chronic_conditions":
            state = await post_answer(client, sid, q, ["none"], n, text)
            answered_history = True
        else:
            state = await post_answer(client, sid, q, safe_value(q), n)
    assert answered_history
    return asked_after, state


async def test_r6_m5_none_said_with_not_knowing_implies_nothing(real_app, staff_headers, inference):  # noqa: F811
    async with client_for(real_app) as client:
        asked, state = await history_flow(client, staff_headers, inference, P7)
    implied = [f for f in state.get("pending_confirmations") or [] if f.get("origin") == "implied"]
    assert implied == []
    # Revision 11 (dahiliye 0.1.3, C12): the signed list covers the diabetes yes/no, so it is not asked
    # again; an unsure "none" still records no "no" for it (P9: never an implied negative).
    assert "diabetes" not in asked


async def test_r6_m5_a_plain_none_still_implies(real_app, staff_headers, inference):  # noqa: F811
    async with client_for(real_app) as client:
        asked, state = await history_flow(client, staff_headers, inference, "hiçbiri")
    assert "diabetes" not in asked
    pending = {f["item_id"]: f for f in state.get("pending_confirmations") or []}
    assert pending["diabetes"]["value"] == "no" and pending["diabetes"]["origin"] == "implied"


async def test_r6_m7_radiation_in_a_later_turn_names_the_leg(real_app, staff_headers, inference):  # noqa: F811
    async with client_for(real_app) as client:
        sid = await at_narrative(client, staff_headers, "ortopedi")
        inference.extract_facts = []
        await say(client, sid, text="belim agriyo")
        state = (await say(client, sid, text="2 aydir. sag bacaga iniyo ayaga kadar", done=True)).json()
    sites = {
        code
        for f in state.get("pending_confirmations") or []
        if f["item_id"] == "pain_sites"
        for code in f["value"]
    }
    assert sites == {"bel", "sag_bacak"}  # the foot has no signed option: never a site


@pytest.mark.parametrize(("text", "kept"), [("karin agri yok", False), ("agrim yok", True)])
async def test_r6_m5_a_site_denial_never_fills_no_pain(real_app, staff_headers, inference, text, kept):  # noqa: F811
    from tests.test_narrative_first import fact

    async with client_for(real_app) as client:
        sid = await at_narrative(client, staff_headers, "dahiliye")
        inference.extract_facts = []
        state = (await say(client, sid, text="cok su iciyorum, kilo verdim", done=True)).json()
        q = state["question"]
        assert q["item_id"] != "pain_present"
        inference.extract_facts = [fact("pain_present", "no")]
        value = "no" if q["kind"] == "yes_no" else safe_value(q)
        state = await post_answer(client, sid, q, value, 1, text)
    pending = {f["item_id"]: f["value"] for f in state.get("pending_confirmations") or []}
    assert (pending.get("pain_present") == "no") is kept
