"""Old releases go after a healthy upgrade: three upgrades in a row leave the current release and one
previous one; a failed health check keeps everything; ``onvizitctl release rollback`` works after a prune;
``--remove-kit`` deletes the install file only after a healthy run.

Needs PostgreSQL (``ONVIZIT_TEST_PG``) like the other installer tests; builds two more small bundles (t3, t4)
from the wheels of t1.
"""

from __future__ import annotations

import json
import os
import shutil
import time
from pathlib import Path

import pytest
from conftest import Bundles, Database, Pod, Runner, _web, build

pytestmark = pytest.mark.skipif(not os.environ.get("ONVIZIT_TEST_PG"), reason="ONVIZIT_TEST_PG is not set")


@pytest.fixture(scope="session")
def later(bundles: Bundles, tmp_path_factory: pytest.TempPathFactory) -> dict[str, Path]:
    """Bundles t3 and t4 (extracted trees, and the .run file of each) beside t1 and t2."""
    out = bundles.first.parent
    web = _web(tmp_path_factory.mktemp("web-later"))
    found: dict[str, Path] = {}
    for version in ("t3", "t4"):
        done = build(out, version, "--web-from", str(web), "--wheels-from", str(bundles.first / "wheels"))
        assert done.returncode == 0, done.stdout[-3000:] + done.stderr[-3000:]
        found[version] = out / f"onvizit-{version}"
        found[f"{version}.run"] = out / f"onvizit-{version}-linux-x86_64.run"
    return found


def _db_args(db: Database) -> list[str]:
    return ["--db-admin-dsn", db.admin_dsn, "--db-admin-password-file", str(db.admin_password_file),
            "--db-name", db.name, "--db-user", db.name, "--public-host", "127.0.0.1"]  # fmt: skip


def _releases(pod: Pod) -> set[str]:
    return {p.name for p in pod.prefix.iterdir() if not p.is_symlink() and (p / "BUNDLE.env").is_file()}


def _links(pod: Pod) -> tuple[str, str]:
    return (pod.prefix / "current").resolve().name, (pod.prefix / "previous").resolve().name


def _audit(pod: Pod) -> list[dict]:
    path = pod.prefix / "var" / "log" / "release-audit.jsonl"
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def _wait_healthy(pod: Pod, timeout: float = 180) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        done = pod.ctl("health", "--json")
        if done.stdout.strip():
            checks = {c["name"]: c["status"] for c in json.loads(done.stdout)["checks"]}
            if checks.get("process.api") == "ok" and checks.get("database") == "ok":
                return
        time.sleep(2)
    pytest.fail("the pod did not become healthy again")


def _copy_run(run: Path, folder: Path) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    for name in (run.name, run.name + ".sha256"):
        shutil.copy2(run.parent / name, folder / name)
    return folder / run.name


def test_three_upgrades_a_failed_one_prune_and_rollback(
    bundles: Bundles, later: dict[str, Path], database: Database, pod: Pod, install: Runner, tmp_path: Path
) -> None:
    first = install(bundles.first, *_db_args(database), manager="none")
    assert first.returncode == 0, (first.stdout + first.stderr)[-4000:]

    # Three upgrades in a row: each healthy one leaves the new release and exactly one previous one.
    for version, tree, previous in (("t2", bundles.second, "t1"), ("t3", later["t3"], "t2")):
        done = install(tree, "--upgrade", manager="none")
        assert done.returncode == 0, (done.stdout + done.stderr)[-4000:]
        assert "Removing old releases" in done.stdout
        assert _links(pod) == (version, previous)
        assert _releases(pod) == {version, previous}
    # The third from its .run file, with --remove-kit: the file and its checksum go once t4 is healthy.
    run = _copy_run(later["t4.run"], tmp_path / "download")
    done = install(run, "--upgrade", "--remove-kit", manager="none")
    assert done.returncode == 0, (done.stdout + done.stderr)[-4000:]
    assert _links(pod) == ("t4", "t3") and _releases(pod) == {"t4", "t3"}
    assert not run.exists() and not Path(f"{run}.sha256").exists()
    assert f"removed {run}" in done.stdout
    prunes = [r for r in _audit(pod) if r["action"] == "prune"]
    assert [r["kept"] for r in prunes] == [["t2", "t1"], ["t3", "t2"], ["t4", "t3"]]
    assert all(r["by"].endswith("(via install.sh)") for r in prunes)
    assert not list(tmp_path.glob("onvizit-bundle.*")), "the unpacked bundle went with the run"
    keep = {"etc/secrets.env", "etc/onvizit.toml", "var/install-state"}
    assert all((pod.prefix / rel).exists() for rel in keep)
    listed = json.loads(pod.ctl("release", "list", "--json").stdout)["releases"]
    assert {r["version"]: r["role"] for r in listed} == {"t4": "current", "t3": "previous"}

    # A failed health check keeps everything: the new release, both old ones, the links and the kit file.
    run = _copy_run(bundles.run_file, tmp_path / "download-failed")
    failed = install(run, "--upgrade", "--remove-kit", "--health-timeout", "0", manager="none")
    assert failed.returncode == 13, (failed.stdout + failed.stderr)[-4000:]
    # N8 (#371): the message names the release that is not ready and its failing check, then the switch back.
    assert " is not ready" in failed.stderr and "Switching back to t4" in failed.stderr, failed.stderr[-2000:]
    assert _links(pod) == ("t4", "t3"), "the rollback target stays the release that ran before"
    assert _releases(pod) == {"t4", "t3", "t1"}
    assert run.exists() and Path(f"{run}.sha256").exists()
    assert len([r for r in _audit(pod) if r["action"] == "prune"]) == 3, "no prune after a failed upgrade"
    _wait_healthy(pod)

    # A prune by hand takes the failed release; the running one and the rollback target stay.
    pruned = pod.ctl("release", "prune")
    assert pruned.returncode == 0, pruned.stdout + pruned.stderr
    assert _releases(pod) == {"t4", "t3"}

    # Rollback after the prune: t3 runs again, t4 is the way forward.
    back = pod.ctl("release", "rollback", timeout=600)
    assert back.returncode == 0, (back.stdout + back.stderr)[-4000:]
    assert _links(pod) == ("t3", "t4")
    _wait_healthy(pod)
    assert _audit(pod)[-1]["action"] == "rollback" and _audit(pod)[-1]["current"] == "t3"
    assert pod.ctl("release", "prune").returncode == 0
    assert _releases(pod) == {"t3", "t4"}, "prune never removes the running release or the rollback target"
