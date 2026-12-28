"""C-FLOW v1.0.1 proxy handover through the API (``POST /sessions/{id}/handover/accept|decline|return``),
with the real engine and content/packs: the screen and its signed texts in the session state, the staff
view's «Dikkat» prompts, and the relative's summary without the patient's answers. The engine's rules are
pinned in ``packages/protocols/tests/test_v101_handover.py``."""

from __future__ import annotations

from typing import Any

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.replay_r21 import replay
from tests.test_medicine_clarify_api import staff
from tests.test_r23_flow import _story

pytestmark = pytest.mark.integration
make_app = redflag.make_app

HANDOVER_TR = (
    "Sıradaki soruyu hastanın kendisine sormamız gerekiyor. Lütfen cihazı hastaya verin ve mümkünse o "
    "yanıtlarken biraz uzaklaşın."
)
RETURN_TR = "Teşekkür ederiz. Lütfen cihazı yakınınıza geri verin."
LABEL = "Kendine zarar verme düşüncesi"
UNASKED_TR = (
    f"{LABEL}: Yakını yanıtladığı için bu soru hastaya cihazda sorulamadı. Lütfen hastaya yüz yüze, "
    "yalnızken sorun."
)
RELATIVE = "annem icin yaziyorum, uc gundur basi agriyor"  # constructed


async def _to_handover(client, staff_headers) -> tuple[str, dict[str, Any]]:
    sid, state = await _story(client, staff_headers, "genel", [RELATIVE])
    for _ in range(40):
        if state["screen"] != "question":
            break
        state, _ = await replay(client, sid, state, {}, limit=1)
    assert state["informant"] == "proxy"
    assert state["screen"] == "handover", state["screen"]
    return sid, state


def _prompts(body: dict[str, Any]) -> list[str]:
    return [str(n.get("text_tr")) for n in body["handoff"].get("prompts") or []]


async def test_the_handover_screen_and_the_patients_answer(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, state = await _to_handover(client, staff_headers)
        view = state["handover"]
        assert view["item_ids"] == ["self_harm_thoughts"] and view["text_tr"] == HANDOVER_TR
        assert (await client.post(f"/api/v1/sessions/{sid}/handover/return")).status_code == 409
        r = await client.post(f"/api/v1/sessions/{sid}/handover/accept")
        assert r.status_code == 200, r.text
        state = r.json()
        assert state["screen"] == "question" and state["question"]["item_id"] == "self_harm_thoughts"
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={"item_id": "self_harm_thoughts", "value": "no", "mode": "typed", "client_ts": "h1"},
        )
        assert r.status_code == 200, r.text
        state = r.json()
        assert state["screen"] == "handover_return" and state["handover"]["text_tr"] == RETURN_TR
        r = await client.post(f"/api/v1/sessions/{sid}/handover/return")
        assert r.status_code == 200, r.text
        assert r.json()["screen"] != "handover_return"
        summary = (await client.get(f"/api/v1/sessions/{sid}/summary")).json()
        assert "self_harm_thoughts" not in str(summary) and LABEL not in str(summary)
        assert LABEL in str(await staff(client, sid, staff_headers))


async def test_declined_the_staff_read_the_unasked_line_first(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await _to_handover(client, staff_headers)
        assert (await client.post(f"/api/v1/sessions/{sid}/handover/accept", json={})).status_code == 200
        # Once per visit: a second choice is refused.
        assert (await client.post(f"/api/v1/sessions/{sid}/handover/decline")).status_code == 409

    app = make_app()
    async with client_for(app) as client:
        sid, _ = await _to_handover(client, staff_headers)
        r = await client.post(f"/api/v1/sessions/{sid}/handover/decline")
        assert r.status_code == 200, r.text
        state = r.json()
        assert state["screen"] not in ("handover", "red", "red_core") and state["red"] is None
        assert state["handover"]["state"] == "declined" and state["handover"]["unasked"] == [
            "self_harm_thoughts"
        ]
        body = await staff(client, sid, staff_headers)
        prompts = _prompts(body)
        assert UNASKED_TR in prompts, prompts
        assert prompts.index(UNASKED_TR) == 0, prompts


async def test_a_patients_visit_has_no_handover(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, state = await _story(client, staff_headers, "genel", ["uc gundur basim agriyor"])
        for _ in range(40):
            if state["screen"] != "question":
                break
            assert state.get("handover") is None
            state, _ = await replay(client, sid, state, {}, limit=1)
        assert state["informant"] == "patient" and state["screen"] != "handover"
        assert (await client.post(f"/api/v1/sessions/{sid}/handover/accept")).status_code == 409


async def test_a_relatives_unknown_stands_beside_the_signed_unanswered_note(
    make_app, staff_headers, inference
):
    """(c) through the API: the relative's «Bilmiyorum» to a first-tier red flag is not RED; the staff read
    the unknown line and, beside it, the signed «Yanıtlanmadı: <label> (bilinmiyor)» note."""
    app = make_app()
    async with client_for(app) as client:
        sid, state = await _story(client, staff_headers, "dahiliye", ["babam icin yaziyorum, karni agriyor"])
        assert state["informant"] == "proxy"
        item = None
        for _ in range(40):
            if state["screen"] != "question":
                break
            q = state["question"]
            if q["item_id"] == "blood_vomit_stool":
                item = q["item_id"]
                r = await client.post(
                    f"/api/v1/sessions/{sid}/answers",
                    json={"item_id": item, "value": "unknown", "mode": "typed", "client_ts": "u1"},
                )
                assert r.status_code == 200, r.text
                state = r.json()
                continue
            state, _ = await replay(client, sid, state, {}, limit=1)
        assert item == "blood_vomit_stool" and state["red"] is None
        label = "Kusmukta kan / dışkıda kan ya da kapkara (siyah) dışkı"
        prompts = _prompts(await staff(client, sid, staff_headers))
        assert prompts == [
            f"{label}: Yakını bilmediğini söyledi. Lütfen hastaya yüz yüze sorun.",
            f"Yanıtlanmadı: {label} (bilinmiyor)",
        ], prompts


def test_the_pods_row_reads_the_same_lines() -> None:
    """Flow 2: ``previsit_flow.attention_lines`` gives the row's «Dikkat» lines from the session state (the
    unasked line of a declined handover, then the unknown lines); none in a patient visit."""
    from onvizit_protocols import PackRegistry

    from onvizit_api import previsit_flow
    from tests.pod import PACKS

    pack = PackRegistry.load(PACKS).pack("genel")
    state = {
        "informant": "proxy",
        "handover": {"state": "declined", "unasked": ["self_harm_thoughts"]},
        "answers": {"coughing_blood": {"value": "unknown", "by": None}},
    }
    lines = previsit_flow.attention_lines(pack, state)
    assert [x["rule_id"] for x in lines] == [
        "proxy_unasked_self_harm_thoughts",
        "proxy_unknown_coughing_blood",
    ]
    assert lines[0]["text_tr"] == UNASKED_TR
    assert previsit_flow.attention_lines(pack, {**state, "informant": "patient", "handover": None}) == []
