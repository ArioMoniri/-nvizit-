"""Client for services/inference lanes. Failures never block a session; every call is MEDLOGged."""

from __future__ import annotations

import asyncio
import time
import uuid
from dataclasses import dataclass
from typing import Any

import httpx

from onvizit_api.canonical import hash_obj
from onvizit_api.ids import uuid7
from onvizit_api.metrics import INFERENCE_CALLS, INFERENCE_LATENCY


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


class InferenceClient:
    def __init__(
        self,
        base_url: str,
        token: str,
        client: httpx.AsyncClient,
        *,
        rank_deadline_ms: int = 800,
        lane_timeout_ms: int = 8000,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self._token = token
        self._client = client
        self.rank_deadline_ms = rank_deadline_ms
        self.lane_timeout_ms = lane_timeout_ms

    async def call(
        self, lane: str, path: str, body: dict[str, Any], deadline_ms: int, input_ref_obj: Any
    ) -> LaneResult:
        run_id = uuid7()
        payload = {**body, "run_id": str(run_id)}
        input_ref = f"sha256:{hash_obj(input_ref_obj)}"
        started = time.perf_counter()
        outcome = "ok"
        data: dict[str, Any] | None = None
        try:
            resp = await asyncio.wait_for(
                self._client.post(
                    f"{self.base_url}{path}",
                    json=payload,
                    timeout=deadline_ms / 1000,
                    headers={"Authorization": f"Bearer {self._token}"},
                ),
                timeout=deadline_ms / 1000,
            )
            if resp.status_code == 504:
                outcome = "deadline"
            elif resp.status_code >= 400:
                outcome = f"http_{resp.status_code // 100}xx"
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
        latency_ms = int((time.perf_counter() - started) * 1000)
        INFERENCE_CALLS.labels(lane=lane, outcome=outcome).inc()
        INFERENCE_LATENCY.labels(lane=lane).observe(latency_ms / 1000)
        rid = run_id
        if data is not None and data.get("run_id"):
            try:
                rid = uuid.UUID(str(data["run_id"]))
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
        )

    async def rank(self, session_id: uuid.UUID, eligible: list[str], context: dict[str, Any]) -> LaneResult:
        body = {
            "session_id": str(session_id),
            "eligible": eligible,
            "context": context,
            "deadline_ms": self.rank_deadline_ms,
        }
        return await self.call(
            "ranker",
            "/internal/rank",
            body,
            self.rank_deadline_ms,
            {"eligible": eligible, "context": context},
        )

    async def plan(self, session_id: uuid.UUID, department: str, context: dict[str, Any]) -> LaneResult:
        body = {"session_id": str(session_id), "department": department, "context": context}
        return await self.call("planner", "/internal/plan", body, self.lane_timeout_ms, body)

    async def extract(
        self, session_id: uuid.UUID, text: str, department: str, catalogue: list[dict[str, Any]]
    ) -> LaneResult:
        body = {"session_id": str(session_id), "text": text, "department": department, "catalogue": catalogue}
        return await self.call(
            "extraction",
            "/internal/extract",
            body,
            self.lane_timeout_ms,
            {"text_sha256": hash_obj(text), "department": department},
        )

    async def summarise(self, session_id: uuid.UUID, summary: dict[str, Any]) -> LaneResult:
        body = {"session_id": str(session_id), "summary": summary}
        return await self.call("summary", "/internal/summarise", body, self.lane_timeout_ms, summary)
