"""The patient's live panel follows the interview turn by turn (live booth report on 5da31ce: the side
list kept the department's generic plan through a headache story). Real engine and content/packs,
synthetic text only: after each story turn and each answer the ``collected`` payload shows the new
pending facts, the modules they open (a preview plan while the story is open, display only) and the
items that became done; a story fragment repeating an earlier one is shown once."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

import pytest
from sqlalchemy import select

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
        make_settings(db_url, tmp_path, packs_dir=str(PACKS), decision_model=False),
        engine=protocols.SessionEngine(registry),
        registry=registry,
        http_client=net,
        telemetry=False,
    )
    yield app
    await app.state.services.db_engine.dispose()
    await net.aclose()


def items_of(state: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {i["item_id"]: i for s in state["collected"]["sections"] for i in s["items"]}


def with_status(state: dict[str, Any], status: str) -> set[str]:
    return {k for k, v in items_of(state).items() if v["status"] == status}


async def say(client, sid: str, text: str, **body: Any) -> dict[str, Any]:
    r = await client.post(f"/api/v1/sessions/{sid}/narrative", json={"source": "typed", "text": text, **body})
    assert r.status_code == 200, r.text
    return r.json()


async def at_story(client, staff_headers, inference, department: str) -> str:
    inference.extract_facts = []  # the model finds nothing: the deterministic story fill only
    inference.rank_status = 500
    sid = await start(client, staff_headers, booked_department=department)
    await give_consent(client, sid)
    r = await client.post(f"/api/v1/sessions/{sid}/department", json={"code": department})
    assert r.json()["screen"] == "narrative"
    return sid


async def test_panel_follows_each_story_turn_and_answer(real_app, staff_headers, inference):
    async with client_for(real_app) as client:
        sid = await at_story(client, staff_headers, inference, "dahiliye")

        # Turn 1: the complaint is noted (to check); nothing else is told yet.
        state = await say(client, sid, "başım çatlıyor")
        assert state["screen"] == "narrative"
        items = items_of(state)
        assert items["chief_complaint"]["status"] == "to_check"
        assert items["chief_complaint"]["value_tr"] == "başım çatlıyor"
        assert {"fever_max", "fever_days"}.isdisjoint(items)
        before = with_status(state, "upcoming")

        # Turn 2 repeats it in ASCII and clipped: the joined complaint is shown once.
        state = await say(client, sid, "basim catliy")
        items = items_of(state)
        assert items["chief_complaint"]["value_tr"] == "başım çatlıyor"
        [fact] = [f for f in state["pending_confirmations"] if f["item_id"] == "chief_complaint"]
        assert fact["value_tr"] == "başım çatlıyor"

        # Turn 3 tells of a fever: to check at once, and the fever questions join the panel's plan
        # while the story is still open (display only: nothing is asked before the story closes).
        state = await say(client, sid, "ateşim de var")
        assert state["screen"] == "narrative"
        items = items_of(state)
        assert items["fever_present"]["status"] == "to_check"
        upcoming = with_status(state, "upcoming")
        # Pack revision 22 (sign-off item SC2): dahiliye's fever is a RED-rule input now (`r_low_urine`), so a
        # told fever is urgent: it previews no module (was: the fever questions joined the plan at once).
        assert not {"fever_max", "fever_days"} & upcoming
        assert "fever_present" not in upcoming and "fever_present" in before
        assert state["collected"]["progress"]["done"] == 0  # told is "to check", never "done"

        # The story closes: the questions start from the plan the panel already showed.
        state = await say(client, sid, "başka yok", done=True)
        assert state["screen"] == "question"
        q = state["question"]
        # Pack revision 22 (sign-off item SC2): the told fever is no provisional fact, so its module's
        # questions join the plan once the fever is confirmed (was: before the story closed).
        assert with_status(state, "asking") == {q["item_id"]}

        # Each answer: the item is done and leaves "still to ask"; the next question is asking.
        for n in range(3):
            q = state["question"]
            kind = q["kind"]
            value: Any = (
                "no"
                if kind == "yes_no"
                else q["options"][0]["code"]
                if kind == "single_choice"
                else [q["options"][0]["code"]]
                if kind == "multi_choice"
                else q.get("min") or 1
                if kind in ("number", "scale")
                else "Ek bilgim yok."
            )
            done_before = state["collected"]["progress"]["done"]
            r = await client.post(
                f"/api/v1/sessions/{sid}/answers",
                json={"item_id": q["item_id"], "value": value, "mode": "typed", "client_ts": f"p{n}"},
            )
            assert r.status_code == 200, r.text
            state = r.json()
            items = items_of(state)
            assert items[q["item_id"]]["status"] == "done"
            assert state["collected"]["progress"]["done"] == done_before + 1
            if state["screen"] == "question":
                assert with_status(state, "asking") == {state["question"]["item_id"]}

        # The panel is a function of the state: the same session read again gives the same panel.
        again = (await client.get(f"/api/v1/sessions/{sid}/state")).json()
        assert again["collected"] == state["collected"]


async def test_vault_keeps_every_fragment_and_the_display_shows_one(real_app, staff_headers, inference):
    """The joined display value drops the repeat; the event log keeps both fragments' references and
    the vault both verbatim texts (evidence and audit)."""
    from onvizit_api.models import Event

    async with client_for(real_app) as client:
        sid = await at_story(client, staff_headers, inference, "dahiliye")
        await say(client, sid, "başım çatlıyor")
        state = await say(client, sid, "basim catliy")
        [fact] = [f for f in state["pending_confirmations"] if f["item_id"] == "chief_complaint"]
        assert fact["value"] == fact["value_tr"] == "başım çatlıyor"
        services = real_app.state.services
        async with services.sessionmaker() as db:
            rows = await db.execute(
                select(Event.type, Event.payload)
                .where(Event.session_id == uuid.UUID(sid))
                .order_by(Event.seq)
            )
            refs = [
                f["value"]
                for t, p in rows.all()
                if t == "facts_extracted"
                for f in p.get("facts", [])
                if f.get("item_id") == "chief_complaint"
            ]
            assert len(refs) == 2 and all(str(r).startswith("txt_") for r in refs)
            texts = [await services.vault.resolve_refs(db, r) for r in refs]
        assert len(texts) == 2 and all(isinstance(t, str) and t for t in texts)


def safe(q: dict[str, Any]) -> Any:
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


async def test_added_rows_and_a_correction_over_the_api(real_app, staff_headers, inference):
    """An answer that opens a module marks its rows ``added`` (with the opening item's signed label); a
    correction shows the old value beside the new one and strikes the rows it made unneeded; both for
    one state only."""
    async with client_for(real_app) as client:
        sid = await at_story(client, staff_headers, inference, "dahiliye")
        state = await say(client, sid, "başım çatlıyor", done=True)
        n = 0
        while state["screen"] == "question" and state["question"]["item_id"] != "fever_present":
            n += 1
            assert n < 40
            q = state["question"]
            r = await client.post(
                f"/api/v1/sessions/{sid}/answers",
                json={"item_id": q["item_id"], "value": safe(q), "mode": "typed", "client_ts": f"a{n}"},
            )
            state = r.json()
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={"item_id": "fever_present", "value": "yes", "mode": "typed", "client_ts": "fever"},
        )
        state = r.json()
        items = items_of(state)
        assert items["fever_days"]["added"] is True
        assert items["fever_days"]["added_by_label"] == items["fever_present"]["label_tr"]
        r = await client.put(
            f"/api/v1/sessions/{sid}/answers/fever_present",
            json={"value": "no", "mode": "typed", "client_ts": "fix"},
        )
        assert r.status_code == 200, r.text
        state = r.json()
        items = items_of(state)
        assert items["fever_present"]["previous_value_tr"] == "Evet"
        assert items["fever_present"]["value_tr"] == "Hayır"
        assert items["fever_days"]["status"] == "not_needed"
        assert items["fever_days"]["reason"] == "out_of_scope"
        assert "added" not in items["fever_days"]
        # The state read again is the same panel (a function of the log); the next turn clears it.
        again = (await client.get(f"/api/v1/sessions/{sid}/state")).json()
        assert again["collected"] == state["collected"]
        if state["screen"] == "question":
            q = state["question"]
            r = await client.post(
                f"/api/v1/sessions/{sid}/answers",
                json={"item_id": q["item_id"], "value": safe(q), "mode": "typed", "client_ts": "next"},
            )
            items = items_of(r.json())
            assert "fever_days" not in items
            assert "previous_value_tr" not in items["fever_present"]
