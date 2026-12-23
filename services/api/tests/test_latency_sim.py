"""Booth latency: measured per step, then made shorter without changing what is asked.

The pod in the on-prem profile (real engine, signed packs) against a model that behaves like the hospital's
vLLM-style server as the live round measured it (:class:`VllmStyleModel`): every model call takes 6 s, two
are worked on at once, a patient's own call goes first and work the api does ahead of an answer holds at
most one of the two (the speech service's pool: ``model.background_reserve``). The note and the story are a
draft and a judge each (two calls).

- ``Server-Timing`` names what an answer waited for (``step_timing.py``).
- Prefetch (``prefetch.py``): the planner is asked ahead for "that's all" at the end of the story; the note
  and the story for the end check's "all correct". The answer takes a prefetched call only when its own call
  is exactly that call; another answer cancels it; a red flag is never skipped and nothing asked changes.
- How the story is read (owner decision 159): by default every story turn waits for the model's reading,
  at most the extraction lane's deadline; past it the booth goes on with the rules' reading and the model
  reads the turn in the background, a red flag it finds asked at once. With the admin setting
  ``model.story_reading`` = ``background``, words that name no red flag do not wait for the model; words that
  name one still do.
- ``test_latency_table_before_and_after`` (``ONVIZIT_LATENCY_SIM=1``, or ``scripts/ops/latency_sim.py
  --local``): whole visits driven as ``onvizitctl latency-sim`` drives the pod, before (prefetch off, every
  story turn waits) and after; prints the two tables.
"""

from __future__ import annotations

import asyncio
import collections
import json
import os
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import pytest
from onvizit_ctl import acceptance, latency
from onvizit_devtools.identities import IdentityGenerator

from onvizit_api.booth_service import BoothService
from tests.pod import PodInference, case

pytestmark = pytest.mark.integration

CALL_S = 6.0
SLOTS = 2
#: Calls of the model per lane request: the note and the story are a draft and the judge.
MODEL_CALLS = {
    "/internal/extract": 1,
    "/internal/plan": 1,
    "/internal/interpret": 1,
    "/internal/list-name": 1,
    "/internal/followup": 1,
    "/internal/note": 2,
    "/internal/story": 2,
}
TTS_S = 0.4
BACKGROUND_PATHS = frozenset({"/internal/note", "/internal/story", "/internal/icd"})


class Slots:
    """The model server's two slots behind the speech service's pool: interactive callers first, and work
    made ahead of an answer (``X-Onvizit-Priority: background``) on one slot at most."""

    def __init__(self, limit: int = SLOTS, background_max: int = SLOTS - 1) -> None:
        self.limit, self.background_max = limit, background_max
        self.held = {"interactive": 0, "background": 0}
        self.waiting: dict[str, collections.deque[asyncio.Future[None]]] = {
            "interactive": collections.deque(),
            "background": collections.deque(),
        }

    def _room(self, kind: str) -> bool:
        if sum(self.held.values()) >= self.limit:
            return False
        return kind == "interactive" or self.held["background"] < self.background_max

    async def hold(self, kind: str, seconds: float) -> None:
        if (
            self._room(kind)
            and not self.waiting[kind]
            and not (kind == "background" and self.waiting["interactive"])
        ):
            self.held[kind] += 1
        else:
            turn: asyncio.Future[None] = asyncio.get_running_loop().create_future()
            self.waiting[kind].append(turn)
            try:
                await turn
            except asyncio.CancelledError:
                if turn.done() and not turn.cancelled():
                    self._release(kind)
                elif turn in self.waiting[kind]:
                    self.waiting[kind].remove(turn)
                raise
        try:
            await asyncio.sleep(seconds)
        finally:
            self._release(kind)

    def _release(self, kind: str) -> None:
        self.held[kind] -= 1
        for k in ("interactive", "background"):
            while self.waiting[k] and self._room(k):
                turn = self.waiting[k].popleft()
                if not turn.done():
                    self.held[k] += 1
                    turn.set_result(None)


@dataclass
class VllmStyleModel(PodInference):
    """The lanes as :class:`PodInference` answers them, at the hospital model's pace."""

    texts: str = "lane"
    call_s: float = CALL_S
    #: A lane's own time per model call, where it differs from ``call_s``.
    path_s: dict[str, float] = field(default_factory=dict)
    calls: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    ahead: list[str] = field(default_factory=list)
    cancelled: list[str] = field(default_factory=list)
    slots: Slots | None = None

    async def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        # The speech service runs the note and the story as background work (``pool.BACKGROUND_JOBS``),
        # and every call made ahead of an answer (``X-Onvizit-Priority: background``).
        ahead = request.headers.get("x-onvizit-priority") == "background"
        kind = "background" if ahead or path in BACKGROUND_PATHS else "interactive"
        if ahead:
            self.ahead.append(path)
        seconds = self.path_s.get(path, self.call_s)
        if path in MODEL_CALLS and seconds > 0:
            if self.slots is None:
                self.slots = Slots()
            try:
                for _ in range(MODEL_CALLS[path]):
                    await self.slots.hold(kind, seconds)
            except asyncio.CancelledError:
                self.cancelled.append(path)
                raise
        if path == "/tts":
            await asyncio.sleep(TTS_S)
        return await super().handle(request)

    def model_calls(self, path: str) -> int:
        """Lane requests answered (made ahead or not; a cancelled one never answers)."""
        return sum(1 for p, _ in self.calls if p == path)


class AsgiBooth(acceptance.Booth):
    """``acceptance.Booth`` over the in-process app: the kiosk's calls from a worker thread, served on the
    test's event loop, timed and with the ``Server-Timing`` header recorded like the real one."""

    def __init__(self, client: httpx.AsyncClient, loop: asyncio.AbstractEventLoop) -> None:
        super().__init__("https://testserver")
        self.client, self.loop = client, loop

    def call(self, method: str, path: str, body: Any = None) -> tuple[int, Any]:
        started = time.perf_counter()
        future = asyncio.run_coroutine_threadsafe(
            self.client.request(method, "/api/v1" + path, json=body), self.loop
        )
        resp = future.result(timeout=300)
        self.record(time.perf_counter() - started, resp.headers.get("server-timing"))
        try:
            return resp.status_code, resp.json() if resp.content else None
        except ValueError:
            return resp.status_code, None


def _pod(pod_factory: Any, seed: int, departments: tuple[str, ...], **settings: Any) -> tuple[Any, dict]:
    gen = IdentityGenerator(seed=seed)
    cases = {
        "dahiliye": case(gen, "dahiliye", age=45, sex="F"),
        "kadin_dogum": case(gen, "kadin_dogum", age=31, sex="F"),
        "pediatri": case(gen, "pediatri", age=6, sex="M"),
    }
    chosen = {d: cases[d] for d in departments}
    pod = pod_factory(*chosen.values(), inference=VllmStyleModel(), **settings)
    pod.client._transport.drain_replies = False  # type: ignore[attr-defined] - the pod's own pace
    return pod, {d: {"tc": c.person.tc} for d, c in chosen.items()}


async def _visits(pod: Any, identities: dict[str, Any], think_s: float) -> dict[str, Any]:
    loop = asyncio.get_running_loop()
    return await asyncio.to_thread(latency.run, lambda: AsgiBooth(pod.client, loop), identities, 1, think_s)


async def _narrative(pod: Any, sid: str, text: str, done: bool = False) -> httpx.Response:
    return await pod.client.post(
        f"/api/v1/sessions/{sid}/narrative", json={"text": text, "source": "typed", "done": done}
    )


# ── measurement ──────────────────────────────────────────────────────────────────────────────────────


async def test_server_timing_names_what_the_answer_waited_for(pod_factory) -> None:
    pod, ids = _pod(pod_factory, 5101, ("dahiliye",), prefetch="off")
    pod.inference.call_s = 0.3
    sid, _ = await pod.begin(ids["dahiliye"]["tc"])
    r = await _narrative(pod, sid, "Birkaç gündür halsizim, iştahım yok.")
    assert r.status_code == 200, r.text
    timing = acceptance.parse_server_timing(r.headers["server-timing"])
    assert (
        timing["lane-extraction"] >= 300 and timing["db"] > 0 and timing["total"] >= timing["lane-extraction"]
    )
    causes = latency.causes_of(timing["total"] / 1000, timing)
    assert causes["extraction"] >= 0.3 and set(causes) == set(latency.CAUSES)
    # Only durations and closed names: no id, value or text.
    assert sid not in r.headers["server-timing"] and "halsiz" not in r.headers["server-timing"]
    admin = await pod.client.get("/healthz/profile")
    assert "server-timing" not in admin.headers


def test_the_report_percentiles_and_causes() -> None:
    steps = [
        latency.Step("dahiliye", 1, n, "question", s, s + 0.1, {"other": s})
        for n, s in enumerate([0.1, 0.1, 0.2, 0.2, 0.3, 6.0], 1)
    ]
    report = latency.summary(steps, {"dahiliye#1": "done"}, 3.0)
    block = report["by_department"]["dahiliye"]["next"]
    assert (block["p50"], block["p95"], block["max"], block["n"]) == (0.2, 6.0, 6.0, 6)
    assert block["over_1s"] == round(1 / 6, 4)
    assert "dahiliye" in latency.table(report) and "6.00" in latency.table(report)


# ── prefetch ─────────────────────────────────────────────────────────────────────────────────────────


async def _story_told(pod_factory: Any, seed: int, **settings: Any) -> tuple[Any, str]:
    """A dahiliye visit whose first story turn the model read before the booth went on."""
    pod, ids = _pod(pod_factory, seed, ("dahiliye",), **settings)
    pod.inference.call_s = 0.2
    # An item the plan may add (revision 32 already asks smoking at the end of every adult visit).
    pod.inference.plan_items = ["chronic_cough"]
    sid, _ = await pod.begin(ids["dahiliye"]["tc"])
    r = await _narrative(pod, sid, "Birkaç gündür halsizim, iştahım yok.")
    assert r.status_code == 200 and r.json()["screen"] == "narrative", r.text
    await pod.services.prefetch.drain()
    return pod, sid


async def test_the_answer_takes_the_planner_call_made_ahead_for_it(pod_factory) -> None:
    pod, sid = await _story_told(pod_factory, 5102)
    assert pod.inference.ahead.count("/internal/plan") == 1, "asked ahead for 'that's all'"
    r = await _narrative(pod, sid, None, done=True)  # type: ignore[arg-type]
    assert r.status_code == 200 and r.json()["screen"] == "question", r.text
    assert pod.inference.model_calls("/internal/plan") == 1, "the answer asked nothing again"
    timing = acceptance.parse_server_timing(r.headers["server-timing"])
    assert "prefetch-planner" in timing and "lane-planner" not in timing
    merged = await pod.fetch(
        "SELECT payload FROM events WHERE session_id = $1 AND type = 'plan_merged'", uuid.UUID(sid)
    )
    assert len(merged) == 1, "the plan made ahead is merged exactly as one asked now"


async def test_a_call_made_ahead_for_another_answer_is_cancelled(pod_factory) -> None:
    """On the last question the note and the story are asked ahead for its likely answers (their futures then
    pass the end check with "all correct"). The patient answers something else: those calls are cancelled,
    and the visit goes on exactly as it would have. Revisions 31 and 32 end the questions with the history
    block's checklists, so the last question may be a checklist (its likely answers: the first option and
    "none of these") or a yes/no question (its likely answer: "no")."""
    pod, ids = _pod(pod_factory, 5103, ("dahiliye",))
    pod.inference.call_s = 0.0
    sid, _ = await pod.begin(ids["dahiliye"]["tc"])
    state = (await _narrative(pod, sid, "Üç gündür başım ağrıyor.", done=True)).json()
    for n in range(120):
        await pod.services.prefetch.drain()
        if state["screen"] != "question" or "/internal/note" in pod.inference.ahead:
            break
        body = {**acceptance.answer_for(state["question"], False), "client_ts": f"t{n}"}
        state = (await pod.client.post(f"/api/v1/sessions/{sid}/answers", json=body)).json()
    q = state["question"]
    assert state["screen"] == "question" and q["kind"] in ("yes_no", "multi_choice"), "the last question"
    codes = [o["code"] for o in q.get("options") or []]
    # An answer none of its futures took: "yes" to a yes/no question, else a checklist's second option.
    other = "yes" if q["kind"] == "yes_no" else [next(c for c in codes[1:] if c != "none")]
    # Again, slowly this time, so the calls are still running when the patient answers.
    await pod.services.prefetch.close()
    pod.inference.path_s = {"/internal/note": 2.0, "/internal/story": 2.0}
    booth = BoothService(pod.services)
    pod.services.prefetch.spawn(booth.lookahead(uuid.UUID(sid)))
    for _ in range(200):  # the note and the story for "no" (and "I don't know") are asked ahead
        if len(pod.services.prefetch.pending(uuid.UUID(sid))) >= 2:
            break
        await asyncio.sleep(0.01)
    await asyncio.sleep(0.3)
    made = [e.task for e in pod.services.prefetch.pending(uuid.UUID(sid))]
    assert len(made) >= 2 and not any(t.done() for t in made), "the note and the story for 'no'"
    r = await pod.client.post(
        f"/api/v1/sessions/{sid}/answers",
        json={"item_id": q["item_id"], "value": other, "mode": "typed", "client_ts": "last"},
    )
    assert r.status_code == 200 and r.json()["screen"] in ("question", "confirm"), r.text
    await pod.services.prefetch.drain()
    assert all(t.cancelled() for t in made), "the calls made for 'no' are cancelled"
    assert set(pod.inference.cancelled) == {"/internal/note", "/internal/story"}
    assert pod.services.prefetch.pending(uuid.UUID(sid)) == [] or all(
        e.task not in made for e in pod.services.prefetch.pending(uuid.UUID(sid))
    )


async def test_prefetch_never_skips_a_red_flag_and_changes_nothing_asked(pod_factory) -> None:
    """The same visit with prefetch on and off, a red flag answered "yes" on the way: the same questions in
    the same order, the same red flag latched, the same row."""
    runs = []
    for seed, prefetch in ((5104, "on"), (5114, "off")):
        pod, ids = _pod(pod_factory, seed, ("dahiliye",), prefetch=prefetch)
        pod.inference.call_s = 0.0
        sid, state = await pod.begin(ids["dahiliye"]["tc"])
        state = (await _narrative(pod, sid, "Birkaç gündür halsizim, iştahım yok.", done=True)).json()
        from onvizit_api.engine_adapter import catalogue

        red_flags = {
            c["item_id"] for c in catalogue(pod.services.registry, "dahiliye", []) if c.get("red_flag")
        }
        asked: list[str] = []
        red_said = None
        for n in range(120):
            if state["screen"] == "confirm":
                decisions = [
                    {"fact_id": f["fact_id"], "decision": "confirm"} for f in state["pending_confirmations"]
                ]
                state = (
                    await pod.client.post(
                        f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions}
                    )
                ).json()
                continue
            if state["screen"] != "question":
                break
            await pod.services.prefetch.drain()  # every future of this screen played ahead
            q = state["question"]
            asked.append(q["item_id"])
            value = acceptance.answer_for(q, False)["value"]
            if q["kind"] == "yes_no" and red_said is None and q["item_id"] in red_flags:
                value, red_said = "yes", q["item_id"]
            r = await pod.client.post(
                f"/api/v1/sessions/{sid}/answers",
                json={"item_id": q["item_id"], "value": value, "mode": "typed", "client_ts": f"t{n}"},
            )
            assert r.status_code == 200, r.text
            state = r.json()
        await pod.settle()
        row = await pod.row(ids["dahiliye"]["tc"])
        runs.append((asked, red_said, row["red"], state["screen"], pod.inference.ahead))
    (
        (asked_on, red_on, row_red_on, end_on, ahead_on),
        (asked_off, red_off, row_red_off, end_off, ahead_off),
    ) = runs
    assert red_on is not None, "a red-flag question was asked and answered yes"
    assert asked_on == asked_off and red_on == red_off and end_on == end_off
    assert row_red_on == row_red_off and row_red_on, "the red flag is latched with prefetch on"
    assert ahead_on and not ahead_off, "prefetch played answers ahead only when on"


async def test_the_end_check_takes_the_note_and_story_made_ahead(pod_factory) -> None:
    # The write waits for the texts here (``wait``), so the request shows what it took.
    pod, ids = _pod(pod_factory, 5105, ("dahiliye",), previsit_texts="wait")
    pod.inference.call_s = 0.2
    sid, _ = await pod.begin(ids["dahiliye"]["tc"])
    state = (await _narrative(pod, sid, "Üç gündür başım ağrıyor.", done=True)).json()
    for n in range(120):
        await pod.services.prefetch.drain()
        if state["screen"] != "question":
            break
        asked_ahead = pod.inference.ahead.count("/internal/story")
        q = state["question"]
        body = {**acceptance.answer_for(q, False), "client_ts": f"t{n}"}
        state = (await pod.client.post(f"/api/v1/sessions/{sid}/answers", json=body)).json()
    assert state["screen"] == "confirm", state["screen"]
    assert asked_ahead >= 1, "on the last question, its end check's story was asked ahead"
    assert pod.inference.ahead.count("/internal/story") == asked_ahead, "the end check made none again"
    before = pod.inference.model_calls("/internal/story")
    decisions = [{"fact_id": f["fact_id"], "decision": "confirm"} for f in state["pending_confirmations"]]
    r = await pod.client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
    # The questions and the end check are done: the row is written now (the closing question, owner decision
    # 106, comes before the read-back and changes neither text).
    assert r.status_code == 200 and r.json()["screen"] in ("story", "question"), r.text
    assert pod.inference.model_calls("/internal/story") == before, "the story made ahead was taken"
    timing = acceptance.parse_server_timing(r.headers["server-timing"])
    assert "prefetch-story" in timing and "lane-story" not in timing


# ── how the story is read ────────────────────────────────────────────────────────────────────────────


async def test_by_default_every_story_turn_waits_for_the_models_reading(pod_factory) -> None:
    """Owner decision 159: the booth waits for the model's reading of the story before it goes on, so a red
    flag only the model reads is asked before any other question. No setting needed: it is the default."""
    pod, ids = _pod(pod_factory, 5111, ("dahiliye",))
    assert await BoothService(pod.services).story_reading() == "wait"
    pod.inference.call_s = 1.0
    sid, _ = await pod.begin(ids["dahiliye"]["tc"])
    started = time.perf_counter()
    r = await _narrative(pod, sid, "Birkaç gündür halsizim, iştahım yok.")
    assert r.status_code == 200 and time.perf_counter() - started >= 1.0, "the turn waited for the model"
    assert pod.services.streamed_turns.pending(uuid.UUID(sid)) == []
    rows = await pod.fetch(
        "SELECT payload FROM events WHERE session_id = $1 AND type = 'facts_extracted' ORDER BY seq",
        uuid.UUID(sid),
    )
    payloads = [p if isinstance(p, dict) else json.loads(p) for p in (r["payload"] for r in rows)]
    assert len(payloads) == 1 and payloads[0]["skipped"] is None and payloads[0]["run_id"]


async def test_the_background_reading_is_an_admin_setting_and_never_the_default(pod_factory) -> None:
    from onvizit_api import settings_registry as reg

    spec = reg.REGISTRY["model.story_reading"]
    assert spec.default == "wait" and spec.schema["enum"] == ["wait", "background"]
    assert spec.applied_by == reg.API and spec.takes_effect == reg.LIVE and spec.page == "Settings › Model"
    with pytest.raises(reg.SettingRefused):
        reg.validate("model.story_reading", "streamed")
    pod, _ = _pod(pod_factory, 5112, ("dahiliye",))
    booth = BoothService(pod.services)
    await pod.set_setting("model.story_reading", "background")
    assert await booth.story_reading() == "background"
    await pod.set_setting("model.story_reading", "wait")
    assert await booth.story_reading() == "wait"

    async def unreadable() -> dict[str, Any]:
        raise RuntimeError("settings table down")

    pod.services.live.get = unreadable  # type: ignore[method-assign]
    assert await booth.story_reading() == "wait", "settings that cannot be read: the safe default"


@dataclass
class DeadlineModel(VllmStyleModel):
    """The first reading of a story turn takes longer than the extraction lane's deadline; the next ones
    answer in ``late_s`` with ``late_facts``."""

    first_s: float = 30.0
    late_s: float = 0.5
    late_facts: list[dict[str, Any]] = field(default_factory=list)
    extracts: int = 0

    async def handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/internal/extract":
            self.extracts += 1
            if self.extracts == 1:
                await asyncio.sleep(self.first_s)
            else:
                self.extract_facts = list(self.late_facts)
                await asyncio.sleep(self.late_s)
        return await super().handle(request)


async def test_a_reading_past_the_deadline_goes_on_and_a_late_red_flag_is_asked_at_once(
    pod_factory, caplog
) -> None:
    """Owner decision 159, the bound: the turn waits for the model's reading at most the extraction lane's
    deadline (``model.timeout_ms.extraction`` + 3 s; 1 s + 3 s here). Past it the booth goes on with the
    rules' reading, ``narrative_wait_cut`` says so (codes only, never the patient's words) and the model
    reads the turn again in the background; no later answer waits for it. The red flag that reading finds is
    the next question, before any other; once the patient confirms it the row is red (the pod: no staff
    alert, no RED screen, owner decision)."""
    import logging

    words = "Dünden beri halsizim, nefesim bir tuhaf, oturduğum yerde bile zorlanıyorum."
    model = DeadlineModel(call_s=0.0)
    model.late_facts = [
        {
            "item_id": "breathless_at_rest",
            "value": "yes",
            "value_tr": "Evet",
            "label_tr": "Dinlenirken ağır nefes darlığı",
            "spans": [{"start": 0, "end": len(words) - 1}],
        }
    ]
    gen = IdentityGenerator(seed=5113)
    one = case(gen, "dahiliye", age=45, sex="F")
    pod = pod_factory(one, inference=model, lane_timeout_ms=1000)
    pod.client._transport.drain_replies = False  # type: ignore[attr-defined] - the pod's own pace
    await pod.set_setting("model.timeout_ms.extraction", 1000)
    sid, _ = await pod.begin(one.person.tc)
    started = time.perf_counter()
    with caplog.at_level(logging.INFO):
        r = await _narrative(pod, sid, words, done=True)
    took = time.perf_counter() - started
    assert r.status_code == 200, r.text
    assert 4.0 <= took < 10.0, f"the wait ends at the deadline, {took:.1f} s"
    state = r.json()
    assert state["screen"] == "question", "the booth goes on with the rules' reading"
    cut = [m.getMessage() for m in caplog.records if m.getMessage().startswith("narrative_wait_cut")]
    assert cut and "mode=wait late_read=background" in cut[0]
    assert all(w not in "\n".join(m.getMessage() for m in caplog.records) for w in ("garip", "tarafım"))
    jobs = pod.services.streamed_turns.pending(uuid.UUID(sid))
    assert len(jobs) == 1, "the model reads the turn again in the background"
    await pod.services.streamed_turns.drain()
    rows = await pod.fetch(
        "SELECT payload FROM events WHERE session_id = $1 AND type = 'facts_extracted' ORDER BY seq",
        uuid.UUID(sid),
    )
    payloads = [p if isinstance(p, dict) else json.loads(p) for p in (r["payload"] for r in rows)]
    assert payloads[0]["skipped"] == "lane_unavailable" and payloads[0]["run_id"]
    assert "breathless_at_rest" not in {f["item_id"] for f in payloads[0]["facts"]}, "only the model reads it"
    late = [p for p in payloads if p.get("origin") == "late"]
    assert len(late) == 1 and [f["item_id"] for f in late[0]["facts"]] == ["breathless_at_rest"]
    # The next answer brings the red flag the late reading found, before any other question.
    first = state["question"]
    if first["item_id"] != "breathless_at_rest":
        body = {**acceptance.answer_for(first, False), "client_ts": "a1"}
        state = (await pod.client.post(f"/api/v1/sessions/{sid}/answers", json=body)).json()
    assert state["screen"] == "question" and state["question"]["item_id"] == "breathless_at_rest", state
    assert model.extracts == 2, "no later answer read the turn again"
    body = {
        "item_id": "breathless_at_rest",
        "mode": "typed",
        "skipped": False,
        "value": "yes",
        "client_ts": "a2",
    }
    r = await pod.client.post(f"/api/v1/sessions/{sid}/answers", json=body)
    assert r.status_code == 200, r.text
    rows = await pod.fetch("SELECT red FROM previsit_record WHERE tc = $1", one.person.tc)
    assert [x["red"] for x in rows] == [True], "confirmed, the late red flag makes the row red"


# ── model.story_reading = background ─────────────────────────────────────────────────────────────────


async def test_a_story_turn_without_a_red_flag_does_not_wait_for_the_model(pod_factory) -> None:
    pod, ids = _pod(pod_factory, 5106, ("dahiliye",))
    await pod.set_setting("model.story_reading", "background")
    pod.inference.call_s = 2.0
    sid, _ = await pod.begin(ids["dahiliye"]["tc"])
    started = time.perf_counter()
    r = await _narrative(pod, sid, "Birkaç gündür halsizim, iştahım yok.")
    assert r.status_code == 200 and time.perf_counter() - started < 1.0
    jobs = pod.services.streamed_turns.pending(uuid.UUID(sid))
    assert len(jobs) == 1 and not jobs[0].model.done(), "the model reads the turn while the booth goes on"
    r = await _narrative(pod, sid, None, done=True)  # type: ignore[arg-type]
    assert r.json()["screen"] == "question", "the booth goes on to the questions"
    await pod.services.streamed_turns.drain()
    rows = await pod.fetch(
        "SELECT payload FROM events WHERE session_id = $1 AND type = 'facts_extracted' ORDER BY seq",
        uuid.UUID(sid),
    )
    payloads = [p if isinstance(p, dict) else json.loads(p) for p in (r["payload"] for r in rows)]
    assert payloads[0]["skipped"] == "streamed" and payloads[0]["run_id"] is None
    assert any(p.get("origin") == "late" and p.get("run_id") for p in payloads), "the model's reading is in"


async def test_a_story_turn_naming_a_red_flag_still_waits_for_the_model(pod_factory) -> None:
    pod, ids = _pod(pod_factory, 5107, ("dahiliye",))
    await pod.set_setting("model.story_reading", "background")
    pod.inference.call_s = 1.0
    sid, _ = await pod.begin(ids["dahiliye"]["tc"])
    started = time.perf_counter()
    r = await _narrative(pod, sid, "Dün akşamdan beri dışkım simsiyah geliyor.")
    assert r.status_code == 200 and time.perf_counter() - started >= 1.0
    assert pod.services.streamed_turns.pending(uuid.UUID(sid)) == []


async def test_the_answer_that_ends_the_questions_applies_a_reading_still_running(pod_factory) -> None:
    """The model is slower than the rest of the questions: the answer that ends them waits for the story
    turn's reading still running, and its told fact is in the end check."""
    pod, ids = _pod(pod_factory, 5108, ("dahiliye",), prefetch="off", narrative_wait_s=60.0)
    await pod.set_setting("model.story_reading", "background")
    words = "Birkaç gündür halsizim, iştahım yok, bir de sigara içiyorum."
    pod.inference.extract_facts = [
        {
            "item_id": "smoking",
            "value": "current",
            "value_tr": "Evet, içiyorum",
            "label_tr": "Sigara",
            "spans": [{"start": words.index("sigara"), "end": len(words) - 1}],
        }
    ]
    pod.inference.call_s, pod.inference.path_s = 0.0, {"/internal/extract": 45.0}
    sid, _ = await pod.begin(ids["dahiliye"]["tc"])
    started = time.perf_counter()
    await _narrative(pod, sid, words)
    state = (await _narrative(pod, sid, None, done=True)).json()  # type: ignore[arg-type]
    asked, waits = [], []
    for n in range(120):
        if state["screen"] != "question":
            break
        q = state["question"]
        asked.append(q["item_id"])
        body = {**acceptance.answer_for(q, False), "client_ts": f"t{n}"}
        t0 = time.perf_counter()
        state = (await pod.client.post(f"/api/v1/sessions/{sid}/answers", json=body)).json()
        waits.append(time.perf_counter() - t0)
    assert state["screen"] == "confirm", state["screen"]
    assert time.perf_counter() - started - waits[-1] < 45.0, "the questions ended before the model answered"
    assert waits[-1] >= 1.0, "the answer that ended the questions waited for the reading"
    assert "smoking" not in asked
    assert "smoking" in {f["item_id"] for f in state["pending_confirmations"]}
    assert pod.services.streamed_turns.pending(uuid.UUID(sid)) == []


async def test_a_long_story_naming_a_red_flag_never_leaves_the_booth_without_an_answer(pod_factory) -> None:
    """Site run 2026-12-22 (s5): a long, detailed story whose reading took 30 s ended the visit with no answer
    (``no_body``). The rules see a red flag in it, so the booth waits for the model, but never longer than
    ``ONVIZIT_NARRATIVE_WAIT_S``; it then goes on with the rules' reading, the red flag asked first, and the
    model's reading lands as the turn's late read when it comes."""
    pod, ids = _pod(pod_factory, 5109, ("dahiliye",), narrative_wait_s=2.0)
    await pod.set_setting("model.story_reading", "background")
    pod.inference.call_s, pod.inference.path_s = 0.0, {"/internal/extract": 30.0}
    sid, _ = await pod.begin(ids["dahiliye"]["tc"])
    words = (
        "Üç haftadır sırtımda ve belimde ağrı var, sabahları daha kötü, merdiven çıkarken artıyor. "
        "Dün akşamdan beri dışkım simsiyah geliyor, biraz da başım dönüyor. Ağrı kesici kullandım, "
        "ilk günler iyi geldi ama son bir haftadır hiç geçmiyor, geceleri uyanıyorum, iştahım da azaldı."
    )
    started = time.perf_counter()
    r = await _narrative(pod, sid, words)
    took = time.perf_counter() - started
    assert r.status_code == 200 and isinstance(r.json(), dict), r.text
    assert 2.0 <= took < 6.0, took
    state = r.json()
    assert state["screen"] in ("narrative", "question"), state["screen"]
    assert len(pod.services.streamed_turns.pending(uuid.UUID(sid))) == 1, "the model's reading goes on"
    await pod.services.streamed_turns.close()


async def test_the_end_texts_are_made_in_the_background(pod_factory) -> None:
    """Site run 2026-12-22: about 21 s after the end check. The note and the story are made in the background
    (``ONVIZIT_PREVISIT_TEXTS=background``): the end check answers at once, the closing screens go on, the
    story's read-back says ``story_not_ready`` (the booth's preparing view) until they are in, and the row
    is then written with them."""
    pod, ids = _pod(pod_factory, 5110, ("dahiliye",), prefetch="off")
    pod.inference.call_s, pod.inference.path_s = 0.0, {"/internal/note": 1.5, "/internal/story": 1.5}
    tc = ids["dahiliye"]["tc"]
    sid, _ = await pod.begin(tc)
    state = (await _narrative(pod, sid, "Üç gündür başım ağrıyor.", done=True)).json()
    for n in range(120):
        if state["screen"] != "question":
            break
        body = {**acceptance.answer_for(state["question"], False), "client_ts": f"t{n}"}
        state = (await pod.client.post(f"/api/v1/sessions/{sid}/answers", json=body)).json()
    assert state["screen"] == "confirm", state["screen"]
    decisions = [{"fact_id": f["fact_id"], "decision": "confirm"} for f in state["pending_confirmations"]]
    started = time.perf_counter()
    r = await pod.client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
    # The two texts take 6 s on the one background slot; the end check answers before.
    assert r.status_code == 200 and time.perf_counter() - started < 4.5, "the end check does not wait"
    story = await pod.client.get(f"/api/v1/sessions/{sid}/story")  # the booth's first ask
    if r.json()["screen"] == "story":
        assert story.status_code == 409 and story.json()["error"]["code"] == "story_not_ready"
    await pod.settle()
    rows = await pod.fetch("SELECT status FROM previsit_record WHERE tc = $1", tc)
    assert [x["status"] for x in rows] == ["filled"], "the row is written once the texts are in"
    assert (
        pod.inference.model_calls("/internal/note") == 1 and pod.inference.model_calls("/internal/story") == 1
    )
    if r.json()["screen"] == "story":
        assert (await pod.story(sid)).status_code == 200


# ── the table ────────────────────────────────────────────────────────────────────────────────────────


@pytest.mark.skipif(not os.environ.get("ONVIZIT_LATENCY_SIM"), reason="whole visits at 6 s a model call")
async def test_latency_table_before_and_after(pod_factory, capsys) -> None:
    think_s = float(os.environ.get("ONVIZIT_LATENCY_THINK_S", "3"))
    departments = tuple(os.environ.get("ONVIZIT_LATENCY_DEPARTMENTS", "dahiliye,kadin_dogum").split(","))
    # ``site``: the latencies of the site run of 2026-12-22 (an extraction 22 s, the note and the story 20 s
    # each: a draft and a judge of 10 s); default: every model call 6 s.
    site = os.environ.get("ONVIZIT_LATENCY_PROFILE") == "site"
    path_s = {"/internal/extract": 22.0, "/internal/note": 10.0, "/internal/story": 10.0} if site else {}
    reports = {}
    modes = os.environ.get("ONVIZIT_LATENCY_MODES", "before,after").split(",")
    for name, settings in (
        ("before", {"prefetch": "off", "previsit_texts": "wait"}),
        ("after", {}),
    ):
        if name not in modes:
            continue
        pod, ids = _pod(pod_factory, 5200 + len(reports), departments, **settings)
        pod.inference.path_s = dict(path_s)
        reports[name] = await _visits(pod, ids, think_s)
        await pod.services.prefetch.drain()
        await pod.services.streamed_turns.drain()
    with capsys.disabled():
        for name, report in reports.items():
            print(f"\n== {name} ==")
            print(latency.step_lines([latency.Step(**s) for s in report["steps"]]), end="")
            print(latency.table(report), end="")
        print("\n== all steps, next screen ready (s) ==")
        for name, report in reports.items():
            st = report["by_department"]["all"]["next"]
            au = report["by_department"]["all"]["audio"]
            f = latency._fmt  # noqa: SLF001
            print(
                f"{name:<7} n={st['n']} p50={f(st['p50'])} p90={f(st['p90'])} p95={f(st['p95'])} "
                f"p99={f(st['p99'])} max={f(st['max'])} | audio p50={f(au['p50'])} p95={f(au['p95'])}"
            )
    out = os.environ.get("ONVIZIT_LATENCY_JSON")
    if out:
        Path(out).write_text(json.dumps(reports, indent=1), encoding="utf-8")
    for report in reports.values():
        assert all(code == "done" for code in report["visits"].values()), report["visits"]
