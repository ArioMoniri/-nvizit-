"""PROPOSAL (C-FLOW v1.0.1, held for the medical gate; not signed): KNOWN GAP, pinned as it is today so it is
easy to flip. In dahiliye (no cough), kardiyoloji (no heart-failure trigger) and noroloji (no allergy clash)
``breathless_at_rest`` is not opened. A reply that says it in the proposed rows' words («nefes alamıyorum»)
while the item was never asked is read by nothing: the general reply reader leaves red flags out and the
re-ask reader needs a «Hayır» first. The item is never asked and no told fact is written. Closing it needs
the frontier to open a told red flag outside its module and a reply alert reader for never-asked red flags
(not built: gate ruling). Flip each test when that lands: the reply hit should then be asked with its signed
told text, and «Evet» give RED as in gogus_hastaliklari."""

from __future__ import annotations

import json

import pytest
from onvizit_devtools.identities import IdentityGenerator

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.pod import PodInference, case
from tests.test_answer_integrity import reply
from tests.test_confirm_redflag import at_narrative, safe_value, say
from tests.test_medicine_capture import events

pytestmark = pytest.mark.integration
make_app = redflag.make_app

FLAG = "breathless_at_rest"
WORDS = "Hayır. nefes alamıyorum"
STORY = "Çarpıntım var, nefes alamıyorum."


async def _reply_hit_never_opened(make_app, staff_headers, inference, dept: str, story: str) -> None:
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, dept)
        inference.extract_facts = []
        state = await say(client, sid, text=story, done=True)
        asked: list[str] = []
        n = 0
        while state["screen"] == "question":
            n += 1
            assert n < 80
            q = state["question"]
            asked.append(q["item_id"])
            if n == 1:  # the hit, with the first reply (the flag never asked before)
                state = await reply(client, sid, q["item_id"], safe_value(q), WORDS, f"g{n}")
            else:
                body = {
                    "item_id": q["item_id"],
                    "value": safe_value(q),
                    "mode": "typed",
                    "client_ts": f"g{n}",
                }
                r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
                assert r.status_code == 200, r.text
                state = r.json()
        told = [
            f
            for e in await events(app, sid)
            if e.type == "facts_extracted"
            for f in e.payload.get("facts") or []
            if f.get("item_id") == FLAG
        ]
        # KNOWN GAP (today): never asked, nothing told. Flip: FLAG in asked, with its signed told text.
        assert FLAG not in asked, asked
        assert told == []
        assert all(f["item_id"] != FLAG for f in state.get("pending_confirmations") or [])


async def test_dahiliye_breathless_reply_hit_not_asked_known_gap(make_app, staff_headers, inference) -> None:
    await _reply_hit_never_opened(make_app, staff_headers, inference, "dahiliye", "Midem ağrıyor.")


async def test_kardiyoloji_breathless_reply_hit_not_asked_known_gap(
    make_app, staff_headers, inference
) -> None:
    await _reply_hit_never_opened(make_app, staff_headers, inference, "kardiyoloji", "Çarpıntım var.")


async def test_noroloji_breathless_reply_hit_not_asked_known_gap(make_app, staff_headers, inference) -> None:
    await _reply_hit_never_opened(make_app, staff_headers, inference, "noroloji", "Başım dönüyor.")


async def test_kardiyoloji_story_hit_is_asked_at_once_on_the_pod_and_evet_gives_red(pod_factory) -> None:
    """FOR THE SIGNING NOTE, flow 2 (the pod), pinned as it behaves: in kardiyoloji with no heart-failure
    trigger, a story saying «nefes alamıyorum» does NOT wait for the end-check card (as the engine-only pin
    with a bare told fact does): the story closes on the red flag and the flag is the first question, with
    its signed told text («... söylediniz. Doğru anladım mı?»). The told card shows the signed label and
    «Evet», not the patient's words (the fact's span points at them in the story). «Evet»: the signed RED
    rule ``r_breathless_at_rest`` latches the row red (the pod by owner decision: no RED screen, no core)."""
    one = case(IdentityGenerator(seed=27280), "kardiyoloji", age=52, sex="M")
    pod = pod_factory(one, inference=PodInference(rank_status=503, rank_plan_status=503))
    sid, state = await pod.begin(one.person.tc)
    state = await pod.narrate(sid, STORY)
    assert state["screen"] == "question" and state["narrative"]["closed_reason"] == "red_flag"
    q = state["question"]
    assert q["item_id"] == FLAG and q["told"]["value"] == "yes" and q["told"]["origin"] == "narrative"
    assert (
        q["confirm_tr"]
        == "Şu anda otururken bile nefes almakta çok zorlandığınızı söylediniz. Doğru anladım mı?"
    )
    (card,) = [f for f in state["pending_confirmations"] if f["item_id"] == FLAG]
    assert (card["label_tr"], card["value_tr"]) == ("Dinlenirken ağır nefes darlığı", "Evet")
    assert "nefes alamıyorum" not in json.dumps(card, ensure_ascii=False)  # the words are not on the card
    (span,) = card["spans"]
    assert STORY[span["start"] : span["end"]] == "nefes alamıyorum"
    state = await pod.answer(sid, FLAG, "yes", 1)
    # The pod (owner decision): a RED rule only latches the row's red value; the interview goes on.
    assert state["screen"] == "question" and state["red"] is None
    state = await pod.drive(sid, state)
    row = await pod.row(one.person.tc)
    # The row is red from the signed RED rule over the confirmed «Evet».
    assert state["screen"] == "story" and state["red"] is None
    assert row["red"] is True
    red = json.loads(row["content_json"])["_onvizit"]["red"]
    assert red["value"] is True
    assert [(x["rule_id"], x["item_id"], x["answer"]) for x in red["sources"]] == [
        ("r_breathless_at_rest", FLAG, "Evet")
    ]
