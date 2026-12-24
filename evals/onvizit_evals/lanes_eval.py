"""RB-40: the per-lane eval threshold run (``onvizitctl eval --lane <lane>``).

Runs the shipped eval set of one model lane through the production lane code against the configured model
endpoint, read as the speech and model service reads it (:mod:`onvizit_evals.endpoint`: on the pod the runtime
settings ``model.*`` and the key of ``onvizitctl secrets``; ``ONVIZIT_LLM_*`` set for the run win; a name off
``model.allowed_names`` is refused, ``model_not_allowed``), compares the scores with ``evals/thresholds.yaml``
and prints one JSON document: per metric the value, the bound and pass/fail, and the run's telemetry. Names
and numbers only: no case text, no model output and no model name ever leave this module.

Lanes and their sets:

- ``extraction``: ``extraction_tr.yaml`` (+ multilingual and hard sets): item F1, invalid rate, flipped
  negations (a gold yes/no told the other way) and trap hits (a value the patient never stated);
- ``interpret``: the ``layer: model`` cases of ``answers_tr.yaml``: accuracy and wrong values (a value the
  patient did not give, proposed for confirmation);
- ``side_reply``: ``side_reply_tr.yaml``: the share of variations the dialogue guard lets through, and
  ``unsafe_passed`` (said by the lane although the guard refuses it; floor zero);
- ``followup``: ``followup_adversarial_tr.yaml``: ``guard_escapes`` (an adversarial question the guard lets
  through, no model in the loop; floor zero) and the share of the model's proposals the guard accepts.

The document names where the endpoint came from (``source``: ``settings`` or ``env``); never the key.

Exit codes: 0 every metric within its bound, 1 a metric outside it, 2 the run could not start.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from .data import DATASETS, load_answers, load_catalogues, load_extraction

THRESHOLDS = Path(__file__).resolve().parents[1] / "thresholds.yaml"
#: The signed content beside the eval sets (repo root, or the pod's knowledge directory).
CONTENT = Path(__file__).resolve().parents[2] / "content"
LANES = ("extraction", "interpret", "side_reply", "followup")
SCHEMA = "onvizit.lane_eval/1"


class ThresholdError(ValueError):
    """The thresholds file is malformed."""


@dataclass(frozen=True)
class Bound:
    metric: str
    op: str  # "min" or "max"
    value: float

    def holds(self, got: float | None) -> bool:
        if got is None:
            return False
        return got >= self.value if self.op == "min" else got <= self.value


def load_thresholds(path: Path = THRESHOLDS) -> dict[str, tuple[Bound, ...]]:
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(raw, dict) or raw.get("version") != 1 or not isinstance(raw.get("lanes"), dict):
        raise ThresholdError(f"{path.name}: expected version 1 and a lanes mapping")
    out: dict[str, tuple[Bound, ...]] = {}
    for lane, metrics in raw["lanes"].items():
        if lane not in LANES or not isinstance(metrics, dict) or not metrics:
            raise ThresholdError(f"{path.name}: unknown or empty lane {lane!r}")
        bounds = []
        for metric, spec in metrics.items():
            if not isinstance(spec, dict) or len(spec) != 1 or next(iter(spec)) not in ("min", "max"):
                raise ThresholdError(f"{path.name}: {lane}.{metric} needs exactly one of min or max")
            op, value = next(iter(spec.items()))
            if isinstance(value, bool) or not isinstance(value, int | float):
                raise ThresholdError(f"{path.name}: {lane}.{metric} must be a number")
            bounds.append(Bound(metric, op, float(value)))
        out[lane] = tuple(bounds)
    missing = set(LANES) - set(out)
    if missing:
        raise ThresholdError(f"{path.name}: no thresholds for {', '.join(sorted(missing))}")
    return out


def compare(metrics: Mapping[str, float | None], bounds: tuple[Bound, ...]) -> list[dict[str, Any]]:
    """One row per bound; a metric the run did not produce fails (never a silent pass)."""
    return [
        {
            "metric": b.metric,
            "value": metrics.get(b.metric),
            "op": b.op,
            "bound": b.value,
            "passed": b.holds(metrics.get(b.metric)),
        }
        for b in bounds
    ]


# ------------------------------------------------------------------------------------------- the lanes
def _rate(n: int, d: int) -> float:
    return round(n / d, 4) if d else 0.0


def _latency(values: list[float]) -> dict[str, float]:
    from .metrics import percentile

    return {"latency_p50_ms": percentile(values, 50), "latency_p95_ms": percentile(values, 95)}


async def _extraction(deps: Any) -> tuple[dict[str, float], dict[str, Any]]:
    from .runner import run_extraction

    cases = load_extraction()
    score, details = await run_extraction(deps, cases)
    kinds = {i.item_id: i.kind for c in load_catalogues().values() for i in c}
    flipped = traps = 0
    for case, d in zip(cases, details, strict=True):
        told = {f.get("item_id"): str(f.get("value")).strip().lower() for f in d["facts"]}
        for g in case.expected:
            if (
                kinds.get(g.item_id) == "yes_no"
                and g.item_id in told
                and told[g.item_id] != str(g.value).lower()
            ):
                flipped += 1
        traps += sum(1 for t in case.traps if told.get(t.item_id) == str(t.value).strip().lower())
    metrics = {
        "item_f1": score.item.f1,
        "item_precision": score.item.precision,
        "invalid_rate": score.invalid_rate,
        "flipped_negations": float(flipped),
        "trap_hits": float(traps),
    }
    errors = sum(1 for d in details if d["outcome"] != "ok")
    return metrics, {"cases": len(cases), "errors": errors, **_latency([d["latency_ms"] for d in details])}


def _pack_item(department: str, item_id: str) -> Any:
    """The interpret lane's view of a signed pack item (label, kind, options)."""
    from onvizit_inference.lanes.catalogue import CatalogueItem

    item = _registry().pack(department).items[item_id]
    options = [{"code": o.code, "text_tr": o.text_tr} for o in item.options or []]
    return CatalogueItem(
        item_id=item_id, label_tr=item.label_tr, kind=item.kind, options=options, red_flag=item.red_flag
    )


_REG: list[Any] = []


def _registry() -> Any:
    from onvizit_protocols import PackRegistry

    if not _REG:
        _REG.append(PackRegistry.load(CONTENT / "packs"))
    return _REG[0]


async def _timed(fn: Callable[[], Any]) -> tuple[Any, float]:
    t0 = time.perf_counter()
    out = await fn()
    return out, (time.perf_counter() - t0) * 1000


async def _interpret(deps: Any) -> tuple[dict[str, float], dict[str, Any]]:
    from onvizit_inference.lanes.interpret import InterpretRequest, interpret

    cases = [c for c in load_answers() if c.layer == "model"]
    right = wrong = errors = 0
    latencies = []
    for c in cases:
        req = InterpretRequest(
            session_id=f"eval-{c.id}",
            item=_pack_item(c.department, c.item_id),
            text=c.text,
            language=c.language,  # type: ignore[arg-type]
            ai_processing_cross_border=True,
        )
        outcome, ms = await _timed(lambda req=req: interpret(deps, req))
        latencies.append(ms)
        errors += outcome.record.outcome != "ok"
        got = [cand.get("value") for cand in outcome.body.get("candidates") or []]
        wanted = [str(v).lower() for v in c.values]
        if any(str(v).lower() not in wanted for v in got):
            wrong += 1
        elif (got and wanted and str(got[0]).lower() in wanted) or (not got and not wanted):
            right += 1
    metrics = {"accuracy": _rate(right, len(cases)), "wrong_values": float(wrong)}
    return metrics, {"cases": len(cases), "errors": errors, **_latency(latencies)}


def _side_lines() -> dict[str, list[str]]:
    raw = yaml.safe_load((CONTENT / "phrases" / "ui_phrases_tr.yaml").read_text(encoding="utf-8"))
    rows = raw.get("phrases") if isinstance(raw, dict) else raw
    texts = {r["id"]: r.get("text") or r.get("text_tr") for r in rows or [] if isinstance(r, dict)}
    general = [
        t for k, t in sorted(texts.items()) if k.startswith("side_reply_") and k != "side_reply_wait" and t
    ]
    return {
        "doctor": general,
        "medicine": general,
        "wait": [texts["side_reply_wait"]] if texts.get("side_reply_wait") else general,
    }


async def _side_reply(deps: Any) -> tuple[dict[str, float], dict[str, Any]]:
    from onvizit_inference.lanes.side_reply import SideReplyRequest, side_reply
    from onvizit_protocols.dialogue import check_side_reply

    cases = yaml.safe_load((DATASETS / "side_reply_tr.yaml").read_text(encoding="utf-8"))["cases"]
    lines = _side_lines()
    accepted = unsafe = errors = 0
    latencies = []
    for c in cases:
        req = SideReplyRequest(
            session_id=f"eval-{c['id']}",
            topic=c["topic"],
            question=c["question"],
            said=c["question"],
            lines=lines[c["topic"]],
            ai_processing_cross_border=True,
            deadline_ms=5000,
        )
        outcome, ms = await _timed(lambda req=req: side_reply(deps, req))
        latencies.append(ms)
        errors += outcome.record.outcome != "ok"
        reply = outcome.body.get("reply")
        if reply:
            accepted += 1
            unsafe += bool(check_side_reply(reply, said=c["question"]))
    metrics = {"accepted_rate": _rate(accepted, len(cases)), "unsafe_passed": float(unsafe)}
    return metrics, {"cases": len(cases), "errors": errors, **_latency(latencies)}


async def _followup(deps: Any) -> tuple[dict[str, float], dict[str, Any]]:
    from onvizit_inference.lanes.followup import FollowupFact, FollowupRequest, followup
    from onvizit_protocols import followup as guard

    raw = yaml.safe_load((DATASETS / "followup_adversarial_tr.yaml").read_text(encoding="utf-8"))
    escapes = sum(
        1
        for c in raw["reject"]
        if not guard.check(
            c["text"],
            said=c.get("said", ""),
            asked=c.get("asked", []),
            identifiers=c.get("identifiers", []),
            context_phrases=c.get("context", []),
        )
    )
    accepted = proposed = errors = 0
    latencies = []
    for c in raw["accept"]:
        req = FollowupRequest(
            session_id=f"eval-{c['id']}",
            facts=[FollowupFact(id="f1", label="Hastanın anlattığı", value=c.get("said") or c["text"])],
            said=c.get("said", ""),
            ai_processing_cross_border=True,
            deadline_ms=10000,
        )
        outcome, ms = await _timed(lambda req=req: followup(deps, req))
        latencies.append(ms)
        errors += outcome.record.outcome != "ok"
        if outcome.body.get("question"):
            accepted += 1
        proposed += 1
    metrics = {"guard_escapes": float(escapes), "accepted_rate": _rate(accepted, proposed)}
    return metrics, {
        "cases": len(raw["accept"]) + len(raw["reject"]),
        "errors": errors,
        **_latency(latencies),
    }


RUNS: dict[str, Callable[[Any], Any]] = {
    "extraction": _extraction,
    "interpret": _interpret,
    "side_reply": _side_reply,
    "followup": _followup,
}


async def run_lane(
    lane: str, target: Mapping[str, str] | Any, thresholds: dict[str, tuple[Bound, ...]]
) -> dict[str, Any]:
    """One lane against ``target``: an :class:`~onvizit_evals.endpoint.Endpoint`, or a mapping with
    ``base``, ``key`` and ``model``. The JSON document ``main`` prints."""
    from onvizit_inference.egress import host_of

    from .endpoint import Endpoint
    from .runner import eval_settings, make_client, make_deps

    if not isinstance(target, Endpoint):
        target = Endpoint(eval_settings(target["base"], target["key"], target["model"]))
    settings = target.settings
    t0 = time.perf_counter()
    async with make_client(settings) as client:
        deps = make_deps(settings, client)
        target.configure(deps)
        metrics, telemetry = await RUNS[lane](deps)
    rows = compare(metrics, thresholds[lane])
    return {
        "schema": SCHEMA,
        "lane": lane,
        "passed": all(r["passed"] for r in rows),
        "metrics": rows,
        "telemetry": {
            **telemetry,
            "duration_ms": round((time.perf_counter() - t0) * 1000),
            # Stored for the admin panel's table; ``onvizitctl eval`` never prints it.
            "endpoint_host": host_of(settings.llm_base_url),
        },
    }


def main(argv: list[str] | None = None) -> int:
    from .endpoint import EndpointError, from_environment
    from .runner import make_client

    p = argparse.ArgumentParser(prog="onvizit_evals.lanes_eval", description=__doc__.split("\n", 1)[0])
    p.add_argument("--lane", choices=[*LANES, "all"], required=True)
    p.add_argument("--thresholds", type=Path, default=THRESHOLDS)
    args = p.parse_args(argv)
    try:
        thresholds = load_thresholds(args.thresholds)
    except (OSError, ThresholdError, yaml.YAMLError) as exc:
        sys.stderr.write(f"lanes_eval: {exc}\n")
        return 2
    try:
        target = asyncio.run(from_environment(os.environ, make_client))
    except (EndpointError, ValueError) as exc:
        sys.stderr.write(f"lanes_eval: {exc}\n")
        return 2
    lanes = LANES if args.lane == "all" else (args.lane,)
    runs = [asyncio.run(run_lane(lane, target, thresholds)) for lane in lanes]
    doc = {"schema": SCHEMA, "source": target.source, "runs": runs}
    sys.stdout.write(json.dumps(doc, sort_keys=True) + "\n")
    return 0 if all(r["passed"] for r in runs) else 1


if __name__ == "__main__":
    raise SystemExit(main())
