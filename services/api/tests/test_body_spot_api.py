"""v1.0.1 body-map spot over the API: ``AnswerBody.spot`` is optional and backward compatible, kept with the
answer (the raw dot for audit only), refused for a card not picked, and read by staff as the signed words
only, never the dot."""

from __future__ import annotations

from typing import Any

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.test_answer_integrity import answer_until, reply, to_question

pytestmark = pytest.mark.integration
make_app = redflag.make_app

BOX = [0.4, 0.4, 0.7, 0.7]
TAP = {"code": "karin", "leaf": "karin_alt_sol", "face": "front", "x": 0.5, "y": 0.5, "box": BOX}


async def _at_sites(client, staff_headers, inference) -> tuple[str, dict[str, Any]]:
    sid, state = await to_question(client, staff_headers, inference, "pain_present")
    state = await reply(client, sid, "pain_present", "yes", "evet", "p")
    return sid, await answer_until(client, sid, state, "pain_sites", "b")


def _body(value: Any, spot: Any = None, ts: str = "s1") -> dict[str, Any]:
    body = {"item_id": "pain_sites", "value": value, "mode": "typed", "client_ts": ts}
    return body if spot is None else {**body, "spot": spot}


async def test_a_spot_outside_the_picked_card_is_refused(make_app, staff_headers, inference) -> None:
    async with client_for(make_app()) as client:
        sid, _ = await _at_sites(client, staff_headers, inference)
        # karin_alt_sol rolls up to «Alt karın», not «Karın»
        r = await client.post(f"/api/v1/sessions/{sid}/answers", json=_body(["karin"], [TAP]))
        assert r.status_code == 422 and r.json()["error"]["code"] == "spot_mismatch", r.text
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers", json=_body(["karin"], [{**TAP, "code": "bel"}], "s2")
        )
        assert r.status_code == 422, r.text


async def test_staff_read_the_signed_words_and_never_the_dot(make_app, staff_headers, inference) -> None:
    async with client_for(make_app()) as client:
        sid, _ = await _at_sites(client, staff_headers, inference)
        spot = [
            {**TAP, "code": "alt_karin"},
            {"code": "bel", "skipped": True},  # «Sağ diz» has no entry: its spot step was not offered
        ]
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers", json=_body(["alt_karin", "bel", "sag_diz"], spot)
        )
        assert r.status_code == 200, r.text
        r = await client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)
        assert r.status_code == 200, r.text
        items = {i["item_id"]: i for s in r.json()["sections"] for i in s["items"]}
        value = items["pain_sites"]["value_tr"]
        assert "Alt karın · işaretlenen yer (yaklaşık): sol iliak (inguinal) bölge (sol alt kadran)" in value
        assert "Bel · tam yer belirtilmedi" in value
        assert "Sağ diz ·" not in value
        assert "karin_alt_sol" not in r.text and '"box"' not in r.text and "0.4" not in value


async def test_an_answer_without_a_spot_is_as_before(make_app, staff_headers, inference) -> None:
    async with client_for(make_app()) as client:
        sid, _ = await _at_sites(client, staff_headers, inference)
        r = await client.post(f"/api/v1/sessions/{sid}/answers", json=_body(["karin"]))
        assert r.status_code == 200, r.text
        r = await client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)
        items = {i["item_id"]: i for s in r.json()["sections"] for i in s["items"]}
        assert "işaretlenen yer" not in items["pain_sites"]["value_tr"]
        assert "belirtilmedi" not in items["pain_sites"]["value_tr"]
