"""Owner request 2026-12-24: a medicine named exactly in the story is followed up, not passed over. The
list is put to the patient during the questions (``told_check_requested``, reason ``medicine_clarify``),
so the signed clarification asks what it is for, how often and how much."""

from __future__ import annotations

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.test_confirm_redflag import at_narrative, say
from tests.test_medicine_capture import events

STORY = [
    "merdiven çıkarken göğsüm sıkışıyor, durunca geçiyor.",
    "tansiyonum var, Beloc kullanıyorum.",
]


async def test_an_exact_medicine_name_in_the_story_is_followed_up(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "kardiyoloji")
        for n, text in enumerate(STORY):
            state = await say(client, sid, text=text, done=n == len(STORY) - 1)
        assert state["screen"] == "question"
        asked = [state["question"]["item_id"]]
        k = 0
        while state["screen"] == "question" and asked[-1] != "medicine_list":
            k += 1
            assert k < 80
            q = state["question"]
            body = {
                "item_id": q["item_id"],
                "value": redflag.safe_value(q),
                "mode": "typed",
                "client_ts": f"m{k}",
            }
            r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
            assert r.status_code == 200, r.text
            state = r.json()
            if state["screen"] == "question":
                asked.append(state["question"]["item_id"])
        assert "medicine_list" in asked, asked
        requested = [
            e.payload
            for e in await events(app, sid)
            if e.type == "told_check_requested" and e.payload.get("item_id") == "medicine_list"
        ]
        assert requested and requested[0].get("reason") == "medicine_clarify", requested


GOGUS_STORY = ["iki haftadır öksürüyorum, öksürürken kan geliyor.", "aspirin kullanıyorum."]


async def test_a_told_medicine_waits_for_the_red_flags(make_app, staff_headers, inference):
    """C-MED gate (#271): göğüs, a told coughing blood and «aspirin kullanıyorum». The told-medicine check
    (``medicine_clarify``) is requested only once no red-flag question is due: every red flag asked in
    the visit is asked before it, none after."""
    from pathlib import Path

    from onvizit_protocols import PackRegistry

    packs = Path(__file__).resolve().parents[3] / "content" / "packs"
    pack = PackRegistry.load(packs).pack("gogus_hastaliklari")
    red = {i for i, it in pack.items.items() if it.red_flag}
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "gogus_hastaliklari")
        for n, text in enumerate(GOGUS_STORY):
            state = await say(client, sid, text=text, done=n == len(GOGUS_STORY) - 1)
        k = 0
        while state["screen"] == "question" and state["question"]["item_id"] != "medicine_list":
            k += 1
            assert k < 80
            q = state["question"]
            body = {
                "item_id": q["item_id"],
                "value": redflag.safe_value(q),
                "mode": "typed",
                "client_ts": f"g{k}",
            }
            r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
            assert r.status_code == 200, r.text
            state = r.json()
        stored = await events(app, sid)
        checks = [
            e.seq
            for e in stored
            if e.type == "told_check_requested" and e.payload.get("reason") == "medicine_clarify"
        ]
        assert checks, [e.type for e in stored]
        presented = [(e.seq, e.payload.get("item_id")) for e in stored if e.type == "question_presented"]
        red_asked = [seq for seq, item in presented if item in red]
        assert red_asked, presented  # the told coughing blood was checked
        assert max(red_asked) < checks[0], (red_asked, checks, presented)
