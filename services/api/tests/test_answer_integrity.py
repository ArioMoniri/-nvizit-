"""Live simulation round 3 (2026-12-11) over the API with the real engine and content/packs: facts a
reply invented for items nobody asked about (M1), the medicine list that lost metformin (m3), edit
detail lost on coded items (M3), the complaint text (m4) and a dialect multiple choice (M5).

Every quoted reply is a real live reply. The extraction stub stands in for the model and proposes
exactly what the live model proposed; what reaches ``pending_confirmations`` is the API's own work.
"""

from __future__ import annotations

from typing import Any

import onvizit_protocols as protocols
import pytest
from onvizit_protocols.understand import understand

from onvizit_api.booth_service import item_terms_of
from onvizit_api.engine_adapter import catalogue
from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.test_confirm_redflag import at_narrative, confirm, fact, safe_value, say, summary_items

pytestmark = pytest.mark.integration
make_app = redflag.make_app  # the same app fixture (real engine, content/packs)

#: Answers that open the question the reply is to (``current_medicines`` yes → ``medicine_list``).
OPEN = {"current_medicines": "yes", "allergies": "yes"}


async def answer_until(client, sid: str, state: dict[str, Any], target: str, tag: str) -> dict[str, Any]:
    """Answer safely until ``target`` is the question on screen."""
    n = 0
    while state["screen"] == "question" and state["question"]["item_id"] != target:
        n += 1
        assert n < 80
        q = state["question"]
        value = OPEN.get(q["item_id"], safe_value(q))
        body = {"item_id": q["item_id"], "value": value, "mode": "typed", "client_ts": f"{tag}{n}"}
        r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
        assert r.status_code == 200, r.text
        state = r.json()
    assert state["screen"] == "question" and state["question"]["item_id"] == target, state["screen"]
    return state


async def reply(client, sid: str, item_id: str, value: Any, text: str, ts: str) -> dict[str, Any]:
    body = {"item_id": item_id, "value": value, "mode": "typed", "client_ts": ts, "text": text}
    r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def pending(state: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {f["item_id"]: f for f in state["pending_confirmations"]}


async def start_visit(client, staff_headers, inference, dept: str = "genel") -> tuple[str, dict[str, Any]]:
    """The visit of :func:`to_question`, on its first question."""
    sid, _ = await at_narrative(client, staff_headers, dept)
    inference.extract_facts = []
    state = await say(client, sid, text="halsizim, bir haftadir", done=True)
    return sid, state


async def answer_in_any_order(
    client, sid: str, state: dict[str, Any], said: dict[str, tuple[Any, str]], tag: str
) -> tuple[dict[str, Any], set[str]]:
    """Issue #424 (the question order follows the rules' blocks; a model only reorders inside one): answer
    whatever comes next, in whatever order the booth asks. An item of ``said`` gets its (value, words)
    reply, any other a safe answer (``OPEN`` opens the medicine and allergy lists), until every item of
    ``said`` is answered or the questions end. Returns the state and the items of ``said`` answered."""
    done: set[str] = set()
    for n in range(90):
        if state["screen"] != "question" or done == set(said):
            break
        q = state["question"]
        item = q["item_id"]
        if item in said:
            value, words = said[item]
            state = await reply(client, sid, item, value, words, f"{tag}{n}")
            done.add(item)
            continue
        value = OPEN.get(item, safe_value(q))
        body = {"item_id": item, "value": value, "mode": "typed", "client_ts": f"{tag}{n}"}
        r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
        assert r.status_code == 200, r.text
        state = r.json()
    return state, done


async def to_question(client, staff_headers, inference, target: str, dept: str = "genel"):
    sid, _ = await at_narrative(client, staff_headers, dept)
    inference.extract_facts = []
    state = await say(client, sid, text="halsizim, bir haftadir", done=True)
    return sid, await answer_until(client, sid, state, target, "a")


# ------------------------------------------------------------------ M1: answer-turn scope


async def test_the_medicine_reply_never_fills_the_blood_group(make_app, staff_headers, inference):
    """P1: "tansiyon hapi. adini bilmeyrum dedim. beyaz kucuk bi hap sabahlari" (the medicines
    question) created "Kan grubu: Bilmiyorum"."""
    async with client_for(make_app()) as client:
        sid, state = await to_question(client, staff_headers, inference, "medicine_list")
        inference.extract_facts = [fact("blood_group", "bilmiyorum"), fact("allergy_list", "bilmiyorum")]
        text = "tansiyon hapi. adini bilmeyrum dedim. beyaz kucuk bi hap sabahlari"
        state = await reply(client, sid, "medicine_list", text, text, "m1")
        assert "blood_group" not in pending(state) and "allergy_list" not in pending(state)


async def test_a_reply_that_names_the_blood_group_still_fills_it(make_app, staff_headers, inference):
    """The control: the blood group is in the reply-fact catalogue; named, its "Bilmiyorum" is kept.
    (Pack revision 11: a "Doktor tamamlar" item, never asked, but a value the patient volunteers is
    still kept for the end check.)"""
    async with client_for(make_app()) as client:
        sid, state = await to_question(client, staff_headers, inference, "fever")
        inference.extract_facts = [fact("blood_group", "bilmiyorum")]
        text = "ateşim yok. kan grubumu da bilmiyorum"
        state = await reply(client, sid, "fever", "no", text, "m1")
        assert pending(state)["blood_group"]["value"] == "bilmiyorum"


async def test_the_allergy_reply_never_fills_the_blood_group(make_app, staff_headers, inference):
    """P7: "alerji yok bilmemek" (the allergy question) created "Kan grubu: Bilmiyorum"."""
    async with client_for(make_app()) as client:
        sid, state = await to_question(client, staff_headers, inference, "allergies")
        inference.extract_facts = [fact("blood_group", "bilmiyorum"), fact("diabetes", "unknown")]
        state = await reply(client, sid, "allergies", "no", "alerji yok bilmemek", "m1")
        assert "blood_group" not in pending(state) and "diabetes" not in pending(state)


# The height/weight reply tests (P7, "bir yetmiş beş") are retired with pack revision 11: height and
# weight are "Doktor tamamlar" items, never asked (test_ddx_hidden checks they are not presented).


# ------------------------------------------------------------------ m3: medicines of every clause


async def test_the_medicine_list_keeps_metformin(make_app, staff_headers, inference):
    """P4: "her gün aspirin bi de ağrı kesici içiyorum, şeker hastasıyım metformin kullanıyom" was
    stored "aspirin, ağrı kesici"."""
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, "dahiliye")
        text = "her gün aspirin bi de ağrı kesici içiyorum, şeker hastasıyım metformin kullanıyom"
        listed = {**fact("medicine_list", "aspirin, ağrı kesici"), "spans": [{"start": 0, "end": 42}]}
        listed["value_tr"] = "aspirin, ağrı kesici"
        inference.extract_facts = [fact("chief_complaint", "halsizim"), listed]
        state = await say(client, sid, text=text, done=True)
        medicines = pending(state)["medicine_list"]
        # Sim review r14 m7: the told list shows names as the lexicon writes them ("Aspirin").
        assert medicines["value_tr"].casefold().startswith("aspirin, ağrı kesici")
        assert "metformin" in medicines["value_tr"]


# ------------------------------------------------------------------ M3: detail kept on coded items


async def check_with_edit(
    client, sid: str, inference, facts: list[dict[str, Any]], item_id: str, words: str
) -> tuple[dict[str, Any], dict[str, Any]]:
    inference.extract_facts = facts
    state = await say(client, sid, text="anlattim", done=True)
    state = await redflag.answer_all(client, sid, state, "a")
    assert state["screen"] == "confirm"
    r = await confirm(client, sid, redflag.confirm_all(state, **{item_id: {"text": words}}))
    assert r.status_code == 200, r.text
    body = r.json()
    [res] = [x for x in body["edit_results"] if x["item_id"] == item_id]
    return body, res


async def staff_items(client, sid: str, staff_headers) -> dict[str, dict[str, Any]]:
    r = await client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)
    assert r.status_code == 200, r.text
    return {i["item_id"]: i for s in r.json()["sections"] for i in s["items"]}


@pytest.mark.parametrize(
    ("dept", "item_id", "told", "words", "code", "kept"),
    [
        ("kardiyoloji", "smoking", "current", "evet kirk senedur iciyrum", "current", "kırk"),
        ("noroloji", "headache_frequency", "monthly", "haftada 3", "weekly", "haftada 3"),
        ("noroloji", "vision_change", "yes", "evet zikzak ışıklar", "yes", "zikzak"),
        ("noroloji", "vision_change", "no", "evet zikzak ışıklar", "yes", "zikzak"),
    ],
)
async def test_an_edit_with_more_than_the_code_keeps_the_words(
    make_app, staff_headers, inference, dept, item_id, told, words, code, kept
):
    """P1 "evet kirk senedur iciyrum" left "Evet, içiyorum" (40 years lost); P2 "haftada 3" and
    "zikzak ışıklar" the same. The code is recorded and the words go with it as a note."""
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, dept)
        complaint = fact("chief_complaint", "başım ağrıyor")
        story = [complaint, fact(item_id, told)]
        if item_id == "headache_frequency":
            story.append(fact("headache_present", "yes"))
        body, res = await check_with_edit(client, sid, inference, story, item_id, words)
        # The same code as told: ``noted`` (value unchanged, the words kept), sim review r7 R7-M6.
        assert res["status"] == ("noted" if told == code else "applied")
        assert res["value"] == code and res["noted"] is True
        await redflag.answer_all(client, sid, body, "b")
        items = await summary_items(client, sid)
        assert "note" in [e["kind"] for e in items[item_id]["evidence"]]
        staff = await staff_items(client, sid, staff_headers)
        assert kept in staff[item_id]["note_tr"] and kept in staff[item_id]["value_tr"]


async def test_a_bare_code_edit_keeps_no_note(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, "kardiyoloji")
        story = [fact("chief_complaint", "göğsüm ağrıyor"), fact("smoking", "never")]
        _, res = await check_with_edit(client, sid, inference, story, "smoking", "evet içiyorum")
        assert res["status"] == "applied" and res["value"] == "current" and res["noted"] is False


async def test_an_onset_edit_reads_back_its_amount(make_app, staff_headers, inference):
    """P7: the onset edit "2 ay önce" recorded the amount and unit but the onset row showed only the
    bucket. Display only: the same items are filled."""
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers)
        story = [fact("chief_complaint", "halsizim"), fact("onset", "few_days")]
        body, res = await check_with_edit(client, sid, inference, story, "onset", "2 ay önce")
        assert res["status"] == "applied" and res["value"] == "months" and res["noted"] is False
        await redflag.answer_all(client, sid, body, "b")
        items = await summary_items(client, sid)
        assert items["onset"]["value_tr"] == "2 ay önce"
        assert items["onset_unit"]["value_tr"] == "Ay"


# ------------------------------------------------------------------ m4: the complaint text


async def test_the_complaint_leaves_out_greetings_closings_and_fears(make_app, staff_headers, inference):
    """P2 "merhaba ya basim…" and "bu tümör mü?", P7 "… ben korkmak yani. şukran" were kept in the
    complaint. A stated fear goes to the staff-only "Hastanın endişesi" line instead."""
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, "noroloji")
        inference.extract_facts = []
        await say(client, sid, text="merhaba ya basim cok agriyo 3 gundur. bu tümör mü?")
        state = await say(client, sid, text="gozum de bulaniyo, ben korkmak yani. şukran", done=True)
        complaint = pending(state)["chief_complaint"]["value_tr"]
        assert complaint.startswith("başım çok ağrıyor")
        for word in ("merhaba", "tümör", "korkmak", "şukran"):
            assert word not in complaint
        r = await client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)
        assert r.status_code == 200, r.text
        concerns = r.json()["handoff"]["concerns"]
        assert [c["text_tr"] for c in concerns] == ["bu tümör mü?", "ben korkmak yani"]
        assert {c["label_tr"] for c in concerns} == {"Hastanın endişesi"}
        # Never in what the patient reads and signs.
        summary = (await client.get(f"/api/v1/sessions/{sid}/summary")).json()
        assert "tümör" not in str(summary) and "endişe" not in str(summary)


async def test_a_turn_that_only_names_another_item_adds_nothing_to_the_complaint(
    make_app, staff_headers, inference
):
    """P1: "tansiyonum var" was merged into the chest-pain complaint."""
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, "kardiyoloji")
        inference.extract_facts = []
        await say(client, sid, text="merdivende gogsum sikisiyo")
        inference.extract_facts = [fact("hypertension", "yes")]
        state = await say(client, sid, text="tansiyonum var", done=True)
        assert "tansiyon" not in pending(state)["chief_complaint"]["value_tr"]
        assert pending(state)["hypertension"]["value"] == "yes"


async def test_the_first_turn_is_always_the_complaint(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, "kardiyoloji")
        inference.extract_facts = [fact("hypertension", "yes")]
        state = await say(client, sid, text="tansiyonum var", done=True)
        assert pending(state)["chief_complaint"]["value_tr"] == "tansiyonum var"


# ------------------------------------------------------------------ M5: dialect multiple choice


async def test_a_dialect_choice_reply_names_every_option_and_is_checked(make_app, staff_headers, inference):
    # Revision 9 (C3): "boğrum" is a signed alias of `gogus`, read as the option said in full.
    async with client_for(make_app()) as client:
        sid, state = await to_question(client, staff_headers, inference, "pain_present")
        state = await reply(client, sid, "pain_present", "yes", "evet", "p")
        state = await answer_until(client, sid, state, "pain_sites", "b")
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers/pain_sites/interpret", json={"text": "bogrum ile sol kol"}
        )
        assert r.status_code == 200, r.text
        candidates = r.json()["candidates"]
        assert {c["code"] for c in candidates} == {"gogus", "sol_kol"}
        assert {c["confidence"] for c in candidates} == {"confident"}


def test_a_dialect_quality_reply_is_read_and_checked():
    """ "sıkışıyı dedim" to the pain-quality question: `sikistirici`, to be checked. Revision 11 (C12)
    made `pain_qualities` optional (the complaint sets ask the specific features), so a neutral
    session no longer reaches it over the API; the booth's own reader is held to the same reading."""
    registry = protocols.PackRegistry.load(redflag.PACKS)
    spec = next(s for s in catalogue(registry, "genel", []) if s["item_id"] == "pain_qualities")
    read = understand(item_terms_of(spec), "sikisiyi dedim").candidates
    assert {c.value if isinstance(c.value, str) else tuple(c.value) for c in read} in (
        {"sikistirici"},
        {("sikistirici",)},
    )
    assert {c.confidence for c in read} == {"needs_check"}


# ------------------------------------------------------------------ R4-M1: abstentions and the clarify

#: The signed clarify text of ``current_medicines`` (content/packs/common.yaml ``clarify_templates``).
MEDICINES_CLARIFY = "Her gün veya sık sık içtiğiniz bir ilaç var mı?"


async def test_r4_a_not_understood_keeps_the_item_and_asks_the_signed_clarify(
    make_app, staff_headers, inference
):
    """Sim review r4 (R4-M1): after the reader abstains the booth posts ``not_understood``; the same item
    stays on screen and is asked with its signed clarify text, never the same question word for word.
    Nothing is recorded (P2): triage and the answers do not change, and a later answer is taken."""
    async with client_for(make_app()) as client:
        sid, state = await to_question(client, staff_headers, inference, "current_medicines")
        asked = state["question"]["text_tr"]
        assert asked != MEDICINES_CLARIFY
        body = {"item_id": "current_medicines", "value": "not_understood", "mode": "typed"}
        r = await client.post(f"/api/v1/sessions/{sid}/answers", json={**body, "client_ts": "nu1"})
        assert r.status_code == 200, r.text
        after = r.json()
        assert after["question"]["item_id"] == "current_medicines"
        assert after["question"]["text_tr"] == MEDICINES_CLARIFY
        assert after["progress"]["answered"] == state["progress"]["answered"]
        # Asked again: still the same item, still the clarify (the booth offers the choices or typing).
        r = await client.post(f"/api/v1/sessions/{sid}/answers", json={**body, "client_ts": "nu2"})
        assert r.json()["question"] == after["question"]
        # The real answer, with its own client_ts, is taken and the interview goes on.
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers", json={**body, "value": "no", "client_ts": "nu3"}
        )
        assert r.status_code == 200, r.text
        assert r.json()["question"]["item_id"] != "current_medicines"


@pytest.mark.parametrize(
    ("text", "value"),
    [
        # Revision 15 (item 24): occasional use is "yes" with a check.
        ("yok. agri kesici iciyom ara sira", "yes"),
        ("dedim ya agri kesici iciyorum neredeyse hergun parol majezik", "yes"),
        ("her gün içiyorum", "yes"),
    ],
)
async def test_r4_regular_use_replies_are_read_not_abstained(make_app, staff_headers, inference, text, value):
    async with client_for(make_app()) as client:
        sid, _ = await to_question(client, staff_headers, inference, "current_medicines")
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers/current_medicines/interpret", json={"text": text}
        )
        assert r.status_code == 200, r.text
        got = r.json()
        assert [c.get("code") or c.get("value") for c in got["candidates"]] == [value]
        assert got["candidates"][0]["confidence"] == "needs_check"
        assert got.get("abstain") is None
