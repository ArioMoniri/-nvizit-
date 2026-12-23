"""Sim review r31 F1 (``docs/handoff/sim-review-r31-live.md``): an answer waits for the model only where the
model's reading of its words can change what is asked next.

The pod in the on-prem profile (real engine, signed packs) against the hospital's model as the live round
measured it: every extraction answer takes 6 s and the endpoint works on two at a time (``SlowModel``).

- A closed answer ("hayır", "evet", "bilmiyorum", a number, an option's words) makes no model call: the
  reader used every word. It answers in well under a second.
- Free text that names no red flag is stored with the rules' reading at once; the model reads it after
  the answer, and its facts join the end check as pending told facts (P2).
- Free text that names a red flag of the department is read by the model before the next question, as
  before (safety first): that answer waits for the model, and only that one.
- The request that ends the questions applies a reading still running, so its facts are in the end check.
- ``ONVIZIT_REPLY_EXTRACTION=always`` is the earlier behaviour: every typed reply waits.

Measured over a whole dahiliye visit with typed replies (``test_median_wait_over_a_visit``, run with
``ONVIZIT_LANE_WAIT_VISIT=1``; 6 s a call, 2 slots): see the CHANGELOG entry of this change.
"""

from __future__ import annotations

import asyncio
import os
import statistics
import time
from dataclasses import dataclass, field
from typing import Any

import httpx
import pytest
from onvizit_devtools.identities import IdentityGenerator

from tests.pod import PodInference, case

pytestmark = pytest.mark.integration

LATENCY_S = 6.0
SLOTS = 2
CLOSED_S = 1.0


@dataclass
class SlowModel(PodInference):
    """The hospital's model behind the extraction lane: 6 s an answer, two at a time."""

    latency_s: float = LATENCY_S
    extract_bodies: list[dict[str, Any]] = field(default_factory=list)
    slots: asyncio.Semaphore | None = None

    async def handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/internal/extract":
            import json

            self.extract_bodies.append(json.loads(request.content))
            if self.slots is None:
                self.slots = asyncio.Semaphore(SLOTS)
            async with self.slots:
                await asyncio.sleep(self.latency_s)
        return await super().handle(request)

    def replies(self) -> list[dict[str, Any]]:
        return [b for b in self.extract_bodies if b.get("origin") == "reply"]


def closed(q: dict[str, Any]) -> tuple[Any, str]:
    """The value and the typed words of a closed reply to ``q``."""
    kind = q["kind"]
    if kind == "yes_no":
        return "no", "hayır"
    if kind in ("single_choice", "multi_choice"):
        option = q["options"][0]
        return (option["code"] if kind == "single_choice" else [option["code"]]), option["text_tr"]
    if kind in ("number", "scale"):
        n = q.get("min") if q.get("min") is not None else 1
        return n, str(n)
    return "yok", "yok"


async def timed_answer(
    pod: Any, sid: str, q: dict[str, Any], value: Any, text: str, n: int
) -> tuple[float, Any]:
    started = time.perf_counter()
    r = await pod.client.post(
        f"/api/v1/sessions/{sid}/answers",
        json={"item_id": q["item_id"], "value": value, "text": text, "mode": "typed", "client_ts": f"w{n}"},
    )
    took = time.perf_counter() - started
    assert r.status_code == 200, r.text
    return took, r.json()


async def at_questions(pod_factory: Any, seed: int, **settings: Any) -> tuple[Any, str, dict[str, Any]]:
    """A dahiliye visit at its first question, against :class:`SlowModel`."""
    one = case(IdentityGenerator(seed=seed), "dahiliye", age=45, sex="F")
    # The story is read before the questions (as in the live round); the replies' waits are measured here.
    # Streamed story turns are tested in test_latency_sim.py.
    settings.setdefault("narrative_extraction", "wait")
    pod = pod_factory(one, inference=SlowModel(), **settings)
    sid, _ = await pod.begin(one.person.tc)
    state = await pod.narrate(sid, "Birkaç gündür halsizim, iştahım yok.")
    assert state["screen"] == "question", state["screen"]
    return pod, sid, state


def _yes_no(state: dict[str, Any]) -> bool:
    return state["screen"] == "question" and state["question"]["kind"] == "yes_no"


async def _to_yes_no(pod: Any, sid: str, state: dict[str, Any]) -> dict[str, Any]:
    for n in range(40):
        if _yes_no(state):
            return state
        value, text = closed(state["question"])
        _, state = await timed_answer(pod, sid, state["question"], value, text, 900 + n)
    raise AssertionError("no yes/no question")


async def test_closed_answers_make_no_model_call_and_answer_at_once(pod_factory) -> None:
    pod, sid, state = await at_questions(pod_factory, 3101)
    before = len(pod.inference.replies())
    waits = []
    for n in range(8):
        if state["screen"] != "question":
            break
        value, text = closed(state["question"])
        took, state = await timed_answer(pod, sid, state["question"], value, text, n)
        waits.append(took)
    assert len(waits) >= 5
    assert pod.inference.replies()[before:] == [], "a closed reply is read by the rules alone"
    assert max(waits) < CLOSED_S, waits


async def test_free_text_without_a_red_flag_is_read_after_the_answer_is_stored(pod_factory) -> None:
    pod, sid, state = await at_questions(pod_factory, 3102)
    pod.client._transport.drain_replies = False  # type: ignore[attr-defined]
    state = await _to_yes_no(pod, sid, state)
    q = state["question"]
    took, state = await timed_answer(pod, sid, q, "no", "hayır, bir de sigara içiyorum", 1)
    assert took < CLOSED_S, took
    jobs = pod.services.reply_extractions.pending(uuid_of(sid))
    assert len(jobs) == 1 and not jobs[0].model.done(), "the model reads the words after the answer"
    assert pod.inference.replies()[-1]["origin"] == "reply"
    # The next answer does not wait for it either.
    if state["screen"] == "question":
        value, words = closed(state["question"])
        took, state = await timed_answer(pod, sid, state["question"], value, words, 2)
        assert took < CLOSED_S, took
    await pod.services.reply_extractions.drain()
    assert pod.services.reply_extractions.pending(uuid_of(sid)) == []


async def test_late_facts_are_pending_told_facts_checked_at_the_end(pod_factory) -> None:
    pod, sid, state = await at_questions(pod_factory, 3103)
    words = "hayır, bir de sigara içiyorum"
    start = words.index("sigara")
    pod.inference.extract_facts = [
        {
            "item_id": "smoking",
            "value": "current",
            "value_tr": "Evet, içiyorum",
            "label_tr": "Sigara",
            "spans": [{"start": start, "end": len(words)}],
        }
    ]
    pod.client._transport.drain_replies = False  # type: ignore[attr-defined]
    state = await _to_yes_no(pod, sid, state)
    took, state = await timed_answer(pod, sid, state["question"], "no", words, 1)
    assert took < CLOSED_S
    assert "smoking" in {c["item_id"] for c in pod.inference.replies()[-1]["catalogue"]}
    await pod.services.reply_extractions.drain()
    rows = await pod.fetch(
        "SELECT payload FROM events WHERE session_id = $1 AND type = 'facts_extracted' ORDER BY seq",
        uuid_of(sid),
    )
    late = [_json(r["payload"]) for r in rows if _json(r["payload"]).get("origin") == "reply"]
    assert [f["item_id"] for p in late for f in p["facts"]] == ["smoking"]
    assert late[-1]["text_ref"] and late[-1]["reply_to"]
    # The told fact is never asked: the booth goes on, and it waits in the end check.
    pod.client._transport.drain_replies = True  # type: ignore[attr-defined]
    asked = []
    for n in range(80):
        if state["screen"] != "question":
            break
        asked.append(state["question"]["item_id"])
        value, text = closed(state["question"])
        _, state = await timed_answer(pod, sid, state["question"], value, text, 10 + n)
    assert "smoking" not in asked
    assert state["screen"] == "confirm"
    assert "smoking" in {f["item_id"] for f in state["pending_confirmations"]}


async def test_free_text_naming_a_red_flag_is_read_before_the_next_question(pod_factory) -> None:
    pod, sid, state = await at_questions(pod_factory, 3104)
    state = await _to_yes_no(pod, sid, state)
    before = len(pod.inference.replies())
    took, state = await timed_answer(pod, sid, state["question"], "no", "hayır ama öksürünce kan geliyor", 1)
    assert LATENCY_S - 0.5 <= took < 2 * LATENCY_S, took
    assert len(pod.inference.replies()) == before + 1
    assert pod.services.reply_extractions.pending(uuid_of(sid)) == []


async def test_always_is_the_earlier_wait_on_every_typed_reply(pod_factory) -> None:
    pod, sid, state = await at_questions(pod_factory, 3105, reply_extraction="always")
    state = await _to_yes_no(pod, sid, state)
    took, _ = await timed_answer(pod, sid, state["question"], "no", "hayır", 1)
    assert took >= LATENCY_S - 0.5, took


async def test_the_request_that_ends_the_questions_applies_a_reading_still_running(pod_factory) -> None:
    """The model is slower than the rest of the questions: the answer that ends them waits for the reading
    still running, and its told fact is in the end check."""
    pod, sid, state = await at_questions(pod_factory, 3106)
    words = "hayır, bir de sigara içiyorum"
    pod.inference.extract_facts = [
        {
            "item_id": "smoking",
            "value": "current",
            "value_tr": "Evet, içiyorum",
            "label_tr": "Sigara",
            "spans": [{"start": words.index("sigara"), "end": len(words)}],
        }
    ]
    pod.client._transport.drain_replies = False  # type: ignore[attr-defined]
    state = await _to_yes_no(pod, sid, state)
    pod.inference.latency_s = 15.0
    first, state = await timed_answer(pod, sid, state["question"], "no", words, 1)
    assert len(pod.services.reply_extractions.pending(uuid_of(sid))) == 1
    waits = [first]
    for n in range(80):
        if state["screen"] != "question":
            break
        value, text = closed(state["question"])
        took, state = await timed_answer(pod, sid, state["question"], value, text, 10 + n)
        waits.append(took)
    assert sum(waits[:-1]) < 15.0, "the questions ended before the model answered"
    assert waits[-1] >= 1.0, "the answer that ended the questions waited for the reading"
    assert state["screen"] == "confirm", state["screen"]
    assert "smoking" in {f["item_id"] for f in state["pending_confirmations"]}
    assert pod.services.reply_extractions.pending(uuid_of(sid)) == []


@pytest.mark.skipif(not os.environ.get("ONVIZIT_LANE_WAIT_VISIT"), reason="a whole visit at 6 s a call")
@pytest.mark.parametrize("mode", ["always", "auto"])
async def test_median_wait_over_a_visit(pod_factory, mode: str, capsys) -> None:
    """A whole visit, every question answered with typed words (closed replies, and three with more words:
    one naming a red flag), as the r31 personas did. Prints the median and p95 answer wait."""
    pod, sid, state = await at_questions(pod_factory, 3110, reply_extraction=mode)
    extra = ["hayır, bir de sigara içiyorum", "hayır, babam şeker hastası", "hayır ama öksürünce kan geliyor"]
    waits: list[float] = []
    for n in range(80):
        if state["screen"] == "confirm":
            decisions = [
                {"fact_id": f["fact_id"], "decision": "confirm"} for f in state["pending_confirmations"]
            ]
            r = await pod.client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
            state = r.json()
            continue
        if state["screen"] != "question":
            break
        q = state["question"]
        value, text = closed(q)
        if q["kind"] == "yes_no" and extra and n % 4 == 1:
            text = extra.pop(0)
        took, state = await timed_answer(pod, sid, q, value, text, n)
        waits.append(took)
    waits.sort()
    with capsys.disabled():
        print(
            f"\nlane_wait mode={mode} answers={len(waits)} median_s={statistics.median(waits):.2f} "
            f"p95_s={waits[int(0.95 * (len(waits) - 1))]:.2f} max_s={waits[-1]:.2f}"
        )


def uuid_of(sid: str) -> Any:
    import uuid

    return uuid.UUID(sid)


def _json(value: Any) -> dict[str, Any]:
    import json

    return value if isinstance(value, dict) else json.loads(value)
