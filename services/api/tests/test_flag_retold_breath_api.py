"""PROPOSAL (C-FLOW v1.0.1, held for the medical gate; not signed): KNOWN GAP, pinned as it is today so it is
easy to flip. In dahiliye (no cough), kardiyoloji (no heart-failure trigger) and noroloji (no allergy clash)
``breathless_at_rest`` is not opened. A reply that says it in the proposed rows' words («nefes alamıyorum»)
while the item was never asked is read by nothing: the general reply reader leaves red flags out and the
re-ask reader needs a «Hayır» first. The item is never asked and no told fact is written. Closing it needs
the frontier to open a told red flag outside its module and a reply alert reader for never-asked red flags
(not built: gate ruling). Flip each test when that lands: the reply hit should then be asked with its signed
told text, and «Evet» give RED as in gogus_hastaliklari."""

from __future__ import annotations

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.test_answer_integrity import reply
from tests.test_confirm_redflag import at_narrative, safe_value, say
from tests.test_medicine_capture import events

pytestmark = pytest.mark.integration
make_app = redflag.make_app

FLAG = "breathless_at_rest"
WORDS = "Hayır. nefes alamıyorum"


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
