"""``onvizitctl eval --lane <lane>``: the shipped eval set of one model lane against the configured model
endpoint, compared with ``evals/thresholds.yaml`` (RB-40).

The run itself is ``onvizit_evals.lanes_eval`` (the production lane code, the inference process's model
settings), started with this interpreter from the knowledge directory's ``evals/`` (a source checkout: the
repository's ``evals/``). It prints a pass/fail table (``--json``: the document) and exits non-zero when a
metric is outside its bound. The result (lane, metrics, telemetry; never dataset text or a model name) is
stored through the api's admin tool (``onvizit-admin eval record``) for the admin panel's "Model
değerlendirmesi" table; a failure to store is a warning, never a changed verdict. Standard library only.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

LANES = ("extraction", "interpret", "side_reply", "followup")
_MODULE = "onvizit_evals.lanes_eval"


class EvalError(RuntimeError):
    """The run could not start or gave no result."""


def evals_dir(knowledge: Path) -> Path:
    """Where ``onvizit_evals`` and ``thresholds.yaml`` are: the bundle's knowledge, else a checkout."""
    for root in (knowledge / "evals", Path(__file__).resolve().parents[4] / "evals"):
        if (root / "onvizit_evals").is_dir() and (root / "thresholds.yaml").is_file():
            return root
    raise EvalError("no eval runner: neither the knowledge directory nor a checkout holds evals/")


def run(
    lane: str, env: dict[str, str], root: Path, thresholds: Path | None = None
) -> tuple[int, dict[str, Any]]:
    """The run's exit code (0 pass, 1 a metric out of bounds) and its document. EvalError otherwise."""
    argv = [sys.executable, "-m", _MODULE, "--lane", lane]
    if thresholds is not None:
        argv += ["--thresholds", str(thresholds)]
    path = os.pathsep.join(p for p in (str(root), env.get("PYTHONPATH", "")) if p)
    done = subprocess.run(  # noqa: S603 - this interpreter, a fixed module and checked arguments
        argv, env={**env, "PYTHONPATH": path}, cwd=root, capture_output=True, text=True, check=False
    )
    if done.returncode not in (0, 1):
        raise EvalError((done.stderr.strip().splitlines() or ["the eval run failed"])[-1])
    try:
        doc = json.loads(done.stdout)
    except ValueError as exc:
        raise EvalError("the eval run printed no result") from exc
    return done.returncode, doc


def table(doc: dict[str, Any]) -> str:
    lines = []
    for r in doc["runs"]:
        t = r["telemetry"]
        lines.append(
            f"{'PASS' if r['passed'] else 'FAIL'}  {r['lane']}  ({t['cases']} cases, {t['errors']} errors, "
            f"p95 {t.get('latency_p95_ms', 0):.0f} ms, {t['duration_ms']} ms)"
        )
        for m in r["metrics"]:
            sign = ">=" if m["op"] == "min" else "<="
            value = "—" if m["value"] is None else f"{m['value']:g}"
            lines.append(
                f"  {'ok  ' if m['passed'] else 'FAIL'}  {m['metric']:<20} {value:>8}  {sign} {m['bound']:g}"
            )
    ok = all(r["passed"] for r in doc["runs"])
    lines.append(f"eval: {'PASS' if ok else 'FAIL'}")
    return "\n".join(lines) + "\n"


def record(argv_for: Callable[[list[str]], list[str]], env: dict[str, str], doc: dict[str, Any]) -> bool:
    """Store the runs for the admin panel (``onvizit-admin eval record``, the document on stdin)."""
    done = subprocess.run(  # noqa: S603 - this interpreter, a fixed module and fixed arguments
        argv_for(["eval", "record"]),
        env=env,
        input=json.dumps(doc),
        capture_output=True,
        text=True,
        check=False,
    )
    return done.returncode == 0
