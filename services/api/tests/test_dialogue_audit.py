# ruff: noqa: F811 (the app_and_inference fixture is imported from test_interpret)
"""Owner decision 98, the audit table: thirty Turkish replies that are not plain answers, over the API with
the real engine and content/packs. Before this change (2026-12-20, on claude/final) the booth was stubborn
on most of them: "karnım ağrımıyor ki" / "başım ağrımıyor" to a question that takes the pain for granted
were not read ("Sizi tam anlayamadım" and the same question), every side question ("bu ciddi mi",
"doktor ne zaman bakacak") was unread, "ilacımı içebilir miyim" was read as a "yes" to the medicines
question and "çay var mı" as a "yes" to palpitations, "sıra bana ne zaman gelecek" as "why are you
asking", and "why are you asking" had a signed reason only on a few red flags.

Now: a premise denial is read and passes the item over (a red flag is still asked, with the signed
"Yine de güvenliğiniz için …": P6); a side question gets a reply that guides to the doctor (never an
answer, never a "yes"), recorded for the doctor, then the same question; an off-topic remark gets the
redirect; a restated complaint the acknowledgement; every question carries a signed reason (its own
``why_tr`` or its section's)."""

from __future__ import annotations

from typing import Any

import pytest
from onvizit_protocols.dialogue import LINES_TR

from tests.conftest import client_for
from tests.test_decision_gate import events
from tests.test_interpret import app_and_inference, interpret  # noqa: F401 (fixture)
from tests.test_premise_denial import BACK, correct, to_item

pytest.importorskip("onvizit_protocols")
pytestmark = pytest.mark.integration

HEAD = ("noroloji", "başım ağrıyor", {"headache_present": "yes"})
HEAD0 = ("noroloji", "başım ağrıyor", {})
BELLY = ("genel_cerrahi", "karnım ağrıyor", {})
KNEE = ("ortopedi", "dizim ağrıyor", {"pain_location": "back"})
FEVER = ("dahiliye", "halsizim, ateşim var", {})
#: Pack revision 43 (dahiliye 0.1.14): ``polyuria`` comes after a "yes" to the urine screen.
FEVER_URINE = ("dahiliye", "halsizim, ateşim var", {"urine_change_screen": "yes"})
CHEST = ("kardiyoloji", "göğsüm ağrıyor", {})

#: (flow, item, reply, what the booth does). ``skip``: premise denied, the item passed over; ``kept``:
#: premise denied on a red flag or against the patient's own confirmed "yes", asked again after
#: the signed apology and safety line; ``why``: the reason, then the
#: question; ``side:<topic>``: Vela's reply, then the same question; ``off``: the redirect;
#: ``restated``: the acknowledgement; ``answer:<label>``: read as an answer, checked as usual.
CASES: list[tuple[tuple[str, str, dict[str, Any]], str, str, str]] = [
    # premise denial
    # The patient answered "Başınız ağrıyor mu?" with "Evet" before (owner decision 105): Vela asks once
    # to confirm; "Evet" there changes the earlier answer (audited), "Hayır" keeps it.
    (HEAD, "ha_duration", "başım ağrımıyor", "confirm"),
    # Owner decision 203: the told "a pain now" is confirmed through that "Evet" (restated), so it is the
    # patient's own yes too: a denial of it gets decision 105's one check of it, never a silent pass-over,
    # and nothing is recorded from the words alone (``confirm_gate``).
    (HEAD, "ha_pressing_band", "başım ağrımıyor ki", "confirm_gate:pain_present"),
    (HEAD0, "pain_frequency", "ağrım yok ki", "skip"),
    (BELLY, "pain_frequency", "karnım ağrımıyor ki", "skip"),
    (BELLY, "pain_qualities", "karnım ağrımıyor ki", "skip"),
    (KNEE, "fever", "belim ağrımıyor", "skip"),
    # Sim review r26 D1: on a red-flag question too, the check comes at the first denial; the earlier yes
    # stays there (decision 105) and the red flag is asked again.
    (HEAD, "worst_headache", "başım ağrımıyor ki", "confirm_red"),
    # A red-flag denial that contradicts no earlier yes (the live screenshot): no check, asked again (P6).
    (
        ("beyin_cerrahisi", "basim catliyo", BACK),
        "bladder_bowel_change",
        "basim agriyo dedim belim degil",
        "kept",
    ),
    (KNEE, "recent_injury", "ben düşmedim", "answer:Hayır"),
    # why asked
    (HEAD, "allergies", "neden soruyorsunuz", "why"),
    (HEAD, "sex", "bunun ne alakası var", "why"),
    (FEVER, "weight_loss", "niye soruyorsunuz bunu", "why"),
    (FEVER_URINE, "polyuria", "bunun ne alakası var şimdi", "why"),
    (CHEST, "syncope", "neden soruyorsunuz", "why"),
    # related side questions
    (HEAD, "onset", "bu ciddi mi", "side:doctor"),
    (HEAD, "seizure", "ciddi bir şey mi bu", "side:doctor"),
    (CHEST, "palpitations", "ne kadar sürer bu", "side:doctor"),
    (FEVER, "allergies", "doktor ne zaman bakacak", "side:wait"),
    (FEVER, "current_medicines", "ilacımı içebilir miyim", "side:medicine"),
    (BELLY, "onset", "sıra bana ne zaman gelecek", "side:wait"),
    (BELLY, "pain_frequency", "bu ağrı geçer mi", "side:doctor"),
    (KNEE, "leg_numbness", "ameliyat olacak mıyım", "side:doctor"),
    (FEVER, "weight_loss", "ne kadar bekleyeceğim", "side:wait"),
    (HEAD0, "dizziness", "kanser olabilir mi", "side:doctor"),
    # restated complaints
    (BELLY, "pain_frequency", "karnım ağrıyor dedim zaten", "restated"),
    (("ortopedi", "dizim ağrıyor", {}), "pain_location", "dizim dedim ya", "answer:Diz"),
    # off topic
    (HEAD, "onset", "Fenerbahçe maçı kaç kaç bitti", "off"),
    (FEVER, "allergies", "bugün hava çok sıcak", "off"),
    (CHEST, "palpitations", "çay var mı", "off"),
    (BELLY, "severity", "dün akşam dizi izledim", "off"),
    (FEVER, "allergies", "Galatasaray yine kazanmış", "off"),
]


@pytest.mark.parametrize(("flow", "item", "reply", "does"), CASES, ids=[c[2] for c in CASES])
async def test_the_booth_answers_the_patient_and_moves_on(
    app_and_inference, staff_headers, flow, item: str, reply: str, does: str
) -> None:
    app, inference = app_and_inference
    dept, story, picks = flow
    async with client_for(app) as client:
        sid, state = await to_item(client, staff_headers, dept, item, story, picks)
        question = state["question"]
        # Every question carries a signed reason for "why are you asking?": its own or its section's.
        assert question["why_tr"] or question["why_section"] in {"safety", "details", "history", "medicines"}
        inference.calls.clear()
        body = await interpret(client, sid, item, reply)
        kind, _, detail = does.partition(":")
        if kind == "confirm":
            assert body["intent"] == "premise_denied" and body["premise"]["skip"] is False
            assert body["premise"]["confirm"] is True
            await _confirm_check(app, client, sid, item)
        elif kind == "confirm_gate":
            assert body["intent"] == "premise_denied" and body["premise"]["skip"] is False
            assert body["premise"]["confirm"] is True
            await _confirm_gate_check(app, client, sid, item, reply, detail)
        elif kind == "confirm_red":
            assert body["intent"] == "premise_denied" and body["premise"]["skip"] is False
            assert body["premise"]["confirm"] is True
            await _confirm_check_on_red_flag(app, client, sid, item)
        elif kind in ("skip", "kept"):
            assert body["intent"] == "premise_denied" and body["candidates"] == []
            assert body["premise"]["skip"] is (kind == "skip")
            assert not body["premise"].get("confirm")
            after = (await correct(client, sid, item, reply)).json()
            if kind == "skip":
                # Never the same question again: the item is passed over as not applicable (never a "no").
                assert after["question"] is None or after["question"]["item_id"] != item
                [recorded] = [p for _, p in await events(app, sid, "answer_recorded") if p["item_id"] == item]
                assert recorded["skipped"] is True and recorded["value"] is None
            else:
                # A red flag (P6), or a premise the patient confirmed before: asked again after the apology.
                assert after["question"]["item_id"] == item
        elif kind == "why":
            assert body["intent"] == "why_asked"
        elif kind == "side":
            assert body["intent"] == "side_question" and body["candidates"] == []
            side = body["side"]
            assert side["topic"] == detail and side["source"] == "signed" and side["text"] is None
            assert side["speaker"] == "vela"  # owner decisions 103, 104: never Vida
            assert side["phrase_id"] in LINES_TR
            [given] = [p for _, p in await events(app, sid, "side_reply_given")]
            assert given["item_id"] == item and given["topic"] == detail and "said_ref" in given
            assert reply not in str(given)  # the words are in the vault, never in the event
            # No answer was recorded and the same question is still the one on screen.
            assert not [p for _, p in await events(app, sid, "answer_recorded") if p["item_id"] == item]
            r = await client.get(f"/api/v1/sessions/{sid}/state")
            assert r.json()["question"]["item_id"] == item
        elif kind == "off":
            assert body["intent"] == "off_topic" and body["candidates"] == []
            assert body["side"] == {
                "topic": "off_topic",
                "phrase_id": "off_topic_redirect",
                "text": None,
                "source": "signed",
                "speaker": "vela",
            }
        elif kind == "restated":
            assert body["intent"] == "restated" and body["candidates"] == []
        else:
            assert body["intent"] is None and [c["label"] for c in body["candidates"]] == [detail]
        # Nothing here asks the model in the cloud flow (the rules decided).
        assert "/internal/side-reply" not in inference.paths()


def test_the_table_covers_every_kind_of_reply() -> None:
    kinds = [does.partition(":")[0] for *_, does in CASES]
    assert len(CASES) == 31
    assert {
        "skip",
        "kept",
        "confirm",
        "confirm_gate",
        "confirm_red",
        "why",
        "side",
        "off",
        "restated",
        "answer",
    } <= set(kinds)


HEADACHE_CHECK = "Daha önce başınızın ağrıdığını söylemiştiniz; şu an ağrı yok mu?"


async def _check_on_screen(client, sid: str, item: str) -> dict[str, Any]:
    state = (await correct(client, sid, item, "başım ağrımıyor")).json()
    q = state["question"]
    assert q["item_id"].startswith("pc-") and q["kind"] == "yes_no" and q["text_tr"] == HEADACHE_CHECK
    assert state["utterance"]["speaker"] == "vela" and state["utterance"]["mascot"]["video_url"] is None
    return q


async def _confirm_gate_check(app, client, sid: str, item: str, reply: str, gate: str) -> None:
    """Owner decisions 105 and 203: the denied premise is a gate the patient confirmed through another
    answer; Vela asks once, "Evet" (gone now) changes that gate to "no" by an audited correction, what it
    alone opened is taken back, and the asked item is never recorded as a "no" (P9). Kit 3f: the headache's
    own yes is not changed by it, so the headache question may be asked once more."""
    state = (await correct(client, sid, item, reply)).json()
    q = state["question"]
    assert q["item_id"].startswith("pc-") and q["kind"] == "yes_no", q
    assert state["utterance"]["speaker"] == "vela"
    assert not await events(app, sid, "summary_edited")  # nothing from the words alone
    r = await client.post(
        f"/api/v1/sessions/{sid}/answers",
        json={"item_id": q["item_id"], "value": "yes", "mode": "typed", "client_ts": "pc1"},
    )
    assert r.status_code == 200, r.text
    after = r.json()
    # One check only; the headache's own yes stays, so its question may be asked again (never a "no").
    assert after["question"] is None or not after["question"]["item_id"].startswith("pc-")
    [edited] = [p for _, p in await events(app, sid, "summary_edited") if p["item_id"] == gate]
    assert edited["value"] == "no" and edited["via"] == "premise_check"
    assert [p for _, p in await events(app, sid, "answers_retracted") if p["gate"] == gate]
    recorded = [p for _, p in await events(app, sid, "answer_recorded") if p["item_id"] == item]
    assert all(p.get("value") != "no" for p in recorded)


async def _confirm_check(app, client, sid: str, item: str) -> None:
    """Owner decision 105: "Evet" (no pain now) replaces the earlier yes with an audited correction and the
    headache's questions are left behind; the item is never recorded as a "no" (P9)."""
    q = await _check_on_screen(client, sid, item)
    r = await client.post(
        f"/api/v1/sessions/{sid}/answers",
        json={"item_id": q["item_id"], "value": "yes", "mode": "typed", "client_ts": "pc1"},
    )
    assert r.status_code == 200, r.text
    after = r.json()
    assert after["question"] is None or not after["question"]["item_id"].startswith(("pc-", "ha_"))
    [edited] = [p for _, p in await events(app, sid, "summary_edited") if p["item_id"] == "headache_present"]
    assert edited["value"] == "no" and edited["via"] == "premise_check"
    assert not [p for _, p in await events(app, sid, "answer_recorded") if p["item_id"] == item]


async def _confirm_check_on_red_flag(app, client, sid: str, item: str) -> None:
    """Sim review r26 D1 (P13, "başım ağrımıyor ki aslında" to the worst-headache red flag after "evet biraz
    ağrıyor"): Vela's check at the first denial, never later. On a red-flag question the earlier yes stays
    (owner decision 105): "Evet" there changes no answer and the red flag is asked again (P6), never a
    second check, never a "no" (P9)."""
    q = await _check_on_screen(client, sid, item)
    r = await client.post(
        f"/api/v1/sessions/{sid}/answers",
        json={"item_id": q["item_id"], "value": "yes", "mode": "typed", "client_ts": "pc1"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["question"]["item_id"] == item
    assert not await events(app, sid, "summary_edited")
    state = (await correct(client, sid, item, "başım ağrımıyor ki aslında", ts="p2")).json()
    assert state["question"]["item_id"] == item  # asked once more, kindly: no second check
    recorded = [p for _, p in await events(app, sid, "answer_recorded") if p["item_id"] == item]
    assert all(p.get("value") != "no" for p in recorded)


async def test_no_to_the_check_keeps_the_earlier_yes_and_asks_the_item(
    app_and_inference, staff_headers
) -> None:
    app, _ = app_and_inference
    dept, story, picks = HEAD
    async with client_for(app) as client:
        sid, _ = await to_item(client, staff_headers, dept, "ha_duration", story, picks)
        q = await _check_on_screen(client, sid, "ha_duration")
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={"item_id": q["item_id"], "value": "no", "mode": "typed", "client_ts": "pc1"},
        )
        assert r.status_code == 200, r.text
        assert r.json()["question"]["item_id"] == "ha_duration"
        assert not await events(app, sid, "summary_edited")
        # Asked once: a second denial is the apology and the item again, never a second check.
        state = (await correct(client, sid, "ha_duration", "başım ağrımıyor", ts="p2")).json()
        assert state["question"]["item_id"] == "ha_duration"
