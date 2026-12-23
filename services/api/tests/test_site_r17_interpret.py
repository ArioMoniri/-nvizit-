"""On-site round 17 through ``POST /answers/{item_id}/interpret`` (style patients: slang, off-topic, angry,
elderly, "historian"): the replies the deterministic reader misread, with what the patient meant. The
reader answers first and the model lane is never asked (it never answered in time on site); nothing is
recorded. A red flag gets no yes and no no from a reply that is no answer: the booth asks again."""

from __future__ import annotations

from typing import Any

import pytest

from tests.conftest import client_for
from tests.test_interpret import THINNER, interpret, to_item_in
from tests.test_languages import ALL, _app

pytest.importorskip("onvizit_protocols")
pytestmark = pytest.mark.integration


@pytest.fixture
async def app_and_inference(db_url, tmp_path, issuer, inference):
    app, net = await _app(
        db_url, tmp_path, issuer, inference, booth_languages=ALL, allow_unreviewed_translations=True
    )
    inference.rank_status = 500
    yield app, inference
    await app.state.services.db_engine.dispose()
    await net.aclose()


#: What the model double would say for every reply: a yes, so a reply that reached it would show.
MODEL_SAYS_YES = {"candidates": [{"value": "yes", "quote": "var", "confirm_explicitly": False}]}

CASES = [
    # (site case, reply, intent, candidates [(code, confidence)], abstain, side topic)
    ("s1 slang", "olmaz öyle şey", None, [("no", "needs_check")], None, None),
    ("s2 slang", "Olmaz öyle şey.", None, [("no", "needs_check")], None, None),
    (
        "s3 question back",
        "Önceki raporlarım nerede, sizin sistemde yok mu?",
        "side_question",
        [],
        None,
        "doctor",
    ),
    ("s4 narrative", "dün bizim sokakta düğün vardı", "off_topic", [], None, "off_topic"),
    ("s5 narrative", "o zaman da çalışmıyordu doğru dürüst", "off_topic", [], None, "off_topic"),
    ("p7 question back", "Geçen sefer de sordular, sizde kayıt yok mu?", "side_question", [], None, "doctor"),
    (
        "p8 question back",
        "Doktor bey geçen sefer bakmıştı, şimdi kim bakacak?",
        "side_question",
        [],
        None,
        "wait",
    ),
    ("p9 narrative", "o zaman doktor doğru dürüst bakmadı", "off_topic", [], None, "off_topic"),
    ("p11 slang beside a yes", "olmaz öyle şey, ateşim var", None, [], "mixed_parts", None),
]


def _read(body: dict[str, Any]) -> tuple[Any, list[tuple[Any, str]], Any, Any]:
    side = body.get("side") or {}
    return (
        body["intent"],
        [(c["code"], c["confidence"]) for c in body["candidates"]],
        body.get("abstain"),
        side.get("topic"),
    )


@pytest.mark.parametrize(
    ("case", "text", "intent", "codes", "abstain", "topic"), CASES, ids=[c[0] for c in CASES]
)
async def test_site_r17_replies_to_a_yes_no_question(
    app_and_inference, staff_headers, case, text, intent, codes, abstain, topic
):
    app, inference = app_and_inference
    inference.interpret_out = MODEL_SAYS_YES
    async with client_for(app) as client:
        sid = await to_item_in(client, staff_headers, "dahiliye", "fever_present")
        inference.calls.clear()
        body = await interpret(client, sid, "fever_present", text)
        assert _read(body) == (intent, codes, abstain, topic), (case, body)
        assert body["source"] == "rules"
        assert "/internal/interpret" not in inference.paths()
        state = (await client.get(f"/api/v1/sessions/{sid}/state")).json()
        assert state["question"]["item_id"] == "fever_present"  # nothing recorded


@pytest.mark.parametrize(
    "text",
    [
        "dün bizim sokakta düğün vardı",
        "Önceki raporlarım nerede, sizin sistemde yok mu?",
        "o zaman da çalışmıyordu doğru dürüst",
        "olmaz öyle şey, var tabii",
    ],
)
async def test_a_red_flag_gets_no_yes_or_no_from_a_reply_that_is_no_answer(
    app_and_inference, staff_headers, text
):
    app, inference = app_and_inference
    inference.interpret_out = MODEL_SAYS_YES
    async with client_for(app) as client:
        sid = await to_item_in(client, staff_headers, "dahiliye", "severe_bleeding", THINNER)
        body = await interpret(client, sid, "severe_bleeding", text)
        assert [c["code"] for c in body["candidates"] if c["code"] in ("yes", "no")] == [], (text, body)
        assert "/internal/interpret" not in inference.paths()


async def test_a_slang_denial_to_a_red_flag_is_a_no_the_patient_confirms(app_and_inference, staff_headers):
    app, inference = app_and_inference
    async with client_for(app) as client:
        sid = await to_item_in(client, staff_headers, "dahiliye", "severe_bleeding", THINNER)
        body = await interpret(client, sid, "severe_bleeding", "olmaz öyle şey")
        (cand,) = body["candidates"]
        assert cand["code"] == "no" and cand["confidence"] == "needs_check" and cand["confirm_explicitly"]
