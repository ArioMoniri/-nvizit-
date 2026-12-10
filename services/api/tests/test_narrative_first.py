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

protocols = pytest.importorskip("onvizit_protocols")
pytestmark = pytest.mark.integration
PACKS = Path(__file__).resolve().parents[3] / "content" / "packs"


@pytest.fixture
async def real_app(db_url, tmp_path, issuer, inference):
    from onvizit_api.app import create_app

    registry = protocols.PackRegistry.load(PACKS)
    net = network(issuer, inference)
    app = create_app(
        make_settings(db_url, tmp_path, packs_dir=str(PACKS)),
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


async def at_narrative(client, staff_headers) -> str:
    sid = await start(client, staff_headers, booked_department="kardiyoloji")
    await give_consent(client, sid)
    r = await client.post(f"/api/v1/sessions/{sid}/department", json={"code": "kardiyoloji"})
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
        assert [c["item_id"] for c in narrative["covered"]] == ["chief_complaint"]
        assert narrative["covered"][0]["label_tr"] == "Ana şikâyet"  # the signed label, not model text
        inference.extract_facts = [fact("diabetes", "yes")]
        state = (await say(client, sid, text="Bir de şekerim var.")).json()
        assert state["narrative"]["turns"] == 2
        assert {c["item_id"] for c in state["narrative"]["covered"]} == {"chief_complaint", "diabetes"}
        extractions = len([p for p in inference.paths() if p == "/internal/extract"])
        # "Başka yok" ends the narrative without another extraction; then the single batched check.
        state = (await say(client, sid, text="Hayır, başka yok.")).json()
        assert len([p for p in inference.paths() if p == "/internal/extract"]) == extractions
        assert state["screen"] == "confirm"
        assert state["narrative"]["open"] is False
        assert state["narrative"]["closed_reason"] == "patient_done"
        assert {f["item_id"] for f in state["pending_confirmations"]} == {"chief_complaint", "diabetes"}
        # P2: nothing reached triage before the check.
        assert "/internal/plan" in inference.paths()


async def test_narrative_ends_after_the_signed_turn_limit(real_app, staff_headers, inference):
    async with client_for(real_app) as client:
        sid = await at_narrative(client, staff_headers)
        for n in range(4):
            state = (await say(client, sid, text=f"Anlatım {n}.")).json()
        assert state["narrative"]["closed_reason"] == "max_turns"
        # Extraction found nothing: only the complaint, filled from the first turn, is checked.
        assert state["screen"] == "confirm"
        assert [f["value_tr"] for f in state["pending_confirmations"]] == ["Anlatım 0."]
        r = await say(client, sid, text="Bir şey daha.")
        assert r.status_code == 409 and r.json()["error"]["code"] == "invalid_screen"


async def test_done_without_text_and_body_validation(real_app, staff_headers, inference):
    async with client_for(real_app) as client:
        sid = await at_narrative(client, staff_headers)
        assert (await say(client, sid)).status_code == 422
        state = (await say(client, sid, done=True)).json()
        assert state["screen"] == "question"
        assert state["narrative"]["turns"] == 0 and state["narrative"]["closed_reason"] == "patient_done"


async def test_reply_fills_other_items_which_are_not_asked_again(real_app, staff_headers, inference):
    inference.rank_status = 500  # static order: the free-text question comes early
    async with client_for(real_app) as client:
        sid = await at_narrative(client, staff_headers)
        state = (await say(client, sid, text="Halsizim.", done=True)).json()
        # The complaint is filled from the narrative (extraction found nothing); rejecting it puts
        # the item back in the questions.
        [filled] = state["pending_confirmations"]
        assert filled["item_id"] == "chief_complaint" and filled["value_tr"] == "Halsizim."
        state = (
            await client.post(
                f"/api/v1/sessions/{sid}/confirmations",
                json={"decisions": [{"fact_id": filled["fact_id"], "decision": "reject"}]},
            )
        ).json()
        n = 0
        while state["screen"] == "question" and state["question"]["item_id"] != "chief_complaint":
            n += 1
            q = state["question"]
            r = await client.post(
                f"/api/v1/sessions/{sid}/answers",
                json={"item_id": q["item_id"], "value": safe_value(q), "mode": "typed", "client_ts": f"a{n}"},
            )
            state = r.json()
        assert state["question"]["item_id"] == "chief_complaint"
        # The reply mentions diabetes (fills it, pending) and bleeding (a red flag: never filled).
        inference.extract_facts = [fact("diabetes", "yes"), fact("severe_bleeding", "no")]
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={
                "item_id": "chief_complaint",
                "value": "Halsizlik, bir de şekerim var ve kanamam yok.",
                "mode": "typed",
                "client_ts": "cc",
            },
        )
        assert r.status_code == 200, r.text
        state = r.json()
        assert state["deferred"] == ["diabetes"]
        pending = {f["item_id"]: f for f in state["pending_confirmations"]}
        assert set(pending) == {"diabetes"}
        assert state["screen"] == "question" and state["question"]["item_id"] != "diabetes"
        asked: list[str] = []
        while state["screen"] == "question":
            n += 1
            q = state["question"]
            asked.append(q["item_id"])
            r = await client.post(
                f"/api/v1/sessions/{sid}/answers",
                json={"item_id": q["item_id"], "value": safe_value(q), "mode": "typed", "client_ts": f"b{n}"},
            )
            state = r.json()
        assert "diabetes" not in asked
        assert state["screen"] == "confirm"
        fid = state["pending_confirmations"][0]["fact_id"]
        r = await client.post(
            f"/api/v1/sessions/{sid}/confirmations",
            json={"decisions": [{"fact_id": fid, "decision": "confirm"}]},
        )
        assert r.json()["screen"] == "summary"
        summary = (await client.get(f"/api/v1/sessions/{sid}/summary")).json()
        items = {i["item_id"]: i for s in summary["sections"] for i in s["items"]}
        assert items["diabetes"]["source"] == "narrative" and items["diabetes"]["confirmed"] is True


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
        assert [c["item_id"] for c in state["narrative"]["covered"]] == ["chief_complaint"]
        state = (await say(client, sid, done=True)).json()
        assert state["screen"] == "confirm"
        [pending] = state["pending_confirmations"]
        assert pending["item_id"] == "chief_complaint" and pending["confidence"] == "needs_check"
        assert pending["value_tr"] == "basim catliyo" and pending["label_tr"] == "Ana şikâyet"
        state = (
            await client.post(
                f"/api/v1/sessions/{sid}/confirmations",
                json={"decisions": [{"fact_id": pending["fact_id"], "decision": "confirm"}]},
            )
        ).json()
        assert state["screen"] == "question" and state["question"]["item_id"] != "chief_complaint"
        summary = (await client.get(f"/api/v1/sessions/{sid}/summary")).json()
        items = {i["item_id"]: i for s in summary["sections"] for i in s["items"]}
        complaint = items["chief_complaint"]
        assert complaint["value_tr"] == "basim catliyo"
        assert complaint["source"] == "narrative" and complaint["confirmed"] is True


async def test_follow_up_carries_a_signed_lead_in_context(real_app, staff_headers, inference):
    async with client_for(real_app) as client:
        sid = await at_narrative(client, staff_headers)
        inference.extract_facts = [fact("pain_present", "yes")]
        state = (await say(client, sid, text="Çok ağrım var.", done=True)).json()
        assert state["screen"] == "confirm"
        # The pain fact, and the complaint filled from the patient's words.
        decisions = [{"fact_id": f["fact_id"], "decision": "confirm"} for f in state["pending_confirmations"]]
        assert len(decisions) == 2
        state = (
            await client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
        ).json()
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
    sid = await at_narrative(client, staff_headers)
    inference.extract_facts = [fact("pain_present", "yes"), fact("chief_complaint", "Başım ağrıyor")]
    state = (await say(client, sid, text="Başım çok ağrıyor.", done=True)).json()
    decisions = [{"fact_id": f["fact_id"], "decision": "confirm"} for f in state["pending_confirmations"]]
    state = (await client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})).json()
    assert state["screen"] == "question"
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
        answers = {a["item_id"]: a for a in context["answers"]}
        assert answers["pain_present"] == {"item_id": "pain_present", "label_tr": "Ağrı", "value": "yes"}
        assert answers["chief_complaint"]["value"] is None  # free text never goes to the ranker
        assert {f["item_id"] for f in context["facts"]} == {"pain_present", "chief_complaint"}
        assert context["asked"] == []
        assert "Başım" not in json.dumps(body, ensure_ascii=False)
        # The pick is the ranker's (inside the first group) and its reasoning is kept in the
        # question_presented event only.
        first = [c["item_id"] for c in candidates if c["precedence"] == 0]
        assert state["question"]["item_id"] == first[-1]
        payloads = await presented_payloads(real_app, sid)
        assert payloads[-1]["chosen_by"] == "ranker"
        assert payloads[-1]["ranker_reasoning"] == inference.rank_reasoning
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
        assert state["question"]["context"] is not None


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
