# ruff: noqa: F811 (the app_and_inference fixture is imported from test_interpret)
"""Correction / premise denial over the API (live booth 2026-12-12, real engine and content/packs).

The owner's screenshot: beyin_cerrahisi, story "basim catliyo", question "Bel ağrınızla birlikte
idrarınızı ya da dışkınızı tutmakta yeni bir sorun başladı mı?", reply "basim agriyo dedim belim degil".
The booth answered "Sizi tam anlayamadım" and asked again. Now interpret returns the ``premise_denied``
intent (never a "no", never an answer) with what posting it does; ``POST /answers`` with ``premise:
true`` reads the words again itself, records the told facts (pending, P2) and passes the item over as
not applicable where the engine allows it (never a red flag whose opening condition is not the denied
symptom, P6), else asks it again. Nothing is recorded as a negative (P9); every decision is in the log
(P15)."""

from __future__ import annotations

from typing import Any

import pytest

from tests.conftest import client_for
from tests.flows import start
from tests.test_decision_gate import events
from tests.test_interpret import app_and_inference, interpret  # noqa: F401 (fixture)
from tests.test_languages import answer, consent, safe_value

#: Pack revision 11 ("only with back pain"): beyin_cerrahisi asks the bladder/bowel red flag only after a
#: back or leg pain, so the screenshot's flow needs the back pain answered too.
BACK = {"pain_present": "yes", "pain_sites": ["bas", "bel"]}

pytest.importorskip("onvizit_protocols")
pytestmark = pytest.mark.integration


async def to_item(
    client, staff_headers, dept: str, item_id: str, story: str, picks: dict[str, Any] | None = None
) -> tuple[str, dict[str, Any]]:
    sid = await start(client, staff_headers, language="tr")
    assert (await consent(client, sid, "kvkk-2026-01:tr")).status_code == 200
    assert (await client.post(f"/api/v1/sessions/{sid}/department", json={"code": dept})).status_code == 200
    r = await client.post(
        f"/api/v1/sessions/{sid}/narrative", json={"text": story, "source": "typed", "done": True}
    )
    assert r.status_code == 200, r.text
    state = r.json()
    n = 0
    while state["question"]["item_id"] != item_id:
        n += 1
        assert n < 80 and state["screen"] == "question", (item_id, state.get("screen"))
        q = state["question"]
        state = (await answer(client, sid, q, (picks or {}).get(q["item_id"], safe_value(q)), n)).json()
    return sid, state


async def correct(client, sid: str, item_id: str, text: str, ts: str = "p1") -> Any:
    return await client.post(
        f"/api/v1/sessions/{sid}/answers",
        json={
            "item_id": item_id,
            "value": None,
            "mode": "typed",
            "client_ts": ts,
            "premise": True,
            "text": text,
        },
    )


async def events_of(app, sid: str, type_: str) -> list[dict[str, Any]]:
    return [p for _, p in await events(app, sid, type_)]


async def test_the_live_screenshot_is_a_correction_and_the_red_flag_is_asked_again_kindly(
    app_and_inference, staff_headers
):
    app, inference = app_and_inference
    async with client_for(app) as client:
        sid, _ = await to_item(
            client, staff_headers, "beyin_cerrahisi", "bladder_bowel_change", "basim catliyo", BACK
        )
        inference.calls.clear()
        body = await interpret(client, sid, "bladder_bowel_change", "basim agriyo dedim belim degil")
        assert "/internal/interpret" not in inference.paths()  # the rules decided
        assert body["intent"] == "premise_denied" and body["source"] == "rules"
        assert body["candidates"] == [] and body["abstain"] is None
        # The answered back pain opened this red flag: it is never passed over (P6), it is asked again
        # after the apology (the story already told the headache: nothing new is noted).
        assert body["premise"] == {
            "skip": False,
            "noted": [],
            "restated": False,
            "site_label": None,
            "confirm": False,
        }
        r = await correct(client, sid, "bladder_bowel_change", "basim agriyo dedim belim degil")
        assert r.status_code == 200, r.text
        state = r.json()
        assert state["screen"] == "question" and state["question"]["item_id"] == "bladder_bowel_change"
        [recorded] = [
            a for a in await events_of(app, sid, "answer_recorded") if a["item_id"] == "bladder_bowel_change"
        ]
        assert recorded["value"] == "not_understood" and not recorded.get("skipped")
        assert "bladder_bowel_change" not in (state.get("answers") or {})


async def test_an_ordinary_item_is_passed_over_as_not_applicable_and_the_other_complaint_noted(
    app_and_inference, staff_headers
):
    app, _ = app_and_inference
    async with client_for(app) as client:
        sid, _ = await to_item(
            client, staff_headers, "ortopedi", "fever", "dizim ağrıyor", {"pain_location": "back"}
        )
        body = await interpret(client, sid, "fever", "bel ağrım yok, başım ağrıyor")
        assert body["intent"] == "premise_denied" and body["candidates"] == []
        assert body["premise"] == {
            "skip": True,
            "noted": [],
            "restated": False,
            "site_label": None,
            "confirm": False,
        }
        r = await correct(client, sid, "fever", "bel ağrım yok, başım ağrıyor")
        assert r.status_code == 200, r.text
        state = r.json()
        assert state["question"] is None or state["question"]["item_id"] != "fever"
        [recorded] = [a for a in await events_of(app, sid, "answer_recorded") if a["item_id"] == "fever"]
        assert recorded["skipped"] is True and recorded["not_applicable"] is True
        assert recorded["value"] is None  # never a "no" (P9)


async def _to_end(client, sid: str, state: dict[str, Any], picks: dict[str, Any]) -> dict[str, Any]:
    n = 0
    while state["screen"] == "question" and n < 80:
        n += 1
        q = state["question"]
        state = (await answer(client, sid, q, picks.get(q["item_id"], safe_value(q)), 100 + n)).json()
    return state


#: The same visit with and without the denial: the chest pain «Evet», then the first option everywhere
#: (cp_trigger exertion), the onset ``onset`` (today: RED by r_cp_exertion_new; months: nothing fires).
@pytest.mark.parametrize(
    ("item", "onset"),
    [("cp_cold_sweat", "today"), ("cp_onset_speed", "months")],
    ids=["red_flag", "ordinary_follow_up"],
)
async def test_a_denied_chest_pain_keeps_its_yes_and_no_premise_check_under_218(
    app_and_inference, staff_headers, item, onset
):
    """Owner final on the 218 side effects (C-MED ruling, CI 51944787337 finding 3): decision 218 makes the
    chest pain a RED-rule input, and the premise check stays OFF for it. After «göğsüm değil midem ağrıyor»
    no check is offered; the chest-pain «Evet» is never undone (no edit, no retraction); a red flag is asked
    again (its answer buttons offered); the RED outcome is the one of the same visit without the denial."""
    app, _ = app_and_inference
    picks = {"chest_pain_present": "yes", "onset": onset}
    async with client_for(app) as client:
        plain, state = await to_item(client, staff_headers, "kardiyoloji", item, "göğsüm ağrıyor", picks)
        plain_end = await _to_end(client, plain, state, picks)
        sid, _ = await to_item(client, staff_headers, "kardiyoloji", item, "göğsüm ağrıyor", picks)
        body = await interpret(client, sid, item, "göğsüm değil midem ağrıyor")
        assert body["intent"] == "premise_denied"
        assert body["premise"]["confirm"] is False  # 1: no premise check offered
        state = (await correct(client, sid, item, "göğsüm değil midem ağrıyor")).json()
        asked = [state["question"]["item_id"]] if state["screen"] == "question" else []
        if item == "cp_cold_sweat":  # 3: the red flag is asked again, its answer buttons offered
            assert state["question"]["item_id"] == item and state["question"].get("offer_answers") is True
        end = await _to_end(client, sid, state, picks)
        assert not any(i.startswith("pc-") for i in asked)
        assert not await events_of(app, sid, "premise_check_asked")
        # 2: the chest-pain «Evet» stays: never edited, never retracted
        assert not await events_of(app, sid, "summary_edited")
        retracted = await events_of(app, sid, "answers_retracted")
        assert not any("chest_pain_present" in str(e) for e in retracted), retracted
        chest = [
            a for a in await events_of(app, sid, "answer_recorded") if a["item_id"] == "chest_pain_present"
        ]
        assert [a["value"] for a in chest] == ["yes"]
        # 4: the RED outcome is unchanged against the same visit without the denial
        assert (end["screen"], (end.get("red") or {}).get("script_id")) == (
            plain_end["screen"],
            (plain_end.get("red") or {}).get("script_id"),
        )
        if onset == "today":
            assert (end.get("red") or {}).get("script_id") == "s_red_cardiac"


async def test_a_real_yes_is_still_read_as_yes(app_and_inference, staff_headers):
    app, _ = app_and_inference
    async with client_for(app) as client:
        sid, _ = await to_item(
            client, staff_headers, "beyin_cerrahisi", "bladder_bowel_change", "belim ağrıyor", BACK
        )
        body = await interpret(
            client, sid, "bladder_bowel_change", "evet belim ağrıyor ve idrarımı tutamıyorum"
        )
        assert body["intent"] is None and body["premise"] is None
        assert [c["code"] for c in body["candidates"]] == ["yes"]


async def test_words_that_are_no_correction_are_refused(app_and_inference, staff_headers):
    app, _ = app_and_inference
    async with client_for(app) as client:
        sid, _ = await to_item(
            client, staff_headers, "beyin_cerrahisi", "bladder_bowel_change", "basim catliyo", BACK
        )
        r = await correct(client, sid, "bladder_bowel_change", "yok dedim ya")
        assert r.status_code == 422 and r.json()["error"]["code"] == "premise_not_read"
        assert [
            a for a in await events_of(app, sid, "answer_recorded") if a["item_id"] == "bladder_bowel_change"
        ] == []


async def test_a_denied_pain_is_a_told_no_for_the_pain_item_checked_at_the_end(
    app_and_inference, staff_headers
):
    """Pain itself denied while "Şu anda ağrı" (pain_present) is not answered yet: a told "no" for it,
    pending for the end check (P2), in the reply's own event with the words vaulted (P15). The same plan
    the interpret dry run reports."""
    import uuid

    from onvizit_protocols.understand import Premise

    from onvizit_api.booth_service import BoothService

    app, _ = app_and_inference
    async with client_for(app) as client:
        sid, _ = await to_item(
            client,
            staff_headers,
            "ortopedi",
            "bladder_bowel_change",
            "dizim şişti",
            {"pain_location": "back"},
        )
    svc = BoothService(app.state.services)
    async with app.state.services.sessionmaker() as db, db.begin():
        loaded = await svc.load_open(db, uuid.UUID(sid))
        assert "pain_present" not in (to_answers(loaded.state))
        plan = await svc.premise_plan(db, loaded, "bladder_bowel_change", Premise("agri", ""))
        assert plan.premise_item == "pain_present" and plan.facts == (("pain_present", "no", ()),)
        assert plan.skip is False  # a red flag opened by the pain location: asked again (P6)
        await svc.record_premise(db, loaded, "bladder_bowel_change", plan, "typed")
        pending = {(f["item_id"], f["value"], f.get("origin")) for f in svc_pending(loaded.state)}
        assert ("pain_present", "no", "reply") in pending
        assert "pain_present" not in to_answers(loaded.state)  # pending, never answered (P2)
    [(_, extracted)] = [e for e in await events(app, sid, "facts_extracted") if e[1].get("reply_to")]
    assert extracted["origin"] == "reply" and extracted["text_ref"].startswith("txt_")
    assert [f["filled_by"] for f in extracted["facts"]] == ["premise_denied"]


def to_answers(state: Any) -> dict[str, Any]:
    from onvizit_api.engine_adapter import get, to_plain

    return to_plain(get(state, "answers")) or {}


def svc_pending(state: Any) -> list[dict[str, Any]]:
    from onvizit_api.engine_adapter import get, to_plain

    return to_plain(get(state, "pending_confirmations")) or []
