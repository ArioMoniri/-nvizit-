"""``onvizitctl eval --lane <lane>``: the shipped eval set of one model lane against the configured model
endpoint, compared with ``evals/thresholds.yaml`` (RB-40).

The run itself is ``onvizit_evals.lanes_eval`` (the production lane code), started with this interpreter from
the knowledge directory's ``evals/`` (a source checkout: the repository's ``evals/``), in the inference
process's environment. It reads the model endpoint as that process does: the runtime settings
(``model.base_url``, ``model.name``, ``model.api_style``, ``model.thinking``, ``model.extra_body``,
``model.max_output``, ...) and the key of ``onvizitctl secrets set model.api_key``, refusing a name off
``model.allowed_names`` (``model_not_allowed``). The ``ONVIZIT_LLM_*`` variables of the operator's own shell
(:data:`PASSED`) win for that run; the machine's ``bin/onvizitctl`` hands them over when it runs this as the
service account (:data:`HANDED_FD`). The table and ``--json`` name the source (``settings`` or ``env``) and
never show the key or the endpoint's address. It prints a pass/fail table (``--json``: the document) and exits
non-zero when a metric is outside its bound. The result (lane, metrics, telemetry; never dataset text or a
model name) is stored through the api's admin tool (``onvizit-admin eval record``) for the admin panel's
"Model değerlendirmesi" table; a failure to store is a warning, never a changed verdict. Standard library
only.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

LANES = ("extraction", "interpret", "side_reply", "followup")
_MODULE = "onvizit_evals.lanes_eval"
#: The model variables an operator may set for one run (never ``ONVIZIT_LLM_ALLOWED_NAMES``: the allow list
#: is the settings' alone). Kept in step with ``onvizit_evals.endpoint.OVERRIDES`` and install.sh's wrapper.
PASSED = (
    "ONVIZIT_LLM_BASE_URL",
    "ONVIZIT_LLM_MODEL",
    "ONVIZIT_LLM_API_KEY",
    "ONVIZIT_LLM_PROVIDER",
    "ONVIZIT_LLM_THINKING",
)
#: Root through ``bin/onvizitctl`` (``runuser ... env -i``): the descriptor that holds the shell's
#: :data:`PASSED` variables as ``NAME=value`` lines, never a command line.
HANDED_FD = "ONVIZIT_HANDED_ENV_FD"
#: Tells the run which of :data:`PASSED` the operator gave (``onvizit_evals.endpoint.GIVEN``).
GIVEN = "ONVIZIT_EVAL_ENV_NAMES"


class EvalError(RuntimeError):
    """The run could not start or gave no result."""


def evals_dir(knowledge: Path) -> Path:
    """Where ``onvizit_evals`` and ``thresholds.yaml`` are: the bundle's knowledge, else a checkout."""
    for root in (knowledge / "evals", Path(__file__).resolve().parents[4] / "evals"):
        if (root / "onvizit_evals").is_dir() and (root / "thresholds.yaml").is_file():
            return root
    raise EvalError("no eval runner: neither the knowledge directory nor a checkout holds evals/")


def shell_overrides(environ: Mapping[str, str] | None = None) -> dict[str, str]:
    """The :data:`PASSED` variables the operator set: in this environment, or on the descriptor
    :data:`HANDED_FD` names (read once; a variable set in both keeps this environment's value)."""
    environ = os.environ if environ is None else environ
    out = {name: environ[name] for name in PASSED if environ.get(name, "").strip()}
    fd = environ.get(HANDED_FD, "")
    if fd.isdigit():
        try:
            with os.fdopen(int(fd), encoding="utf-8") as handed:
                text = handed.read(65536)
        except OSError:
            text = ""
        for line in text.splitlines():
            name, sep, value = line.partition("=")
            if sep and name in PASSED and value.strip():
                out.setdefault(name, value)
    return out


def with_overrides(env: dict[str, str], given: Mapping[str, str]) -> dict[str, str]:
    """The inference process's ``env`` with the operator's variables over it, and their names."""
    return {**env, **given, GIVEN: ",".join(n for n in PASSED if n in given)}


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


def printable(doc: dict[str, Any]) -> dict[str, Any]:
    """The document as the terminal shows it: without the endpoint's address (stored for the panel only)."""
    runs = [
        {**r, "telemetry": {k: v for k, v in r.get("telemetry", {}).items() if k != "endpoint_host"}}
        for r in doc.get("runs", [])
    ]
    return {**doc, "runs": runs}


def table(doc: dict[str, Any]) -> str:
    lines = [f"model endpoint: {doc.get('source', 'settings')}"]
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
