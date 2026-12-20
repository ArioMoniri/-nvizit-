"""RB-22 over the API: the follow prompts in order (owner decision 111: the story, prompt 1, the complaint's
red-flag questions, then prompt 2 in the story opened again), skipped when the story already told their
covers, logged with the turn that answers them, and off until signed (the signed overlay here is a test
one)."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest

from tests.conftest import client_for, make_settings
from tests.stubs import network
from tests.test_narrative_first import at_narrative, fact, safe_value, say

protocols = pytest.importorskip("onvizit_protocols")
pytestmark = pytest.mark.integration
PACKS = Path(__file__).resolve().parents[3] / "content" / "packs"
OVERLAYS = PACKS.parent / "overlays"


def _registry(signed: bool) -> object:
    from onvizit_protocols import open_prompts as op

    registry = protocols.PackRegistry.load(PACKS)
    if signed:
        doc = op.load_follow_prompts(OVERLAYS / op.FOLLOW_PROMPTS_FILE)
        assert doc is not None
        doc = doc.model_copy(
            update={
                "approved": True,
                "signoff": op.RoleSignOff(role="clinician", at=dt.date(2026, 12, 20), decision=99),
                "approved_sha256": op.follow_sha256(doc),
                "follow": op.FollowSwitch(enabled=True),
            }
        )
        registry.use_open_prompts(op.load_open_prompts(OVERLAYS / op.OPEN_PROMPTS_FILE), doc)
    return registry


async def _app(db_url, tmp_path, issuer, inference, signed: bool):
    from onvizit_api.app import create_app

    registry = _registry(signed)
    net = network(issuer, inference)
    app = create_app(
        make_settings(db_url, tmp_path, packs_dir=str(PACKS), decision_model=False),
        engine=protocols.SessionEngine(registry),
        registry=registry,
        http_client=net,
        telemetry=False,
    )
    return app, net


@pytest.fixture
async def followed_app(db_url, tmp_path, issuer, inference):
    app, net = await _app(db_url, tmp_path, issuer, inference, signed=True)
    yield app
    await app.state.services.db_engine.dispose()
    await net.aclose()


@pytest.fixture
async def shipped_app(db_url, tmp_path, issuer, inference):
    app, net = await _app(db_url, tmp_path, issuer, inference, signed=False)
    yield app
    await app.state.services.db_engine.dispose()
    await net.aclose()


async def _answer_until_story(client, sid: str, state: dict, registry) -> tuple[dict, list[str]]:
    """Answer each question "no" or its first option until the story opens again (or the questions end)."""
    asked: list[str] = []
    while state["screen"] == "question":
        assert len(asked) < 80
        q = state["question"]
        asked.append(q["item_id"])
        body = {
            "item_id": q["item_id"],
            "value": safe_value(q),
            "mode": "typed",
            "client_ts": f"f{len(asked)}",
        }
        r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
        assert r.status_code == 200, r.text
        state = r.json()
    return state, asked


async def test_story_prompt_one_red_flags_then_prompt_two(followed_app, staff_headers, inference):
    registry = followed_app.state.services.registry
    pack = registry.pack("dahiliye")
    async with client_for(followed_app) as client:
        sid = await at_narrative(client, staff_headers, dept="dahiliye")
        inference.extract_facts = [fact("chief_complaint", "Halsizlik")]
        n = (await say(client, sid, text="Halsizlik.")).json()["narrative"]
        assert n["open"] and n["follow_prompt"]["n"] == 1
        assert n["follow_prompt"]["text_tr"].startswith("Şikâyetiniz başladığından beri")
        inference.extract_facts = []
        n = (await say(client, sid, text="Bilmiyorum.")).json()["narrative"]
        assert n["follow_prompt"] is None  # prompt 2 waits for the red flags
        state = (await say(client, sid, done=True)).json()
        state, asked = await _answer_until_story(client, sid, state, registry)
        assert state["screen"] == "narrative" and state["narrative"]["follow_prompt"]["n"] == 2
        red = [i for i in asked if pack.items[i].red_flag]
        assert red  # the complaint's red-flag questions came before prompt 2
        assert state["narrative"]["follow_prompt"]["text_tr"].startswith("Bilinen bir hastalığınız")
        n = (await say(client, sid, text="Yok.")).json()["narrative"]
        assert n["follow_prompt"] is None


async def test_a_story_that_told_the_course_skips_prompt_one(followed_app, staff_headers, inference):
    async with client_for(followed_app) as client:
        sid = await at_narrative(client, staff_headers, dept="dahiliye")
        inference.extract_facts = [fact("chief_complaint", "Halsizlik"), fact("severity", 6)]
        state = (await say(client, sid, text="Üç gündür halsizim, çok kötü, ona altı veririm.")).json()
        assert state["narrative"]["follow_prompt"] is None  # prompt 1 told; prompt 2 after the red flags


async def test_the_shipped_signed_prompts_ask_prompt_1_when_the_story_leaves_it_untold(
    shipped_app, staff_headers, inference
):
    """Owner decision 111: the shipped follow prompts are signed and on; prompt 1 follows a bare story."""
    async with client_for(shipped_app) as client:
        sid = await at_narrative(client, staff_headers, dept="dahiliye")
        inference.extract_facts = [fact("chief_complaint", "Halsizlik")]
        n = (await say(client, sid, text="Halsizlik.")).json()["narrative"]
        assert n["open"] and n["follow_prompt"] is not None
        assert n["follow_prompt"]["text_tr"].startswith("Şikâyetiniz başladığından beri")
