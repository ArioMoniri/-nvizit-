"""RB-22 over the API: the signed follow prompts after the first story turn, in order, skipped when the
story already told their covers, logged with the turn that answers them, and off until signed."""

from __future__ import annotations

import datetime as dt
from pathlib import Path

import pytest

from tests.conftest import client_for, make_settings
from tests.stubs import network
from tests.test_narrative_first import at_narrative, fact, say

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


async def test_a_one_word_story_gets_both_follow_prompts_in_order(followed_app, staff_headers, inference):
    async with client_for(followed_app) as client:
        sid = await at_narrative(client, staff_headers, dept="dahiliye")
        inference.extract_facts = [fact("chief_complaint", "Halsizlik")]
        n = (await say(client, sid, text="Halsizlik.")).json()["narrative"]
        assert n["open"] and n["follow_prompt"]["n"] == 1
        assert n["follow_prompt"]["text_tr"].startswith("Şikâyetiniz başladığından beri")
        inference.extract_facts = []
        n = (await say(client, sid, text="Bilmiyorum.")).json()["narrative"]
        assert n["follow_prompt"]["n"] == 2  # the turn answered prompt 1: the engine moved on
        n = (await say(client, sid, text="Bilmiyorum.")).json()["narrative"]
        assert n["follow_prompt"] is None  # the normal flow ("anything else?", then the questions)


async def test_a_story_that_told_the_course_skips_prompt_one(followed_app, staff_headers, inference):
    async with client_for(followed_app) as client:
        sid = await at_narrative(client, staff_headers, dept="dahiliye")
        inference.extract_facts = [fact("chief_complaint", "Halsizlik"), fact("severity", 6)]
        state = (await say(client, sid, text="Üç gündür halsizim, çok kötü, ona altı veririm.")).json()
        assert state["narrative"]["follow_prompt"]["n"] == 2


async def test_the_shipped_draft_offers_no_follow_prompt(shipped_app, staff_headers, inference):
    async with client_for(shipped_app) as client:
        sid = await at_narrative(client, staff_headers, dept="dahiliye")
        inference.extract_facts = [fact("chief_complaint", "Halsizlik")]
        n = (await say(client, sid, text="Halsizlik.")).json()["narrative"]
        assert n["open"] and n["follow_prompt"] is None
