"""The DDx scorer over the API (pack revision 11, owner decision 2026-12-12): on by default, it picks
targeted questions from the signed question bank, and nothing it holds in mind (the differential, a
score, a feature) reaches the patient, staff, the API, logs or metrics. The session records only the
pick with the scorer's model and the signed weights' hash (P15). The same holds for the decision model and
the ranker plan: their hypotheses stay in memory, the stored trace is the model and table reference only.
"""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path
from typing import Any

import pytest

from tests.conftest import client_for
from tests.test_confirm_redflag import safe_value
from tests.test_decision_gate import at_narrative, events, fact, gate_app, say  # noqa: F401

protocols = pytest.importorskip("onvizit_protocols")
from onvizit_protocols import ddx  # noqa: E402
from onvizit_protocols.decision_model import load_tables  # noqa: E402
from onvizit_protocols.frontier import HISTORY_BLOCK  # noqa: E402

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[3]
WEIGHTS = ROOT / "content" / "ddx" / "weights.yaml"
TABLES = ROOT / "content" / "decision"
PLAN_SECRETS = ["gizli hipotez", "ikinci olasılık"]  # the stub planner's hypotheses
STORY = "göğsümde yokuş çıkarken sıkışma oluyor, birkaç aydır, dinlenince geçiyor"
PAYLOAD_KEYS = {"item_id", "chosen_by", "run_id", "ddx", "decision_trace"}


def hidden_words() -> set[str]:
    """What the scorer holds in mind: differential names and feature ids, and differential ids long
    enough not to occur by chance in other text."""
    model = ddx.load_model(WEIGHTS)
    out: set[str] = set()
    for cs in model.sets:
        for d in cs.differentials:
            out.add(d.name)
            if len(d.id) >= 6:
                out.add(d.id)
        out.update(f.id for f in cs.features)
    return out | decision_hypotheses()


def ordinary_text() -> str:
    """Words the booth uses for its own reasons (item ids and pack texts, the server's fixed strings,
    UI phrases): a hypothesis id or alias that is also one of these ("hypertension", "kontrol") cannot
    tell a leak apart."""
    parts = [p.read_text(encoding="utf-8") for p in (ROOT / "content" / "packs").glob("*.yaml")]
    parts += [p.read_text(encoding="utf-8") for p in (ROOT / "content" / "lexicon").glob("*.yaml")]
    parts += [p.read_text(encoding="utf-8") for p in (ROOT / "content" / "phrases").glob("*.yaml")]
    parts += [p.read_text(encoding="utf-8") for p in (ROOT / "services" / "api" / "src").rglob("*.py")]
    return "\n".join(parts).lower()


def decision_hypotheses() -> set[str]:
    """The kardiyoloji decision table's hypotheses: ids and aliases (diagnosis names) long enough not to
    occur by chance and not words the booth uses for its own reasons."""
    table = load_tables(TABLES)["kardiyoloji"]
    out: set[str] = set()
    for h in table.hypotheses:
        out.update(w for w in (h.id, *h.aliases) if len(w) >= 6)
    ordinary = ordinary_text()
    return {w for w in out if w.lower() not in ordinary}


async def walk(client, sid: str, state: dict[str, Any], seen: list[str]) -> dict[str, Any]:
    n = 0
    while state["screen"] == "question":
        n += 1
        assert n < 90
        q = state["question"]
        value = "yes" if q["item_id"] == "chest_pain_present" else safe_value(q)
        body = {"item_id": q["item_id"], "value": value, "mode": "typed", "client_ts": f"w{n}"}
        r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
        assert r.status_code == 200, r.text
        seen.append(r.text)
        state = r.json()
    return state


async def test_ddx_picks_are_recorded_with_the_weights_hash_and_nothing_else(
    gate_app,  # noqa: F811
    staff_headers,
    inference,
    caplog,
):
    caplog.set_level(logging.DEBUG)
    app = gate_app(ddx_told_checks=True)  # the early told checks too (off by default since lean confirm)
    seen: list[str] = []
    async with client_for(app) as client:
        sid = await at_narrative(client, staff_headers)
        inference.extract_facts = [fact("chest_pain_present", "yes"), fact("cp_trigger", "exertion")]
        state = await say(client, sid, text=STORY, done=True)
        seen.append(str(state))
        state = await walk(client, sid, state, seen)
        r = await client.get(f"/api/v1/sessions/{sid}/state")
        seen.append(r.text)
        for path in (f"/api/v1/sessions/{sid}/summary", f"/api/v1/sessions/{sid}/staff-summary"):
            r = await client.get(path, headers=staff_headers)
            if r.status_code == 200:
                seen.append(r.text)
        seen.append((await client.get("/metrics")).text)
    presented = [p for _, p in await events(app, sid, "question_presented")]
    picks = [p for p in presented if p["chosen_by"] == "ddx"]
    assert picks, [p["chosen_by"] for p in presented]
    sha = hashlib.sha256(WEIGHTS.read_bytes()).hexdigest()
    for p in picks:
        assert set(p) <= PAYLOAD_KEYS and "decision_trace" not in p
        assert p["ddx"] == {"model": ddx.MODEL, "weights_sha256": sha}
    # The scorer's mind never leaves it: not in any response, any event, any log line, metrics.
    every_event = str(await events(app, sid))
    text = "\n".join(seen) + every_event + caplog.text
    leaked = sorted(w for w in hidden_words() if w in text)
    assert not leaked
    assert "weights_sha256" not in "\n".join(seen)  # the hash is in the record only, never returned
    # The scorer's own steps carry an item id or a reason only (no differential).
    for _, p in await events(app, sid, "told_check_requested"):
        assert set(p) <= {"item_id", "ddx"}
        assert p.get("ddx", {"model": ddx.MODEL, "weights_sha256": sha}) == {
            "model": ddx.MODEL,
            "weights_sha256": sha,
        }
    stops = [p for _, p in await events(app, sid, "finish_early_requested")]
    assert all(p.get("reason") in {"ddx", "decision_model"} for p in stops)


async def walk_all(client, app, sid: str, staff_headers, state: dict[str, Any]) -> list[str]:
    seen = [str(state)]
    state = await walk(client, sid, state, seen)
    seen.append((await client.get(f"/api/v1/sessions/{sid}/state")).text)
    for path in (
        f"/api/v1/sessions/{sid}/summary",
        f"/api/v1/sessions/{sid}/staff-summary",
        f"/api/v1/sessions/{sid}/staff",
        f"/api/v1/sessions/{sid}/events",
    ):
        r = await client.get(path, headers=staff_headers)
        if r.status_code == 200:
            seen.append(r.text)
    seen.append((await client.get("/metrics")).text)
    return seen


@pytest.mark.parametrize("planner", [False, True])
async def test_the_decision_model_path_stores_no_hypothesis(
    gate_app,  # noqa: F811
    staff_headers,
    inference,
    caplog,
    planner,
):
    """The decision model (and the ranker plan feeding it) ranks hypotheses in memory: the stored trace
    is ``{model, table}`` for replay (P15), never a hypothesis, a score or a diagnosis name, in an event,
    a staff or ops view, the API or a log."""
    caplog.set_level(logging.DEBUG)
    app = gate_app(ddx_scorer=False, decision_model=True, rank_planner=planner)
    inference.rank_plan_hypotheses = ["stable angina", *PLAN_SECRETS]
    async with client_for(app) as client:
        sid = await at_narrative(client, staff_headers)
        inference.extract_facts = [fact("chest_pain_present", "yes"), fact("cp_trigger", "exertion")]
        state = await say(client, sid, text=STORY, done=True)
        await app.state.services.rank_plans.drain()
        seen = await walk_all(client, app, sid, staff_headers, state)
        await app.state.services.rank_plans.drain()
    presented = [p for _, p in await events(app, sid, "question_presented")]
    by_model = [p for p in presented if p["chosen_by"] == "decision_model"]
    assert by_model, [p["chosen_by"] for p in presented]
    for p in by_model:
        trace = p["decision_trace"]
        assert set(trace) == {"model", "table"} and trace["model"] == "decision.v1"
        assert trace["table"].startswith("kardiyoloji@")
    for p in presented:
        assert set(p.get("ranker_reasoning") or {}) <= {"source", "plan_seq"}
    text = "\n".join(seen) + str(await events(app, sid)) + caplog.text
    leaked = sorted(w for w in decision_hypotheses() | set(PLAN_SECRETS) if w in text)
    assert not leaked


async def test_with_the_flag_off_the_booth_orders_as_before(gate_app, staff_headers, inference):  # noqa: F811
    app = gate_app(ddx_scorer=False)
    assert app.state.services.ddx.model is None
    async with client_for(app) as client:
        sid = await at_narrative(client, staff_headers)
        inference.extract_facts = [fact("chest_pain_present", "yes")]
        state = await say(client, sid, text=STORY, done=True)
        await walk(client, sid, state, [])
    presented = [p for _, p in await events(app, sid, "question_presented")]
    assert presented and all(p["chosen_by"] != "ddx" and "ddx" not in p for p in presented)


async def test_weights_load_for_every_department(gate_app):  # noqa: F811
    """The signed weights fit every department pack ("follow the complaint"): the scorer is on."""
    app = gate_app()
    model = app.state.services.ddx.model
    assert model is not None and model.sha256 == hashlib.sha256(WEIGHTS.read_bytes()).hexdigest()


async def test_doctor_completed_items_are_never_asked_and_named_for_staff(
    gate_app,  # noqa: F811
    staff_headers,
    inference,
):
    """Pack revision 11, "shorten the core": the examination-page items are not asked; the staff handoff
    lists them as "Doktor tamamlar"; since pack revision 32 fall risk, smoking and alcohol are asked."""
    app = gate_app()
    async with client_for(app) as client:
        sid = await at_narrative(client, staff_headers)
        inference.extract_facts = [fact("chest_pain_present", "yes")]
        state = await say(client, sid, text=STORY, done=True)
        await walk(client, sid, state, [])
        r = await client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)
        assert r.status_code == 200, r.text
        rows = {e["item_id"]: e for e in r.json()["handoff"]["doctor_completes"]}
    presented = {p["item_id"] for _, p in await events(app, sid, "question_presented")}
    # Pack revision 23 (sign-off item H7): the family history is asked now (test_signoff_r23).
    assert "family_history" in presented and "family_history" not in rows
    for item in ("height_cm", "weight_kg", "blood_group"):
        assert item not in presented
        assert rows[item]["value_tr"] == "Doktor tamamlar" and rows[item]["status"] == "doctor_completes"
    # Pack revision 32 (decisions 140, 141): fall risk, smoking and alcohol are asked of every adult, last.
    for item in ("fall_risk", "smoking", "alcohol_use"):
        assert item in presented and item not in rows, item
    # The signed complaint budget. Pack revision 12: an item put to the patient as a check of the story's
    # fact is not a new question against it.
    told = {f["item_id"] for _, p in await events(app, sid, "facts_extracted") for f in p.get("facts", [])}
    # Pack revision 23: the family block is asked last, on top of the budget (``HISTORY_BLOCK``).
    assert len(presented - told - HISTORY_BLOCK) <= 25
