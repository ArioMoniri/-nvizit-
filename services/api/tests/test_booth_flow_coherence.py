"""Issue #424 (the pod, model wired: "no flow, it seems to ask random questions"): through the booth, a model
lane only reorders the block the rules' order is in, a block that fell back to the rules keeps them, the
rank plan a block began with orders it to its end, and the planner adds only the told complaint's
questions. The sequence measures over the three fake-lane modes are in packages/protocols
(tests/test_flow_coherence.py)."""

# ruff: noqa: F811 (the fixture imported from test_rank_planner)
from __future__ import annotations

import uuid
from typing import Any

import pytest

from tests.test_narrative_first import at_narrative, fact, presented_payloads, safe_value, say
from tests.test_rank_planner import make_real_app  # noqa: F401 - the fixture

protocols = pytest.importorskip("onvizit_protocols")
pytestmark = pytest.mark.integration


async def events_of(app, sid: str, type_: str) -> list[dict[str, Any]]:
    from sqlalchemy import select

    from onvizit_api.models import Event

    async with app.state.services.sessionmaker() as db:
        rows = await db.execute(
            select(Event.payload)
            .where(Event.session_id == uuid.UUID(sid), Event.type == type_)
            .order_by(Event.seq)
        )
        return list(rows.scalars())


async def chest_pain_questions(client, staff_headers, inference) -> tuple[str, dict[str, Any]]:
    from tests.conftest import client_for  # noqa: F401 - the caller holds the client

    sid = await at_narrative(client, staff_headers, "kardiyoloji")
    inference.extract_facts = [fact("chest_pain_present", "yes")]
    state = (await say(client, sid, text="Göğsümde ağrı var.", done=True)).json()
    if state["screen"] == "confirm":
        decisions = [{"fact_id": f["fact_id"], "decision": "confirm"} for f in state["pending_confirmations"]]
        state = (
            await client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
        ).json()
    assert state["screen"] == "question"
    return sid, state


async def test_the_planner_adds_only_the_told_complaints_questions(make_real_app, staff_headers, inference):
    from onvizit_protocols.flow import plan_scope

    from tests.conftest import client_for

    pack = protocols.PackRegistry.load(protocols_packs()).pack("kardiyoloji")
    scope = plan_scope(pack, {"chest_pain_present"})
    in_scope = sorted(scope)
    # A headache red flag and an abdominal question in a chest pain visit: another complaint's questions.
    inference.plan_items = ["ha_thunderclap", "abd_faint", *in_scope[:2]]
    app = make_real_app()
    async with client_for(app) as client:
        sid, state = await chest_pain_questions(client, staff_headers, inference)
        for n in range(40):
            if state["screen"] != "question":
                break
            q = state["question"]
            r = await client.post(
                f"/api/v1/sessions/{sid}/answers",
                json={"item_id": q["item_id"], "value": safe_value(q), "mode": "typed", "client_ts": f"t{n}"},
            )
            assert r.status_code == 200, r.text
            state = r.json()
    body = next(b for p, b in inference.calls if p == "/internal/plan")
    told = set(body["context"]["told_items"])
    assert "chest_pain_present" in told
    offered = {c["item_id"] for c in body["catalogue"]}
    assert offered <= plan_scope(pack, told) and offered & scope
    other = {i for i, it in pack.items.items() if str(it.module or "").startswith(("ha_", "abd_"))}
    assert not offered & other  # never another complaint's questions
    added = [i for e in await events_of(app, sid, "plan_merged") for i in e["added"]]
    assert set(added) <= plan_scope(pack, told) and not set(added) & other
    asked = {p["item_id"] for p in await presented_payloads(app, sid)}
    assert not {"ha_thunderclap", "abd_faint"} & asked


async def test_nothing_told_with_a_module_means_no_planner_call(make_real_app, staff_headers, inference):
    from tests.conftest import client_for

    inference.plan_items = ["ha_thunderclap"]
    inference.extract_facts = []
    app = make_real_app()
    async with client_for(app) as client:
        sid = await at_narrative(client, staff_headers, "kardiyoloji")
        state = (await say(client, sid, text="Kontrole geldim.", done=True)).json()
        if state["screen"] == "confirm":
            decisions = [
                {"fact_id": f["fact_id"], "decision": "confirm"} for f in state["pending_confirmations"]
            ]
            await client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
    assert not any(p == "/internal/plan" for p, _ in inference.calls)
    assert not await events_of(app, sid, "plan_merged")


async def test_a_ranker_cut_mid_block_keeps_the_rules_order_to_the_blocks_end(
    make_real_app, staff_headers, inference
):
    """The live ranker answers, then is cut (503) on one step: the rest of that block is the rules' order,
    even once the ranker answers again; a new block is the model's again."""
    from onvizit_protocols.flow import MODEL_CHOOSERS, block_key

    from tests.conftest import client_for

    pack = protocols.PackRegistry.load(protocols_packs()).pack("kardiyoloji")
    app = make_real_app()

    def key(item: str) -> tuple[bool, str, str]:
        it = pack.items[item]
        return (bool(it.red_flag or it.tier == "T0"), *block_key(pack, item)[1:])

    async with client_for(app) as client:
        sid, state = await chest_pain_questions(client, staff_headers, inference)
        for n in range(40):
            if state["screen"] != "question":
                break
            inference.rank_status = 503 if n % 2 else 200  # cut on alternate steps
            q = state["question"]
            r = await client.post(
                f"/api/v1/sessions/{sid}/answers",
                json={"item_id": q["item_id"], "value": safe_value(q), "mode": "typed", "client_ts": f"c{n}"},
            )
            assert r.status_code == 200, r.text
            state = r.json()
    presented = await presented_payloads(app, sid)
    assert any(p["chosen_by"] == "ranker" for p in presented), "the ranker was used"
    for before, after in zip(presented, presented[1:], strict=False):
        if key(before["item_id"]) == key(after["item_id"]) and before["chosen_by"] not in MODEL_CHOOSERS:
            # The block fell back to the rules once: never handed back to the model mid-block.
            assert after["chosen_by"] not in MODEL_CHOOSERS, (before, after)


def test_a_rank_plan_is_pinned_to_its_block():
    from onvizit_api.rank_planner import Plan, RankPlanner

    planner = RankPlanner(max_sessions=1)
    one, two = uuid.uuid4(), uuid.uuid4()
    plan = Plan(seq=3, hash="h3", run_id="r", hypotheses=[], scores=[])
    planner.pin(one, (0, "cp_ddx"), plan)
    assert planner.pinned(one, (0, "cp_ddx")) is plan
    assert planner.pinned(one, (1, "cp_ddx")) is None  # another block: no pin
    planner.pin(two, (0, "cp_ddx"), plan)  # bounded: the oldest session's pin goes
    assert planner.pinned(one, (0, "cp_ddx")) is None
    planner.forget(two)
    assert planner.pinned(two, (0, "cp_ddx")) is None


def protocols_packs():
    from pathlib import Path

    return Path(__file__).resolve().parents[3] / "content" / "packs"


async def test_a_reply_reading_cut_at_the_budget_leaves_no_time_for_the_ranker(pod_factory):
    """The kit 3f pod smoke (ranker on, 20 s model): /answers took 4.2-4.4 s when the reply's reading was
    cut at the budget (about 3.2 s) and the live ranker then took its own 800 ms. The ranker only gets
    what the request's budget still leaves; with nothing left, the rules choose the next question.
    On the train, owner decision 213: this reply names a red flag (waking at night), so its reading is
    waited for, past the budget; the ranker after it still gets only what is left (nothing: the rules)."""
    import time

    from onvizit_devtools.identities import IdentityGenerator

    from tests.pod import PodInference, case

    inference = PodInference()
    one = case(IdentityGenerator(seed=2242), "ortopedi", age=46, sex="F")
    pod = pod_factory(one, inference=inference)
    sid, state = await pod.begin(one.person.tc)
    state = await pod.narrate(sid, "üç gündür sağ dizim ağrıyor")
    for n in range(20):
        if state["screen"] != "question" or state["question"]["kind"] == "yes_no":
            break
        q = state["question"]
        body = {"item_id": q["item_id"], "value": safe_value(q), "mode": "typed", "client_ts": f"a{n}"}
        r = await pod.client.post(f"/api/v1/sessions/{sid}/answers", json=body)
        assert r.status_code == 200, r.text
        state = r.json()
    q = state["question"]
    assert state["screen"] == "question" and q["kind"] == "yes_no", q
    inference.extract_delay_s = 5.0  # past the 3.5 s budget: decision 213 waits for it
    inference.rank_delay_s = 0.7  # a ranker that would use its whole 800 ms
    ranks = inference.paths().count("/internal/rank")
    started = time.monotonic()
    r = await pod.client.post(
        f"/api/v1/sessions/{sid}/answers",
        json={
            "item_id": q["item_id"],
            "value": safe_value(q),
            "mode": "typed",
            "client_ts": "b1",
            "text": "hayır ama geceleri de uykumdan uyandırıyor",
        },
    )
    took = time.monotonic() - started
    assert r.status_code == 200, r.text
    # The ranker never waits its own 800 ms past the budget the cut reading already spent.
    later = [body for path, body in inference.calls if path == "/internal/rank"][ranks:]
    assert all(body["deadline_ms"] < 800 for body in later), [body["deadline_ms"] for body in later]
    # decision 213: the red-flag reply's reading was waited for (5 s), and no full ranker wait came after it
    assert 5.0 <= took < 5.7, took


async def test_the_ranker_gets_only_what_the_budget_leaves():
    import time
    from types import SimpleNamespace

    from onvizit_api.booth_service import BoothService, Loaded

    async def budget() -> int:
        return 3500

    booth = BoothService.__new__(BoothService)
    booth.s = SimpleNamespace(inference=SimpleNamespace(interactive_budget_ms=budget))
    fresh = Loaded(uuid.uuid4(), [], None)
    assert 3000 < (await booth._rank_left_ms(fresh) or 0) <= 3200
    late = Loaded(uuid.uuid4(), [], None)
    late.started = time.monotonic() - 3.1
    assert await booth._rank_left_ms(late) == 0  # under 100 ms left: the rules choose
    story = Loaded(uuid.uuid4(), [], None)
    story.story = True
    assert await booth._rank_left_ms(story) is None  # POST /narrative: no budget (decision 159)


def test_a_newer_plan_takes_a_block_only_when_the_pinned_plan_scores_nothing_left(monkeypatch):
    """e22d0046 (#424): inside a block the pinned plan is used while it scores what is left; a newer
    plan never takes the block mid-way. Only when the pinned plan scores nothing left does the newer
    plan order the rest of the block (and is pinned to it)."""
    from types import SimpleNamespace

    from onvizit_api import booth_service
    from onvizit_api.rank_planner import Plan, RankPlanner

    block = (0, "cp_ddx")
    monkeypatch.setattr(
        booth_service,
        "flow_order",
        SimpleNamespace(current_block=lambda pack, state: block, block_run=lambda pack, state: True),
    )
    monkeypatch.setattr(booth_service, "plan_applies", lambda plan, events, eligible: True)
    planner = RankPlanner(max_sessions=4)
    sid = uuid.uuid4()
    fake = SimpleNamespace(
        s=SimpleNamespace(settings=SimpleNamespace(rank_planner=True), rank_plans=planner),
        compiled_pack=lambda loaded: object(),
    )
    loaded = SimpleNamespace(session_id=sid, state={}, events=[])
    pinned = Plan(
        seq=3,
        hash="h3",
        run_id="pinned",
        hypotheses=[],
        scores=[{"item_id": "a", "value": 0.9, "discriminates": [0]}],
    )
    newer = Plan(
        seq=5,
        hash="h5",
        run_id="newer",
        hypotheses=[],
        scores=[
            {"item_id": "a", "value": 0.1, "discriminates": [0]},
            {"item_id": "b", "value": 0.95, "discriminates": [0]},
        ],
    )
    planner.pin(sid, block, pinned)
    planner._put(sid, newer)

    def pick(slice_ids):
        out = booth_service.BoothService.planned_pick(fake, loaded, slice_ids, slice_ids)
        return out and out[:2]

    # The pinned plan still scores "a": it decides, though the newer plan ranks "b" higher.
    assert pick(["a", "b"]) == ("a", "pinned")
    assert planner.pinned(sid, block) is pinned
    # The pinned plan scores none of what is left: the newer plan takes the rest of the block.
    assert pick(["b"]) == ("b", "newer")
    assert planner.pinned(sid, block) is newer
