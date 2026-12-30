# ruff: noqa: F811 (the gate_app fixture is imported from test_decision_gate)
"""RB-47 (owner decision 75): who answers in a paediatric visit, over the API with the real engine and
content/packs. The choice at the start, wording by answerer, the age bands, the child-mode presentation
contract, the switch from the menu, the child-reported marks and the parent check.

Child mode is off by default: the first tests show that nothing of a session changes then."""

from __future__ import annotations

import datetime as dt
import json
import uuid
from typing import Any

import asyncpg
import pytest
from onvizit_protocols import answerer as wording

from onvizit_api.booth_lookup import Ticket
from tests.conftest import client_for
from tests.flows import give_consent, start
from tests.test_decision_gate import PACKS, events, gate_app  # noqa: F401 (fixture)

pytest.importorskip("onvizit_protocols")
pytestmark = pytest.mark.integration

STORY = "Dünden beri öksürüyor."
PROMPT = "Bugün seni buraya ne getirdi? Kendi sözlerinle anlatabilirsin."
PROMPT_HELP = "Seni en çok ne rahatsız ediyorsa onunla başla, acele etme."


async def setting(raw_dsn: str, **values: Any) -> None:
    conn = await asyncpg.connect(raw_dsn)
    try:
        for n, (key, value) in enumerate(values.items(), start=1):
            await conn.execute(
                "INSERT INTO runtime_settings (key, value, version, updated_at, updated_by) "
                "VALUES ($1, $2::jsonb, $3, now(), 'test') "
                "ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value",
                key.replace("__", "."),
                json.dumps(value),
                n,
            )
    finally:
        await conn.close()


def approve_wording(app: Any) -> wording.AnswererOverlay:
    """The shipped overlay, signed (clinician, 2026-12-19; owner decision 86 item 9), as this app uses it."""
    signed = wording.load_overlay(PACKS.parent / "overlays" / wording.OVERLAY_FILE)
    assert signed is not None and signed.approved and signed.signoff is not None
    assert app.state.services.registry.answerer_overlay == signed
    return signed


def unsign_wording(app: Any) -> None:
    """The same overlay with its gate closed (``approved: false``, no sign-off record), for this app only."""
    signed = wording.load_overlay(PACKS.parent / "overlays" / wording.OVERLAY_FILE)
    assert signed is not None
    app.state.services.registry.use_answerer_overlay(
        signed.model_copy(update={"approved": False, "signoff": None})
    )


async def at_narrative(client, staff_headers, dept: str = "pediatri") -> tuple[str, dict[str, Any]]:
    sid = await start(client, staff_headers, booked_department=dept)
    await give_consent(client, sid)
    r = await client.post(f"/api/v1/sessions/{sid}/department", json={"code": dept})
    assert r.status_code == 200 and r.json()["screen"] == "narrative", r.text
    return sid, r.json()


async def choose(client, sid: str, who: str, reason: str = "start") -> Any:
    return await client.post(f"/api/v1/sessions/{sid}/answerer", json={"answerer": who, "reason": reason})


async def tell(client, sid: str, text: str = STORY) -> dict[str, Any]:
    r = await client.post(
        f"/api/v1/sessions/{sid}/narrative", json={"source": "typed", "text": text, "done": True}
    )
    assert r.status_code == 200, r.text
    state = r.json()
    if state["screen"] == "confirm":
        state = await confirm_all(client, sid, state)
    return state


async def confirm_all(client, sid: str, state: dict[str, Any]) -> dict[str, Any]:
    decisions = [{"fact_id": f["fact_id"], "decision": "confirm"} for f in state["pending_confirmations"]]
    r = await client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
    assert r.status_code == 200, r.text
    return r.json()


def default(q: dict[str, Any]) -> Any:
    if q["kind"] == "yes_no":
        return "no"
    if q["kind"] == "single_choice":
        return q["options"][0]["code"]
    if q["kind"] == "multi_choice":
        return [q["options"][-1]["code"]]
    if q["kind"] in ("number", "scale"):
        return q.get("min") if q.get("min") is not None else 1
    return "Yok."


async def walk(
    client, sid: str, state: dict[str, Any], answers: dict[str, Any] | None = None, until: Any = None
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Answer the questions (``answers`` by item, else a plain default) until ``until`` is on screen
    (an item id, or a test of the ids answered so far) or the questions end. Returns the state and every
    question that was asked."""
    asked: list[dict[str, Any]] = []
    answers = answers or {}
    for n in range(120):
        if state["screen"] == "confirm":
            state = await confirm_all(client, sid, state)
            continue
        if state["screen"] != "question":
            return state, asked
        if callable(until) and until([q["item_id"] for q in asked]):
            return state, asked
        if state["question"]["item_id"] == until:
            return state, asked
        q = state["question"]
        asked.append(q)
        value = answers.get(q["item_id"], default(q))
        body = {"item_id": q["item_id"], "value": value, "mode": "typed", "client_ts": f"rb47-{n}"}
        if q["kind"] == "free_text":
            body["text"] = str(value)
        r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
        assert r.status_code == 200, r.text
        state = r.json()
    raise AssertionError("the questions never ended")


async def bind_age(app: Any, client, sid: str, age: int) -> dict[str, Any]:
    """The session bound to an appointment of a child of ``age`` (the lookup ticket is the service's)."""
    lookup_id = uuid.uuid4()

    async def open_ticket(db: Any, wanted: uuid.UUID, kiosk: str) -> Ticket | None:
        if wanted != lookup_id:
            return None
        choices = (
            {"choice_id": "c1", "appointment_id": "a", "identifiers": {"patient": {"age_years": age}}},
        )
        expires = dt.datetime.now(dt.UTC) + dt.timedelta(minutes=5)
        return Ticket(wanted, kiosk, "0" * 11, dt.date(2026, 12, 19), choices, expires)

    app.state.services.lookup.open_ticket = open_ticket
    r = await client.post(
        f"/api/v1/sessions/{sid}/answerer/appointment", json={"lookup_id": str(lookup_id), "choice_id": "c1"}
    )
    assert r.status_code == 200, r.text
    return r.json()


# --- off by default: nothing changes ------------------------------------------------------------------


async def test_off_by_default_a_paediatric_session_is_as_before(gate_app, staff_headers):
    app = gate_app()
    approve_wording(app)  # even with a signed wording, the switch decides
    async with client_for(app) as client:
        sid, state = await at_narrative(client, staff_headers)
        assert state["answerer"] is None and state["presentation"] is None and state["parent_check"] is None
        assert (await choose(client, sid, "child")).status_code == 404
        state = await tell(client, sid)
        state, asked = await walk(client, sid, state)
        pack = app.state.services.registry.pack("pediatri")
        signed = {c.text_tr for c in pack.clips.values()}
        assert asked and all(q["text_tr"] in signed for q in asked)
        assert all("audience" not in q and "decoration" not in q for q in asked)
        assert not await events(app, sid, "answerer_set")
        r = await client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)
        assert r.status_code == 200, r.text
        assert r.json()["answerer"] is None and r.json()["child_reported"] == []


async def test_an_adult_department_never_gets_the_choice(gate_app, staff_headers, raw_dsn):
    await setting(raw_dsn, child__mode_enabled=True)
    app = gate_app()
    approve_wording(app)
    async with client_for(app) as client:
        sid, state = await at_narrative(client, staff_headers, "kardiyoloji")
        assert state["answerer"] is None and state["presentation"] is None
        r = await choose(client, sid, "parent")
        assert r.status_code == 404 and r.json()["error"]["code"] == "answerer_not_applicable"
        r = await client.post(
            f"/api/v1/sessions/{sid}/narrative", json={"source": "typed", "text": "Göğsüm ağrıyor."}
        )
        assert r.status_code == 200, r.text
        assert not await events(app, sid, "answerer_set")


# --- the choice at the start --------------------------------------------------------------------------


async def test_unsigned_child_wording_means_no_child_option(gate_app, staff_headers, raw_dsn):
    """With the overlay's gate closed: the child option is not offered, no choice screen is shown and
    the parent answers, with signed wording only."""
    await setting(raw_dsn, child__mode_enabled=True)
    app = gate_app()
    unsign_wording(app)
    async with client_for(app) as client:
        sid, state = await at_narrative(client, staff_headers)
        assert state["answerer"]["options"] == ["parent"] and state["answerer"]["required"] is False
        r = await choose(client, sid, "child")
        assert r.status_code == 422 and r.json()["error"]["code"] == "answerer_not_offered"
        state = await tell(client, sid)
        assert [p["reason"] for _, p in await events(app, sid, "answerer_set")] == ["auto"]
        assert state["answerer"]["value"] == "parent" and state["presentation"]["child_mode"] == "off"
        state, asked = await walk(client, sid, state)
        signed = {c.text_tr for c in app.state.services.registry.pack("pediatri").clips.values()}
        assert asked and all(q["text_tr"] in signed and q["audience"] == "parent" for q in asked)
        assert all(q["decoration"] is None for q in asked)


async def test_the_choice_comes_first_and_is_recorded(gate_app, staff_headers, raw_dsn):
    await setting(raw_dsn, child__mode_enabled=True)
    app = gate_app()
    approve_wording(app)
    async with client_for(app) as client:
        sid, state = await at_narrative(client, staff_headers)
        assert state["answerer"] == {
            "value": None,
            "required": True,
            "options": ["parent", "child"],
            "age_band": "unknown",
            "age_source": None,
            "can_switch": False,
        }
        r = await client.post(f"/api/v1/sessions/{sid}/narrative", json={"source": "typed", "text": STORY})
        assert r.status_code == 409 and r.json()["error"]["code"] == "answerer_required"
        assert not await events(app, sid, "narrative_submitted")
        r = await choose(client, sid, "child")
        assert r.status_code == 200, r.text
        state = r.json()
        assert state["answerer"]["value"] == "child" and state["answerer"]["required"] is False
        assert state["answerer"]["can_switch"] is True
        # No age known yet: restrained, never playful.
        assert state["presentation"] == {
            "child_mode": "teen",
            "audience": "child",
            "voice_rate": 1.0,
            "celebrate": True,
            "celebration_level": "subtle",
            "cheer_expression": None,
            "narrative_prompt_tr": PROMPT,
            "narrative_help_tr": PROMPT_HELP,
        }
        assert [(p["answerer"], p["reason"]) for _, p in await events(app, sid, "answerer_set")] == [
            ("child", "start")
        ]
        assert (await choose(client, sid, "child")).status_code == 200  # the same choice again: no new event
        assert len(await events(app, sid, "answerer_set")) == 1


# --- wording, bands and decorations -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("age", "mode", "emoji"),
    [(8, "playful", True), (12, "playful", True), (13, "teen", False), (15, "teen", False)],
)
async def test_child_wording_and_presentation_by_age(gate_app, staff_headers, raw_dsn, age, mode, emoji):
    await setting(raw_dsn, child__mode_enabled=True)
    app = gate_app()
    overlay = approve_wording(app)
    pack = app.state.services.registry.pack("pediatri")
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers)
        assert (await choose(client, sid, "child")).status_code == 200
        state = await tell(client, sid)
        state, asked = await walk(client, sid, state, {"age_years": age})
        assert state["screen"] == "summary"
        after_age = asked[[q["item_id"] for q in asked].index("age_years") + 1 :]
        assert len(after_age) >= 5
        assert "child_colour" in [q["item_id"] for q in asked]
        for q in asked:
            entry = overlay.items.get(q["item_id"])
            item = pack.items[q["item_id"]]
            # C-MED draft 3, owner option (a), signed 2026-12-29: child_colour alone goes to the parent.
            if q["item_id"] == "child_colour":
                assert q["audience"] == "parent"
                # The signed text, addressed to the parent (no parent or relative's wording exists).
                assert q["text_tr"] == item.text_tr
                assert [o["code"] for o in q["options"]] == [o.code for o in item.options]
                continue
            assert q["audience"] == "child"
            # The child wording where there is one, else the signed text; option values never change.
            assert q["text_tr"] == ((entry.child_tr if entry else None) or item.text_tr)
            assert [o["code"] for o in q["options"]] == [o.code for o in item.options]
        for q in after_age:
            d = q["decoration"]
            item = pack.items[q["item_id"]]
            serious = item.red_flag or q["item_id"] in ("child_fever", "infant_under_3_months")
            if mode == "teen" or serious:
                assert (d["emoji"], d["reward"]) == (None, "none")
            else:
                assert d["reward"] == "star" and (d["emoji"] is None or d["emoji"] in wording.EMOJI.values())
        assert any(q["decoration"]["emoji"] for q in after_age) is emoji
        assert state["presentation"]["child_mode"] == mode
        assert state["answerer"]["age_band"] == mode and state["answerer"]["age_source"] == "answer"
        assert state["presentation"]["voice_rate"] == 1.0


async def test_below_the_minimum_age_child_mode_is_off(gate_app, staff_headers, raw_dsn):
    await setting(raw_dsn, child__mode_enabled=True, child__min_age=7)
    app = gate_app()
    approve_wording(app)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers)
        assert (await choose(client, sid, "child")).status_code == 200
        state = await tell(client, sid)
        state, _ = await walk(client, sid, state, {"age_years": 6}, until="allergies")
        assert state["answerer"]["age_band"] == "none" and state["answerer"]["options"] == ["parent"]
        assert state["presentation"] == {
            "child_mode": "off",
            "audience": "child",
            "voice_rate": None,
            "celebrate": False,
            "celebration_level": None,
            "cheer_expression": None,
            "narrative_prompt_tr": None,
            "narrative_help_tr": None,
        }
        assert state["question"]["decoration"] is None
        # The parent can take over; the child option is no longer offered.
        assert (await choose(client, sid, "child", "menu")).status_code == 200  # already the child: no change
        assert (await choose(client, sid, "parent", "menu")).status_code == 200
        r = await choose(client, sid, "child", "menu")
        assert r.status_code == 422 and r.json()["error"]["code"] == "answerer_not_offered"


async def test_the_appointment_age_is_read_on_the_server_and_never_asked_from_the_client(
    gate_app, staff_headers, raw_dsn
):
    await setting(raw_dsn, child__mode_enabled=True)
    app = gate_app()
    approve_wording(app)
    async with client_for(app) as client:
        sid, state = await at_narrative(client, staff_headers)
        assert state["answerer"]["required"] is True
        url = f"/api/v1/sessions/{sid}/answerer/appointment"
        state = await bind_age(app, client, sid, 4)
        r = await client.post(url, json={"lookup_id": str(uuid.uuid4()), "choice_id": "c1"})
        assert r.status_code == 404  # a ticket that is gone, or another kiosk's
        r = await client.post(url, json={"lookup_id": str(uuid.uuid4()), "choice_id": "c1", "age_years": 9})
        assert r.status_code == 422  # the client cannot send an age
        # A four-year-old: the child option is not offered, no choice screen, the parent answers.
        assert state["answerer"] == {
            "value": None,
            "required": False,
            "options": ["parent"],
            "age_band": "none",
            "age_source": "appointment",
            "can_switch": False,
        }
        assert [p for _, p in await events(app, sid, "appointment_bound")] == [
            {"age_years": 4, "source": "appointment"}
        ]
        state = await tell(client, sid)
        assert state["answerer"]["value"] == "parent"
        assert [p["reason"] for _, p in await events(app, sid, "answerer_set")] == ["auto"]


# --- red flags ----------------------------------------------------------------------------------------


async def test_a_red_flag_stops_every_reward_and_the_red_core_addresses_the_parent(
    gate_app, staff_headers, raw_dsn
):
    await setting(raw_dsn, child__mode_enabled=True)
    app = gate_app()
    overlay = approve_wording(app)
    pack = app.state.services.registry.pack("pediatri")
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers)
        assert (await bind_age(app, client, sid, 8))["answerer"]["age_band"] == "playful"
        assert (await choose(client, sid, "child")).status_code == 200
        state = await tell(client, sid)
        state, _ = await walk(client, sid, state, until="child_breathing_difficulty")
        q = state["question"]
        assert q["text_tr"] == overlay.items["child_breathing_difficulty"].child_tr
        assert q["decoration"] == {
            "topic": None,
            "emoji": None,
            "reward": "none",
            "mascot_expression": "care",
        }
        assert state["presentation"]["child_mode"] == "playful" and state["presentation"]["celebrate"] is True
        # Playful: celebrations at full with the child cheer clip (owner decision 80).
        assert (state["presentation"]["celebration_level"], state["presentation"]["cheer_expression"]) == (
            "full",
            "clap",
        )
        body = {"item_id": q["item_id"], "value": "yes", "mode": "typed", "client_ts": "rb47-red"}
        r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
        assert r.status_code == 200, r.text
        state = r.json()
        assert state["screen"] in ("red_core", "red")
        # RED: adult presentation, nothing playful, the signed script.
        assert state["presentation"] == {
            "child_mode": "off",
            "audience": "parent",
            "voice_rate": None,
            "celebrate": False,
            "celebration_level": None,
            "cheer_expression": None,
            "narrative_prompt_tr": None,
            "narrative_help_tr": None,
        }
        assert state["red"]["text_tr"] == pack.red_scripts["s_red_child"]
        signed = {c.text_tr for c in pack.clips.values()}
        drafts = {e.child_tr for e in overlay.items.values()}
        while state["screen"] == "red_core":
            core = state["question"]
            assert core["audience"] == "parent" and core["decoration"] is None
            assert core["text_tr"] in signed or core["text_tr"] in {
                e.parent_tr for e in overlay.items.values()
            }
            assert core["text_tr"] not in drafts
            body = {
                "item_id": core["item_id"],
                "value": default(core),
                "mode": "typed",
                "client_ts": core["item_id"],
            }
            if core["kind"] == "free_text":
                body["text"] = "Yok."
            r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
            assert r.status_code == 200, r.text
            state = r.json()
        assert state["screen"] == "red" and state["presentation"]["celebrate"] is False


async def test_an_unknown_red_flag_answer_also_stops_the_rewards(gate_app, staff_headers, raw_dsn):
    await setting(raw_dsn, child__mode_enabled=True)
    app = gate_app()
    approve_wording(app)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers)
        await bind_age(app, client, sid, 9)
        assert (await choose(client, sid, "child")).status_code == 200
        state = await tell(client, sid)
        state, _ = await walk(client, sid, state, until="child_lethargy")
        assert state["presentation"]["celebrate"] is True
        body = {"item_id": "child_lethargy", "value": "unknown", "mode": "typed", "client_ts": "rb47-unk"}
        state = (await client.post(f"/api/v1/sessions/{sid}/answers", json=body)).json()
        assert state["screen"] == "question"
        assert (
            state["presentation"]["child_mode"] == "playful" and state["presentation"]["celebrate"] is False
        )
        assert (state["presentation"]["celebration_level"], state["presentation"]["cheer_expression"]) == (
            "off",
            None,
        )


@pytest.mark.parametrize(
    ("stored", "level", "cheer"),
    [(None, "full", "clap"), ("off", "off", None), ("subtle", "full", "clap"), (7, "full", "clap")],
)
async def test_the_celebrations_setting_is_read_defensively(
    gate_app, staff_headers, raw_dsn, monkeypatch, stored, level, cheer
):
    """``celebrations.level`` belongs to the adult stage layer and may be absent from this registry
    (``None``): a site that set ``off`` is obeyed, any other value leaves the child's own level
    (playful: full, with the clap)."""
    from onvizit_api import answerer as answerer_view
    from onvizit_api import settings_store

    real = settings_store.snapshot

    async def with_level(db, overlay=None):
        snap = await real(db, overlay)
        if stored is not None:
            snap.values["celebrations.level"] = stored
        return snap

    monkeypatch.setattr(answerer_view.settings_store, "snapshot", with_level)
    await setting(raw_dsn, child__mode_enabled=True)
    app = gate_app()
    approve_wording(app)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers)
        await bind_age(app, client, sid, 8)
        assert (await choose(client, sid, "child")).status_code == 200
        presentation = (await tell(client, sid))["presentation"]
        assert presentation["child_mode"] == "playful"
        assert (presentation["celebration_level"], presentation["cheer_expression"]) == (level, cheer)
        assert presentation["celebrate"] is (level != "off")


# --- switch, child-reported marks, parent check -------------------------------------------------------


async def test_switch_child_reported_marks_and_parent_check(gate_app, staff_headers, raw_dsn):
    await setting(raw_dsn, child__mode_enabled=True)
    app = gate_app()
    approve_wording(app)
    pack = app.state.services.registry.pack("pediatri")
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers)
        assert (await choose(client, sid, "child")).status_code == 200
        state = await tell(client, sid)
        answers = {"age_years": 9, "allergies": "yes", "allergy_list": "Fıstık"}
        state, asked = await walk(client, sid, state, answers, until=lambda done: "current_medicines" in done)
        # The child gets stuck: the parent takes over from the menu.
        stuck = state["question"]["item_id"]
        r = await choose(client, sid, "parent", "menu")
        assert r.status_code == 200, r.text
        state = r.json()
        assert state["answerer"]["value"] == "parent" and state["presentation"]["child_mode"] == "off"
        assert state["question"]["item_id"] == stuck  # the same question, now in the parent's words
        assert state["question"]["text_tr"] in {c.text_tr for c in pack.clips.values()}
        assert state["question"]["audience"] == "parent" and state["question"]["decoration"] is None
        state, later = await walk(client, sid, state)
        assert state["screen"] == "summary"
        assert [(p["answerer"], p["reason"]) for _, p in await events(app, sid, "answerer_set")] == [
            ("child", "start"),
            ("parent", "menu"),
        ]
        by_child = {q["item_id"] for q in asked}
        by_parent = {q["item_id"] for q in later}
        # The list the parent gave also settles its yes/no: that answer is the parent's now.
        assert "allergy_list" in by_parent
        expected = state["parent_check"]["item_ids"]
        assert state["parent_check"]["required"] is True
        assert {"severe_bleeding", "child_lethargy", "child_fever", "current_medicines"} <= set(expected)
        assert set(expected) <= by_child and not set(expected) & by_parent and "allergies" not in expected
        assert all(
            pack.items[i].red_flag or pack.items[i].section == "medications" or i == "child_fever"
            for i in expected
        )
        assert expected == [i for i in pack.item_order if i in expected]  # pack order

        staff = (await client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)).json()
        rows = {i["item_id"]: i for s in staff["sections"] for i in s["items"]}
        marked = {r["item_id"] for r in staff["child_reported"]}
        assert set(expected) <= marked and "age_years" in marked and "severity" in marked  # numbers too
        assert not marked & by_parent and "cough" not in marked
        assert rows["current_medicines"]["value_tr"].endswith("(çocuk bildirdi)")
        assert rows["current_medicines"]["reported_by"] == "child"
        assert all("reported_by" not in rows[i] for i in by_parent if i in rows)
        assert staff["child_reported_tr"].startswith("Çocuk bildirdi: ")
        assert all(not r["confirmed_by_parent"] for r in staff["child_reported"])
        assert staff["answerer"] == "parent" and len(staff["answerer_log"]) == 2
        # The patient's own summary carries no mark: it is their signed text.
        summary = (await client.get(f"/api/v1/sessions/{sid}/summary")).json()
        assert "çocuk bildirdi" not in json.dumps(summary, ensure_ascii=False)

        # Approving waits for the parent.
        approve = {"section_ids": "all", "document_hash": summary["document_hash"]}
        r = await client.post(f"/api/v1/sessions/{sid}/summary/approve", json=approve)
        assert r.status_code == 409 and r.json()["error"]["code"] == "parent_check_required"
        # The parent corrects one answer through the summary's own edit path ...
        edit = {"item_id": "child_dehydration", "value": "unknown"}
        r = await client.post(f"/api/v1/sessions/{sid}/summary/edits", json=edit)
        assert r.status_code == 200, r.text
        state = (await client.get(f"/api/v1/sessions/{sid}/state")).json()
        left = state["parent_check"]["item_ids"]
        assert left == [
            i for i in expected if i != "child_dehydration"
        ]  # corrected by the parent: theirs now
        # ... and confirms the rest as it stands.
        r = await client.post(f"/api/v1/sessions/{sid}/parent-check")
        assert r.status_code == 200, r.text
        assert r.json()["parent_check"] == {"required": False, "item_ids": []}
        confirmed = [p for _, p in await events(app, sid, "parent_check_confirmed")]
        assert len(confirmed) == 1 and confirmed[0]["by"] == "parent" and confirmed[0]["item_ids"]
        staff = (await client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)).json()
        assert all(
            r["confirmed_by_parent"]
            for r in staff["child_reported"]
            if r["item_id"] in confirmed[0]["item_ids"]
        )
        assert "ebeveyn onayladı" in staff["child_reported_tr"]
        summary = (await client.get(f"/api/v1/sessions/{sid}/summary")).json()
        approve = {"section_ids": "all", "document_hash": summary["document_hash"]}
        r = await client.post(f"/api/v1/sessions/{sid}/summary/approve", json=approve)
        assert r.status_code == 200, r.text


async def test_the_parent_check_at_the_end_makes_the_parent_the_answerer(gate_app, staff_headers, raw_dsn):
    await setting(raw_dsn, child__mode_enabled=True)
    app = gate_app()
    approve_wording(app)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers)
        assert (await choose(client, sid, "child")).status_code == 200
        state, _ = await walk(client, sid, await tell(client, sid), {"age_years": 10})
        assert state["screen"] == "summary" and state["parent_check"]["required"] is True
        assert state["presentation"]["child_mode"] == "playful"
        r = await client.post(f"/api/v1/sessions/{sid}/parent-check")
        assert r.status_code == 200, r.text
        state = r.json()
        assert state["answerer"]["value"] == "parent" and state["parent_check"]["required"] is False
        assert [(p["answerer"], p["reason"]) for _, p in await events(app, sid, "answerer_set")] == [
            ("child", "start"),
            ("parent", "parent_check"),
        ]


async def test_without_confirm_with_parent_there_is_no_check(gate_app, staff_headers, raw_dsn):
    await setting(raw_dsn, child__mode_enabled=True, child__confirm_with_parent=False)
    app = gate_app()
    approve_wording(app)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers)
        assert (await choose(client, sid, "child")).status_code == 200
        state, _ = await walk(client, sid, await tell(client, sid), {"age_years": 10})
        assert state["screen"] == "summary" and state["parent_check"] is None
        summary = (await client.get(f"/api/v1/sessions/{sid}/summary")).json()
        approve = {"section_ids": "all", "document_hash": summary["document_hash"]}
        assert (await client.post(f"/api/v1/sessions/{sid}/summary/approve", json=approve)).status_code == 200
        # The marks for the doctor stay.
        staff = (await client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)).json()
        assert staff["child_reported"]
