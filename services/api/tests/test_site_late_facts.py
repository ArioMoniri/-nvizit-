"""Site walkthrough 2026-12-22 (kit gf29989b003), items 2 and 3: after a cardiology complaint (two weeks,
pressure in the chest on the stairs, gone after a rest) the extraction answered, then the api logged
``engine_rejected_event type=facts_extracted`` with ``optional_step_failed step=turn_reading`` and again with
``step=late_read`` (``SafeError``): the model's facts were thrown away and the next questions asked for what
the patient had said.

The cause: the engine refuses a fact on its own (here the free text the model put in the RED core's closing
item, which no story may tell) and the api took any refusal as a refusal of the whole event, so the turn kept
the rules' reading only, and the late read of the same words failed the same way. Now the api stores the
event without the facts the engine refuses one by one, and the others are told facts as any (P2).

The lane facts below are those ``services/inference/tests/test_site_facts_shape.py`` gets from the extraction
lane over a vLLM-style server for the same words. Made-up wording; no patient's.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any

import pytest
from onvizit_devtools.identities import IdentityGenerator
from sqlalchemy import select

from tests.pod import PodInference, case

pytestmark = pytest.mark.integration

TEXT = (
    "iki haftadır merdiven çıkınca göğsüme bir ağırlık çöküyor, beş dakika kadar sürüyor, "
    "biraz durup dinlenince geçiyor"
)
#: The extraction lane's facts for TEXT: ``(item_id, value, quote)``.
LANE = [
    (
        "chief_complaint",
        "merdiven çıkınca göğsüme bir ağırlık çöküyor",
        "merdiven çıkınca göğsüme bir ağırlık çöküyor",
    ),
    ("onset", "weeks", "iki haftadır"),
    ("cp_trigger", "exertion", "merdiven çıkınca"),
    ("cp_relief_rest", "yes", "durup dinlenince geçiyor"),
    ("cp_duration", 5, "beş dakika kadar sürüyor"),
    ("red_core_anything_else", "biraz durup dinlenince geçiyor", "biraz durup dinlenince geçiyor"),
]
#: What the patient said: never asked again before the end check.
TOLD = {
    "onset": "weeks",
    "onset_weeks_count": 2,
    "cp_trigger": "exertion",
    "cp_relief_rest": "yes",
    "cp_duration": 5,
}
RED_FLAGS = {"cp_rest_20min", "cp_cold_sweat", "cp_crescendo", "syncope"}


def lane_facts() -> list[dict[str, Any]]:
    out = []
    for item_id, value, quote in LANE:
        start = TEXT.index(quote)
        out.append(
            {
                "fact_id": str(uuid.uuid4()),
                "item_id": item_id,
                "label_tr": item_id,
                "value_tr": str(value),
                "value": value,
                "spans": [{"start": start, "end": start + len(quote)}],
                "source_text_ref": "narrative",
                "confirm_explicitly": item_id == "cp_relief_rest",
            }
        )
    return out


class FlakyLane(PodInference):
    """The extraction lane fails its first ``down`` calls (the model busy), then answers."""

    down: int = 0

    async def handle(self, request):  # type: ignore[no-untyped-def]
        if request.url.path == "/internal/extract":
            self.extract_status = 503 if self.down > 0 else 200
            self.down -= 1
        return await super().handle(request)


async def _events(pod, sid: str, type_: str) -> list[dict[str, Any]]:
    from onvizit_api.models import Event

    async with pod.services.sessionmaker() as db:
        rows = await db.execute(
            select(Event.payload)
            .where(Event.session_id == uuid.UUID(sid), Event.type == type_)
            .order_by(Event.seq)
        )
        return list(rows.scalars())


def _engine_clean(pod, caplog) -> None:
    logged = [r.getMessage() for r in caplog.records]
    assert not [m for m in logged if m.startswith(("engine_rejected_event", "optional_step_failed"))], logged
    dropped = [
        m.split("reasons=")[1].split()[0].split(",") for m in logged if m.startswith("engine_dropped_facts")
    ]
    assert any("fact_dropped" in d for d in dropped), logged
    assert not [m for m in logged if "dinlenince" in m or "merdiven" in m]  # no patient words in the logs


async def _replay_clean(pod, sid: str) -> None:
    from onvizit_api import eventstore

    async with pod.services.sessionmaker() as db:
        stored = await eventstore.load(db, uuid.UUID(sid))
    state = pod.services.engine.replay(
        [e.as_engine_dict() for e in stored if e.type not in eventstore.API_ONLY_EVENTS]
    )
    assert state.rejected_events == [], state.rejected_events


async def _to_the_end_check(pod, sid: str, state: dict[str, Any]) -> list[str]:
    """Answer every question up to the end check: chest pain yes, everything else a safe value."""
    from tests.pod import safe_value

    asked: list[str] = []
    for n in range(80):
        if state["screen"] != "question":
            break
        q = state["question"]
        asked.append(q["item_id"])
        value = "yes" if q["item_id"] == "chest_pain_present" else safe_value(q)
        state = await pod.answer(sid, q["item_id"], value, n)
    assert state["screen"] == "confirm", state["screen"]
    told = {f["item_id"]: f["value"] for f in state["pending_confirmations"]}
    assert {i: told.get(i) for i in TOLD} == TOLD, told
    return asked


async def test_the_turns_facts_are_kept_without_the_one_the_engine_refuses(pod_factory, caplog) -> None:
    caplog.set_level(logging.INFO)
    inference = PodInference()
    inference.extract_facts = lane_facts()
    one = case(IdentityGenerator(seed=2212), "kardiyoloji", age=58, sex="M")
    pod = pod_factory(one, inference=inference)
    sid, state = await pod.begin(one.person.tc)
    state = await pod.narrate(sid, TEXT)
    told = {f["item_id"]: f["value"] for f in state["pending_confirmations"]}
    assert {i: told.get(i) for i in TOLD} == TOLD, told
    assert "red_core_anything_else" not in told
    stored = await _events(pod, sid, "facts_extracted")
    assert len(stored) == 1 and stored[0]["skipped"] is None and stored[0]["run_id"], stored
    assert "red_core_anything_else" not in {f["item_id"] for f in stored[0]["facts"]}
    assert inference.paths().count("/internal/extract") == 1  # nothing owed, no second reading
    _engine_clean(pod, caplog)
    asked = await _to_the_end_check(pod, sid, state)
    assert not set(TOLD) & set(asked), asked
    assert "chief_complaint" not in asked, asked  # "Sizi bugün buraya ne getirdi?" (retest finding 4, k4)
    assert RED_FLAGS <= set(asked), asked  # the red flags are asked, never taken from the story (P6/P9)
    await _replay_clean(pod, sid)


async def test_a_late_read_after_the_questions_began_keeps_what_still_applies(pod_factory, caplog) -> None:
    """The model is busy when the turn is told: the rules read it (the onset, the trigger, the relief, not
    how long one episode lasts) and the turn is owed to the model. Its late read comes with the first
    answer: the fact for the item just asked no longer applies, the RED core's item never does, and the
    episode's length is merged; the turn is read once, so no later request waits for the model again."""
    from onvizit_api import booth_service

    caplog.set_level(logging.INFO)
    inference = FlakyLane()
    inference.down = 1  # the turn's reading fails; the late read waits its pause (never the same request)
    inference.extract_facts = lane_facts()
    one = case(IdentityGenerator(seed=2213), "kardiyoloji", age=61, sex="F")
    pod = pod_factory(one, inference=inference)
    sid, state = await pod.begin(one.person.tc)
    state = await pod.narrate(sid, TEXT)
    assert state["screen"] == "question"
    assert "cp_duration" not in {f["item_id"] for f in state["pending_confirmations"]}  # the rules' reading
    first = state["question"]["item_id"]
    assert not [p for p in await _events(pod, sid, "facts_extracted") if p.get("origin") == "late"]
    booth_service._LATE_FAILED.clear()  # the pause after a failed late read is over
    inference.extract_facts.append({**lane_facts()[2], "item_id": first, "value": "yes", "label_tr": first})
    state = await pod.answer(sid, first, "yes", 0)
    late = [p for p in await _events(pod, sid, "facts_extracted") if p.get("origin") == "late"]
    assert len(late) == 1 and late[0]["run_id"], late
    assert [(f["item_id"], f["value"]) for f in late[0]["facts"]] == [("cp_duration", 5)], late[0]["facts"]
    _engine_clean(pod, caplog)
    calls = inference.paths().count("/internal/extract")
    asked = [first, *await _to_the_end_check(pod, sid, state)]
    assert inference.paths().count("/internal/extract") == calls  # nothing owed any more
    assert not set(TOLD) & set(asked), asked
    assert RED_FLAGS <= set(asked), asked
    await _replay_clean(pod, sid)
