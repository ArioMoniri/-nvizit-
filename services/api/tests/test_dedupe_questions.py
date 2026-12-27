"""Repeated questions over the API (live simulation round 3, 2026-12-11: M4, M5, M6, m2).

The real engine, content/packs and the signed decision tables (SIGNOFF.md revision 7). The quoted
paths are the live replies; each test asserts the repeated question is gone or is a check of what
the patient told. A cold model (no extracted facts), so only the deterministic story fill acts.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from sqlalchemy import select

from tests.conftest import client_for
from tests.test_confirm_redflag import (
    answer_all,
    at_narrative,
    confirm,
    confirm_all,
    make_app,  # noqa: F401 - fixture
    safe_value,
    say,
    summary_items,
)

pytest.importorskip("onvizit_protocols")
pytestmark = pytest.mark.integration


async def events(app, sid: str, type_: str) -> list[dict[str, Any]]:
    from onvizit_api.models import Event

    async with app.state.services.sessionmaker() as db:
        rows = await db.execute(
            select(Event.type, Event.payload).where(Event.session_id == uuid.UUID(sid)).order_by(Event.seq)
        )
        return [p for t, p in rows.all() if t == type_]


async def answer_through(
    client,
    sid: str,
    state: dict[str, Any],
    values: dict[str, Any],
    tag: str,
    checks: list[str] | None = None,
) -> tuple[dict[str, Any], list[str]]:
    """Answer every question (``values`` by item, else a safe value; a told check with its told value);
    returns the presented items. ``checks`` collects the told items put as a check ("Anlattığınıza göre:
    …. Doğru mu?"), which confirm what was told rather than ask it again."""
    asked: list[str] = []
    n = 0
    while state["screen"] == "question":
        n += 1
        assert n < 80
        q = state["question"]
        asked.append(q["item_id"])
        if q.get("told"):
            if checks is not None:
                checks.append(q["item_id"])
            value = values.get(q["item_id"], q["told"]["value"])
        else:
            value = values.get(q["item_id"], safe_value(q))
        body = {"item_id": q["item_id"], "value": value, "mode": "typed", "client_ts": f"{tag}{n}"}
        r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
        assert r.status_code == 200, r.text
        state = r.json()
    return state, asked


P1_STORY = "merdiven cikarken bogrum sikisiyi. ama bazen sol kolum da agirlasiyi yokusta"


async def test_p1_chest_pain_story_asks_no_duplicate_pain_questions(make_app, staff_headers, inference):  # noqa: F811
    """P1 (kardiyoloji): "Şu anda ne kadar şiddetli?" → 0 then the 0-10 pain score again; "Ağrı başka bir
    yere vuruyor mu?" → "dedim ya sol kola"; "Ağrınız nerede?" after chest pain was answered."""
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, dept="kardiyoloji")
        inference.extract_facts = []
        state = await say(client, sid, text=P1_STORY, done=True)
        pending = {f["item_id"]: f for f in state["pending_confirmations"]}
        assert pending["cp_radiation"]["value"] == "left_arm"  # told: "sol kolum da ağırlaşıyor"
        # chest pain told: asked directly first (it opens red-flag questions), as a check
        assert state["question"]["item_id"] == "chest_pain_present"
        told = state["question"]["told"]
        assert {k: told[k] for k in ("label_tr", "value_tr", "origin")} == {
            "label_tr": "Göğüs ağrısı",
            "value_tr": "Evet",
            "origin": "narrative",
        }
        # Pack revision 10 (F7): the told value and fact, and the check from the signed template.
        assert told["value"] == "yes" and told["fact_id"] == pending["chest_pain_present"]["fact_id"]
        # Pack revision 33 (decision 152, signed in decision 160): the item's own confirmation of the told
        # "yes".
        assert state["question"]["confirm_tr"] == (
            "Göğsünüzde ağrı, baskı ya da sıkışma olduğunu söylediniz, şu anda olmasa bile. Doğru anladım mı?"
        )
        # Decision 218: an exertional chest pain begun today is RED; months keeps this story to the pain
        # questions.
        values = {"chest_pain_present": "yes", "pain_present": "yes", "severity": 0, "onset": "months"}
        checks: list[str] = []
        state, asked = await answer_through(client, sid, state, values, "a", checks)
        assert "severity" in asked
        for repeated in ("pain_score", "pain_sites"):
            assert repeated not in asked, repeated
        # Pack revision 11: the hidden DDx may put the told radiation to the patient as a check (its told
        # value confirmed), never as the question again.
        assert "cp_radiation" not in asked or "cp_radiation" in checks
        covered = await events(app, sid, "item_covered")
        assert ("pain_score", ["severity"]) in [(e["item_id"], e["by"]) for e in covered]
        # one of the two identical "Ağrınızı en iyi hangileri anlatıyor?" questions only
        assert not {"pain_qualities", "cp_character"} <= set(asked)
        assert covered[0]["rule"].startswith("kardiyoloji@0.1.6:")  # pack revision 18: table 0.1.6
        implied = await events(app, sid, "facts_extracted")
        implied = [e for e in implied if e.get("origin") == "implied"]
        implied_items = [f["item_id"] for e in implied for f in e["facts"]]
        assert len(implied_items) == len(set(implied_items))
        assert state["screen"] == "confirm"
        # Sim round 10 (M1): "sıkışıyor" is a pain word, so the story itself told the chest as the pain
        # site (before: implied by the decision table from the chest pain). Owner decision 203: the told
        # "Göğüs" is the same fact as the confirmed chest pain, so it is confirmed through that "Evet" and
        # is neither asked nor put on the end-check card a second time; the summary still has it (below).
        assert "pain_sites" not in {f["item_id"] for f in state["pending_confirmations"]}
        r = await confirm(client, sid, confirm_all(state))
        assert r.status_code == 200, r.text
        await answer_all(client, sid, r.json(), "b")
        items = await summary_items(client, sid)
        assert "pain_score" not in items  # one severity, no contradicting pain score
        assert items["severity"]["value_tr"].startswith("0")
        assert items["pain_sites"]["value_tr"] == "Göğüs"
        assert items["cp_radiation"]["value_tr"] == "Sol kola"  # revision 9, B3


async def test_p2_headache_story_is_not_asked_again(make_app, staff_headers, inference):  # noqa: F811
    """P2 (nöroloji): "Başınız ağrıyor mu?" → "evet dedim ya": the told headache is a check."""
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, dept="noroloji")
        inference.extract_facts = []
        state = await say(client, sid, text="merhaba ya basim agriyor, 3 gundur", done=True)
        pending = {f["item_id"]: f["value"] for f in state["pending_confirmations"]}
        assert pending["headache_present"] == "yes"
        # It opens a red-flag question (worst headache), so it is asked directly, first, now as a
        # check of what the patient told.
        assert state["question"]["item_id"] == "headache_present"
        assert state["question"]["told"]["value_tr"] == "Evet"
        state, asked = await answer_through(client, sid, state, {"severity": 6}, "a")
        assert asked.count("headache_present") == 1


async def test_p6_told_weakness_is_asked_as_a_check(make_app, staff_headers, inference):  # noqa: F811
    """P6: one-sided weakness asked cold after "sağ elim bardağı tutamadı". A red flag stays a direct
    question (P6, P9); it now carries the told fact, and the answer still decides RED."""
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, dept="noroloji")
        inference.extract_facts = []
        state = await say(client, sid, text="sabah sağ elim bardağı tutamadı")
        assert state["screen"] == "question"
        q = state["question"]
        assert q["item_id"] == "sudden_one_side_weakness"
        assert (
            q["told"]["label_tr"] == "Tek tarafta ani güçsüzlük veya uyuşma"
            and q["told"]["value_tr"] == "Evet"
        )
        assert state["screen"] != "red"  # told only (P2)
        body = {"item_id": q["item_id"], "value": "yes", "mode": "typed", "client_ts": "w1"}
        r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
        assert r.status_code == 200 and r.json()["screen"] == "red_core"


async def test_p5_child_fever_told_in_the_story_is_a_check(make_app, staff_headers, inference):  # noqa: F811
    """P5 (pediatri): "Çocuğunuzun ateşi var mı?" → "evet dedim ya". Fever is a RED input in
    pediatrics (under 3 months), so it is still asked directly, now as a check of the told fact."""
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, dept="pediatri")
        inference.extract_facts = []
        state = await say(client, sid, text="oglumun 3 gundur atesi var, oksuruyor", done=True)
        child = [f for f in state["pending_confirmations"] if f["item_id"] == "child_fever"]
        assert [f["value"] for f in child] == ["yes"]
        first = state["question"]
        if first["item_id"] != "child_fever":
            # Kit 3f (pack revision 38's hospital line): "oğlumun" tells the child's sex, and the told sex
            # opens the testis red-flag questions, so it is urgent too (sim review r24 S8: red flags,
            # RED-rule inputs and told values that open a red flag come first, in the signed order). Only
            # that told check may come before the told fever, never any other question.
            assert first["item_id"] == "sex" and first["told"]["value"] == "erkek", first
            body = {"item_id": "sex", "value": "erkek", "mode": "typed", "client_ts": "s0"}
            r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
            assert r.status_code == 200, r.text
            state = r.json()
        assert state["question"]["item_id"] == "child_fever"
        assert state["question"]["told"]["value_tr"] == "Evet"
        state, asked = await answer_through(client, sid, state, {"child_fever": "yes"}, "a")
        assert asked.count("child_fever") == 1


@pytest.mark.parametrize(
    "listed", [["other_chronic"], ["diabetes", "other_chronic"]], ids=["baska", "diyabet_baska"]
)
async def test_e8_an_illness_outside_the_history_list_is_still_recorded(
    make_app,  # noqa: F811
    staff_headers,
    inference,
    listed,
):
    """E8 (dahiliye), revision 11 (C12): the history list covers the long-term-illness yes/no, and its
    "Başka uzun süreli bir hastalık" option opens the same open question, so an illness the list does
    not name ("guatr") is still asked and recorded (P2: nothing is lost)."""
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, dept="dahiliye")
        inference.extract_facts = []
        state = await say(client, sid, text="cok su iciyorum, 6 kilo verdim", done=True)
        values = {"chronic_conditions": listed, "chronic_illness_list": "guatr"}
        state, asked = await answer_through(client, sid, state, values, "a")
        r = await confirm(client, sid, confirm_all(state))
        assert r.status_code == 200, r.text
        state, more = await answer_through(client, sid, r.json(), values, "b")
        asked += more
        assert "chronic_illness" not in asked
        assert asked.index("chronic_conditions") < asked.index("chronic_illness_list")
        covered = await events(app, sid, "item_covered")
        assert "chronic_illness" in [e["item_id"] for e in covered]
        items = await summary_items(client, sid)
        guatr = items["chronic_illness_list"]
        assert (guatr["status"], guatr["confirmed"]) == ("answered", True)
        # Sim review r15 M3, m5: the condition by its lexicon name; a known condition answered "yes" on its
        # own row is named beside it.
        assert guatr["value_tr"].endswith("Guatr"), guatr
        assert ("Diyabet" in guatr["value_tr"]) == ("diabetes" in listed), guatr
