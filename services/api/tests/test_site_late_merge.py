"""Site round 6 on the P0 kit (2026-12-23): 20/20 visits completed in time, but many extractions were cut at
the request's 18 s budget and their facts never reached the visit (the call was cancelled: the model server
logged it as an error, and its latency read 0). Now a cut story reading is not cancelled: it finishes in the
background, inside the concurrency cap, and its facts are merged as the turn's late read with its run
(provenance; ``extraction_late_merged``). What still applies is kept: nothing over an item answered, skipped,
asked or told, so nothing already handled is asked again. The merged facts are told facts as any (P2) and
reach the story the patient hears, the note and the record. The cut itself is logged at INFO
(``extraction_deadline``). Made-up wording; no patient's."""

from __future__ import annotations

import asyncio
import logging
import uuid
from typing import Any

import httpx
import pytest
from onvizit_devtools.identities import IdentityGenerator
from sqlalchemy import select

from tests.pod import PodInference, case
from tests.test_site_late_facts import TEXT, lane_facts

pytestmark = pytest.mark.integration


class GatedLane(PodInference):
    """The extraction lane answers once the test opens the gate (a reading longer than the budget)."""

    gate: asyncio.Event | None = None
    started: int = 0

    async def handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/internal/extract":
            self.started += 1
            if self.gate is not None:
                await self.gate.wait()
        return await super().handle(request)


async def _late(pod, sid: str) -> list[dict[str, Any]]:
    from onvizit_api.models import Event

    async with pod.services.sessionmaker() as db:
        rows = await db.execute(
            select(Event.payload)
            .where(Event.session_id == uuid.UUID(sid), Event.type == "facts_extracted")
            .order_by(Event.seq)
        )
        return [p for p in rows.scalars() if p.get("origin") == "late"]


async def test_a_cut_reading_reaches_the_story_note_and_record(pod_factory, caplog) -> None:
    from onvizit_api.booth_service import drain_late

    caplog.set_level(logging.INFO)
    inference = GatedLane(texts="lane")
    inference.gate = asyncio.Event()
    inference.extract_facts = lane_facts()
    one = case(IdentityGenerator(seed=2260), "kardiyoloji", age=58, sex="M")
    pod = pod_factory(one, inference=inference, extract_request_deadline_s=0.5)
    sid, state = await pod.begin(one.person.tc)
    state = await pod.narrate(sid, TEXT)  # cut: the rules' reading, the model's still coming
    assert state["screen"] == "question"
    assert "cp_duration" not in {f["item_id"] for f in state["pending_confirmations"]}
    first = state["question"]["item_id"]
    state = await pod.answer(sid, first, "yes", 0)  # the visit moves on meanwhile
    assert not await _late(pod, sid)
    inference.gate.set()
    await drain_late()
    late = await _late(pod, sid)
    assert len(late) == 1 and late[0]["run_id"], late  # its run: provenance
    assert [(f["item_id"], f["value"]) for f in late[0]["facts"]] == [("cp_duration", 5)], late[0]["facts"]
    assert inference.started == 1  # merged, never read again
    logged = [(r.levelno, r.getMessage()) for r in caplog.records]
    assert any(lv == logging.INFO and m.startswith("extraction_deadline") for lv, m in logged), logged
    assert any(m.startswith(f"extraction_late_merged session_id={sid} kept=1") for _, m in logged), logged
    assert not [m for lv, m in logged if lv >= logging.WARNING and "lane=extraction" in m], logged
    state = await pod.drive(sid, state, {"chest_pain_present": "yes"})
    assert first not in pod.asked and "cp_duration" not in pod.asked, pod.asked  # nothing asked again
    assert state["screen"] == "story", state["screen"]
    story = (await pod.story(sid)).json()
    assert "Göğüs ağrısının süresi: 5 dakika" in story["text"], story["text"]
    r = await pod.decide(sid, story["story_sha256"])
    assert r.status_code == 200, r.text
    await pod.settle()
    row = await pod.row(one.person.tc)
    assert "5 dakika" in row["content_json"]


async def test_a_cut_reading_arriving_after_the_end_check_began_is_a_staff_line(pod_factory, caplog) -> None:
    """Owner decision 207 (T2-VERIFY note 3) changed this: a reading that comes once the end check has
    begun is still never merged into the answers (the patient is not asked again), but it is no longer
    dropped silently: what it found that nobody answered is kept for the staff (``late_story_alert``,
    the row's ``model_story_<item_id>`` lines), by the item's signed label only, and red is unchanged."""
    from onvizit_api.booth_service import drain_late
    from onvizit_api.models import Event

    caplog.set_level(logging.INFO)
    inference = GatedLane()
    inference.gate = asyncio.Event()
    inference.extract_facts = lane_facts()
    one = case(IdentityGenerator(seed=2261), "kardiyoloji", age=60, sex="F")
    # The lane's own timeout is long here, so the reading arrives (late) rather than failing.
    pod = pod_factory(one, inference=inference, extract_request_deadline_s=0.5, lane_timeout_ms=600_000)
    sid, state = await pod.begin(one.person.tc)
    state = await pod.narrate(sid, TEXT)
    from tests.pod import safe_value

    answered: set[str] = set()
    for n in range(90):  # up to the end check, which the reading must not reopen
        if state["screen"] != "question":
            break
        q = state["question"]
        answered.add(q["item_id"])
        state = await pod.answer(
            sid, q["item_id"], "yes" if q["item_id"] == "chest_pain_present" else safe_value(q), n
        )
    assert state["screen"] == "confirm", state["screen"]
    inference.gate.set()
    await drain_late()
    assert not await _late(pod, sid)
    logged = [r.getMessage() for r in caplog.records]
    assert any(m.startswith(f"extraction_late_dropped session_id={sid} reason=moved_on") for m in logged), (
        logged
    )
    async with pod.services.sessionmaker() as db:
        found = await db.execute(
            select(Event.payload).where(Event.session_id == uuid.UUID(sid), Event.type == "late_story_alert")
        )
        alerts = list(found.scalars())
    assert len(alerts) == 1 and alerts[0]["run_id"], alerts  # its run: provenance
    items = alerts[0]["items"]
    assert items and all(i["item_id"] not in answered for i in items), (items, answered)
    assert all(set(i) == {"item_id", "label_tr", "red_flag"} for i in items)  # labels, never the words
    assert not any(i["red_flag"] for i in items)
    assert any(
        m.startswith(f"late_story_reading_after_end session_id={sid} items={len(items)} red_flags=0")
        for m in logged
    ), logged
    assert not [m for m in logged if "merdiven" in m]  # no patient words in the logs
