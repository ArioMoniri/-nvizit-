"""Baseline evaluation of the current prompts against a live endpoint (no optimisation).

    cd evals && ONVIZIT_LLM_BASE_URL=... ONVIZIT_LLM_API_KEY=... \\
      ../services/inference/.venv/bin/python -m onvizit_evals.evaluate
Writes evals/results/<date>-baseline.json.

Ranker only, live ranker next to the planner mode (``ranker_plan``: the background plan with its
generous deadline, then the deterministic question-time pick)::

    cd evals && ONVIZIT_LLM_BASE_URL=... ONVIZIT_LLM_API_KEY=... ONVIZIT_PROMPT_RANKER=v1 \\
      ../.venv/bin/python -m onvizit_evals.evaluate --ranker-only
Writes evals/results/<date>-ranker.json.
"""

from __future__ import annotations

import asyncio
import json
import sys
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from onvizit_inference.egress import host_of
from onvizit_inference.prompts import load_prompt

from .data import load_extraction, load_ranker, load_summary
from .optimise import RESULTS, env_from_os
from .runner import (
    eval_settings,
    make_client,
    make_deps,
    run_extraction,
    run_ranker,
    run_ranker_plan,
    run_summary,
)


async def evaluate_ranker(env: dict[str, str]) -> dict[str, Any]:
    settings = eval_settings(env["base"], env["key"], env["model"])
    async with make_client(settings) as client:
        deps = make_deps(settings, client)
        ranker, _ = await run_ranker(deps, load_ranker())
        ranker_plan, details = await run_ranker_plan(deps, load_ranker())
    return {
        "date": datetime.now(UTC).isoformat(),
        "model": env["model"],
        "endpoint_host": host_of(env["base"]),
        "prompts": {lane: load_prompt(lane).tag for lane in ("ranker", "rank_plan")},
        "ranker": ranker,
        "ranker_plan": ranker_plan,
        "ranker_plan_cases": [
            {k: d[k] for k in ("id", "chosen", "status", "latency_ms", "completion_tokens")} for d in details
        ],
    }


async def evaluate_all(env: dict[str, str]) -> dict[str, Any]:
    settings = eval_settings(env["base"], env["key"], env["model"])
    async with make_client(settings) as client:
        deps = make_deps(settings, client)
        extraction, _ = await run_extraction(deps, load_extraction())
        ranker, _ = await run_ranker(deps, load_ranker())
        # Planner mode next to the live ranker: plan with the generous deadline, deterministic pick.
        ranker_plan, _ = await run_ranker_plan(deps, load_ranker())
        summary = await run_summary(deps, load_summary())
    return {
        "date": datetime.now(UTC).isoformat(),
        "model": env["model"],
        "endpoint_host": host_of(env["base"]),
        "prompts": {lane: load_prompt(lane).tag for lane in ("extraction", "ranker", "rank_plan", "summary")},
        "extraction": extraction.as_dict(),
        "ranker": ranker,
        "ranker_plan": ranker_plan,
        "summary": summary,
    }


def main(
    env: dict[str, str] | None = None, results_dir: Path = RESULTS, argv: list[str] | None = None
) -> Path:
    ranker_only = "--ranker-only" in (sys.argv[1:] if argv is None else argv)
    run = evaluate_ranker if ranker_only else evaluate_all
    report = asyncio.run(run(env or env_from_os()))
    results_dir.mkdir(parents=True, exist_ok=True)
    suffix = "ranker" if ranker_only else "baseline"
    out = results_dir / f"{datetime.now(UTC).strftime('%Y-%m-%d')}-{suffix}.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(out)
    return out


if __name__ == "__main__":
    main()
