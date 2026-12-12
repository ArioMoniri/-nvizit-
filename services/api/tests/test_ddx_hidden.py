"""The DDx scorer over the API (pack revision 11, owner decision 2026-12-12): on by default, it picks
targeted questions from the signed question bank, and nothing it holds in mind (the differential, a
score, a feature) reaches the patient, staff, the API, logs or metrics. The session records only the
pick with the scorer's model and the signed weights' hash (P15)."""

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

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[3]
WEIGHTS = ROOT / "content" / "ddx" / "weights.yaml"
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
            if len(d.id) >= 6 and d.id != "stable_angina":  # the decision table's own id (staff trace)
                out.add(d.id)
        out.update(f.id for f in cs.features)
    return out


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
    app = gate_app()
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
