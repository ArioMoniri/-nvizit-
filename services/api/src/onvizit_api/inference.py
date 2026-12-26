"""Client for services/inference lanes. Failures never block a session; every call is MEDLOGged."""

from __future__ import annotations

import asyncio
import contextlib
import contextvars
import logging
import time
import uuid
from collections.abc import Awaitable, Callable, Iterator, Mapping
from dataclasses import dataclass
from typing import Any

import httpx
from onvizit_obs.endpoints import calling

from onvizit_api import step_timing
from onvizit_api.canonical import hash_obj
from onvizit_api.ids import uuid7
from onvizit_api.metrics import INFERENCE_CALLS, INFERENCE_LATENCY, OPTIONAL_STEP_FAILED, PREFETCH
from onvizit_api.prefetch import LanePrefetch, key_of

ACTOR_ROLE = "api"
#: A lane call made ahead of the patient's answer asks the speech service for its background class.
PRIORITY_HEADER = "X-Onvizit-Priority"
#: Inside :meth:`InferenceClient.speculating`: ``(session id, event seq)`` of the future being played.
_SPECULATING: contextvars.ContextVar[tuple[uuid.UUID, int] | None] = contextvars.ContextVar(
    "onvizit_speculating", default=None
)
log = logging.getLogger("onvizit.api.inference")
VOICE_TIMEOUT_S = 120.0


@dataclass(frozen=True)
class LaneResult:
    lane: str
    run_id: uuid.UUID
    ok: bool
    body: dict[str, Any] | None
    latency_ms: int
    outcome: str
    input_ref: str
    model_id: str = "unknown"
    model_version: str = "unknown"
    remote_run: bool = False


#: The api waits this much longer than a lane's model timeout (``model.timeout_ms.<lane>``), so the lane's
#: own answer (its fallback, or its 504) arrives before the api gives up.
LANE_MARGIN_MS = 3000
#: The speech service's lane list (which lanes are on) is read at the first lane call after start (the boot
#: itself calls nothing but the database). While it is not known (the service did not answer), it is asked
#: again at most this often. Once known it is read again only when a setting changes
#: (:meth:`InferenceClient.forget_lanes`).
LANES_RETRY_S = 60.0
#: After a setting changed, the lane list is read again at once and once more this many seconds later: the
#: speech service applies the panel's settings on its own pull (every 15 s).
LANES_SETTLE_S = 20.0
#: Paths the speech service answers ``lane_disabled`` while their lane is off; the api never calls them then.
#: Any other path that answers ``lane_disabled`` once is added for as long as its lane stays off.
LANE_GATED_PATHS = {"/internal/rank": "ranker", "/internal/rank/plan": "ranker"}

#: A call the patient waits on between answers (the planner, the ranker, the reading of one answer or of a
#: reply's other words, a follow-up or side reply, a translation) is cut at ``model.interactive_budget_ms``
#: (site round 16, 2026-12-23: a thinking model kept the booth waiting up to the planner's 20 s). The speech
#: service is told to stop its model call this much earlier, so its own answer (the fallback) still comes in
#: the budget. The one exception is the reading after the story, which owner decision 159 waits for (the
#: extraction deadline); background lanes keep their own timeouts.
INTERACTIVE_MARGIN_MS = 300

#: A clip is one request; a video is submitted and polled by the speech service until it is done.
MEDIA_RENDER_TIMEOUT_S = {"voice": 60.0, "video": 600.0}


def _json_or_none(resp: httpx.Response) -> Any:
    try:
        return resp.json()
    except ValueError:
        return None


class InferenceClient:
    def __init__(
        self,
        base_url: str,
        token: str,
        client: httpx.AsyncClient,
        *,
        rank_deadline_ms: int = 800,
        lane_timeout_ms: int = 8000,
        rank_plan_deadline_ms: int = 15000,
        sweep_deadline_ms: int = 4000,
        text_deadline_ms: int = 90000,
        icd_deadline_ms: int = 60000,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._token = token
        self._client = client
        self.rank_deadline_ms = rank_deadline_ms
        self.lane_timeout_ms = lane_timeout_ms
        self.rank_plan_deadline_ms = rank_plan_deadline_ms
        # Red check and context flags: nobody waits for them, so their own short deadline.
        self.sweep_deadline_ms = sweep_deadline_ms
        # The note and the story are background work: a model call with retries, then the judge.
        self.text_deadline_ms = text_deadline_ms
        # The ICD council: seats, the table check and one verify call per kept code. Nobody waits for it.
        self.icd_deadline_ms = icd_deadline_ms
        self.activity_interval_s = 30.0
        self._last_activity = float("-inf")
        #: The runtime settings as they stand now (``LiveValues.get``); the per-lane model timeouts are read
        #: from them. None: the registry defaults.
        self.settings: Callable[[], Awaitable[Mapping[str, Any]]] | None = None
        #: Which lanes the speech service has switched on (``lane_enabled``); None: not known yet.
        self._lanes: dict[str, bool] | None = None
        self._lanes_at = float("-inf")
        #: Booth latency: the lane calls made ahead of the patient's answer (``prefetch.py``); None: off.
        self.prefetch: LanePrefetch | None = None
        #: Whether the lane list was ever read (a ``lane_disabled`` answer alone does not make it known).
        self._lanes_read = False
        #: When the lane list is to be read again (a setting changed); empty: only while it is unknown.
        self._lanes_due: list[float] = []
        #: Paths that answered ``lane_disabled`` -> their lane; not called while that lane stays off.
        self._off_paths: dict[str, str] = dict(LANE_GATED_PATHS)
        self.clock: Callable[[], float] = time.monotonic

    async def refresh_lanes(self) -> bool:
        """Reads which lanes the speech service has switched on (``GET /internal/models``) now: at the first
        lane call after start, and again when a setting changes. False when the service did not answer (the
        list stays as it was; unknown until it answers)."""
        self._lanes_at = self.clock()
        try:
            resp = await self._client.get(
                f"{self.base_url}/internal/models", headers=self._headers(), timeout=2.0
            )
            body = resp.json() if resp.status_code == 200 else None
        except (httpx.HTTPError, ValueError):
            return False
        lanes = body.get("lanes") if isinstance(body, dict) else None
        if not isinstance(lanes, list):
            return False
        self._lanes = {
            str(item["lane"]): bool(item.get("enabled", True))
            for item in lanes
            if isinstance(item, dict) and "lane" in item
        }
        self._lanes_read = True
        return True

    def forget_lanes(self) -> None:
        """A setting changed in the panel: the lane list is read again at the next call, and once more
        :data:`LANES_SETTLE_S` seconds later (the speech service applies settings on its own pull)."""
        now = self.clock()
        self._lanes_due = [now, now + LANES_SETTLE_S]

    async def lane_enabled(self, lane: str) -> bool:
        """Whether the speech service has ``lane`` switched on. The list is read once, at the first call
        after start (:meth:`refresh_lanes`), and again after a setting changes; while it is unknown it is
        asked at most every :data:`LANES_RETRY_S` seconds. The ranker is off on the pod by design (its 0.8 s
        deadline is shorter than the pod model's answers): a lane that is off is not called at all. True
        when the service does not say (the call is made, as before)."""
        now = self.clock()
        due = bool(self._lanes_due) and now >= self._lanes_due[0]
        if due:
            self._lanes_due = [t for t in self._lanes_due if t > now]
        if due or (not self._lanes_read and now - self._lanes_at >= LANES_RETRY_S):
            await self.refresh_lanes()
        return True if self._lanes is None else self._lanes.get(lane, True)

    async def _lane_off(self, path: str) -> bool:
        """A call to a path its lane gates while that lane is off is not made."""
        gate = self._off_paths.get(path)
        return gate is not None and not await self.lane_enabled(gate)

    def _learn_off(self, lane: str, path: str) -> None:
        """``path`` answered ``lane_disabled``: its lane is off now (whatever the list said), until the list
        is read again."""
        self._off_paths[path] = lane
        if self._lanes is None:
            self._lanes = {}
        self._lanes[lane] = False

    async def interactive_budget_ms(self) -> int:
        """``model.interactive_budget_ms`` (live; its default when the table cannot be read)."""
        from onvizit_api import settings_registry as reg

        key = "model.interactive_budget_ms"
        budget = int(reg.REGISTRY[key].default)
        if self.settings is not None:
            try:
                budget = int((await self.settings())[key])
            except Exception:  # noqa: BLE001 - the settings table unreachable: the default stands
                budget = int(reg.REGISTRY[key].default)
        return budget

    async def _interactive(self, own_ms: int) -> tuple[int, int, bool]:
        """(the api's wait, the speech service's deadline, whether the budget shortened it) of a call the
        patient waits on: its own wait, never longer than the interactive budget."""
        budget = await self.interactive_budget_ms()
        wait = min(own_ms, budget)
        return wait, max(100, wait - INTERACTIVE_MARGIN_MS), budget < own_ms

    async def lane_deadline_ms(self, lane: str, floor_ms: int) -> int:
        """How long to wait for a ``planner``, ``extraction`` or ``summary`` call: the lane's model timeout
        (``model.timeout_ms.<lane>``, live) plus :data:`LANE_MARGIN_MS`, and never less than ``floor_ms``.
        A summary call is a draft and then the judge: two model calls."""
        from onvizit_api import settings_registry as reg

        key = f"model.timeout_ms.{lane}"
        timeout_ms = reg.REGISTRY[key].default
        if self.settings is not None:
            try:
                timeout_ms = int((await self.settings())[key])
            except Exception:  # noqa: BLE001 - the settings table unreachable: the default stands
                timeout_ms = reg.REGISTRY[key].default
        calls = 2 if lane == "summary" else 1
        return max(floor_ms, calls * timeout_ms + LANE_MARGIN_MS)

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self._token}", "X-Onvizit-Actor-Role": ACTOR_ROLE}

    @contextlib.contextmanager
    def speculating(self, session_id: uuid.UUID, seq: int) -> Iterator[None]:
        """Inside: a lane call is not made but started ahead (:class:`LanePrefetch`) for a future of the
        session at event ``seq``; the caller gets a failed result (outcome ``prefetched``) and goes on."""
        token = _SPECULATING.set((session_id, seq))
        try:
            yield
        finally:
            _SPECULATING.reset(token)

    async def call(
        self,
        lane: str,
        path: str,
        body: dict[str, Any],
        deadline_ms: int,
        input_ref_obj: Any,
        metric_lane: str | None = None,
        interactive: bool = False,
    ) -> LaneResult:
        """``lane`` is the MEDLOG lane; ``metric_lane`` (default ``lane``) labels the metrics. A call whose
        path and body are exactly those of a prefetched one takes that run's answer (``prefetch.py``).
        ``interactive``: the patient waits on it and ``deadline_ms`` is the interactive budget; a call that
        ran into it is logged as cut (#414)."""
        name = metric_lane or lane
        prefetch = self.prefetch
        if prefetch is None:
            return await self._call(
                lane, path, body, deadline_ms, input_ref_obj, metric_lane, interactive=interactive
            )
        key = key_of(path, body)
        speculating = _SPECULATING.get()
        if speculating is not None:
            session_id, seq = speculating
            prefetch.start(
                session_id,
                seq,
                key,
                name,
                lambda: self._call(lane, path, body, deadline_ms, input_ref_obj, metric_lane, ahead=True),
            )
            return LaneResult(lane, uuid7(), False, None, 0, "prefetched", "")
        try:
            session_id = uuid.UUID(str(body.get("session_id")))
        except ValueError:
            session_id = None
        entry = prefetch.take(session_id, key) if session_id is not None else None
        if entry is not None:
            started = time.perf_counter()
            try:
                res: LaneResult | None = await asyncio.shield(entry.task)
            except Exception:  # noqa: BLE001 - the run failed or was cancelled: the call is made now
                res = None
            finally:  # also when the caller's own deadline cuts the wait
                step_timing.add(f"prefetch-{name}", time.perf_counter() - started)
            if res is not None and res.ok:
                PREFETCH.labels(lane=name, outcome="hit").inc()
                return res
            PREFETCH.labels(lane=name, outcome="failed").inc()
        return await self._call(
            lane, path, body, deadline_ms, input_ref_obj, metric_lane, interactive=interactive
        )

    async def _call(
        self,
        lane: str,
        path: str,
        body: dict[str, Any],
        deadline_ms: int,
        input_ref_obj: Any,
        metric_lane: str | None = None,
        ahead: bool = False,
        interactive: bool = False,
    ) -> LaneResult:
        """One lane call. ``ahead``: made before the patient's answer, at the model server's background
        priority (a patient's own call is never queued behind it). A lane the speech service has switched
        off is not called: the answer is the outcome ``disabled`` at once (the caller's deterministic
        fallback), never an error and never a round trip."""
        run_id = uuid7()
        payload = {**body, "run_id": str(run_id)}
        input_ref = f"sha256:{hash_obj(input_ref_obj)}"
        if await self._lane_off(path):
            INFERENCE_CALLS.labels(lane=metric_lane or lane, outcome="disabled").inc()
            return LaneResult(
                lane=lane,
                run_id=run_id,
                ok=False,
                body=None,
                latency_ms=0,
                outcome="disabled",
                input_ref=input_ref,
            )
        started = time.perf_counter()
        outcome = "ok"
        data: dict[str, Any] | None = None
        error_body: Any = None
        try:
            with calling(metric_lane or lane):  # the lane, in the drill-down of the endpoint's calls
                resp = await asyncio.wait_for(
                    self._client.post(
                        f"{self.base_url}{path}",
                        json=payload,
                        timeout=deadline_ms / 1000,
                        headers={**self._headers(), PRIORITY_HEADER: "background"}
                        if ahead
                        else self._headers(),
                    ),
                    timeout=deadline_ms / 1000,
                )
            if resp.status_code == 504:
                outcome = "deadline"
            elif resp.status_code >= 400:
                outcome = f"http_{resp.status_code // 100}xx"
                error_body = _json_or_none(resp)
                code = (error_body or {}).get("error", {}) if isinstance(error_body, dict) else {}
                if isinstance(code, dict) and code.get("code") == "lane_disabled":
                    outcome = "disabled"  # switched off on purpose: the deterministic order is used
                    self._learn_off(lane, path)
            else:
                parsed = resp.json()
                if isinstance(parsed, dict):
                    data = parsed
                else:
                    outcome = "invalid_body"
        except TimeoutError:
            outcome = "deadline"
        except httpx.TimeoutException:
            outcome = "deadline"
        except (httpx.HTTPError, ValueError):
            outcome = "error"
        except asyncio.CancelledError:  # the caller's own deadline cut the wait: counted all the same
            step_timing.add(f"lane-{metric_lane or lane}", time.perf_counter() - started)
            raise
        latency_ms = int((time.perf_counter() - started) * 1000)
        step_timing.add(f"lane-{metric_lane or lane}", time.perf_counter() - started)
        INFERENCE_CALLS.labels(lane=metric_lane or lane, outcome=outcome).inc()
        # One line per lane call in var/log/api.log: what the api waited for and what came back. A
        # lane's own verdict (its MEDLOG outcome) is in the inference log; never any text here.
        said = (data or {}).get("degraded")
        verdict = {
            "ok": "responded",
            "deadline": "timeout",
            "invalid_body": "invalid",
            "disabled": "disabled",
        }.get(outcome, "error")
        log.log(
            logging.INFO if verdict in ("responded", "disabled") and not said else logging.WARNING,
            "inference_call lane=%s path=%s deadline_ms=%d outcome=%s detail=%s latency_ms=%d degraded=%s",
            metric_lane or lane,
            path,
            deadline_ms,
            verdict,
            outcome,
            latency_ms,
            "yes" if said else "no",
        )
        INFERENCE_LATENCY.labels(lane=metric_lane or lane).observe(latency_ms / 1000)
        if interactive and (outcome == "deadline" or latency_ms >= deadline_ms - INTERACTIVE_MARGIN_MS):
            # The booth goes on with its rules: what was cut, and where (codes and numbers only).
            log.warning(
                "interactive_budget_cut lane=%s path=%s budget_ms=%d latency_ms=%d",
                metric_lane or lane,
                path,
                deadline_ms,
                latency_ms,
            )
            OPTIONAL_STEP_FAILED.labels(step="interactive_budget").inc()
        rid = run_id
        remote = False
        echoed = (data or error_body or {}).get("run_id") if isinstance(data or error_body, dict) else None
        if echoed:
            try:
                rid = uuid.UUID(str(echoed))
                remote = True
            except ValueError:
                rid = run_id
        return LaneResult(
            lane=lane,
            run_id=rid,
            ok=data is not None,
            body=data,
            latency_ms=latency_ms,
            outcome=outcome,
            input_ref=input_ref,
            model_id=str((data or {}).get("model_id", "unknown")),
            model_version=str((data or {}).get("model_version", "unknown")),
            remote_run=remote,
        )

    async def rank(
        self,
        session_id: uuid.UUID,
        eligible: list[str],
        context: dict[str, Any],
        candidates: list[dict[str, Any]] | None = None,
        left_ms: int | None = None,
    ) -> LaneResult:
        """``eligible``: the ids the pick must come from; ``candidates`` (ranker.v2): the same ids with
        signed labels and follow-up precedence. ``left_ms``: what the request's interactive budget still
        leaves (an extraction cut earlier in the same request spent the rest): never waited past it."""
        wait = min(self.rank_deadline_ms, await self.interactive_budget_ms())
        if left_ms is not None:
            wait = max(1, min(wait, left_ms))
        body: dict[str, Any] = {
            "session_id": str(session_id),
            "eligible": eligible,
            "context": context,
            "deadline_ms": wait,
            "ai_processing_cross_border": True,
        }
        if candidates is not None:
            body["candidates"] = candidates
        return await self.call(
            "ranker",
            "/internal/rank",
            body,
            wait,
            {"eligible": eligible, "context": context, "candidates": candidates},
            interactive=wait < self.rank_deadline_ms,
        )

    async def rank_plan(
        self,
        session_id: uuid.UUID,
        eligible: list[str],
        context: dict[str, Any],
        candidates: list[dict[str, Any]],
    ) -> LaneResult:
        """The background rank plan (same inputs as ``rank``), with its own generous deadline; the
        HTTP wait allows one extra second for the lane's own 504."""
        body: dict[str, Any] = {
            "session_id": str(session_id),
            "eligible": eligible,
            "candidates": candidates,
            "context": context,
            "deadline_ms": self.rank_plan_deadline_ms,
            "ai_processing_cross_border": True,
        }
        return await self.call(
            "ranker",
            "/internal/rank/plan",
            body,
            self.rank_plan_deadline_ms + 1000,
            {"eligible": eligible, "context": context, "candidates": candidates, "mode": "plan"},
            metric_lane="ranker_plan",
        )

    async def plan(
        self,
        session_id: uuid.UUID,
        department: str,
        catalogue: list[dict[str, Any]],
        planned: list[str],
        context: dict[str, Any],
    ) -> LaneResult:
        body = {
            "session_id": str(session_id),
            "department": department,
            "catalogue": catalogue,
            "planned": planned,
            "context": context,
            "ai_processing_cross_border": True,
        }
        wait, cut, capped = await self._interactive(
            await self.lane_deadline_ms("planner", self.lane_timeout_ms)
        )
        ref = dict(body)  # the MEDLOG input: the planner's inputs, not the budget
        return await self.call(
            "planner", "/internal/plan", {**body, "deadline_ms": cut}, wait, ref, interactive=capped
        )

    async def extract(
        self,
        session_id: uuid.UUID,
        text: str,
        department: str,
        catalogue: list[dict[str, Any]],
        identifiers: list[str],
        language: str = "tr",
        origin: str = "narrative",
        interactive: bool = False,
    ) -> LaneResult:
        """``text`` is already anonymised; ``identifiers`` travel transiently for a second scrub and are
        never part of the MEDLOG input hash or any log line. ``origin`` ``reply``: the words of one answer
        (the lane asks for a few facts at most, sim review r31 F2). ``interactive``: the patient waits on this
        reading for the next question (a reply between questions): it is cut at the interactive budget like
        the planner. The reading of the story (owner decision 159) keeps the extraction deadline."""
        body: dict[str, Any] = {
            "session_id": str(session_id),
            "text": text,
            "department": department,
            "catalogue": catalogue,
            "identifiers": [i for i in identifiers if i][:10],
            "ai_processing_cross_border": True,
            "language": language,
        }
        if origin != "narrative":
            body["origin"] = origin
        wait = await self.lane_deadline_ms("extraction", self.lane_timeout_ms)
        capped = False
        if interactive:
            wait, cut, capped = await self._interactive(wait)
            body["deadline_ms"] = cut
        return await self.call(
            "extraction",
            "/internal/extract",
            body,
            wait,
            {"text_sha256": hash_obj(text), "department": department},
            interactive=capped,
        )

    async def interpret(
        self,
        session_id: uuid.UUID,
        item: dict[str, Any],
        text: str,
        language: str,
        identifiers: list[str],
    ) -> LaneResult:
        """One free-text answer → candidate values (``text`` already anonymised)."""
        body = {
            "session_id": str(session_id),
            "item": item,
            "text": text,
            "language": language,
            "identifiers": [i for i in identifiers if i][:10],
            "ai_processing_cross_border": True,
        }
        wait, cut, capped = await self._interactive(
            await self.lane_deadline_ms("extraction", self.lane_timeout_ms)
        )
        return await self.call(
            "extraction",
            "/internal/interpret",
            {**body, "deadline_ms": cut},
            wait,
            {"text_sha256": hash_obj(text), "item_id": item.get("item_id"), "language": language},
            interactive=capped,
        )

    async def list_name(
        self,
        session_id: uuid.UUID,
        words: str,
        kind: str,
        names: list[str],
        language: str,
        identifiers: list[str],
    ) -> LaneResult:
        """Unmatched words of a bare list reply → one of ``names`` (the lexicon's nearest) or none
        (``words`` already anonymised)."""
        body = {
            "session_id": str(session_id),
            "words": words,
            "kind": kind,
            "names": names,
            "language": language,
            "identifiers": [i for i in identifiers if i][:10],
            "ai_processing_cross_border": True,
        }
        wait, cut, capped = await self._interactive(
            await self.lane_deadline_ms("extraction", self.lane_timeout_ms)
        )
        return await self.call(
            "extraction",
            "/internal/list-name",
            {**body, "deadline_ms": cut},
            wait,
            {"text_sha256": hash_obj(words), "kind": kind, "language": language},
            interactive=capped,
        )

    def _skipped(self, lane: str, body: dict[str, Any], input_ref_obj: Any) -> LaneResult:
        """A sweep with nothing to read: no call was made and the answer is the empty one."""
        return LaneResult(
            lane=lane,
            run_id=uuid7(),
            ok=True,
            body=body,
            latency_ms=0,
            outcome="skipped",
            input_ref=f"sha256:{hash_obj(input_ref_obj)}",
            model_id="none",
            model_version="none",
        )

    async def red_check(
        self,
        session_id: uuid.UUID,
        text: str,
        department: str,
        catalogue: list[dict[str, Any]],
        identifiers: list[str],
        language: str = "tr",
    ) -> LaneResult:
        """Which signed red-flag questions to ask first, from what the patient told in their own words.

        The answer is ``items``: ids of red-flag items of ``catalogue``, each with the span of a
        verbatim quote in ``text``. It only orders signed questions. It never sets or clears red:
        that is the rules engine over confirmed answers. A miss, a late answer or no model is an
        empty result and the interview goes on as planned. ``identifiers`` (name tokens, TC) travel
        transiently for the scrub and are never part of the MEDLOG input hash or any log line.
        """
        red = [c for c in catalogue if c.get("red_flag")]
        ref = {"text_sha256": hash_obj(text), "department": department, "mode": "red_check"}
        if not red or not text.strip():
            return self._skipped("extraction", {"items": [], "degraded": False}, ref)
        body = {
            "session_id": str(session_id),
            "text": text,
            "department": department,
            "catalogue": red,
            "identifiers": [i for i in identifiers if i][:10],
            "ai_processing_cross_border": True,
            "language": language,
            "deadline_ms": self.sweep_deadline_ms,
        }
        return await self.call(
            "extraction",
            "/internal/red-check",
            body,
            self.sweep_deadline_ms + 500,
            ref,
            metric_lane="red_check",
        )

    async def followup(
        self,
        session_id: uuid.UUID,
        *,
        facts: list[dict[str, str]],
        last_question: str,
        said: str,
        asked: list[str],
        identifiers: list[str],
        deadline_ms: int,
    ) -> LaneResult:
        """RB-41: at most one model-phrased follow-up question from this visit's facts (``question``,
        ``fact_ids``; ``question`` null when there is none or it did not pass the lane's guard). The
        booth waits no longer than ``deadline_ms``; the caller runs the guard again."""
        ref = {"facts": [f.get("id") for f in facts], "said_sha256": hash_obj(said), "mode": "followup"}
        if not facts:
            return self._skipped("summary", {"question": None, "fact_ids": []}, ref)
        body = {
            "session_id": str(session_id),
            "facts": facts[:60],
            "last_question": last_question[:600],
            "said": said[:6000],
            "asked": asked[-150:],
            "identifiers": [i for i in identifiers if i][:10],
            "ai_processing_cross_border": True,
            "deadline_ms": deadline_ms,
        }
        wait, cut, capped = await self._interactive(deadline_ms + 300)
        body["deadline_ms"] = min(deadline_ms, cut) if capped else deadline_ms
        return await self.call(
            "summary", "/internal/followup", body, wait, ref, metric_lane="followup", interactive=capped
        )

    async def side_reply(
        self,
        session_id: uuid.UUID,
        *,
        topic: str,
        question: str,
        said: str,
        lines: list[str],
        identifiers: list[str],
        deadline_ms: int,
    ) -> LaneResult:
        """Owner decisions 98 and 99: the model may vary the signed side reply (``lines``) within its
        intent, one short sentence that guides the patient to the doctor and never answers ``said``
        (``reply``; null when none passed the lane's guard). The caller runs the guard again and falls
        back to the signed line."""
        ref = {"topic": topic, "said_sha256": hash_obj(said), "mode": "side_reply"}
        body = {
            "session_id": str(session_id),
            "topic": topic,
            "question": question[:600],
            "said": said[:600],
            "lines": lines[:6],
            "identifiers": [i for i in identifiers if i][:10],
            "ai_processing_cross_border": True,
            "deadline_ms": deadline_ms,
        }
        wait, cut, capped = await self._interactive(deadline_ms + 200)
        body["deadline_ms"] = min(deadline_ms, cut) if capped else deadline_ms
        return await self.call(
            "summary", "/internal/side-reply", body, wait, ref, metric_lane="side_reply", interactive=capped
        )

    async def translate(
        self,
        session_id: uuid.UUID,
        *,
        language: str,
        texts: list[str],
        identifiers: list[str],
        deadline_ms: int,
    ) -> LaneResult:
        """Owner decision 118: a Turkish translation of each of the patient's questions for the doctor
        (``translations``, in order; null where none passed the lane's check). Doctor-facing only. The
        caller runs the check again and keeps the patient's words alone without one."""
        ref = {"texts_sha256": hash_obj(texts), "language": language, "mode": "translate"}
        body = {
            "session_id": str(session_id),
            "language": language,
            "texts": [t[:2000] for t in texts[:10]],
            "identifiers": [i for i in identifiers if i][:10],
            "ai_processing_cross_border": True,
            "deadline_ms": deadline_ms,
        }
        wait, cut, capped = await self._interactive(deadline_ms + 200)
        body["deadline_ms"] = min(deadline_ms, cut) if capped else deadline_ms
        return await self.call(
            "summary", "/internal/translate", body, wait, ref, metric_lane="translate", interactive=capped
        )

    async def context_flags(
        self,
        session_id: uuid.UUID,
        context_text: str | None,
        topics: list[dict[str, Any]],
        identifiers: list[str],
    ) -> LaneResult:
        """Signed topics the previous-visit text brings forward: ``flags``, each a ``topic_id`` of
        ``topics`` with the span of a verbatim quote in ``context_text``. The context supplies no
        wording and sets nothing; an empty context or topic list makes no call."""
        text = context_text or ""
        ref = {"text_sha256": hash_obj(text), "topics": [t.get("topic_id") for t in topics]}
        if not topics or not text.strip():
            return self._skipped("extraction", {"flags": [], "degraded": False}, ref)
        body = {
            "session_id": str(session_id),
            "context_text": text,
            "topics": topics,
            "identifiers": [i for i in identifiers if i][:10],
            "ai_processing_cross_border": True,
            "deadline_ms": self.sweep_deadline_ms,
        }
        return await self.call(
            "extraction",
            "/internal/context-flags",
            body,
            self.sweep_deadline_ms + 500,
            ref,
            metric_lane="context_flags",
        )

    async def context_questions(
        self,
        session_id: uuid.UUID,
        *,
        context_text: str,
        department: str,
        complaint: str,
        topics: list[dict[str, Any]],
        told_medicines: list[str],
        told_conditions: list[str],
        mode: str,
        disclosure: str,
        identity_confirmed: bool,
        max_questions: int,
        frames: dict[str, Any],
        identifiers: list[str],
        language: str,
        deadline_ms: int,
        consent: bool,
    ) -> LaneResult:
        """Questions from the previous-visit context (RB-46): ``questions``, each with the span of the
        context it is grounded in and a text that passed the lane's gate. A background call that nobody
        waits for. An empty context, mode ``off``, a zero ceiling or a language other than Turkish makes
        no call. The caller runs the gate again on what comes back."""
        ref = {"text_sha256": hash_obj(context_text), "mode": mode, "disclosure": disclosure}
        if not context_text.strip() or mode == "off" or max_questions <= 0 or language != "tr":
            return self._skipped("summary", {"questions": [], "degraded": False}, ref)
        body = {
            "session_id": str(session_id),
            "context_text": context_text,
            "department": department,
            "complaint": complaint[:4000],
            "topics": topics[:200],
            "told_medicines": told_medicines[:100],
            "told_conditions": told_conditions[:100],
            "mode": mode,
            "disclosure": disclosure,
            "identity_confirmed": identity_confirmed,
            "max_questions": max_questions,
            "frames": frames,
            "identifiers": [i for i in identifiers if i][:10],
            "ai_processing_cross_border": consent,
            "language": language,
            "deadline_ms": deadline_ms,
        }
        return await self.call(
            "summary",
            "/internal/context-questions",
            body,
            deadline_ms + 2000,
            ref,
            metric_lane="context_questions",
        )

    async def _text(
        self,
        kind: str,
        session_id: uuid.UUID,
        sheet: dict[str, Any],
        identifiers: list[str],
        judge_votes: int,
        force_template: bool,
    ) -> LaneResult:
        body = {
            "session_id": str(session_id),
            # Confirmed facts and their signed template sentences (onvizit_protocols.story.fact_sheet).
            "facts": sheet["facts"],
            "templates": sheet["templates"],
            "identifiers": [i for i in identifiers if i][:10],
            "judge_votes": judge_votes,
            "force_template": force_template,
            "ai_processing_cross_border": True,
        }
        return await self.call(
            "summary",
            f"/internal/{kind}",
            body,
            await self.lane_deadline_ms("summary", self.text_deadline_ms),
            {"kind": kind, "facts_sha256": hash_obj(sheet["facts"])},
            metric_lane=kind,
        )

    async def note(
        self,
        session_id: uuid.UUID,
        sheet: dict[str, Any],
        identifiers: list[str],
        *,
        judge_votes: int = 1,
        force_template: bool = False,
    ) -> LaneResult:
        """The doctor note (Yakınma and Öykü) from the confirmed facts of ``sheet`` (staff voice).
        ``identifiers`` travel transiently for the scrubber and are never hashed or logged."""
        return await self._text("note", session_id, sheet, identifiers, judge_votes, force_template)

    async def story(
        self,
        session_id: uuid.UUID,
        sheet: dict[str, Any],
        identifiers: list[str],
        *,
        judge_votes: int = 1,
        force_template: bool = False,
    ) -> LaneResult:
        """The patient story from the confirmed facts of ``sheet`` (patient voice)."""
        return await self._text("story", session_id, sheet, identifiers, judge_votes, force_template)

    async def icd(
        self,
        session_id: uuid.UUID,
        facts: list[dict[str, Any]],
        identifiers: list[str],
        *,
        age_years: int | None = None,
        sex: str | None = None,
        enabled: bool | None = None,
        seats: int | None = None,
        quorum: int | None = None,
        max_suggestions: int | None = None,
    ) -> LaneResult:
        """ICD-10 and ICD-11 suggestions for the doctor from the confirmed ``facts`` of this visit (the
        block of docs/contracts/onprem-v1.md section 11 under ``icd_suggestions``). The ``icd.*``
        settings in force travel with the request; ``identifiers`` only for the scrubber."""
        body = {
            "session_id": str(session_id),
            "facts": facts,
            "age_years": age_years,
            "sex": sex,
            "enabled": enabled,
            "seats": seats,
            "quorum": quorum,
            "max_suggestions": max_suggestions,
            "identifiers": [i for i in identifiers if i][:10],
            "ai_processing_cross_border": True,
        }
        return await self.call(
            "summary",
            "/internal/icd",
            body,
            self.icd_deadline_ms,
            {"kind": "icd", "facts_sha256": hash_obj(facts)},
            metric_lane="icd",
        )

    async def anonymise_voice(
        self, audio: bytes, content_type: str, answer_type: str = "audio/mpeg"
    ) -> tuple[bytes | None, str]:
        """Voice-convert raw speech for research. Returns (audio, "ok") or (None, reason). No session id
        is sent: research audio must not be linkable to a visit. ``answer_type`` is what the lane gives
        back: MP3 from the cloud's voice changer, WAV from the pod's local transform (RB-37)."""
        reason = "voice_anonymiser_failed"
        try:
            resp = await self._client.post(
                f"{self.base_url}/internal/voice/anonymise",
                content=audio,
                headers={**self._headers(), "Content-Type": content_type},
                timeout=VOICE_TIMEOUT_S,
            )
        except httpx.HTTPError:
            INFERENCE_CALLS.labels(lane="voice_anonymise", outcome="error").inc()
            return None, reason
        answered = resp.headers.get("content-type", "").split(";")[0].strip() == answer_type
        if resp.status_code == 200 and answered and resp.content:
            INFERENCE_CALLS.labels(lane="voice_anonymise", outcome="ok").inc()
            return resp.content, "ok"
        body = _json_or_none(resp)
        if isinstance(body, dict):
            nested = body.get("error")
            code = body.get("code") or (nested.get("code") if isinstance(nested, dict) else None)
            if code == "voice_anonymiser_unavailable":
                reason = code
        INFERENCE_CALLS.labels(lane="voice_anonymise", outcome=f"http_{resp.status_code // 100}xx").inc()
        return None, reason

    async def tts(self, text: str, language: str, speaker: str = "viva") -> str | None:
        """Speech for the booth's "Dinle" read-back (``POST /tts``): the clip URL, or None when the speech
        service is unavailable. Only the text, the language and, for Vela (owner decisions 103, 104: the
        on-prem voice only) and Vida (decision 202: his told confirmations, his on-prem male voice), the
        speaker are sent, never the session id."""
        return (await self.tts_said(text, language, speaker))[0]

    async def tts_said(self, text: str, language: str, speaker: str = "viva") -> tuple[str | None, str]:
        """:meth:`tts` and who the speech service says speaks it (``speaker`` of its answer; the one asked
        for when it names none). On the pod a line asked without Vela is the host's: her shipped clip, her
        own on-prem voice (owner decision 183), else Vela; the answer says which."""
        body = {"text_tr": text, "language": language} | (
            {"speaker": speaker} if speaker in ("vela", "vida") else {}
        )
        started = time.perf_counter()
        try:
            resp = await self._client.post(
                f"{self.base_url}/tts",
                json=body,
                headers=self._headers(),
                timeout=self.lane_timeout_ms / 1000 * 4,
            )
        except httpx.HTTPError:
            INFERENCE_CALLS.labels(lane="tts", outcome="error").inc()
            return None
        finally:
            step_timing.add("tts", time.perf_counter() - started)
        body = _json_or_none(resp)
        url = body.get("clip_url") if isinstance(body, dict) else None
        said = body.get("speaker") if isinstance(body, dict) else None
        if resp.status_code == 200 and isinstance(url, str) and url.startswith("/"):
            INFERENCE_CALLS.labels(lane="tts", outcome="ok").inc()
            return url, said if said in ("viva", "vida", "vela") else speaker
        INFERENCE_CALLS.labels(lane="tts", outcome=f"http_{resp.status_code // 100}xx").inc()
        return None, speaker

    # ---- media regeneration for the question catalogue (admin panel; never on a patient's request)
    async def voice_subscription(self) -> dict[str, Any] | None:
        """The cloud voice provider's character usage and limit (counts only); None when not known."""
        try:
            resp = await self._client.get(
                f"{self.base_url}/internal/voice/subscription", headers=self._headers(), timeout=5.0
            )
        except httpx.HTTPError:
            return None
        body = _json_or_none(resp)
        return body if resp.status_code == 200 and isinstance(body, dict) else None

    async def media_providers(self) -> dict[str, Any] | None:
        """Which voice and video providers are connected, by presence only; None when unreachable."""
        try:
            resp = await self._client.get(
                f"{self.base_url}/internal/media/providers", headers=self._headers(), timeout=5.0
            )
        except httpx.HTTPError:
            return None
        body = _json_or_none(resp)
        return body if resp.status_code == 200 and isinstance(body, dict) else None

    async def media_render(
        self,
        kind: str,
        provider: str,
        text: str,
        language: str,
        expression: str,
        quality: str | None = None,
    ) -> dict[str, Any] | None:
        """Render one signed or approved wording as a clip or a video. The answer is ``{"status": "done",
        …}`` or ``{"status": "failed", "reason": <closed code>}``; None when the service did not answer."""
        try:
            resp = await self._client.post(
                f"{self.base_url}/internal/media/render",
                json={
                    "kind": kind,
                    "provider": provider,
                    "text": text,
                    "language": language,
                    "expression": expression,
                    # Owner decision 110: the master's quality (the panel's setting); none: the service's.
                    **({"quality": quality} if quality else {}),
                },
                headers=self._headers(),
                timeout=MEDIA_RENDER_TIMEOUT_S[kind],
            )
        except httpx.HTTPError:
            return None
        body = _json_or_none(resp)
        return body if resp.status_code == 200 and isinstance(body, dict) else None

    async def media_import(self, body: dict[str, Any]) -> dict[str, Any] | None:
        """Store a clip or video from an offline clip kit (``/internal/media/import``). The answer is
        ``{"status": "done", …}`` or ``{"status": "failed", "reason": <closed code>}``; None when the service
        did not answer."""
        try:
            resp = await self._client.post(
                f"{self.base_url}/internal/media/import", json=body, headers=self._headers(), timeout=60.0
            )
        except httpx.HTTPError:
            return None
        found = _json_or_none(resp)
        return found if resp.status_code == 200 and isinstance(found, dict) else None

    async def media_file(self, kind: str, clip_sha256: str) -> tuple[bytes, str] | None:
        """The rendered clip or video of a clip key, with its content type; None when there is none."""
        try:
            resp = await self._client.get(
                f"{self.base_url}/internal/media/file/{kind}/{clip_sha256}",
                headers=self._headers(),
                timeout=15.0,
            )
        except httpx.HTTPError:
            return None
        mime = resp.headers.get("content-type", "").split(";")[0].strip().lower()
        if resp.status_code != 200 or not resp.content or not mime.startswith(("audio/", "video/")):
            return None
        return resp.content, mime

    async def clip(self, name: str, etag: str | None = None) -> httpx.Response | None:
        """``GET /clips/<sha>.mp3`` of the speech service (the booth's clips on the pod, where no web server
        of the booth sits in between); None when it did not answer."""
        try:
            return await self._client.get(
                f"{self.base_url}/clips/{name}",
                headers=self._headers() | ({"If-None-Match": etag} if etag else {}),
                timeout=15.0,
            )
        except httpx.HTTPError:
            return None

    async def admin(
        self, method: str, path: str, *, json: Any = None, timeout: float = 10.0
    ) -> tuple[int, Any] | None:
        """An ``/internal`` route of the speech and model service for the admin panel (endpoint probes,
        telemetry, prompts, secrets); (status, JSON body or None), or None when it did not answer."""
        try:
            resp = await self._client.request(
                method, f"{self.base_url}{path}", json=json, headers=self._headers(), timeout=timeout
            )
        except httpx.HTTPError:
            return None
        return resp.status_code, _json_or_none(resp)

    def activity_due(self) -> bool:
        return time.monotonic() - self._last_activity >= self.activity_interval_s

    async def report_activity(self, active_sessions: int) -> bool:
        """Tell the GPU idle-terminate controller how many sessions are live. Best effort, throttled."""
        now = time.monotonic()
        if now - self._last_activity < self.activity_interval_s:
            return False
        self._last_activity = now
        try:
            resp = await self._client.post(
                f"{self.base_url}/internal/gpu/activity",
                json={"active_sessions": max(0, min(active_sessions, 10000))},
                headers=self._headers(),
                timeout=2.0,
            )
        except httpx.HTTPError:
            INFERENCE_CALLS.labels(lane="gpu_activity", outcome="error").inc()
            return False
        INFERENCE_CALLS.labels(lane="gpu_activity", outcome="ok" if resp.status_code < 400 else "error").inc()
        return resp.status_code < 400

    async def gpu_status(self) -> dict[str, Any] | None:
        """``GET /internal/gpu/status`` (state, eta_s, cap_reached, …); None when unreachable."""
        try:
            resp = await self._client.get(
                f"{self.base_url}/internal/gpu/status", headers=self._headers(), timeout=2.0
            )
        except httpx.HTTPError:
            INFERENCE_CALLS.labels(lane="gpu_status", outcome="error").inc()
            return None
        body = _json_or_none(resp) if resp.status_code < 400 else None
        INFERENCE_CALLS.labels(
            lane="gpu_status", outcome="ok" if isinstance(body, dict) else f"http_{resp.status_code // 100}xx"
        ).inc()
        return body if isinstance(body, dict) else None

    async def icd_status(self) -> dict[str, Any] | None:
        """``GET /internal/icd/status`` (table state, editions, row counts, the last self-check); None
        when unreachable. The inference service fetches the active tables before it answers."""
        return await self._icd("GET", "/internal/icd/status", 20.0)

    async def icd_self_check(self) -> dict[str, Any] | None:
        """``POST /internal/icd/self-check``: one council on a made-up case; None when unreachable."""
        return await self._icd("POST", "/internal/icd/self-check", 150.0)

    async def _icd(self, method: str, path: str, timeout: float) -> dict[str, Any] | None:
        lane = "icd_status" if method == "GET" else "icd_self_check"
        try:
            resp = await self._client.request(
                method, f"{self.base_url}{path}", headers=self._headers(), timeout=timeout
            )
        except httpx.HTTPError:
            INFERENCE_CALLS.labels(lane=lane, outcome="error").inc()
            return None
        body = _json_or_none(resp) if resp.status_code < 400 else None
        INFERENCE_CALLS.labels(
            lane=lane, outcome="ok" if isinstance(body, dict) else f"http_{resp.status_code // 100}xx"
        ).inc()
        return body if isinstance(body, dict) else None

    async def gpu_warm(self) -> bool:
        """``POST /internal/gpu/warm`` (idempotent on the inference side). Best effort: True when the
        controller accepted it; a refusal (disabled controller, daily cap) or an error is False."""
        try:
            resp = await self._client.post(
                f"{self.base_url}/internal/gpu/warm", headers=self._headers(), timeout=2.0
            )
        except httpx.HTTPError:
            INFERENCE_CALLS.labels(lane="gpu_warm", outcome="error").inc()
            return False
        INFERENCE_CALLS.labels(lane="gpu_warm", outcome=f"http_{resp.status_code // 100}xx").inc()
        return resp.status_code < 400
