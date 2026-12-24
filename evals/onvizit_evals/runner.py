"""Runs the production lane code against a live OpenAI-compatible endpoint (vLLM on the GPU).

Environment: ONVIZIT_LLM_BASE_URL (e.g. https://<ip-dashed>.sslip.io/v1), ONVIZIT_LLM_API_KEY,
ONVIZIT_LLM_MODEL (required: there is no built-in model name). The same anonymiser, structured
outputs and validators as in production are used, so numbers reflect what the booth would get.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Callable
from typing import Any

import httpx
from onvizit_inference.config import Settings
from onvizit_inference.egress import EgressPolicy, guarded_client
from onvizit_inference.lanes.common import LaneDeps
from onvizit_inference.lanes.extract import ExtractRequest, extract
from onvizit_inference.lanes.rank import RankCandidate, RankRequest, rank
from onvizit_inference.lanes.rank_plan import RankPlanRequest, plan_items, rank_plan
from onvizit_inference.lanes.summarise import SummariseRequest, summarise
from onvizit_inference.metrics import Metrics
from onvizit_inference.model import ModelGateway
from onvizit_inference.prompts import Prompt
from onvizit_inference.registry import ModelRegistry
from onvizit_protocols.rank_plan import plan_pick

from .data import ExtractionCase, RankerCase, SummaryCase, load_catalogues
from .metrics import ExtractionScore, percentile, score_extraction, score_ranker


def eval_settings(base_url: str, api_key: str, model: str, timeout_ms: int = 30000) -> Settings:
    return Settings(llm_base_url=base_url, llm_api_key=api_key, llm_model=model, llm_timeout_ms=timeout_ms)


def make_deps(settings: Settings, client: httpx.AsyncClient) -> LaneDeps:
    metrics = Metrics()
    registry = ModelRegistry(settings, client, metrics, remote=False)
    return LaneDeps(
        settings=settings, registry=registry, llm=ModelGateway(client, settings, metrics), metrics=metrics
    )


def make_client(settings: Settings) -> httpx.AsyncClient:
    return guarded_client(EgressPolicy.from_settings(settings), timeout=60.0)


async def _bounded(items: list[Any], fn: Callable[[Any], Any], concurrency: int) -> list[Any]:
    sem = asyncio.Semaphore(concurrency)

    async def one(item: Any) -> Any:
        async with sem:
            return await fn(item)

    return await asyncio.gather(*(one(i) for i in items))


async def run_extraction(
    deps: LaneDeps, cases: list[ExtractionCase], prompt: Prompt | None = None, concurrency: int = 4
) -> tuple[ExtractionScore, list[dict[str, Any]]]:
    catalogues = load_catalogues()

    async def one(case: ExtractionCase) -> tuple[Any, ...]:
        req = ExtractRequest(
            session_id=f"eval-{case.id}",
            text=case.text,
            department=case.department,
            catalogue=catalogues[case.department],
            identifiers=list(case.identifiers),
            ai_processing_cross_border=True,
            language=case.language,
        )
        t0 = time.perf_counter()
        outcome = await extract(deps, req, prompt)
        latency = (time.perf_counter() - t0) * 1000
        return case, outcome, latency

    rows = await _bounded(cases, one, concurrency)
    results = []
    details = []
    for case, outcome, latency in rows:
        facts = outcome.body.get("facts", [])
        valid = outcome.record.schema_valid and outcome.record.outcome == "ok"
        results.append((list(case.expected), facts, valid, latency))
        details.append(
            {
                "id": case.id,
                "outcome": outcome.record.outcome,
                "facts": facts,
                "latency_ms": round(latency, 1),
            }
        )
    return score_extraction(results, catalogues), details


async def run_ranker(
    deps: LaneDeps,
    cases: list[RankerCase],
    prompt: Prompt | None = None,
    deadline_ms: int = 800,
    concurrency: int = 4,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    catalogues = load_catalogues()

    async def one(case: RankerCase) -> tuple[Any, ...]:
        labels = {i.item_id: i.label_tr for i in catalogues[case.department]}
        req = RankRequest(
            session_id=f"eval-{case.id}",
            eligible=list(case.eligible),
            candidates=[RankCandidate(item_id=i, label_tr=labels.get(i, "")) for i in case.eligible],
            context={"department": case.department, **case.context},
            deadline_ms=deadline_ms,
            ai_processing_cross_border=True,
        )
        t0 = time.perf_counter()
        outcome = await rank(deps, req, prompt)
        return case, outcome, (time.perf_counter() - t0) * 1000

    rows = await _bounded(cases, one, concurrency)
    results = []
    details = []
    for case, outcome, latency in rows:
        chosen = outcome.body.get("item_id") if outcome.status_code == 200 else None
        results.append((case.acceptable, chosen, latency, case.informative))
        details.append(
            {
                "id": case.id,
                "chosen": chosen,
                "status": outcome.status_code,
                "latency_ms": round(latency, 1),
                "hypotheses": [
                    h.get("label")
                    for h in (outcome.body.get("reasoning") or {}).get("hypotheses") or []
                    if isinstance(h, dict)
                ],
            }
        )
    return score_ranker(results), details


async def run_ranker_plan(
    deps: LaneDeps,
    cases: list[RankerCase],
    prompt: Prompt | None = None,
    deadline_ms: int = 15000,
    concurrency: int = 4,
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Planner mode: the background rank plan with its generous deadline, then the deterministic pick
    services/api makes at question time (``plan_pick`` over the case's eligible slice). Latency is the
    plan's (off the question path); ``completion_tokens_p50/p95`` are as the server reported them."""
    catalogues = load_catalogues()

    async def one(case: RankerCase) -> tuple[Any, ...]:
        labels = {i.item_id: i.label_tr for i in catalogues[case.department]}
        req = RankPlanRequest(
            session_id=f"eval-{case.id}",
            eligible=list(case.eligible),
            candidates=[RankCandidate(item_id=i, label_tr=labels.get(i, "")) for i in case.eligible],
            context={"department": case.department, **case.context},
            deadline_ms=deadline_ms,
            ai_processing_cross_border=True,
        )
        t0 = time.perf_counter()
        outcome = await rank_plan(deps, req, prompt)
        return case, req, outcome, (time.perf_counter() - t0) * 1000

    rows = await _bounded(cases, one, concurrency)
    results = []
    details = []
    tokens = []
    for case, req, outcome, latency in rows:
        body = outcome.body if outcome.status_code == 200 else {}
        chosen = plan_pick(body.get("scores") or [], plan_items(req)) if body else None
        results.append((case.acceptable, chosen, latency, case.informative))
        if isinstance(body.get("completion_tokens"), int):
            tokens.append(body["completion_tokens"])
        details.append(
            {
                "id": case.id,
                "chosen": chosen,
                "status": outcome.status_code,
                "latency_ms": round(latency, 1),
                "completion_tokens": body.get("completion_tokens"),
                "hypotheses": body.get("hypotheses") or [],
            }
        )
    score = score_ranker(results)
    score["completion_tokens_p50"] = percentile(tokens, 50) if tokens else None
    score["completion_tokens_p95"] = percentile(tokens, 95) if tokens else None
    return score, details


async def run_summary(
    deps: LaneDeps, cases: list[SummaryCase], prompt: Prompt | None = None
) -> dict[str, Any]:
    llm = 0
    for case in cases:
        req = SummariseRequest(
            session_id=f"eval-{case.id}", facts=list(case.facts), ai_processing_cross_border=True
        )
        outcome = await summarise(deps, req, prompt)
        llm += 1 if outcome.body.get("source") == "llm" else 0
    n = len(cases)
    return {"n": n, "validator_pass_rate": round(llm / n, 4) if n else 0.0}
