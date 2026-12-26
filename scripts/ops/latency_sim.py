"""Booth latency harness: the wait per step ("answer submitted → next screen ready", "→ its audio ready"),
split by cause (planner, extraction, judge, TTS, DB, other), p50/p95 per department.

On the pod (the bundle's Python; the same as ``onvizitctl latency-sim``, which reads the admin panel's
acceptance test patients itself):

    /opt/onvizit/current/venv/bin/python scripts/ops/latency_sim.py \\
        --booth-url https://127.0.0.1:8443 --identities /root/latency-ids.json --visits 3 --steps

``--identities`` is a JSON file kept outside the repository: ``{"<department label>": {"tc": "..."}}``, test
patients with an appointment today (the ``onvizitctl acceptance --identities`` shape). Each visit is driven
as ``onvizitctl acceptance`` drives it, with ``--think-s`` seconds on every screen as a patient reads it; the
causes come from the booth's ``Server-Timing`` header. Nothing about a person is printed or written.

Locally, against the API in the on-prem profile with a vLLM-style model stand-in (every model call 6 s, two
at a time; ``services/api/tests/test_latency_sim.py``), before and after the booth-latency changes:

    uv run python scripts/ops/latency_sim.py --local [--think-s 3] [--json-out out.json]

which needs a PostgreSQL the tests may create databases on (``ONVIZIT_TEST_PG``).
"""

from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

from onvizit_ctl import acceptance, latency

ROOT = Path(__file__).resolve().parents[2]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n", 1)[0])
    parser.add_argument("--booth-url", help="the booth panel, e.g. https://127.0.0.1:8443")
    parser.add_argument("--identities", type=Path, help='{"<department>": {"tc": "..."}}, outside the repo')
    parser.add_argument("--visits", type=int, default=1)
    parser.add_argument("--think-s", type=float, default=3.0)
    parser.add_argument("--confirm-think-s", type=float, help="the end check (default 4 x --think-s)")
    parser.add_argument("--steps", action="store_true", help="also one line per step")
    parser.add_argument("--json-out", type=Path)
    parser.add_argument("--local", action="store_true", help="the API with the 6 s, 2-slot model stand-in")
    args = parser.parse_args(argv)
    if args.local:
        env = {**os.environ, "ONVIZIT_LATENCY_SIM": "1", "ONVIZIT_LATENCY_THINK_S": str(args.think_s)}
        if args.json_out:
            env["ONVIZIT_LATENCY_JSON"] = str(args.json_out.resolve())
        test = "tests/test_latency_sim.py::test_latency_table_before_and_after"
        cmd = ["uv", "run", "pytest", "-q", "-s", "-o", "addopts=", test]
        return subprocess.run(cmd, cwd=ROOT / "services" / "api", env=env, check=False).returncode  # noqa: S603
    if not args.booth_url or not args.identities:
        parser.error("--booth-url and --identities (or --local)")
    try:
        identities = acceptance.load_identities(args.identities)
    except (OSError, ValueError) as exc:
        print(f"latency-sim: {exc}", file=sys.stderr)
        return 2
    base = args.booth_url.rstrip("/")
    report = latency.run(
        lambda: acceptance.Booth(base), identities, args.visits, args.think_s, confirm_s=args.confirm_think_s
    )
    return latency.main_output(report, args.steps, args.json_out)


if __name__ == "__main__":
    sys.exit(main())
