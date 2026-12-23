"""Prompt optimisation for the extraction and ranker lanes (DSPy GEPA by default, MIPROv2 optional).

Only the system-prompt text is optimised; production keeps its own message layout, anonymiser,
structured outputs and validators. Before/after numbers are therefore measured through the
production lane code on the held-out split, not through DSPy, and a new prompt version is written
only when the held-out primary metric improves (``--force`` overrides).

    cd evals
    ONVIZIT_LLM_BASE_URL=https://<ip-dashed>.sslip.io/v1 ONVIZIT_LLM_API_KEY=... \\
      ../services/inference/.venv/bin/python -m onvizit_evals.optimise --lane extraction --budget light

Reflection LM: the same endpoint/model unless REFLECTION_BASE_URL / REFLECTION_API_KEY /
REFLECTION_MODEL are set. Writes services/inference/src/onvizit_inference/prompts/<lane>.v<N+1>.md
and evals/results/<date>-<lane>.json.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from onvizit_inference.egress import host_of
from onvizit_inference.lanes.catalogue import CatalogueItem
from onvizit_inference.lanes.extract import validate_output
from onvizit_inference.llm import parse_json_object
from onvizit_inference.pii import scrub
from onvizit_inference.prompts import PROMPT_DIR, Prompt, load_prompt, next_version_path

from .data import ExtractionCase, RankerCase, load_catalogues, load_extraction, load_ranker, split
from .metrics import item_counts
from .runner import eval_settings, make_client, make_deps, run_extraction, run_ranker

RESULTS = Path(__file__).resolve().parents[1] / "results"
LANE_PROMPT = {"extraction": "extraction", "ranker": "ranker"}


# ---------------------------------------------------------------- feedback metrics (pure, unit-tested)


_DROP_HINT = "quotes must be verbatim substrings"
_DROP_HINTS = {
    "no_without_negation": 'a "no" needs a quote with an explicit negation; do not emit unmentioned items',
    "unknown_without_uncertainty": 'an "unknown" needs a quote with an explicit hedge',
    "value_unsupported": "the quote must contain the words that state the value",
}


def extraction_feedback(
    case: ExtractionCase, catalogue: list[CatalogueItem], raw_output: str
) -> tuple[float, str]:
    """Item-level F1 for one case plus Turkish/English feedback for the reflection LM."""
    scrubbed = scrub(case.text, case.identifiers)
    parsed = parse_json_object(raw_output or "")
    if parsed is None:
        return (
            0.0,
            "Output was not a JSON object with 'facts' and 'yellow_review_candidates'. Return only JSON.",
        )
    validated = validate_output(parsed, catalogue, scrubbed, case.language, case.department)
    kinds = {c.item_id: c.kind for c in catalogue}
    tp, fp, fn = item_counts(list(case.expected), validated.facts, kinds)
    precision = tp / (tp + fp) if tp + fp else 1.0
    recall = tp / (tp + fn) if tp + fn else 1.0
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    notes: list[str] = []
    predicted = {f["item_id"]: f for f in validated.facts}
    for gold in case.expected:
        got = predicted.get(gold.item_id)
        if got is None:
            notes.append(f"MISSED {gold.item_id}={gold.value!r} (patient said: {gold.quote!r})")
        elif kinds.get(gold.item_id) != "free_text" and str(got["value"]).lower() != str(gold.value).lower():
            notes.append(
                f"WRONG VALUE {gold.item_id}: got {got['value']!r}, expected {gold.value!r} ({gold.quote!r})"
            )
    gold_ids = {g.item_id for g in case.expected}
    for item_id in predicted:
        if item_id not in gold_ids:
            notes.append(f"EXTRA {item_id}: not stated in the text; do not infer")
    for reason, count in validated.dropped.items():
        hint = _DROP_HINTS.get(reason, _DROP_HINT)
        notes.append(f"DROPPED {count} fact(s) by validator: {reason} ({hint})")
    if not notes:
        notes.append("All facts correct.")
    return round(f1, 4), "\n".join(notes)


def ranker_feedback(case: RankerCase, choice: str) -> tuple[float, str]:
    choice = (choice or "").strip().strip('"')
    parsed = parse_json_object(choice) if choice.startswith("{") else None
    if parsed is not None and isinstance(parsed.get("pick"), str):  # ranker.v2 JSON output
        choice = parsed["pick"]
    if choice in case.acceptable:
        return 1.0, "Good choice."
    if choice not in case.eligible:
        return 0.0, f"Answer {choice!r} is not an eligible id. Output exactly one id from the eligible list."
    return 0.0, f"Chose {choice!r}; clinically better next questions here: {', '.join(case.acceptable)}."


# ---------------------------------------------------------------- DSPy programs


def build_extraction_program(dspy: Any, instructions: str) -> Any:
    class ExtractFacts(dspy.Signature):
        bolum: str = dspy.InputField(desc="department code")
        katalog: str = dspy.InputField(desc="JSON list of catalogue items")
        metin: str = dspy.InputField(desc="patient narrative (anonymised)")
        cikti: str = dspy.OutputField(desc='JSON object {"facts": [...], "yellow_review_candidates": [...]}')

    return dspy.Predict(ExtractFacts.with_instructions(instructions))


def build_ranker_program(dspy: Any, instructions: str) -> Any:
    class NextItem(dspy.Signature):
        uygun_sorular: str = dspy.InputField(desc="JSON list of eligible item ids")
        baglam: str = dspy.InputField(desc="JSON context: department, complaint, answered ids/codes")
        secim: str = dspy.OutputField(desc="exactly one id from uygun_sorular")

    return dspy.Predict(NextItem.with_instructions(instructions))


def extraction_examples(
    dspy: Any, cases: list[ExtractionCase], catalogues: dict[str, list[CatalogueItem]]
) -> list[Any]:
    out = []
    for case in cases:
        katalog = json.dumps([c.prompt_view() for c in catalogues[case.department]], ensure_ascii=False)
        ex = dspy.Example(
            bolum=case.department,
            katalog=katalog,
            metin=scrub(case.text, case.identifiers).text,
            case_id=case.id,
        ).with_inputs("bolum", "katalog", "metin")
        out.append(ex)
    return out


def ranker_examples(dspy: Any, cases: list[RankerCase]) -> list[Any]:
    return [
        dspy.Example(
            uygun_sorular=json.dumps(list(c.eligible)),
            baglam=json.dumps({"department": c.department, **c.context}, ensure_ascii=False),
            case_id=c.id,
        ).with_inputs("uygun_sorular", "baglam")
        for c in cases
    ]


def make_metric(
    dspy: Any, lane: str, by_id: dict[str, Any], catalogues: dict[str, list[CatalogueItem]]
) -> Callable[..., Any]:
    def metric(gold: Any, pred: Any, trace: Any = None, pred_name: Any = None, pred_trace: Any = None) -> Any:
        case = by_id[gold.case_id]
        if lane == "extraction":
            score, feedback = extraction_feedback(
                case, catalogues[case.department], getattr(pred, "cikti", "")
            )
        else:
            score, feedback = ranker_feedback(case, getattr(pred, "secim", ""))
        return dspy.Prediction(score=score, feedback=feedback)

    return metric


def lm_from_env(dspy: Any, prefix: str, fallback: dict[str, str], temperature: float, max_tokens: int) -> Any:
    base = os.environ.get(f"{prefix}_BASE_URL") or fallback["base"]
    key = os.environ.get(f"{prefix}_API_KEY") or fallback["key"]
    model = os.environ.get(f"{prefix}_MODEL") or fallback["model"]
    return dspy.LM(
        f"openai/{model}",
        api_base=base,
        api_key=key,
        temperature=temperature,
        max_tokens=max_tokens,
        cache=False,
    )


def dspy_optimise(
    lane: str,
    optimizer: str,
    budget: str,
    instructions: str,
    train: list[Any],
    val: list[Any],
    catalogues: dict[str, list[CatalogueItem]],
    env: dict[str, str],
    threads: int,
) -> str:
    """Runs DSPy and returns the optimised instruction text."""
    import dspy

    task_lm = lm_from_env(dspy, "ONVIZIT_LLM", env, temperature=0.0, max_tokens=1500)
    reflection_lm = lm_from_env(dspy, "REFLECTION", env, temperature=1.0, max_tokens=8000)
    dspy.configure(lm=task_lm)
    by_id = {c.id: c for c in [*train, *val]}
    if lane == "extraction":
        program = build_extraction_program(dspy, instructions)
        trainset, valset = (
            extraction_examples(dspy, train, catalogues),
            extraction_examples(dspy, val, catalogues),
        )
    else:
        program = build_ranker_program(dspy, instructions)
        trainset, valset = ranker_examples(dspy, train), ranker_examples(dspy, val)
    metric = make_metric(dspy, lane, by_id, catalogues)
    if optimizer == "gepa":
        opt = dspy.GEPA(
            metric=metric,
            auto=budget,
            reflection_lm=reflection_lm,
            num_threads=threads,
            track_stats=True,
            seed=0,
        )
        compiled = opt.compile(program, trainset=trainset, valset=valset)
    else:
        opt = dspy.MIPROv2(
            metric=lambda g, p, trace=None: metric(g, p, trace).score,
            prompt_model=reflection_lm,
            task_model=task_lm,
            auto=budget,
            max_bootstrapped_demos=0,
            max_labeled_demos=0,
            num_threads=threads,
            seed=0,
        )
        compiled = opt.compile(program, trainset=trainset, valset=valset, requires_permission_to_run=False)
    return str(compiled.signature.instructions).strip()


# ---------------------------------------------------------------- orchestration


async def evaluate(lane: str, prompt: Prompt, cases: list[Any], env: dict[str, str]) -> dict[str, Any]:
    settings = eval_settings(env["base"], env["key"], env["model"])
    async with make_client(settings) as client:
        deps = make_deps(settings, client)
        if lane == "extraction":
            score, _ = await run_extraction(deps, cases, prompt)
            return score.as_dict()
        result, _ = await run_ranker(deps, cases, prompt)
        return result


def primary(lane: str, scores: dict[str, Any]) -> float:
    return float(scores["item"]["f1"]) if lane == "extraction" else float(scores["accuracy"])


def run(
    args: argparse.Namespace,
    env: dict[str, str],
    optimise_fn: Callable[..., str] = dspy_optimise,
    prompt_dir: Path = PROMPT_DIR,
    results_dir: Path = RESULTS,
) -> dict[str, Any]:
    lane = args.lane
    current = load_prompt(LANE_PROMPT[lane], prompt_dir)
    catalogues = load_catalogues()
    cases: list[Any] = load_extraction() if lane == "extraction" else load_ranker()
    train_ids, val_ids = split([c.id for c in cases], args.val_fraction)
    train = [c for c in cases if c.id in train_ids]
    val = [c for c in cases if c.id in val_ids]
    before = asyncio.run(evaluate(lane, current, val, env))
    new_text = optimise_fn(
        lane, args.optimizer, args.budget, current.text, train, val, catalogues, env, args.threads
    )
    candidate = Prompt(current.lane, current.version + 1, new_text)
    after = asyncio.run(evaluate(lane, candidate, val, env))
    improved = primary(lane, after) > primary(lane, before)
    written = None
    if (improved or args.force) and new_text and new_text != current.text:
        path = next_version_path(current.lane, prompt_dir)
        path.write_text(new_text + "\n", encoding="utf-8")
        written = str(path)
    report = {
        "date": datetime.now(UTC).isoformat(),
        "lane": lane,
        "optimizer": args.optimizer,
        "budget": args.budget,
        "model": env["model"],
        "endpoint_host": host_of(env["base"]),
        "prompt_before": current.tag,
        "prompt_after": candidate.tag,
        "written_prompt": written,
        "improved": improved,
        "train_ids": sorted(train_ids),
        "val_ids": sorted(val_ids),
        "before": before,
        "after": after,
    }
    results_dir.mkdir(parents=True, exist_ok=True)
    out = results_dir / f"{datetime.now(UTC).strftime('%Y-%m-%d')}-{lane}.json"
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "lane": lane,
                "before": primary(lane, before),
                "after": primary(lane, after),
                "written_prompt": written,
                "results": str(out),
            },
            ensure_ascii=False,
        )
    )
    return report


def env_from_os() -> dict[str, str]:
    base = os.environ.get("ONVIZIT_LLM_BASE_URL", "")
    model = os.environ.get("ONVIZIT_LLM_MODEL", "")
    if not base or not model:
        raise SystemExit(
            "set ONVIZIT_LLM_BASE_URL, ONVIZIT_LLM_MODEL (and ONVIZIT_LLM_API_KEY) to the live endpoint: "
            "there is no built-in model name"
        )
    return {"base": base.rstrip("/"), "key": os.environ.get("ONVIZIT_LLM_API_KEY", ""), "model": model}


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(prog="onvizit_evals.optimise")
    p.add_argument("--lane", choices=sorted(LANE_PROMPT), required=True)
    p.add_argument("--optimizer", choices=["gepa", "mipro"], default="gepa")
    p.add_argument("--budget", choices=["light", "medium", "heavy"], default="light")
    p.add_argument("--val-fraction", type=float, default=0.4)
    p.add_argument("--threads", type=int, default=4)
    p.add_argument("--force", action="store_true", help="write the new prompt even if it does not improve")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    run(parse_args(argv), env_from_os())
    return 0


if __name__ == "__main__":
    sys.exit(main())
