"""Simulation round 11 (main 378d888): every story turn raised an unhandled exception (a missing body-site
file, fixed separately). The crash exposed safety gaps, covered here over the API with the real engine and
content/packs, by fault injection into the optional steps:

- C2: a red flag typed in a failing turn is never lost. The turn is stored and the deterministic red-flag
  check runs whatever an optional step (site localisation, the model's extraction, the medicine fill, the
  planner) raises; the optional step's failure is logged by type only (no patient words).
- C1: "done" always closes the story: a failing optional step on the way falls back to the first question
  in static order.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

import pytest
from sqlalchemy import select

from onvizit_api import booth_service
from onvizit_api.booth_service import BoothService
from onvizit_api.consent import AI_CROSS_BORDER, HEALTH_DATA, VOICE
from tests.conftest import client_for
from tests.flows import give_consent, start
from tests.test_confirm_redflag import at_narrative, make_app  # noqa: F401 - fixture

pytestmark = pytest.mark.integration

#: The round-11 TIA story (noroloji), typed as the patient typed it (no Turkish letters).
TIA = (
    "bu sabah cay icerken sag elim bardagi tutamadi, bi 15 dakika kadar. "
    "konusmam da biraz pelteklesti… gecti zaten"
)
STROKE = {"sudden_one_side_weakness", "sudden_speech_difficulty"}


class Boom(RuntimeError):
    """The injected fault (its message carries words a log must never repeat)."""


def boom(*_a: Any, **_k: Any) -> Any:
    raise Boom("hasta sozleri: sag elim")


async def aboom(*_a: Any, **_k: Any) -> Any:
    raise Boom("hasta sozleri: sag elim")


async def events(app, sid: str, type_: str | None = None) -> list[tuple[str, dict[str, Any]]]:
    from onvizit_api.models import Event

    async with app.state.services.sessionmaker() as db:
        rows = await db.execute(
            select(Event.type, Event.payload).where(Event.session_id == uuid.UUID(sid)).order_by(Event.seq)
        )
        return [(t, p) for t, p in rows.all() if type_ is None or t == type_]


async def narrative(client, sid: str, **body: Any) -> dict[str, Any]:
    r = await client.post(f"/api/v1/sessions/{sid}/narrative", json={"source": "typed", **body})
    assert r.status_code == 200, r.text
    return r.json()


async def staff(client, sid: str, staff_headers) -> dict[str, Any]:
    r = await client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)
    assert r.status_code == 200, r.text
    return r.json()


def no_patient_words(caplog: pytest.LogCaptureFixture) -> None:
    text = "\n".join(r.getMessage() for r in caplog.records)
    for words in ("sag elim", "bardagi", "pelteklesti", "hasta sozleri"):
        assert words not in text


# ------------------------------------------------------------------ C2: the red flag survives


FAULTS = {
    "site_fill": ("_site_fill", boom),
    "model_extract": ("_extract", aboom),
    "medicine_fill": ("_medicine_fill", aboom),
    "complaint_fill": ("_complaint_fill", aboom),
    "planner": ("_plan", aboom),
    "site_open": ("site_open", boom),
    "dedupe": ("dedupe", aboom),
    "turn_reading": ("_read_turn", aboom),
}


@pytest.mark.parametrize("fault", sorted(FAULTS))
async def test_c2_a_red_flag_in_a_failing_turn_is_kept(
    make_app,  # noqa: F811
    staff_headers,
    inference,
    monkeypatch,
    caplog,
    fault,
):
    """The TIA story still closes on its red flag, the red flag is asked first (P6/P9) and staff see the
    possible stroke at once, whichever optional step raised; the turn is stored."""
    name, fn = FAULTS[fault]
    monkeypatch.setattr(BoothService, name, fn)
    caplog.set_level(logging.INFO)
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "noroloji")
        inference.extract_facts = []
        state = await narrative(client, sid, text=TIA)
        assert state["narrative"]["closed_reason"] == "red_flag"
        assert state["screen"] == "question" and state["question"]["item_id"] in STROKE
        assert len(await events(app, sid, "narrative_submitted")) == 1
        assert ("narrative_finished", {"reason": "red_flag"}) in await events(app, sid)
        handoff = (await staff(client, sid, staff_headers))["handoff"]
        assert handoff["priority"] == "high"
        # The patient confirms: RED, as in the normal flow.
        q = state["question"]
        body = {"item_id": q["item_id"], "value": "yes", "mode": "typed", "client_ts": "t1"}
        r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
        assert r.status_code == 200, r.text
        assert r.json()["screen"] in {"red_core", "red"}
    failed = [r.getMessage() for r in caplog.records if "optional_step_failed" in r.getMessage()]
    assert failed and all("error=Boom" in m for m in failed)
    no_patient_words(caplog)


async def test_c2_the_body_site_table_missing_keeps_the_red_flag(
    make_app,  # noqa: F811
    staff_headers,
    inference,
    monkeypatch,
):
    """The round-11 root cause itself (the body-site table cannot be read): the story turn is answered."""
    import onvizit_protocols.body_sites as body_sites
    import onvizit_protocols.narrative_fill as narrative_fill

    def missing(*_a: Any, **_k: Any) -> Any:
        raise FileNotFoundError("body_sites")

    for mod in (body_sites, narrative_fill, booth_service.site_localise):
        if hasattr(mod, "load_body_sites"):
            monkeypatch.setattr(mod, "load_body_sites", missing)
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "noroloji")
        inference.extract_facts = []
        state = await narrative(client, sid, text=TIA)
        assert state["narrative"]["closed_reason"] == "red_flag"
        assert state["question"]["item_id"] in STROKE
        assert len(await events(app, sid, "narrative_submitted")) == 1


async def test_c2_a_failing_turn_without_a_red_flag_is_stored(
    make_app,  # noqa: F811
    staff_headers,
    inference,
    monkeypatch,
):
    """A turn with no red flag is stored and read by the rules that still work; the story stays open."""
    monkeypatch.setattr(BoothService, "_site_fill", boom)
    monkeypatch.setattr(BoothService, "_extract", aboom)
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "noroloji")
        state = await narrative(client, sid, text="iki gundur basim agriyor")
        assert state["screen"] == "narrative"
        assert len(await events(app, sid, "narrative_submitted")) == 1
        assert len(await events(app, sid, "facts_extracted")) == 1


# ------------------------------------------------------------------ C1: done always closes the story


async def at_story(client, staff_headers, scopes: list[str], dept: str = "noroloji") -> str:
    sid = await start(client, staff_headers, booked_department=dept)
    await give_consent(client, sid, scopes)
    r = await client.post(f"/api/v1/sessions/{sid}/department", json={"code": dept})
    assert r.status_code == 200, r.text
    assert r.json()["screen"] == "narrative"
    return sid


def first_question(state: dict[str, Any]) -> None:
    assert state["screen"] == "question", state["screen"]
    q = state["question"]
    assert q is not None and q["item_id"] and q["text_tr"]


SCOPES = {
    "ai_consent": [HEALTH_DATA, AI_CROSS_BORDER, VOICE],
    "no_ai_consent": [HEALTH_DATA, VOICE],
}


@pytest.mark.parametrize("turns", [0, 1])
@pytest.mark.parametrize("scopes", sorted(SCOPES))
async def test_c1_done_reaches_the_first_question_without_ai(
    make_app,  # noqa: F811
    staff_headers,
    inference,
    scopes,
    turns,
):
    """AI unavailable (the GPU status cannot be read): "done" after 0 or 1 turns shows a question."""
    inference.gpu_status_reachable = False
    inference.extract_status = 503
    async with client_for(make_app()) as client:
        sid = await at_story(client, staff_headers, SCOPES[scopes])
        if turns:
            state = await narrative(client, sid, text="iki gundur basim agriyor")
            assert state["screen"] == "narrative"
        state = await narrative(client, sid, done=True)
        if state["screen"] == "confirm":
            decisions = [
                {"fact_id": f["fact_id"], "decision": "confirm"} for f in state["pending_confirmations"]
            ]
            r = await client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
            assert r.status_code == 200, r.text
            state = r.json()
        first_question(state)


@pytest.mark.parametrize("fault", ["site_open", "dedupe", "planner", "decision_choice", "ddx_steps", "rank"])
@pytest.mark.parametrize("turns", [0, 1])
async def test_c1_done_falls_back_to_the_static_first_question(
    make_app,  # noqa: F811
    staff_headers,
    inference,
    monkeypatch,
    caplog,
    fault,
    turns,
):
    """A failing optional step while the story closes: the patient still reaches the first question."""
    names = {
        "site_open": ("site_open", boom),
        "dedupe": ("dedupe", aboom),
        "planner": ("_plan", aboom),
        "decision_choice": ("decision_choice", aboom),
        "ddx_steps": ("ddx_steps", aboom),
        "rank": ("start_rank_plan", aboom),
    }
    name, fn = names[fault]
    monkeypatch.setattr(BoothService, name, fn)
    caplog.set_level(logging.INFO)
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid = await at_story(client, staff_headers, SCOPES["ai_consent"])
        inference.extract_facts = []
        if turns:
            state = await narrative(client, sid, text="iki gundur basim agriyor")
        state = await narrative(client, sid, done=True)
        if state["screen"] == "confirm":
            decisions = [
                {"fact_id": f["fact_id"], "decision": "confirm"} for f in state["pending_confirmations"]
            ]
            r = await client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
            assert r.status_code == 200, r.text
            state = r.json()
        first_question(state)
        assert any(t == "narrative_finished" for t, _ in await events(app, sid))
    no_patient_words(caplog)


# ------------------------------------------------------------------ C3: no GREEN for an empty intake


@pytest.mark.parametrize("where", ["narrative", "question"])
async def test_c3_the_patient_summary_waits_for_the_summary_screens(
    make_app,  # noqa: F811
    staff_headers,
    inference,
    where,
):
    """Before the end check the patient's summary is refused (409 ``invalid_screen``): an empty or failed
    intake never reads as a verdict with the pack's closing line."""
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, "noroloji")
        if where == "question":
            inference.extract_facts = []
            state = await narrative(client, sid, done=True)
            assert state["screen"] == "question"
        r = await client.get(f"/api/v1/sessions/{sid}/summary")
        assert r.status_code == 409, r.text
        assert r.json()["error"]["code"] == "invalid_screen"
        assert "hepsi bu kadar" not in r.text


async def test_c3_staff_never_see_green_while_no_red_flag_was_asked(
    make_app,  # noqa: F811
    staff_headers,
    inference,
):
    """A session whose department red flags were all left unasked reads YELLOW (staff review), never
    GREEN, for staff; once the red flags are answered, the engine's level is shown as before."""
    from tests.test_confirm_redflag import answer_all, confirm, confirm_all

    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, "noroloji")
        body = await staff(client, sid, staff_headers)
        assert body["triage"]["level"] == "YELLOW" and body["triage"]["red_flags_not_asked"] is True
        assert body["handoff"]["level"] == "YELLOW"
        inference.extract_facts = []
        state = await narrative(client, sid, text="iki gundur basim agriyor", done=True)
        state = await answer_all(client, sid, state, "a")
        if state["screen"] == "confirm":
            r = await confirm(client, sid, confirm_all(state))
            assert r.status_code == 200, r.text
            state = await answer_all(client, sid, r.json(), "b")
        assert state["screen"] == "summary"
        patient = await client.get(f"/api/v1/sessions/{sid}/summary")
        assert patient.status_code == 200, patient.text
        body = await staff(client, sid, staff_headers)
        assert body["triage"]["level"] == patient.json()["triage"]["level"]
        assert body["triage"].get("red_flags_not_asked") is not True
