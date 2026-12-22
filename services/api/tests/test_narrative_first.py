"""Narrative-first interview over the API with the real engine and content/packs: several narrative
turns, replies that fill other items, follow-ups with a signed lead-in context."""

from __future__ import annotations

import json
import uuid
from pathlib import Path
from typing import Any

import pytest

from tests.conftest import client_for, make_settings
from tests.flows import give_consent, start
from tests.stubs import network
from tests.test_confirm_redflag import confirm, confirm_all

protocols = pytest.importorskip("onvizit_protocols")
pytestmark = pytest.mark.integration
PACKS = Path(__file__).resolve().parents[3] / "content" / "packs"


@pytest.fixture
async def real_app(db_url, tmp_path, issuer, inference):
    from onvizit_api.app import create_app

    registry = protocols.PackRegistry.load(PACKS)
    net = network(issuer, inference)
    app = create_app(
        # Static/ranker order under test: the decision model (tested in test_decision_gate.py) is off.
        make_settings(db_url, tmp_path, packs_dir=str(PACKS), decision_model=False),
        engine=protocols.SessionEngine(registry),
        registry=registry,
        http_client=net,
        telemetry=False,
    )
    yield app
    await app.state.services.db_engine.dispose()
    await net.aclose()


def fact(item_id: str, value: Any, label: str = "x") -> dict[str, Any]:
    return {"item_id": item_id, "value": value, "spans": [{"start": 0, "end": 5}], "label_tr": label}


async def at_narrative(client, staff_headers, dept: str = "kardiyoloji") -> str:
    sid = await start(client, staff_headers, booked_department=dept)
    await give_consent(client, sid)
    r = await client.post(f"/api/v1/sessions/{sid}/department", json={"code": dept})
    assert r.json()["screen"] == "narrative"
    return sid


async def say(client, sid: str, **body: Any) -> Any:
    return await client.post(f"/api/v1/sessions/{sid}/narrative", json={"source": "typed", **body})


def safe_value(q: dict[str, Any]) -> Any:
    kind = q["kind"]
    if kind == "yes_no":
        return "no"
    if kind == "single_choice":
        return q["options"][0]["code"]
    if kind == "multi_choice":
        return [q["options"][0]["code"]]
    if kind in ("number", "scale"):
        return q.get("min") if q.get("min") is not None else 1
    return "Ek bilgim yok."


async def test_narrative_takes_several_turns_and_reports_covered_items(real_app, staff_headers, inference):
    async with client_for(real_app) as client:
        sid = await at_narrative(client, staff_headers)
        inference.extract_facts = [fact("chief_complaint", "Göğsüm ağrıyor")]
        state = (await say(client, sid, text="Göğsüm iki gündür ağrıyor.")).json()
        assert state["screen"] == "narrative"
        narrative = state["narrative"]
        assert narrative["open"] and narrative["turns"] == 1 and narrative["max_turns"] == 4
        assert narrative["time_left_s"] is not None and narrative["time_left_s"] <= 180
        # "iki gündür": the onset is filled from the patient's words; its unit and amount are
        # derived from the onset answer itself (pack revision 6), never filled from the story.
        # "Göğsüm … ağrıyor" names the pain site and chest pain (cue fill, sim review r2 M4). Sim review
        # r12 M1: the amount also fills the bucket's number item (asked only without a number).
        assert [c["item_id"] for c in narrative["covered"]] == [
            "chief_complaint",
            "onset",
            "onset_days_count",
            "pain_sites",
            "chest_pain_present",
        ]
        assert narrative["covered"][0]["label_tr"] == "Ana şikâyet"  # the signed label, not model text
        inference.extract_facts = [fact("diabetes", "yes")]
        state = (await say(client, sid, text="Bir de şekerim var.")).json()
        assert state["narrative"]["turns"] == 2
        onset = {"onset", "onset_days_count", "pain_sites", "chest_pain_present"}
        assert {c["item_id"] for c in state["narrative"]["covered"]} == {
            "chief_complaint",
            "diabetes",
            *onset,
        }
        extractions = len([p for p in inference.paths() if p == "/internal/extract"])
        # "Başka yok" ends the narrative without another extraction; then straight to the questions:
        # the facts wait for the single batched check at the end and their items are not asked.
        state = (await say(client, sid, text="Hayır, başka yok.")).json()
        assert len([p for p in inference.paths() if p == "/internal/extract"]) == extractions
        assert state["screen"] == "question"
        # chest pain gates a red-flag module: its story fact is asked directly, first (P6/P9)
        assert state["question"]["item_id"] == "chest_pain_present"
        # Pack revision 16 (item 5): the told diabetes implies the heart-history list (kardiyoloji table
        # 0.1.4 dedupe.implies), so that item waits for the same check too.
        assert set(state["deferred"]) == {"chief_complaint", "diabetes", "heart_history", *onset} - {
            "chest_pain_present"
        }
        assert state["narrative"]["open"] is False
        assert state["narrative"]["closed_reason"] == "patient_done"
        assert {f["item_id"] for f in state["pending_confirmations"]} == {
            "chief_complaint",
            "diabetes",
            "heart_history",  # pack revision 16 (item 5): implied by the told diabetes
            *onset,
        }
        values = {f["item_id"]: f["value"] for f in state["pending_confirmations"]}
        assert values["onset"] == "few_days" and values["pain_sites"] == ["gogus"]
        assert "onset_unit" not in values and "onset_amount" not in values  # derived, never own facts
        # Pack revision 7 (A4a): the onset fact carries the duration its own clause states.
        [onset_fact] = [f for f in state["pending_confirmations"] if f["item_id"] == "onset"]
        assert onset_fact["related"] == [
            {"item_id": "onset_unit", "value": "gun"},
            {"item_id": "onset_amount", "value": 2},
        ]
        assert onset_fact["value_tr"] == "Birkaç gün önce (2 gün önce)"
        # P2: nothing reached triage before the check.
        assert "/internal/plan" in inference.paths()


async def test_narrative_ends_after_the_signed_turn_limit(real_app, staff_headers, inference):
    async with client_for(real_app) as client:
        sid = await at_narrative(client, staff_headers)
        for n in range(4):
            state = (await say(client, sid, text=f"Anlatım {n}.")).json()
        assert state["narrative"]["closed_reason"] == "max_turns"
        # Extraction found nothing: the complaint is filled from every turn, joined into one fact
        # (sim review r2 m4), and waits for the end.
        assert state["screen"] == "question" and state["deferred"] == ["chief_complaint"]
        assert [f["value_tr"] for f in state["pending_confirmations"]] == [
            # Sim review r15 M4: the joined turns without doubled punctuation (".," never).
            "Anlatım 0. Anlatım 1. Anlatım 2. Anlatım 3."
        ]
        r = await say(client, sid, text="Bir şey daha.")
        assert r.status_code == 409 and r.json()["error"]["code"] == "invalid_screen"


async def test_done_without_text_and_body_validation(real_app, staff_headers, inference):
    async with client_for(real_app) as client:
        sid = await at_narrative(client, staff_headers)
        assert (await say(client, sid)).status_code == 422
        state = (await say(client, sid, done=True)).json()
        assert state["screen"] == "question"
        assert state["narrative"]["turns"] == 0 and state["narrative"]["closed_reason"] == "patient_done"


async def answer_all(client, sid: str, state: dict[str, Any], tag: str) -> tuple[dict[str, Any], list[str]]:
    """Answer the questions with safe values until another screen comes; the items asked."""
    asked: list[str] = []
    while state["screen"] == "question":
        assert len(asked) < 80
        q = state["question"]
        asked.append(q["item_id"])
        body = {
            "item_id": q["item_id"],
            "value": safe_value(q),
            "mode": "typed",
            "client_ts": f"{tag}{len(asked)}",
        }
        r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
        assert r.status_code == 200, r.text
        state = r.json()
    return state, asked


async def decide(client, sid: str, decisions: dict[str, str], state: dict[str, Any]) -> dict[str, Any]:
    by_item = {f["item_id"]: f["fact_id"] for f in state["pending_confirmations"]}
    body = {"decisions": [{"fact_id": by_item[i], "decision": d} for i, d in decisions.items()]}
    r = await client.post(f"/api/v1/sessions/{sid}/confirmations", json=body)
    assert r.status_code == 200, r.text
    return r.json()


async def test_narrative_and_reply_facts_are_checked_once_at_the_end(real_app, staff_headers, inference):
    inference.rank_status = 500  # static order
    async with client_for(real_app) as client:
        sid = await at_narrative(client, staff_headers)
        state = (await say(client, sid, text="Halsizim.", done=True)).json()
        # No check after the narrative: the complaint (filled from the patient's words) waits.
        assert state["screen"] == "question" and state["deferred"] == ["chief_complaint"]
        [filled] = state["pending_confirmations"]
        assert filled["item_id"] == "chief_complaint" and filled["value_tr"] == "Halsizim."
        # A reply mentions diabetes (fills it, pending) and bleeding (a red flag: never filled).
        inference.extract_facts = [fact("diabetes", "yes"), fact("severe_bleeding", "no")]
        q = state["question"]
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={
                "item_id": q["item_id"],
                "value": safe_value(q),
                "mode": "typed",
                "client_ts": "first",
                "text": "Bir de şekerim var ve kanamam yok.",
            },
        )
        assert r.status_code == 200, r.text
        state = r.json()
        assert set(state["deferred"]) == {"chief_complaint", "diabetes", "heart_history"}  # r16 item 5
        state, asked = await answer_all(client, sid, state, "a")
        assert "diabetes" not in asked and "chief_complaint" not in asked
        # The single batched check, at the end, for both.
        assert state["screen"] == "confirm"
        pending = {f["item_id"]: f for f in state["pending_confirmations"]}
        # Revision 11: the safe answer to the heart-history list (its first option, high blood
        # pressure) adds that history's implied facts; they wait at the same single check.
        # Sim review r13 M4: the red-flag "no" the reply's words gave only with a check ("kanamam yok"
        # said to the first question) waits at the same check too (evals/datasets/CHANGES.md).
        assert {i for i, f in pending.items() if f.get("origin") not in ("implied", "answer_check")} == {
            "chief_complaint",
            "diabetes",
        }
        assert {i for i, f in pending.items() if f.get("origin") == "answer_check"} <= {q["item_id"]}
        others = {i: "confirm" for i in pending if i not in {"chief_complaint", "diabetes"}}
        decisions = {"chief_complaint": "reject", "diabetes": "confirm", **others}
        state = await decide(client, sid, decisions, state)
        # The rejected complaint is asked once more; a reply there is not extracted (no new check).
        assert state["screen"] == "question" and state["question"]["item_id"] == "chief_complaint"
        extractions = len([p for p in inference.paths() if p == "/internal/extract"])
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={
                "item_id": "chief_complaint",
                "value": "Halsizlik, bir de öksürüğüm var.",
                "mode": "typed",
                "client_ts": "cc",
            },
        )
        assert r.status_code == 200, r.text
        assert len([p for p in inference.paths() if p == "/internal/extract"]) == extractions
        state, _ = await answer_all(client, sid, r.json(), "b")
        assert state["screen"] == "summary" and state["pending_confirmations"] == []
        summary = (await client.get(f"/api/v1/sessions/{sid}/summary")).json()
        items = {i["item_id"]: i for s in summary["sections"] for i in s["items"]}
        assert items["diabetes"]["source"] == "narrative" and items["diabetes"]["confirmed"] is True
        assert items["chief_complaint"]["source"] == "answer"


@pytest.mark.parametrize("failure", ["no_facts", "inference_down"])
async def test_narrative_fills_the_complaint_when_extraction_finds_nothing(
    real_app, staff_headers, inference, failure
):
    """Staging bug: "basim catliyo" was noted, then "Sizi bugün buraya ne getirdi?" was asked."""
    if failure == "inference_down":
        inference.extract_status = 503
    async with client_for(real_app) as client:
        sid = await at_narrative(client, staff_headers)
        state = (await say(client, sid, text="  basim catliyo ")).json()
        # Revision 11 ("follow the complaint"): the headache is noted in every adult department too; sim
        # round 10 (M1): "çatlıyor" is a pain word, so the head is told as the pain site.
        assert {c["item_id"] for c in state["narrative"]["covered"]} == {
            "chief_complaint",
            "headache_present",
            "pain_sites",
        }
        state = (await say(client, sid, done=True)).json()
        # Straight to the questions, and not the complaint question.
        assert state["screen"] == "question" and state["question"]["item_id"] != "chief_complaint"
        assert state["deferred"] == ["chief_complaint", "pain_sites"]
        state, asked = await answer_all(client, sid, state, "q")
        assert "chief_complaint" not in asked and "pain_sites" not in asked
        # The single batched check at the end shows the patient's words.
        assert state["screen"] == "confirm"
        # (A history answer may also have stated other items: pending "implied" facts, R2-M7.)
        told = [f for f in state["pending_confirmations"] if f["origin"] != "implied"]
        [pending] = [f for f in told if f["item_id"] != "pain_sites"]
        assert [f["value"] for f in told if f["item_id"] == "pain_sites"] in ([["bas"]], [])
        assert pending["item_id"] == "chief_complaint" and pending["confidence"] == "needs_check"
        # in standard written form (sim review r2 m4); the verbatim words stay the evidence
        assert pending["value_tr"] == "başım çatlıyor" and pending["label_tr"] == "Ana şikâyet"
        every = {f["item_id"]: "confirm" for f in state["pending_confirmations"]}
        state = await decide(client, sid, every, state)
        assert state["screen"] == "summary"
        summary = (await client.get(f"/api/v1/sessions/{sid}/summary")).json()
        items = {i["item_id"]: i for s in summary["sections"] for i in s["items"]}
        complaint = items["chief_complaint"]
        assert complaint["value_tr"] == "başım çatlıyor"
        assert complaint["source"] == "narrative" and complaint["confirmed"] is True


async def test_narrative_red_flag_is_asked_first_and_red_on_that_answer(real_app, staff_headers, inference):
    async with client_for(real_app) as client:
        sid = await at_narrative(client, staff_headers)
        inference.extract_facts = [fact("diabetes", "yes"), fact("severe_bleeding", "yes")]
        state = (await say(client, sid, text="Çok kanıyor, şekerim de var.", done=True)).json()
        # P2: the pending "yes" is not triage; P6/P9: the red flag is asked directly, before anything.
        assert state["screen"] == "question" and state["red"] is None
        assert state["question"]["item_id"] == "severe_bleeding"
        assert "severe_bleeding" not in state["deferred"] and "diabetes" in state["deferred"]
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={"item_id": "severe_bleeding", "value": "yes", "mode": "typed", "client_ts": "rf"},
        )
        assert r.status_code == 200, r.text
        assert r.json()["screen"] == "red_core"  # P10: on that answer


async def test_follow_up_carries_a_signed_lead_in_context(real_app, staff_headers, inference):
    async with client_for(real_app) as client:
        sid = await at_narrative(client, staff_headers)
        inference.extract_facts = [fact("pain_present", "yes")]
        state = (await say(client, sid, text="Çok ağrım var.", done=True)).json()
        assert state["screen"] == "question"  # the facts wait for the check at the end
        # The model reads the turn while the booth goes on (booth latency, ``streamed``): its facts are in
        # once it has answered, as the booth reads its state again.
        state = (await client.get(f"/api/v1/sessions/{sid}/state")).json()
        assert {f["item_id"] for f in state["pending_confirmations"]} == {"pain_present", "chief_complaint"}
        n = 0
        seen = None
        while state["screen"] == "question" and n < 40:
            n += 1
            q = state["question"]
            if q["context"] is not None:
                seen = q
                break
            r = await client.post(
                f"/api/v1/sessions/{sid}/answers",
                json={"item_id": q["item_id"], "value": safe_value(q), "mode": "typed", "client_ts": f"c{n}"},
            )
            state = r.json()
        assert seen is not None
        # Only the signed label of the related narrative fact; never free text.
        signed = {"pain_present": "Ağrı", "chief_complaint": "Ana şikâyet"}
        about = seen["context"]["about_item"]
        assert seen["context"] == {"about_item": about, "about_label": signed[about]}


# ---------------------------------------------------------------- ranker.v2 inputs and fallback


async def presented_payloads(app, sid: str) -> list[dict[str, Any]]:
    from sqlalchemy import select

    from onvizit_api.models import Event

    async with app.state.services.sessionmaker() as db:
        rows = await db.execute(
            select(Event.payload)
            .where(Event.session_id == uuid.UUID(sid), Event.type == "question_presented")
            .order_by(Event.seq)
        )
        return list(rows.scalars())


async def narrated_pain(client, staff_headers, inference) -> tuple[str, dict[str, Any]]:
    # Noroloji: since pack revision 10 (F1) a told pain is asked first in kardiyoloji (`pain_present` is
    # read by `r_cp_breathless`), so the ranker's first call would see only that check.
    sid = await at_narrative(client, staff_headers, "noroloji")
    inference.extract_facts = [fact("pain_present", "yes"), fact("chief_complaint", "Başım ağrıyor")]
    state = (await say(client, sid, text="Başım çok ağrıyor.", done=True)).json()
    assert state["screen"] == "question"  # no check after the narrative
    return sid, state


async def test_ranker_gets_precedence_and_a_signed_context(real_app, staff_headers, inference):
    inference.rank_reasoning = {"hypotheses": [{"label": "migren", "why_item_ids": ["pain_present"]}]}
    async with client_for(real_app) as client:
        sid, state = await narrated_pain(client, staff_headers, inference)
        body = [b for p, b in inference.calls if p == "/internal/rank"][-1]
        candidates = body["candidates"]
        assert [c["item_id"] for c in candidates] == body["eligible"]
        groups = [c["precedence"] for c in candidates]
        assert groups == sorted(groups) and groups[0] == 0  # red flags and required T0 first
        assert 1 in groups  # the gaps the narrative touched come next
        assert all(c["label_tr"] for c in candidates)
        context = body["context"]
        assert context["answers"] == []  # P2: pending facts are not answers
        facts = {f["item_id"]: f for f in context["facts"]}
        assert set(facts) == {
            "pain_present",
            "chief_complaint",
            "pain_sites",
            "headache_present",
        }  # "Başım … ağrıyor"
        assert facts["pain_present"]["value"] == "yes"
        assert facts["chief_complaint"]["value"] is None  # free text never goes to the ranker
        assert context["asked"] == []
        assert "Başım" not in json.dumps(body, ensure_ascii=False)
        # The pick is the ranker's (inside the first group). Pack revision 11 (the DDx is never shown):
        # its reasoning (hypotheses) is not stored, not even in the question_presented event.
        first = [c["item_id"] for c in candidates if c["precedence"] == 0]
        assert state["question"]["item_id"] == first[-1]
        payloads = await presented_payloads(real_app, sid)
        assert payloads[-1]["chosen_by"] == "ranker"
        assert "ranker_reasoning" not in payloads[-1]
        assert "migren" not in json.dumps(payloads, ensure_ascii=False)
        assert "migren" not in json.dumps(state, ensure_ascii=False)
        assert "migren" not in (await client.get(f"/api/v1/sessions/{sid}")).text
        summary = (await client.get(f"/api/v1/sessions/{sid}/summary")).text
        assert "migren" not in summary


async def test_related_gaps_follow_once_required_items_are_done(real_app, staff_headers, inference):
    inference.rank_status = 500
    async with client_for(real_app) as client:
        sid, state = await narrated_pain(client, staff_headers, inference)
        inference.rank_status = 200
        n = 0
        while state["screen"] == "question" and n < 60:
            body = [b for p, b in inference.calls if p == "/internal/rank"][-1]
            if body["candidates"][0]["precedence"] == 1:
                break
            n += 1
            q = state["question"]
            r = await client.post(
                f"/api/v1/sessions/{sid}/answers",
                json={"item_id": q["item_id"], "value": safe_value(q), "mode": "typed", "client_ts": f"p{n}"},
            )
            state = r.json()
        body = [b for p, b in inference.calls if p == "/internal/rank"][-1]
        related = [c["item_id"] for c in body["candidates"] if c["precedence"] == 1]
        assert related and state["question"]["item_id"] in related
        # Owner report 2026-12 (wrong topic lead-in): a pain question follows up the told pain; a
        # complaint-section neighbour (dizziness beside a told headache) gets no lead-in.
        q = state["question"]
        if q["item_id"] in {"pain_frequency", "pain_qualities"}:
            assert q["context"]["about_item"] == "pain_present"
        else:
            assert q["context"] is None, q


@pytest.mark.parametrize("failure", ["status", "deadline"])
async def test_ranker_failure_falls_back_to_the_follow_up_order(real_app, staff_headers, inference, failure):
    inference.rank_reasoning = {"hypotheses": ["x"]}
    if failure == "status":
        inference.rank_status = 503
    else:
        inference.rank_delay_s = 2.0  # beyond the rank deadline
    async with client_for(real_app) as client:
        sid, state = await narrated_pain(client, staff_headers, inference)
        body = [b for p, b in inference.calls if p == "/internal/rank"][-1]
        assert state["question"]["item_id"] == body["eligible"][0]
        payloads = await presented_payloads(real_app, sid)
        assert payloads[-1]["chosen_by"] == "static"
        assert "ranker_reasoning" not in payloads[-1]


def test_reasoning_is_bounded() -> None:
    from onvizit_api.booth_service import bounded_reasoning

    assert bounded_reasoning({"hypotheses": ["a"]}) == {"hypotheses": ["a"]}
    big = {"hypotheses": ["a"], "candidates": [{"item_id": "x" * 100}] * 400}
    assert bounded_reasoning(big) == {"hypotheses": ["a"], "truncated": True}
    assert bounded_reasoning(object()) is None and bounded_reasoning(["y" * 20000]) is None


async def test_story_onset_duration_is_recorded_only_when_the_patient_confirms(
    real_app, staff_headers, inference
):
    """Pack revision 7 (A4a): "2 aydır" in the story → the pending onset shows "(2 ay önce)"; the unit
    and amount reach the record with the onset's evidence only on "confirm" (P2)."""
    inference.rank_status = 500  # static order
    for decision in ("confirm", "reject"):
        async with client_for(real_app) as client:
            sid = await at_narrative(client, staff_headers)
            state = (await say(client, sid, text="Göğsüm 2 aydır sıkışıyor.", done=True)).json()
            state, _ = await answer_all(client, sid, state, decision[0])
            assert state["screen"] == "confirm"
            [onset] = [f for f in state["pending_confirmations"] if f["item_id"] == "onset"]
            assert onset["value_tr"] == "Birkaç ay önce ya da daha da önce (2 ay önce)"
            every = {f["item_id"]: "confirm" for f in state["pending_confirmations"]}
            every["onset"] = decision
            state = await decide(client, sid, every, state)
            state, _ = await answer_all(client, sid, state, decision[0] + "x")
            summary = (await client.get(f"/api/v1/sessions/{sid}/summary")).json()
            items = {i["item_id"]: i for sec in summary["sections"] for i in sec["items"]}
            if decision == "confirm":
                assert items["onset"]["value_tr"] == "2 ay önce"
                assert items["onset_amount"]["confirmed"] is True
            else:
                assert "onset_amount" not in items and "onset_unit" not in items


async def test_question_carries_the_signed_why(real_app, staff_headers, inference):
    """Pack revision 7 (C1a): the bleeding red flag says why it is asked. Pack revision 15 (items 4 and 7):
    it is asked with a context (here a blood thinner in the medicine list), and the other questions carry
    only their own signed why line."""
    inference.rank_status = 500
    picks = {"current_medicines": "yes", "medicine_list": "Coumadin"}
    pack = real_app.state.services.engine.registry.pack("kardiyoloji")
    async with client_for(real_app) as client:
        sid = await at_narrative(client, staff_headers)
        state = (await say(client, sid, text="Halsizim.", done=True)).json()
        seen: dict[str, Any] = {}
        while state["screen"] in ("question", "confirm") and "severe_bleeding" not in seen:
            if state["screen"] == "confirm":
                state = (await confirm(client, sid, confirm_all(state))).json()
                continue
            q = state["question"]
            seen[q["item_id"]] = q.get("why_tr", "missing")
            value = picks.get(q["item_id"], safe_value(q))
            body = {"item_id": q["item_id"], "value": value, "mode": "typed", "client_ts": str(len(seen))}
            if q["item_id"] == "medicine_list":
                body["text"] = value  # the typed list words (the blood-thinner marker reads them)
            r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
            state = r.json()
        # Pack revision 15: owner-approved wording 2026-12-14.
        assert seen["severe_bleeding"] == (
            "Anlattıklarınız kanama riskini artırabileceği için soruyoruz, acil bir durumu kaçırmamak için."
        )
        assert all(v == pack.items[k].why_tr for k, v in seen.items()), seen
