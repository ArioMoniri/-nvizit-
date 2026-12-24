"""Issue #424 (the pod, model wired: "no flow, it seems to ask random questions"): the model can't scramble
the question order.

Three visits (chest pain in kardiyoloji, headache in nöroloji, a child with fever in pediatri) run through
the real engine as the booth picks (the signed DDx scorer, then a model lane, then static order), with a
fake model lane that (a) answers every step with a plausible plan, (b) is cut at the budget on alternate
steps, (c) answers with a plausible but off-topic ranking. Measured against the rules-only sequence of the
same visit: blocks kept together (no more block switches, no block split more often), the told complaint
first, every red flag still asked, a red flag or T0 question never behind another while one is eligible,
and the same number of questions. The same runs with ``flow.model_slice`` left out show the scramble.
"""

from __future__ import annotations

import datetime as dt
import hashlib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from onvizit_protocols import PackRegistry, SessionEngine, flow
from onvizit_protocols import ddx as ddx_scorer

REPO = Path(__file__).resolve().parents[3]
REGISTRY = PackRegistry.load(REPO / "content" / "packs")
ENGINE = SessionEngine(REGISTRY)
DDX = ddx_scorer.load_model(ddx_scorer.default_weights_path(REPO / "content"))
T0 = dt.datetime(2026, 12, 10, 9, 0, 0, tzinfo=dt.UTC)

VISITS: dict[str, tuple[str, dict[str, Any], dict[str, Any]]] = {
    "chest_pain": (
        "kardiyoloji",
        {
            "chief_complaint": "merdiven çıkarken göğsüm sıkışıyor",
            "chest_pain_present": "yes",
            "cp_trigger": "exertion",
            "cp_relief_rest": "yes",
            "smoking": "current",
            "hypertension": "yes",
        },
        {"severity": 0, "age_years": 68, "sex": "erkek", "current_medicines": "yes"},
    ),
    "headache": (
        "noroloji",
        {
            "chief_complaint": "baş ağrısı",
            "headache_present": "yes",
            "headache_side": "yes",
            "aura_present": "yes",
            "aura_minutes": 20,
            "headache_frequency": "weekly",
        },
        {"severity": 3, "age_years": 29, "sex": "kadin", "current_medicines": "yes", "pain_present": "yes"},
    ),
    "child_fever": (
        "pediatri",
        {"chief_complaint": "ateş", "child_fever": "yes", "child_fever_max": 39},
        {"age_years": 4, "sex": "erkek", "severity": 4},
    ),
}


def _score(item: str, salt: str) -> float:
    return int(hashlib.sha256(f"{salt}:{item}".encode()).hexdigest()[:8], 16) / 0xFFFFFFFF


Lane = Callable[[int, list[str], Any], "str | None"]


def in_time(step: int, slice_ids: list[str], state: Any) -> str | None:
    """A plausible plan, every step in time: a fixed scoring of the items."""
    return max(slice_ids, key=lambda i: _score(i, "plan"))


def alternate(step: int, slice_ids: list[str], state: Any) -> str | None:
    """The same plan, cut at the interactive budget on every other step."""
    return None if step % 2 else in_time(step, slice_ids, state)


def off_topic(step: int, slice_ids: list[str], state: Any) -> str | None:
    """Plausible but off-topic: what was told least about first (the rest before the related)."""
    return max(slice_ids, key=lambda i: (state.precedence.get(i, 2), _score(i, "off")))


LANES: dict[str, Lane] = {"in_time": in_time, "alternate": alternate, "off_topic": off_topic}


class _Log:
    def __init__(self) -> None:
        self.events: list[dict[str, Any]] = []

    def add(self, type_: str, **fields: Any) -> None:
        at = T0 + dt.timedelta(seconds=5 * len(self.events))
        self.events.append({"type": type_, "seq": len(self.events) + 1, "at": at.isoformat(), **fields})


def _value(pack: Any, item_id: str, answers: dict[str, Any]) -> Any:
    if item_id in answers:
        return answers[item_id]
    item = pack.items[item_id]
    codes = [o.code for o in item.options]
    if item.kind == "yes_no":
        return "no"
    if item.kind == "single_choice":
        return "unknown" if item.allow_unknown else codes[0]
    if item.kind == "multi_choice":
        return ["none"] if "none" in codes else codes[:1]
    if item.kind == "free_text":
        return "yok"
    low = item.min if item.min is not None else 0
    high = item.max if item.max is not None else low + 10
    return int((low + high) // 2)


def run(visit: str, lane: Lane | None, *, coherent: bool = True) -> dict[str, Any]:
    """The booth's pick (``BoothService._pick_next``): the DDx scorer, else the model lane over
    ``flow.model_slice`` (over the engine's whole slice with ``coherent`` off), else static order."""
    department, facts, answers = VISITS[visit]
    pack = REGISTRY.pack(department)
    log = _Log()
    log.add("session_started", department_booked=department, language="tr")
    log.add("consent_given", scopes=["care"], terms_version="eval")
    log.add("department_set", code=department)
    log.add("narrative_submitted", text_ref="n1", source="typed", max_turns=4, time_cap_s=180)
    log.add(
        "facts_extracted",
        facts=[
            {"fact_id": f"f{n}", "item_id": i, "value": v, "spans": []}
            for n, (i, v) in enumerate(facts.items())
        ],
        yellow_review=[],
        text_ref="n1",
    )
    log.add("narrative_finished", reason="patient_done")
    answers = {**facts, **answers}
    asked: list[tuple[str, str]] = []
    head_order_kept = True
    for step in range(150):
        state = ENGINE.replay(log.events)
        if state.screen == "confirm":
            for f in state.pending_confirmations:
                log.add("fact_decided", fact_id=f["fact_id"], decision="confirm")
            continue
        if state.screen != "question":
            break
        ranked, via = ddx_scorer.choose(DDX, pack, state), "ddx"
        if ranked is None and lane is not None:
            slice_ids = (
                flow.model_slice(pack, state) if coherent else list(state.candidates or state.eligible)
            )
            ranked, via = (lane(step, slice_ids, state) if slice_ids else None), "ranker"
        item = ENGINE.choose_next(state, ranked)
        assert item is not None
        if any(state.precedence.get(i) == 0 for i in state.eligible) and state.precedence.get(item) != 0:
            head_order_kept = False
        chosen = via if ranked is not None and item == ranked else "static"
        log.add("question_presented", item_id=item, chosen_by=chosen)
        log.add("answer_recorded", item_id=item, value=_value(pack, item, answers))
        asked.append((item, chosen))
    else:
        pytest.fail("no stop")
    # The topic the patient sees: the module (or section), red flags and T0 questions apart from the rest.
    keys = [
        flow.block_key(pack, i)[2:] + (pack.items[i].red_flag or pack.items[i].tier == "T0",)
        for i, _ in asked
    ]
    switches = sum(1 for a, b in zip(keys, keys[1:], strict=False) if a != b)
    runs: dict[Any, int] = {}
    for n, k in enumerate(keys):
        if n == 0 or keys[n - 1] != k:
            runs[k] = runs.get(k, 0) + 1
    flips = 0  # inside one block run (``flow.block_key``, tier included): a model pick after a rules pick
    bkeys = [flow.block_key(pack, i)[1:] + keys[n][-1:] for n, (i, _) in enumerate(asked)]
    for n in range(1, len(asked)):
        same = bkeys[n] == bkeys[n - 1]
        if same and asked[n][1] == "ranker" and asked[n - 1][1] != "ranker":
            flips += 1
    return {
        "asked": [i for i, _ in asked],
        "choosers": [c for _, c in asked],
        "switches": switches,
        "split": sum(1 for v in runs.values() if v > 1),
        "flips": flips,
        "reds": [i for i, _ in asked if pack.items[i].red_flag],
        "head_order_kept": head_order_kept,
        "first": asked[0][0],
    }


RULES = {visit: run(visit, None) for visit in VISITS}


@pytest.mark.parametrize("mode", sorted(LANES))
@pytest.mark.parametrize("visit", sorted(VISITS))
def test_a_model_lane_keeps_the_rules_flow(visit: str, mode: str) -> None:
    rules, model = RULES[visit], run(visit, LANES[mode])
    assert "ranker" in model["choosers"], "the model lane was used"
    # Blocks kept together: never more switches between blocks, never a block split more often.
    assert model["switches"] <= rules["switches"], (model["asked"], rules["asked"])
    assert model["split"] <= rules["split"], (model["asked"], rules["asked"])
    # A block that fell back to the rules' order keeps it: never back to the model mid-block.
    assert model["flips"] == 0, list(zip(model["asked"], model["choosers"], strict=True))
    # The told complaint first; every red flag the rules ask is asked; red flags and T0 lead.
    assert model["first"] == rules["first"]
    assert sorted(model["reds"]) == sorted(rules["reds"])
    assert model["head_order_kept"] and rules["head_order_kept"]
    assert len(model["asked"]) == len(rules["asked"])


def test_without_the_block_rule_the_model_scrambles_the_flow() -> None:
    """The repro of the pod's report: over the engine's whole slice, each fake lane jumps blocks more than
    the rules do, and the alternate cut flips between the model and the rules inside a block."""
    for visit in VISITS:
        rules = RULES[visit]
        splits = {mode: run(visit, lane, coherent=False)["split"] for mode, lane in LANES.items()}
        # C-FLOW (kit 3f.2): the rules' order groups the complaint band, so a lane may now split no more
        # blocks than the rules in one visit (nöroloji, the alternate cut); never fewer, and some lane more.
        assert all(s >= rules["split"] for s in splits.values()), (visit, splits, rules["split"])
        assert any(s > rules["split"] for s in splits.values()), (visit, splits, rules["split"])
        assert run(visit, alternate, coherent=False)["flips"] > 0, visit


def test_model_slice_is_the_head_block_and_locks_after_a_rules_pick() -> None:
    department, facts, answers = VISITS["chest_pain"]
    pack = REGISTRY.pack(department)
    log = _Log()
    log.add("session_started", department_booked=department, language="tr")
    log.add("consent_given", scopes=["care"], terms_version="eval")
    log.add("department_set", code=department)
    log.add("narrative_submitted", text_ref="n1", source="typed", max_turns=4, time_cap_s=180)
    log.add(
        "facts_extracted",
        facts=[
            {"fact_id": f"f{n}", "item_id": i, "value": v, "spans": []}
            for n, (i, v) in enumerate(facts.items())
        ],
        yellow_review=[],
        text_ref="n1",
    )
    log.add("narrative_finished", reason="patient_done")
    state = ENGINE.replay(log.events)
    for f in state.pending_confirmations:
        log.add("fact_decided", fact_id=f["fact_id"], decision="confirm")
    state = ENGINE.replay(log.events)
    head = state.candidates[0]
    block = flow.block_key(pack, head, state.precedence[head])
    allowed = flow.model_slice(pack, state)
    assert allowed and allowed[0] == head and set(allowed) <= set(state.candidates)
    assert all(flow.block_key(pack, i, state.precedence[i]) == block for i in allowed)
    # Two items of the same block: the first by the rules, so the second is the rules' too.
    log.add("question_presented", item_id=head, chosen_by="static")
    log.add("answer_recorded", item_id=head, value=_value(pack, head, {**facts, **answers}))
    state = ENGINE.replay(log.events)
    if flow.current_block(pack, state)[1:] == block[1:]:
        assert flow.block_run(pack, state)
        assert flow.model_slice(pack, state) == []


def test_plan_scope_is_the_told_complaints_modules() -> None:
    pack = REGISTRY.pack("kardiyoloji")
    scope = flow.plan_scope(pack, {"chest_pain_present", "chief_complaint"})
    assert scope and all(pack.items[i].module is not None or i in scope for i in scope)
    assert not any(str(pack.items[i].module or "").startswith(("ha_", "abd_")) for i in scope), sorted(scope)
    assert "ha_thunderclap" not in scope and "sudden_speech_difficulty" not in scope
    assert flow.plan_scope(pack, set()) == frozenset()
    assert flow.keep_in_scope(["ha_thunderclap", *sorted(scope)[:1], 3], scope) == sorted(scope)[:1]
