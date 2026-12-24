"""Simulation round 11b (pack revision 11, rules only) over the API with the real engine and content/packs:
told and volunteered facts reach the brief.

- C4: a penicillin allergy ("penisiline alerjim var kurdesen yapiyo") and "ventalin pompa ile largopen"
  give the staff-only "Doktor dikkatine: penisilin grubu …" line, whether the booth sent the entries it
  read or the server read the words itself.
- M4: the words of a reply the answer did not use reach the staff brief verbatim ("Hastanın sözleri: …"),
  never the patient's summary; a partial yes to a compound item keeps the swelling.
- M1 (iv): "Karın" picked as the pain site makes the belly-pain question a check of what was told.
- M7: a told medicine the lexicon does not know exactly, or a nameless one, is asked during the
  questions (the signed medicine clarification), not left as a free-text fact to the end check.
- M2: a long-term illness list naming high cholesterol states ``high_cholesterol`` (checked at the end).
- m1: with ONVIZIT_SITE_ASK, "Yani: Diğer" for a knee reads "Diğer: Sağ diz" (display only).

The extraction stub reads nothing (the GPU warming all round): what reaches the views is the rules'.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.flows import patient_summary
from tests.test_confirm_redflag import at_narrative, safe_value, say
from tests.test_medicine_capture import events, interpret
from tests.test_medicine_clarify_api import staff

pytestmark = pytest.mark.integration
make_app = redflag.make_app

FLAG = "Doktor dikkatine: penisilin grubu alerjisi bildirildi"
ALLERGY = "penisiline alerjim var kurdesen yapiyo"
MEDICINES = "ventalin pompa ile largopen"
OPENS = {
    "current_medicines": "medicine_list",
    "allergies": "allergy_list",
    "chronic_illness": "chronic_illness_list",
}


async def post_answer(client, sid: str, body: dict[str, Any]) -> dict[str, Any]:
    r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
    assert r.status_code == 200, r.text
    return r.json()


def confirmed(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """What the booth sends back for entries the patient confirmed as read."""
    keys = ("said", "name", "ingredient", "code", "dose", "unit", "frequency", "match", "score")
    return [{**{k: e.get(k) for k in keys}, "decision": "confirmed"} for e in entries if e.get("name")]


async def answer_until(
    client,
    sid: str,
    state: dict[str, Any],
    lists: dict[str, str],
    *,
    booth_entries: bool = True,
    texts: dict[str, tuple[Any, str]] | None = None,
    stop: str | None = None,
    tag: str = "a",
) -> dict[str, Any]:
    """Answer every question (until ``stop`` is on screen): the list items in ``lists`` with their words
    (and the entries the booth read, or none: the server reads them), the yes/no that opens them "yes",
    ``texts`` with ``(value, words)``, every other question its safe value."""
    texts = texts or {}
    n = 0
    while state["screen"] == "question":
        n += 1
        assert n < 80
        q = state["question"]
        item = q["item_id"]
        if item == stop:
            return state
        body: dict[str, Any] = {"item_id": item, "mode": "typed", "client_ts": f"{tag}{n}"}
        if item in lists:
            words = lists[item]
            body |= {"value": words, "text": words}
            if booth_entries:
                read = await interpret(client, sid, item, words)
                body["entries"] = confirmed(read.get("entries") or [])
        elif item in texts:
            value, words = texts[item]
            body |= {"value": value, "text": words}
        else:
            body["value"] = "yes" if OPENS.get(item) in lists else safe_value(q)
        state = await post_answer(client, sid, body)
    return state


def medicine_flags(body: dict[str, Any]) -> list[str]:
    return [p["text_tr"] for p in body["handoff"]["prompts"] if p["code"] == "medicine_check"]


def staff_rows(body: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {i["item_id"]: i for s in body.get("sections") or [] for i in s.get("items") or []}


# ------------------------------------------------------------------ C4


@pytest.mark.parametrize("booth_entries", [True, False])
async def test_c4_penicillin_allergy_and_largopen_reach_the_staff_view(
    make_app, staff_headers, inference, booth_entries: bool
):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "gogus_hastaliklari")
        state = await say(client, sid, text="bi iki aydir öksürüyorum, nefesim daraliyo", done=True)
        lists = {"allergy_list": ALLERGY, "medicine_list": MEDICINES}
        state = await answer_until(client, sid, state, lists, booth_entries=booth_entries)
        body = await staff(client, sid, staff_headers)
        assert any(f.startswith(FLAG) and "Largopen" in f for f in medicine_flags(body)), medicine_flags(body)
        state = (await client.get(f"/api/v1/sessions/{sid}/state")).json()
        assert "Doktor dikkatine" not in json.dumps(state, ensure_ascii=False)


# ------------------------------------------------------------------ M4


async def test_m4_reply_words_the_answer_did_not_use_reach_staff_only(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "ortopedi")
        state = await say(client, sid, text="sağ dizim ağrıyor", done=True)
        swollen = ("no", "aksam sisiyo dedim. kizariklik sicaklik yok")
        state = await answer_until(client, sid, state, {}, texts={"hot_swollen_joint": swollen})
        app_events = await events(app, sid)
        answered = [e for e in app_events if e.type == "answer_recorded"]
        assert any(e.payload.get("item_id") == "hot_swollen_joint" for e in answered)
        row = staff_rows(await staff(client, sid, staff_headers))["hot_swollen_joint"]
        assert row["residue_tr"] == "aksam sisiyo dedim"
        assert "(Hastanın sözleri: aksam sisiyo dedim)" in row["value_tr"]
        # never the patient's summary or state, never the event itself (vaulted)
        assert "sisiyo" not in json.dumps(await patient_summary(client, sid), ensure_ascii=False)
        assert all("sisiyo" not in json.dumps(e.payload, ensure_ascii=False) for e in app_events)


async def test_m4_a_plain_answer_has_no_residue(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "ortopedi")
        state = await say(client, sid, text="sağ dizim ağrıyor", done=True)
        state = await answer_until(client, sid, state, {}, texts={"hot_swollen_joint": ("no", "hayır yok")})
        row = staff_rows(await staff(client, sid, staff_headers))["hot_swollen_joint"]
        assert "residue_tr" not in row and "Hastanın sözleri" not in str(row["value_tr"])


# ------------------------------------------------------------------ M1, site implies complaint


async def test_m1_a_picked_head_site_makes_the_headache_question_a_check(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "beyin_cerrahisi")
        state = await say(client, sid, text="ağrım var", done=True)
        state = await answer_until(client, sid, state, {}, stop="pain_sites")
        assert state["question"]["item_id"] == "pain_sites"
        body = {"item_id": "pain_sites", "value": ["bas"], "mode": "typed", "client_ts": "site"}
        state = await post_answer(client, sid, body)
        app_events = await events(app, sid)
        implied = [
            f
            for e in app_events
            if e.type == "facts_extracted" and e.payload.get("origin") == "implied"
            for f in e.payload.get("facts") or []
        ]
        assert any(f["item_id"] == "headache_present" and f["value"] == "yes" for f in implied)
        # never asked cold: the headache question is the told check
        n = 0
        while state["screen"] == "question" and state["question"]["item_id"] != "headache_present":
            n += 1
            assert n < 80
            q = state["question"]
            body = {"item_id": q["item_id"], "value": safe_value(q), "mode": "typed", "client_ts": f"b{n}"}
            state = await post_answer(client, sid, body)
        assert state["screen"] == "question", "the told headache opens its set and is checked"
        # Pack revision 33 (decision 152, signed in decision 160): the item's own confirmation of the told
        # "yes".
        assert state["question"]["confirm_tr"] == "Başınızın ağrıdığını söylediniz. Doğru anladım mı?"


async def test_m1_other_site_states_no_complaint(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "beyin_cerrahisi")
        state = await say(client, sid, text="ağrım var", done=True)
        state = await answer_until(client, sid, state, {}, stop="pain_sites")
        body = {"item_id": "pain_sites", "value": ["diger"], "mode": "typed", "client_ts": "site"}
        await post_answer(client, sid, body)
        app_events = await events(app, sid)
        assert not any(
            f["item_id"] in ("headache_present", "abdominal_pain", "chest_pain_present")
            for e in app_events
            if e.type == "facts_extracted" and e.payload.get("origin") == "implied"
            for f in e.payload.get("facts") or []
        )


# ------------------------------------------------------------------ M7


@pytest.mark.parametrize(
    "story",
    [
        "karnım ağrıyor, tansiyon hapı içiyorum her gün ama adını bilmiyorum",
        "karnım ağrıyor, her gün belok kullanıyorum",
    ],
)
async def test_m7_a_told_medicine_to_clarify_is_asked_during_the_questions(
    make_app, staff_headers, inference, story
):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "dahiliye")
        state = await say(client, sid, text=story, done=True)
        assert state["screen"] == "question"
        state = await answer_until(client, sid, state, {}, stop="medicine_list")
        assert state["screen"] == "question" and state["question"]["item_id"] == "medicine_list"
        app_events = await events(app, sid)
        assert any(
            e.type == "told_check_requested" and e.payload.get("item_id") == "medicine_list"
            for e in app_events
        )
        # the list answer runs the signed clarification
        read = await interpret(client, sid, "medicine_list", "belok" if "belok" in story else "tansiyon hapı")
        assert any(e.get("clarify") == "dig" for e in read["entries"])


async def test_m7_an_exact_medicine_is_put_to_the_patient(make_app, staff_headers, inference):
    """Owner request 2026-12-24: an exact name told in the story is followed up during the questions."""
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "dahiliye")
        state = await say(client, sid, text="karnım ağrıyor, her gün ator kullanıyorum", done=True)
        await answer_until(client, sid, state, {}, stop="medicine_list")
        app_events = await events(app, sid)
        requested = [e.payload for e in app_events if e.type == "told_check_requested"]
        assert any(p.get("item_id") == "medicine_list" for p in requested), requested


async def test_m7_without_clarification_an_exact_medicine_waits_for_the_end_check(
    make_app, staff_headers, inference
):
    app = make_app(med_clarify=False)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "dahiliye")
        state = await say(client, sid, text="karnım ağrıyor, her gün ator kullanıyorum", done=True)
        state = await answer_until(client, sid, state, {}, stop="medicine_list")
        assert not (state["screen"] == "question" and state["question"]["item_id"] == "medicine_list")
        app_events = await events(app, sid)
        assert not any(e.type == "told_check_requested" for e in app_events)


# ------------------------------------------------------------------ M2


async def test_m2_a_listed_high_cholesterol_states_the_item(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "genel")
        state = await say(client, sid, text="karnım ağrıyor", done=True)
        lists = {"chronic_illness_list": "tansiyon, bi de kolesterol yuksek"}
        state = await answer_until(client, sid, state, lists, booth_entries=False)
        app_events = await events(app, sid)
        asked = [e.payload.get("item_id") for e in app_events if e.type == "question_presented"]
        assert "chronic_illness_list" in asked and "high_cholesterol" not in asked
        assert state["screen"] == "confirm"
        assert ("high_cholesterol", "yes") in [
            (f["item_id"], f["value"]) for f in state["pending_confirmations"]
        ]


# ------------------------------------------------------------------ m1


@pytest.mark.parametrize(("site_ask", "label"), [(True, "Diğer: Sağ kulak"), (False, "Diğer")])
async def test_m1_other_site_shows_the_neutral_label_with_its_side(
    make_app, staff_headers, inference, site_ask: bool, label: str
):
    app = make_app(site_ask=site_ask)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "dahiliye")
        state = await say(client, sid, text="ağrım var", done=True)
        state = await answer_until(client, sid, state, {}, stop="pain_sites")
        assert state["question"]["item_id"] == "pain_sites"
        read = await interpret(client, sid, "pain_sites", "sag kulagim dedim ya")
        labels = [c["label"] for c in read["candidates"]]
        assert label in labels, labels


@pytest.mark.parametrize("site_ask", [True, False])
async def test_r12_sided_knee_is_its_own_option(make_app, staff_headers, inference, site_ask: bool):
    app = make_app(site_ask=site_ask)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "dahiliye")
        state = await say(client, sid, text="ağrım var", done=True)
        state = await answer_until(client, sid, state, {}, stop="pain_sites")
        read = await interpret(client, sid, "pain_sites", "sag dizim dedim ya")
        assert [c["label"] for c in read["candidates"]] == ["Sağ diz"]


# ------------------------------------------------------------------ M3


async def test_m3_red_handoff_complaint_is_the_patients_own(make_app, staff_headers, inference):
    from tests.test_r11_brief_turns import P5_TURNS

    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "dahiliye")
        state = await say(client, sid, text=P5_TURNS[0])
        state = await say(client, sid, text=P5_TURNS[1], done=True)
        complaint = [f for f in state.get("pending_confirmations") or [] if f["item_id"] == "chief_complaint"]
        body = await staff(client, sid, staff_headers)
        shown = json.dumps(body["handoff"].get("complaint") or complaint, ensure_ascii=False)
        assert "onunki" not in shown and "nerden" not in shown and "safra" not in shown, shown
        assert "midem yanıyor" in shown, shown
