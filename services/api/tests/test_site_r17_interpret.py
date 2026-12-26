"""On-site round 17 through ``POST /answers/{item_id}/interpret`` (style patients: slang, off-topic, angry,
elderly, "historian"): the replies the deterministic reader misread, with what the patient meant. The
reader answers first and the model lane is never asked (it never answered in time on site); nothing is
recorded. A red flag gets no yes and no no from a reply that is no answer: the booth asks again."""

from __future__ import annotations

from typing import Any

import pytest
from onvizit_protocols import PackRegistry

from tests.conftest import client_for
from tests.pod import PACKS
from tests.test_confirm_redflag import confirm, confirm_all
from tests.test_interpret import THINNER, interpret, to_item_in
from tests.test_languages import ALL, _app, answer, safe_value, to_questions_in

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


# ── The site's exact texts (7 distinct), word for word, each in a department it was said in ──────────────

_REGISTRY = PackRegistry.load(PACKS)


async def _to_plain_yes_no(client, staff_headers, dept: str) -> tuple[str, str]:
    """A session in ``dept`` at its first plain (non-red) yes/no question; earlier ones answered safely."""
    pack = _REGISTRY.pack(dept)
    sid, state = await to_questions_in(client, staff_headers, "tr", dept=dept)
    for n in range(80):
        if state["screen"] == "confirm":
            state = (await confirm(client, sid, confirm_all(state))).json()
            continue
        assert state["screen"] == "question", state.get("screen")
        q = state["question"]
        item = pack.items.get(q["item_id"])
        if q["kind"] == "yes_no" and item is not None and not item.red_flag:
            return sid, q["item_id"]
        state = (await answer(client, sid, q, safe_value(q), n)).json()
    raise AssertionError(f"no plain yes/no question in {dept}")


SITE_TEXTS = [
    # (department, the site's text, intent, candidate codes)
    ("goz_hastaliklari", "olmaz oyle sey", None, ["no"]),
    ("endokrinoloji", "olmaz oyle sey", None, ["no"]),
    ("kardiyoloji", "Önceki raporlarım nerede, sizin sistemde yok mu?", "side_question", []),
    ("ortopedi", "dün bizim sokakta düğün vardı, sabaha kadar sürdü.", "off_topic", []),
    ("kulak_burun_bogaz", "dün bizim sokakta düğün vardı, sabaha kadar sürdü.", "off_topic", []),
    ("uroloji", "Önceki gelişimde de otopark doluydu, bir çözüm bulunmadı mı?", "side_question", []),
    (
        "uroloji",
        "Üç ay önce geldiğimde de bu ekran vardı, o zaman da çalışmıyordu doğru dürüst.",
        "off_topic",
        [],
    ),
    (
        "pediatri",
        "Üç ay önce geldiğimde de bu ekran vardı, o zaman da çalışmıyordu doğru dürüst.",
        "off_topic",
        [],
    ),
    (
        "pediatri",
        "Altı ay önce göz kontrolüne geldim, gözlük numaram değişti sadece. Hayır, bulanıklık yok.",
        None,
        ["no"],
    ),
    ("pediatri", "Daha önceki doktorum emekli oldu dediler, kim bakacak şimdi?", "side_question", []),
]


@pytest.mark.parametrize(
    ("dept", "text", "intent", "codes"), SITE_TEXTS, ids=[f"{c[0]}-{c[1][:20]}" for c in SITE_TEXTS]
)
async def test_the_site_texts_word_for_word(app_and_inference, staff_headers, dept, text, intent, codes):
    app, inference = app_and_inference
    inference.interpret_out = MODEL_SAYS_YES
    async with client_for(app) as client:
        sid, item_id = await _to_plain_yes_no(client, staff_headers, dept)
        body = await interpret(client, sid, item_id, text)
        assert body["intent"] == intent, (dept, item_id, body)
        assert [c["code"] for c in body["candidates"] if c["code"] in ("yes", "no")] == codes, (
            dept,
            item_id,
            body,
        )
        assert body["source"] == "rules" and "/internal/interpret" not in inference.paths()
        state = (await client.get(f"/api/v1/sessions/{sid}/state")).json()
        assert state["question"]["item_id"] == item_id  # nothing recorded


# ── The pod's thinking-off rounds (kit 3c): the deterministic reader decides ─────────────────────────────

QUESTION_BACK = "Önceki raporlarım nerede, sizin sistemde yok mu?"
DAUGHTER_WAITS = "kızım dışarıda bekliyor, ona kim bakacak?"
POD_CASES = [
    # (dept, item, picks, text, intent, yes/no/unknown codes); never a number ("ona" is no 10)
    ("endokrinoloji", "self_harm_thoughts", {}, "olmaz öyle şey", None, ["no"]),
    ("endokrinoloji", "self_harm_thoughts", {}, "olmaz oyle sey", None, ["no"]),
    ("dahiliye", "severe_bleeding", THINNER, QUESTION_BACK, "side_question", []),
    ("dahiliye", "fever_present", {}, QUESTION_BACK, "side_question", []),
    ("dahiliye", "current_medicines", {}, "eskiden de böyleydi. bilmiyorum", None, ["unknown"]),
    ("dahiliye", "onset", {}, DAUGHTER_WAITS, "side_question", []),
]


@pytest.mark.parametrize(
    ("dept", "item_id", "picks", "text", "intent", "codes"),
    POD_CASES,
    ids=[f"{c[1]}-{c[3][:16]}" for c in POD_CASES],
)
async def test_the_pod_rounds_replies(
    app_and_inference, staff_headers, dept, item_id, picks, text, intent, codes
):
    app, inference = app_and_inference
    inference.interpret_out = MODEL_SAYS_YES
    async with client_for(app) as client:
        sid = await to_item_in(client, staff_headers, dept, item_id, picks)
        body = await interpret(client, sid, item_id, text)
        assert body["intent"] == intent, (item_id, body)
        said = [c["code"] for c in body["candidates"] if c["code"] in ("yes", "no", "unknown")]
        assert said == codes, (item_id, body)
        assert not [c for c in body["candidates"] if c.get("value") is not None or c.get("related")], body
        assert "/internal/interpret" not in inference.paths()
