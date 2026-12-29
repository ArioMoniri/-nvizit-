"""The CI workflow runs the RB-06 gates on every pull request, and says which jobs are cloud-only.

Run: uv run pytest -q -o addopts="" scripts/tests/test_ci_gates.py
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

ROOT = Path(__file__).resolve().parents[2]
WORKFLOW = ROOT / ".github" / "workflows" / "ci.yml"
MAKEFILE = ROOT / "Makefile"
CLOUD_ONLY = "cloud development only"
# One file of scripts/tests is not run in CI yet: it checks a wording proposal against the signed packs
# and has been failing on main since the packs moved on (reported with RB-06). It is kept, not weakened;
# when it is green again, remove it from this set and from the job.
NOT_YET_IN_CI = {"scripts/tests/test_apply_wording_proposal.py"}


@pytest.fixture(scope="module")
def jobs() -> dict[str, Any]:
    return yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))["jobs"]


def _script(job: dict[str, Any]) -> str:
    """Every step's command; a job that calls a reusable workflow (``uses:``, e.g. installer.yml) has none."""
    return "\n".join(
        str(step.get("run", "")) + str(step.get("uses", "")) for step in job.get("steps", [])
    ) + str(job.get("uses", ""))


def _always_runs(job: dict[str, Any]) -> bool:
    """Not limited to the nightly schedule and not allowed to fail."""
    return (
        "if" not in job
        and not job.get("continue-on-error")
        and all(not step.get("continue-on-error") for step in job["steps"])
    )


def test_the_phi_canary_is_its_own_job_with_the_database_log(jobs: dict[str, Any]) -> None:
    job = jobs["phi-canary"]
    assert _always_runs(job)
    assert "postgres" in job["services"]
    script = _script(job)
    assert "tests/test_phi_canary.py" in script
    assert "docker logs" in script and "ONVIZIT_TEST_PG_LOG" in script, (
        "the server log is followed into a file"
    )
    assert job["env"]["ONVIZIT_CANARY_REQUIRE_PG_LOG"] == "1", (
        "no silent skip of the PostgreSQL log scan in CI"
    )
    assert "ONVIZIT_TEST_PG" in job["env"]


def test_the_repository_guards_run_on_every_change(jobs: dict[str, Any]) -> None:
    job = jobs["repo-guards"]
    assert _always_runs(job)
    script = _script(job)
    assert "scripts/ci/check_no_raw_form.py" in script
    assert "pytest" in script and " scripts/tests" in script, (
        "the whole directory, so a new file is picked up"
    )
    ignored = {word.split("=", 1)[1] for word in script.split() if word.startswith("--ignore=")}
    assert ignored == NOT_YET_IN_CI
    for path in NOT_YET_IN_CI:
        assert (ROOT / path).is_file(), "the stale test stays in the tree"
    for name in (
        "test_rebuild_docs.py",
        "test_property_index.py",
        "test_no_raw_form.py",
        "test_access_logs.py",
    ):
        assert (ROOT / "scripts" / "tests" / name).is_file()


def test_the_semgrep_job_loads_the_rebuild_rules_and_tests_them(jobs: dict[str, Any]) -> None:
    script = _script(jobs["semgrep"])
    assert "--config .semgrep/" in script
    assert "scripts/ci/semgrep_rule_tests.sh" in script
    assert (ROOT / ".semgrep" / "phi.yml").is_file()
    rules = yaml.safe_load((ROOT / ".semgrep" / "phi.yml").read_text(encoding="utf-8"))["rules"]
    ids = {rule["id"] for rule in rules}
    assert {
        "onvizit-python-log-identifier",
        "onvizit-python-exception-identifier",
        "onvizit-ts-log-identifier",
    } <= ids
    assert all(rule["severity"] == "ERROR" for rule in rules), "blocking, not advisory"
    targets = "".join(p.read_text(encoding="utf-8") for p in (ROOT / "scripts/tests/semgrep").glob("phi.*"))
    for rule_id in ids:
        assert f"ruleid: {rule_id}" in targets and f"ok: {rule_id}" in targets, rule_id


def test_compose_and_image_jobs_are_marked_cloud_development_only(jobs: dict[str, Any]) -> None:
    marked = set()
    for key, job in jobs.items():
        script = _script(job)
        needs_docker_stack = "docker compose" in script or "docker/build-push-action" in script
        if needs_docker_stack:
            assert CLOUD_ONLY in job["name"], (
                f"job {key} builds images or uses compose; the pod has no Docker"
            )
            marked.add(key)
    assert marked == {"infra-config", "trivy-image", "schemathesis"}
    for key in ("phi-canary", "repo-guards", "python", "safety-properties", "node"):
        assert CLOUD_ONLY not in jobs[key].get("name", key)


def test_the_phi_canary_also_serves_the_inference_service(jobs: dict[str, Any]) -> None:
    """The inference service receives the patient's words too; its server-log test is part of the gate."""
    assert "tests/test_server_logs.py" in _script(jobs["phi-canary"])
    assert "tests/test_server_logs.py" in MAKEFILE.read_text(encoding="utf-8")


def test_makefile_offers_the_same_gates_locally() -> None:
    text = MAKEFILE.read_text(encoding="utf-8")
    for target in ("phi-canary:", "guards:"):
        assert f"\n{target}" in text
    assert "scripts/ci/check_no_raw_form.py" in text
    assert "tests/test_phi_canary.py" in text
    for target in ("dev-up", "infra-up", "config-check"):
        line = next(line for line in text.splitlines() if line.startswith(f"{target}:"))
        assert CLOUD_ONLY in line.lower(), f"make {target} needs Docker"


def test_the_api_suite_runs_in_shards_and_one_job_gates_the_combined_coverage(jobs: dict[str, Any]) -> None:
    """One pytest process for the whole api suite outgrows the runner's memory; the gate is 85 % overall."""
    assert "api" not in jobs["python"]["strategy"]["matrix"]["package"]
    shards = jobs["api-shard"]
    n = len(shards["strategy"]["matrix"]["shard"])
    assert shards["strategy"]["matrix"]["shard"] == list(range(1, n + 1))
    assert f"/{n})" in shards["name"] and "postgres" in shards["services"]
    assert f"coverage_gates.sh api --shard ${{{{ matrix.shard }}}}/{n}" in _script(shards)
    upload = next(step for step in shards["steps"] if "upload-artifact" in str(step.get("uses", "")))
    assert upload["with"]["include-hidden-files"] is True, "the .coverage.* data files are hidden files"
    gate = jobs["api-coverage"]
    assert gate["name"] == "python (api)", "the check name branch protection already knows"
    assert gate["needs"] == "api-shard" and gate["if"] == "${{ !cancelled() }}"
    script = _script(gate)
    assert "coverage_gates.sh api --combine" in script
    assert "needs.api-shard.result" in str(gate["steps"]), "a failed shard fails the gate job"


def test_a_hung_package_job_stops_and_protocols_must_conclude(jobs: dict[str, Any]) -> None:
    """The per-package job has a time cap well above the slowest package (protocols, up to 50 min), and a
    protocols job cut off by it fails the run instead of reading as cancelled."""
    python = jobs["python"]
    assert "protocols" in python["strategy"]["matrix"]["package"]
    assert python["timeout-minutes"] >= 100, "at least 2x the slowest package's recent time"
    guard = jobs["protocols-concluded"]
    assert guard["needs"] == "python" and guard["if"] == "always()"
    assert guard["permissions"] == {"actions": "read"}
    script = _script(guard)
    assert 'select(.name == "python (protocols)")' in script
    assert "success) ;;" in script and "exit 1" in script
    assert not guard.get("continue-on-error")
