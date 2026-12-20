"""POST /answers/{item_id}/interpret: the deterministic reader answers first (no model call, so a cold
GPU does not matter); the model lane only classifies what it could not read; nothing is recorded."""

from __future__ import annotations

from typing import Any

import pytest

from tests.conftest import client_for
from tests.flows import patient_summary
from tests.test_confirm_redflag import confirm, confirm_all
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


async def to_item(client, staff_headers, item_id: str, language: str = "tr") -> tuple[str, dict[str, Any]]:
    sid, state = await to_questions_in(client, staff_headers, language, dept="dahiliye")
    n = 0
    while state["question"]["item_id"] != item_id:
        n += 1
        assert n < 60 and state["screen"] == "question", state
        state = (await answer(client, sid, state["question"], safe_value(state["question"]), n)).json()
    return sid, state


async def interpret(client, sid: str, item_id: str, text: str) -> dict[str, Any]:
    r = await client.post(f"/api/v1/sessions/{sid}/answers/{item_id}/interpret", json={"text": text})
    assert r.status_code == 200, r.text
    return r.json()


async def test_typo_onset_is_read_without_the_model(app_and_inference, staff_headers):
    app, inference = app_and_inference
    async with client_for(app) as client:
        sid, _ = await to_item(client, staff_headers, "onset")
        inference.calls.clear()
        body = await interpret(client, sid, "onset", "6 gunderu var")
        assert "/internal/interpret" not in inference.paths()
        assert body["source"] == "rules" and body["intent"] is None
        (cand,) = body["candidates"]
        assert cand["code"] == "few_days" and cand["label"] == "Birkaç gün önce"
        assert cand["confidence"] == "needs_check"  # typo-corrected
        assert cand["related"] == [
            {"item_id": "onset_unit", "value": "gun"},
            {"item_id": "onset_amount", "value": 6},
        ]
        body = await interpret(client, sid, "onset", "birkac gun once")
        assert [(c["code"], c["confidence"]) for c in body["candidates"]] == [("few_days", "confident")]
        body = await interpret(client, sid, "onset", "6-7 gündür")
        assert [(c["code"], c["confidence"]) for c in body["candidates"]] == [
            ("few_days", "needs_check"),
            ("weeks", "needs_check"),
        ]
        assert "/internal/interpret" not in inference.paths()
        state = (await client.get(f"/api/v1/sessions/{sid}/state")).json()
        assert state["question"]["item_id"] == "onset"  # nothing recorded


@pytest.mark.parametrize(
    ("text", "intent"),
    [("ne alakası var", "why_asked"), ("ne demek", "not_understood"), ("?", "not_understood")],
)
async def test_meta_replies_are_intents_not_answers(app_and_inference, staff_headers, text, intent):
    app, inference = app_and_inference
    async with client_for(app) as client:
        sid, _ = await to_item(client, staff_headers, "onset")
        inference.calls.clear()
        body = await interpret(client, sid, "onset", text)
        assert body["intent"] == intent and body["candidates"] == [] and body["source"] == "rules"
        assert "/internal/interpret" not in inference.paths()


@pytest.mark.parametrize(
    ("out", "intent", "codes"),
    [
        ({"intent": "off_topic"}, "off_topic", []),
        ({"intent": "repeat"}, "repeat", []),
        ({"intent": "tell the patient to rest"}, None, []),  # not in the enum: ignored
        (
            {"candidates": [{"value": "weeks", "quote": "epeydir", "confirm_explicitly": False}]},
            None,
            [("weeks", "needs_check")],
        ),
        ({"candidates": [{"value": "forever", "quote": "x", "confirm_explicitly": False}]}, None, []),
    ],
)
async def test_model_lane_classifies_only_what_rules_could_not_read(
    app_and_inference, staff_headers, out, intent, codes
):
    app, inference = app_and_inference
    inference.interpret_out = out
    async with client_for(app) as client:
        sid, _ = await to_item(client, staff_headers, "onset")
        inference.calls.clear()
        body = await interpret(client, sid, "onset", "epeydir")
        assert inference.paths().count("/internal/interpret") == 1
        assert body["intent"] == intent
        assert [(c["code"], c["confidence"]) for c in body["candidates"]] == codes
        assert body["source"] == ("llm" if intent or codes else "none")


async def test_cold_model_keeps_the_clarify_path(app_and_inference, staff_headers):
    app, inference = app_and_inference
    inference.interpret_status = 503
    async with client_for(app) as client:
        sid, _ = await to_item(client, staff_headers, "onset")
        body = await interpret(client, sid, "onset", "epeydir")
        assert body == {
            "item_id": "onset",
            "language": "tr",
            "candidates": [],
            "needs_confirmation": True,
            "intent": None,
            "source": "none",
            "display": "epeydir",
            "yes_no": None,
            "readback": None,  # sim review r13 M4: set for a multi-choice reading only
            "abstain": None,
            "correction": None,
            "told_check": None,
            "told_confirmed": False,  # sim review r15 M8
            "premise": None,
            "entries": None,
            "lexicon_version": None,
            "stt_unsure": False,
            "list_reply": None,
            "side": None,  # owner decision 98: set for a side question or an off-topic remark only
        }
        # The deterministic reader still works with the model down.
        body = await interpret(client, sid, "onset", "dünden beri")
        # Pack revision 17 (sign-off item 10): "dünden beri" is the onset option "Dün".
        assert [(c["code"], c["confidence"]) for c in body["candidates"]] == [("yesterday", "confident")]


# ---------------------------------------------------------------- one onset question (pack revision 6)


async def answer_onset(client, sid: str, value: str, text: str | None, ts: str = "onset-1") -> Any:
    body: dict[str, Any] = {"item_id": "onset", "value": value, "mode": "typed", "client_ts": ts}
    if text is not None:
        body["text"] = text
    r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
    assert r.status_code == 200, r.text
    return r.json()


async def summary_values(client, sid: str) -> dict[str, str]:
    summary = await patient_summary(client, sid)
    return {i["item_id"]: i["value_tr"] for s in summary["sections"] for i in s["items"]}


@pytest.mark.parametrize(
    ("text", "value", "amount"),
    [("6 gündür", "few_days", "6 gün önce"), ("2 haftadır", "weeks", "2 hafta önce")],
)
async def test_onset_answer_fills_amount_and_unit_from_its_own_words(
    app_and_inference, staff_headers, text, value, amount
):
    app, _ = app_and_inference
    async with client_for(app) as client:
        sid, _ = await to_item(client, staff_headers, "onset")
        await answer_onset(client, sid, value, text)
        values = await summary_values(client, sid)
        assert values["onset_amount"] == amount


async def test_onset_without_an_amount_or_with_other_words_derives_nothing(app_and_inference, staff_headers):
    app, _ = app_and_inference
    async with client_for(app) as client:
        # A tapped chip: no words, nothing derived.
        sid, _ = await to_item(client, staff_headers, "onset")
        await answer_onset(client, sid, "few_days", None)
        values = await summary_values(client, sid)
        assert "onset_amount" not in values and "onset_unit" not in values
        # Words that do not say the confirmed value are not used ("2 haftadır" is not few_days).
        sid, _ = await to_item(client, staff_headers, "onset")
        await answer_onset(client, sid, "few_days", "2 haftadır")
        values = await summary_values(client, sid)
        assert "onset_amount" not in values and "onset_unit" not in values


async def test_unit_and_amount_are_never_asked(app_and_inference, staff_headers):
    app, _ = app_and_inference
    async with client_for(app) as client:
        sid, _ = await to_item(client, staff_headers, "onset")
        state = await answer_onset(client, sid, "weeks", "üç haftadır")
        n = 0
        while state["screen"] == "question":
            n += 1
            assert n < 80
            q = state["question"]
            assert q["item_id"] not in {"onset_unit", "onset_amount"}
            r = await answer(client, sid, q, safe_value(q), 1000 + n)
            assert r.status_code == 200, r.text
            state = r.json()


# ---------------------------------------------------------------- live simulation round 2 (pipeline level)
# Every quoted reply of sim-review-r2-2026-12-11 (R2-C1, R2-C3, R2-M6, m1, m2) through the whole
# interpret pipeline: the deterministic reader, then (only when it found nothing and did not abstain) the
# model lane (inference double), then the keyword reader. The double answers "no" to everything it is
# asked, the live failure: an abstention must never reach it or the keyword reader.

MODEL_SAYS_NO = {"candidates": [{"value": "no", "quote": "yok", "confirm_explicitly": False}]}


async def to_item_in(
    client, staff_headers, dept: str, item_id: str, picks: dict[str, Any] | None = None
) -> str:
    """A session in ``dept`` at question ``item_id``; earlier questions answered safely or from ``picks``."""
    sid, state = await to_questions_in(client, staff_headers, "tr", dept=dept)
    n = 0
    while state["screen"] != "question" or state["question"]["item_id"] != item_id:
        n += 1
        assert n < 80 and state["screen"] in ("question", "confirm"), (item_id, state.get("screen"))
        if state["screen"] == "confirm":
            state = (await confirm(client, sid, confirm_all(state))).json()
            continue
        q = state["question"]
        value = (picks or {}).get(q["item_id"], safe_value(q))
        if isinstance(value, str) and q["kind"] not in ("yes_no", "single_choice"):
            # a typed list reply keeps its words (the medicine markers read them)
            body = {
                "item_id": q["item_id"],
                "value": value,
                "mode": "typed",
                "client_ts": f"t{n}",
                "text": value,
            }
            state = (await client.post(f"/api/v1/sessions/{sid}/answers", json=body)).json()
            continue
        state = (await answer(client, sid, q, value, n)).json()
    return sid


CHECKED_YES, CHECKED_NO = [("yes", "needs_check")], [("no", "needs_check")]
ANGINA = "dedim ya merdiven cikinca sikisiyi. su an yok"
WORRIED = "yok pek sanmam, ama bunlar tumor belirtisi mi neden soruyosunuz"
BACK = {"pain_location": "back"}
# Pack revision 15 (sign-off item 4): the bleeding question is asked with a context, here a blood thinner.
THINNER = {"current_medicines": "yes", "medicine_list": "Coumadin"}
R2_CASES = [
    # (dept, item, picks, text, expected candidates [(code, confidence)], intent, abstain)
    # R2-C1: the angina reply; an affirmed item term beside "şu an yok" is a checked yes.
    ("kardiyoloji", "chest_pain_present", {}, ANGINA, CHECKED_YES, None, None),
    # R2-C1: no item term: a typed abstention, nothing else asked.
    ("kardiyoloji", "chest_pain_present", {}, "dün oldu geçti", [], None, "episodic"),
    # R2-C3: a clear answer with "why are you asking?": the answer and the intent.
    ("dahiliye", "severe_bleeding", THINNER, "yok. ne alakasi var kanamaynan", CHECKED_NO, "why_asked", None),
    (
        "dahiliye",
        "severe_bleeding",
        THINNER,
        "hayir kanama yok, ne alakasi var ki",
        CHECKED_NO,
        "why_asked",
        None,
    ),
    ("ortopedi", "severe_bleeding", THINNER, "yok. ne alakasi var", CHECKED_NO, "why_asked", None),
    ("noroloji", "memory_change", {}, WORRIED, CHECKED_NO, "why_asked", None),
    # R2-M6: "şimdi yok" to a past-event question is no answer; "hiç olmadı" still is a no.
    ("noroloji", "sudden_one_side_weakness", {}, "hayır, şimdi yok", [], None, "past_event"),
    ("noroloji", "sudden_one_side_weakness", {}, "hayır hiç olmadı", CHECKED_NO, None, None),
    # m1: a leading dialect "he" with content: a checked yes.
    ("kardiyoloji", "exertional_dyspnea", {}, "he biraz nefesum da daraliyi", CHECKED_YES, None, None),
    # m2: an item-term stem in a non-negated verb form: a checked yes.
    # Revision 9 (A8): numbness is its own item, leg_numbness.
    ("ortopedi", "leg_numbness", BACK, "sag ayak uyusuyo dedim ya", CHECKED_YES, None, None),
]


@pytest.mark.parametrize(("dept", "item_id", "picks", "text", "expected", "intent", "abstain"), R2_CASES)
async def test_r2_replies_through_the_whole_pipeline(
    app_and_inference, staff_headers, dept, item_id, picks, text, expected, intent, abstain
):
    app, inference = app_and_inference
    inference.interpret_out = MODEL_SAYS_NO
    async with client_for(app) as client:
        sid = await to_item_in(client, staff_headers, dept, item_id, picks)
        inference.calls.clear()
        body = await interpret(client, sid, item_id, text)
        assert "/internal/interpret" not in inference.paths()  # the rules decided: no model call
        assert [(c["code"], c["confidence"]) for c in body["candidates"]] == expected
        assert body["intent"] == intent
        assert body["abstain"] == abstain
        assert body["source"] == "rules"
        assert all(c["code"] != "no" for c in body["candidates"]) or expected == CHECKED_NO


async def test_an_abstention_never_reaches_the_model_or_the_keyword_reader(app_and_inference, staff_headers):
    """R2-C1: before, the double's "no" (or the keyword reader's, with the model down) was offered."""
    app, inference = app_and_inference
    async with client_for(app) as client:
        sid = await to_item_in(client, staff_headers, "dahiliye", "severe_bleeding", THINNER)
        for status in (200, 503):
            inference.interpret_status = status
            inference.interpret_out = MODEL_SAYS_NO
            inference.calls.clear()
            body = await interpret(client, sid, "severe_bleeding", "merdivende oluyo dedim ya")
            assert body["candidates"] == [] and body["abstain"] == "said_before"
            assert "/internal/interpret" not in inference.paths()


async def test_answers_without_an_abstention_still_use_the_model(app_and_inference, staff_headers):
    app, inference = app_and_inference
    inference.interpret_out = MODEL_SAYS_NO
    async with client_for(app) as client:
        sid = await to_item_in(client, staff_headers, "dahiliye", "severe_bleeding", THINNER)
        inference.calls.clear()
        # "öyle" (a yes word) beside "sayılmaz" (a no): no rule reading. Sim review r6 (R6-M6): "öyle bir
        # şey" is glue now, so "pek sayılmaz öyle bir şey" is read like "pek sayılmaz", a checked no.
        body = await interpret(client, sid, "severe_bleeding", "pek sayılmaz öyle")
        assert inference.paths().count("/internal/interpret") == 1
        assert body["abstain"] is None and body["source"] == "llm"


# ---------------------------------------------------------------- live simulation round 3 (pipeline level)
# Every quoted reply of sim-review-r3-2026-12-11 (C1, C3, C4, M7, M8) through the whole interpret
# pipeline, with the inference double answering "no" to everything (the worst error is a wrong confident
# "no" on a red flag): the rules decide each one, so the model is never asked.

FEMALE = {"sex": "kadin", "age_years": 30}
TIA = "evet dedim ya, sağ elim bu sabah. ama geçti"
NO_BLOOD = "yok yok, kan mafi. ama gözüm biraz bulanık olmak bazen"
R3_CASES = [
    # (dept, item, picks, text, expected candidates [(code, confidence)], abstain)
    # C1: "mafi" is a no (live: "Evet (needs_check)" from the keyword reader's item-word rule).
    ("dahiliye", "fever_present", {}, "ateş mafi", [("no", "confident")], None),
    ("dahiliye", "fever_present", {}, "ne ateşi? ateş yok dedim, mafi yani yok", CHECKED_NO, None),
    ("dahiliye", "blood_vomit_stool", {}, "kan mafi", CHECKED_NO, None),
    # C3: an explicit yes with "bu sabah … geçti" to a past-event red flag is a checked yes (the TIA RED).
    ("noroloji", "sudden_one_side_weakness", {}, TIA, CHECKED_YES, None),
    ("noroloji", "sudden_one_side_weakness", {}, "hayır, şimdi yok", [], "past_event"),  # R2-M6 kept
    ("noroloji", "sudden_one_side_weakness", {}, "hayır hiç olmadı", CHECKED_NO, None),
    ("kardiyoloji", "chest_pain_present", {}, ANGINA, CHECKED_YES, None),  # R2-C1 kept
    # C4: a no, then "sadece/ama" and the item affirmed: never a confident no.
    ("kardiyoloji", "chest_pain_present", {}, "yok, sadece merdivende sıkışıyor", CHECKED_YES, None),
    ("kardiyoloji", "chest_pain_present", {}, "yok sadece merdivende sikisiyi", CHECKED_YES, None),
    ("kardiyoloji", "chest_pain_present", {}, "yok ama yokuşta ağırlaşıyor", [], "episodic"),
    # M7: the clause that names the item decides; a "bazen" clause about another symptom does not block.
    ("dahiliye", "blood_vomit_stool", {}, NO_BLOOD, CHECKED_NO, None),
    ("dahiliye", "pain_present", {}, "ağrı yok dedim. bacak bazen karıncalanmak ama", CHECKED_NO, None),
    # M8: a hedge lowers the confidence, it does not replace the polarity.
    ("kardiyoloji", "exertional_dyspnea", {}, "biraz oyle. sigaradandur herhalde", CHECKED_YES, None),
    ("dahiliye", "pregnancy", FEMALE, "yok sanmiyorum", CHECKED_NO, None),
]  # fmt: skip


@pytest.mark.parametrize(("dept", "item_id", "picks", "text", "expected", "abstain"), R3_CASES)
async def test_r3_replies_through_the_whole_pipeline(
    app_and_inference, staff_headers, dept, item_id, picks, text, expected, abstain
):
    app, inference = app_and_inference
    inference.interpret_out = MODEL_SAYS_NO
    async with client_for(app) as client:
        sid = await to_item_in(client, staff_headers, dept, item_id, picks)
        inference.calls.clear()
        body = await interpret(client, sid, item_id, text)
        assert "/internal/interpret" not in inference.paths()  # the rules decided: no model call
        assert [(c["code"], c["confidence"]) for c in body["candidates"]] == expected
        assert body["abstain"] == abstain and body["intent"] is None
        assert body["source"] == "rules"
        assert body["correction"] is None


@pytest.mark.parametrize("status", [503, 200])
async def test_r3_the_items_own_word_never_becomes_a_yes(app_and_inference, staff_headers, status):
    """C1: with the model down (or saying nothing), the keyword reader read "ateş" beside words it could
    not read as "yes". Now the item word alone is no answer."""
    app, inference = app_and_inference
    inference.interpret_status = status
    inference.interpret_out = {"candidates": []}
    async with client_for(app) as client:
        sid = await to_item_in(client, staff_headers, "dahiliye", "fever_present")
        body = await interpret(client, sid, "fever_present", "ateş tbt falan")
        assert body["candidates"] == [] and body["source"] == "none"


async def test_r3_a_correction_of_an_earlier_answer_is_surfaced_not_applied(app_and_inference, staff_headers):
    """ "ne ateşi? ateş yok dedim" said at a later question: the booth gets ``correction``; the recorded
    fever answer is unchanged and the reply is no answer to the question asked."""
    app, inference = app_and_inference
    inference.interpret_out = MODEL_SAYS_NO
    async with client_for(app) as client:
        sid = await to_item_in(client, staff_headers, "dahiliye", "fever_present")
        state = (await client.get(f"/api/v1/sessions/{sid}/state")).json()
        state = (await answer(client, sid, state["question"], "yes", 500)).json()
        n = 0
        while state["screen"] == "question" and state["question"]["kind"] != "yes_no":
            n += 1
            assert n < 40
            state = (
                await answer(client, sid, state["question"], safe_value(state["question"]), 600 + n)
            ).json()
        assert state["screen"] == "question"
        item_id = state["question"]["item_id"]
        inference.calls.clear()
        body = await interpret(client, sid, item_id, "ne ateşi? ateş yok dedim, mafi yani yok")
        assert body["correction"] == {"item_id": "fever_present", "value": "no"}
        assert body["candidates"] == [] and body["source"] == "rules"
        assert "/internal/interpret" not in inference.paths()
        values = await summary_values(client, sid)
        assert values["fever_present"] == "Evet"  # never applied automatically


# ---------------------------------------------------------------- live simulation round 4 (pipeline level)
# R4-C1: a relative's or a negated history is never the patient's own, whatever the model would say; the
# model double offers the very option the reply names ("Şeker hastalığı"). R4-m1: "yok … bilmiyorum".

MODEL_SAYS_DIABETES = {"candidates": [{"value": ["diabetes"], "quote": "şeker", "confirm_explicitly": False}]}
P7_HISTORY = "bana söylenmedi. babam şeker var, ben bilmiyorum"
OWN_HTN = [("hypertension", "needs_check")]
R4_CASES = [
    # (dept, item, text, expected candidates [(code, confidence)], abstain)
    ("dahiliye", "chronic_conditions", P7_HISTORY, [], "other_person"),
    ("dahiliye", "chronic_conditions", "annemde tansiyon var", [], "other_person"),
    ("dahiliye", "chronic_conditions", "bana söylenmedi", [], "negated_option"),
    ("dahiliye", "chronic_conditions", "şeker hastalığı yok", [], "negated_option"),
    ("dahiliye", "chronic_conditions", "bende tansiyon var, babamda şeker", OWN_HTN, None),
    # Sim review r15 m4 (supersedes R4-m1 for allergies): not knowing of an allergy is unknown, checked.
    ("dahiliye", "allergies", "alerji yok bilmiyorum, hiç olmadı", [("unknown", "needs_check")], None),
    ("dahiliye", "allergies", "yok bilmeyrum alerji", [("unknown", "needs_check")], None),
]  # fmt: skip


@pytest.mark.parametrize(("dept", "item_id", "text", "expected", "abstain"), R4_CASES)
@pytest.mark.parametrize("status", [200, 503])
async def test_r4_replies_through_the_whole_pipeline(
    app_and_inference, staff_headers, dept, item_id, text, expected, abstain, status
):
    app, inference = app_and_inference
    inference.interpret_status = status
    inference.interpret_out = MODEL_SAYS_DIABETES if item_id == "chronic_conditions" else MODEL_SAYS_NO
    async with client_for(app) as client:
        sid = await to_item_in(client, staff_headers, dept, item_id)
        inference.calls.clear()
        body = await interpret(client, sid, item_id, text)
        assert "/internal/interpret" not in inference.paths()  # the rules decided: no model call
        assert [(c["code"], c["confidence"]) for c in body["candidates"]] == expected
        assert body["abstain"] == abstain and body["source"] == "rules"


# ---------------------------------------------------------------- live simulation round 5 (pipeline level)
# R5-C1: a red flag's own cue (the department decision table's alert cues, read by the booth) wins over a
# denial in another clause: a checked yes, decided by the rules, whatever the model would say. R5-M3: the
# patient's own words beside a relative ("babam gibi bende de şeker var") are the patient's, checked.

CHECKED_YES = [("yes", "needs_check")]
R5_CASES = [
    ("dahiliye", "blood_vomit_stool", "kan görmedim, dışkım kömür gibiydi", CHECKED_YES, None),
    ("dahiliye", "blood_vomit_stool", "kusmadım, kan görmedim. dışkım siyahtı", CHECKED_YES, None),
    ("kardiyoloji", "syncope", "göğsüm ağrımadı, yere düştüm", CHECKED_YES, None),  # table cue only
    ("dahiliye", "chronic_conditions", "babam gibi bende de şeker var", [("diabetes", "needs_check")], None),
]  # fmt: skip


@pytest.mark.parametrize(("dept", "item_id", "text", "expected", "abstain"), R5_CASES)
async def test_r5_replies_through_the_whole_pipeline(
    app_and_inference, staff_headers, dept, item_id, text, expected, abstain
):
    app, inference = app_and_inference
    inference.interpret_out = MODEL_SAYS_DIABETES if item_id == "chronic_conditions" else MODEL_SAYS_NO
    async with client_for(app) as client:
        sid = await to_item_in(client, staff_headers, dept, item_id)
        inference.calls.clear()
        body = await interpret(client, sid, item_id, text)
        assert "/internal/interpret" not in inference.paths()  # the rules decided: no model call
        assert [(c["code"], c["confidence"]) for c in body["candidates"]] == expected
        assert body["abstain"] == abstain and body["source"] == "rules"
