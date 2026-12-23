"""Site P0 2026-12-22: a long, detailed complaint ended at the story step after ~30 s with ``no_body``: the
booth stops waiting for the api after 30 s, and the turn's model reading (and, in the same request, its late
read) ran longer. Now one request waits at most ``extract_request_deadline_s`` for the extraction model; past
it the request goes on with the rules' reading (the complaint kept in the patient's own words, the turn owed
to the model's late read after its pause), logs ``extraction_deadline`` with the session id only, and never
asks the model again in the same request. The same story words sent again are never sent to the model twice.
Made-up wording; no patient's."""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from typing import Any

import httpx
import pytest
from onvizit_devtools.identities import IdentityGenerator
from sqlalchemy import select

from tests.conftest import client_for
from tests.pod import Pod, PodInference, case

pytestmark = pytest.mark.integration

LONG = (
    "üç haftadır sabahları kalkınca başım dönüyor, ayağa kalkarken gözlerim kararıyor, bazen kulaklarım "
    "çınlıyor, iki kere düşecek gibi oldum, tansiyon ilacımı da yeni değiştirdiler, "
    "geceleri çarpıntı oluyor, yemek yedikten sonra da bir halsizlik çöküyor, işe gidemiyorum, "
    "eşim de çok endişeleniyor"
)


class SlowLane(PodInference):
    """The extraction lane answers after ``delay_s`` (a long complaint read on a busy model server)."""

    delay_s: float = 10.0
    started: int = 0  # extraction calls begun (a cut call never reaches ``paths()``)

    async def handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/internal/extract":
            self.started += 1
            await asyncio.sleep(self.delay_s)
        return await super().handle(request)


async def _facts_events(pod, sid: str) -> list[dict[str, Any]]:
    from onvizit_api.models import Event

    async with pod.services.sessionmaker() as db:
        rows = await db.execute(
            select(Event.payload)
            .where(Event.session_id == uuid.UUID(sid), Event.type == "facts_extracted")
            .order_by(Event.seq)
        )
        return list(rows.scalars())


async def test_a_slow_reading_never_costs_the_booth_its_answer(pod_factory, caplog) -> None:
    caplog.set_level(logging.INFO)
    inference = SlowLane()
    one = case(IdentityGenerator(seed=2240), "dahiliye", age=63, sex="F")
    pod = pod_factory(one, inference=inference, extract_request_deadline_s=0.5)
    sid, state = await pod.begin(one.person.tc)
    started = time.monotonic()
    state = await pod.narrate(sid, LONG)  # 200, with a body
    took = time.monotonic() - started

    assert took < inference.delay_s, took  # the request did not wait for the model
    assert state["screen"] == "question" and state["question"]["item_id"] != "chief_complaint"
    told = {f["item_id"]: f["value"] for f in state["pending_confirmations"]}
    assert told.get("chief_complaint"), told  # the complaint is kept, in the patient's own words
    stored = await _facts_events(pod, sid)
    assert stored[0]["skipped"] == "lane_unavailable" and stored[0]["run_id"] is None
    assert not [p for p in stored if p.get("origin") == "late"]  # no second call in the same request
    assert inference.started == 1
    logged = [r.getMessage() for r in caplog.records]
    assert any(m.startswith(f"extraction_deadline session_id={sid}") for m in logged), logged
    assert not [m for m in logged if "başım" in m or "çarpıntı" in m]  # never the patient's words
    # The next answer comes within the pause: still no model call, still an answer.
    q = state["question"]
    state = await pod.answer(sid, q["item_id"], "no" if q["kind"] == "yes_no" else q.get("min") or 1, 0)
    assert inference.started == 1


async def test_the_same_story_words_are_never_sent_twice(pod_factory) -> None:
    inference = SlowLane()
    inference.delay_s = 0.0
    one = case(IdentityGenerator(seed=2241), "dahiliye", age=58, sex="M")
    pod = pod_factory(one, inference=inference)
    sid, state = await pod.begin(one.person.tc)
    said = "iki gündür boğazım ağrıyor, yutkunurken zorlanıyorum"
    r = await pod.client.post(f"/api/v1/sessions/{sid}/narrative", json={"text": said, "source": "typed"})
    assert r.status_code == 200, r.text
    assert r.json()["screen"] == "narrative", r.json()["screen"]
    calls = inference.started
    r = await pod.client.post(
        f"/api/v1/sessions/{sid}/narrative", json={"text": said, "source": "typed", "done": True}
    )
    assert r.status_code == 200, r.text
    assert inference.started == calls, "the resent words went to the rules only"


class SiteLane(SlowLane):
    """The model server as on site: one extraction answers after 20 to 25 s, two calls at most at once."""

    delays: tuple[float, ...] = (20.0, 25.0)
    in_flight: int = 0
    most: int = 0

    async def handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.path != "/internal/extract":
            return await PodInference.handle(self, request)
        self.started += 1
        self.in_flight += 1
        self.most = max(self.most, self.in_flight)
        try:
            await asyncio.sleep(self.delays[(self.started - 1) % len(self.delays)])
        finally:
            self.in_flight -= 1
        return await PodInference.handle(self, request)


async def test_two_booths_at_site_latencies_both_get_their_answer_in_time(pod_factory, caplog) -> None:
    """Site P0 update (2 booths in parallel, short ordinary complaints, 2 of 20 visits ``no_body``): both
    booths get the next question well before their 30 s, with the complaint kept in the patient's words,
    the model server never has more than ``extract_max_concurrent`` calls of this api, and each visit's
    turn reaches it at most once in the request."""
    caplog.set_level(logging.INFO)
    inference = SiteLane()
    first = case(IdentityGenerator(seed=2250), "endokrinoloji", age=49, sex="F")
    second = case(IdentityGenerator(seed=2251), "nefroloji", age=61, sex="M")
    pod = pod_factory(first, second, inference=inference, extract_max_concurrent=1)
    booth2 = Pod(pod.app, client_for(pod.app), pod.stub, pod.dsn)  # the second kiosk, its own cookie
    sid1, _ = await pod.begin(first.person.tc)
    sid2, _ = await booth2.begin(second.person.tc)
    started = time.monotonic()
    try:
        one, two = await asyncio.gather(
            pod.narrate(sid1, "son zamanlarda çok su içiyorum, sık sık tuvalete kalkıyorum"),
            booth2.narrate(sid2, "ayaklarımda şişlik var, idrarım köpüklü geliyor"),
        )
    finally:
        await booth2.client.aclose()
    took = time.monotonic() - started
    assert took < 25.0, took  # under the booth's 30 s with room to spare
    for state in (one, two):
        assert state["screen"] == "question", state["screen"]
        told = {f["item_id"]: f["value"] for f in state["pending_confirmations"]}
        assert told.get("chief_complaint"), told
    assert inference.most <= 1 and inference.started <= 2, (inference.most, inference.started)
    logged = [r.getMessage() for r in caplog.records]
    assert sum(m.startswith("extraction_deadline") for m in logged) >= 1, logged
    assert not [m for m in logged if m.startswith("optional_step_failed") and "SafeError" in m], logged
