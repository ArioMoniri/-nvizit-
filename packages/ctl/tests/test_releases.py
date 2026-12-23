"""``onvizitctl release``: the release folders under the prefix, pruned to current + N previous."""

from __future__ import annotations

import json
import os
import time
from collections.abc import Callable
from pathlib import Path

import pytest

from onvizit_ctl import cli, config, releases


def _release(prefix: Path, version: str, *, age: float, complete: bool = True, head: str = "r1") -> Path:
    folder = prefix / version
    (folder / "venv" / "bin").mkdir(parents=True)
    (folder / "venv" / "bin" / "python").write_bytes(b"x" * 1024)
    (folder / "BUNDLE.env").write_text(f"VERSION={version}\nSCHEMA_HEAD={head}\n")
    stamp = time.time() - age
    if complete:
        (folder / ".complete").touch()
        os.utime(folder / ".complete", (stamp, stamp))
    os.utime(folder, (stamp, stamp))
    return folder


def _link(prefix: Path, name: str, version: str) -> None:
    link = prefix / name
    if link.is_symlink():
        link.unlink()
    link.symlink_to(version)


@pytest.fixture
def pod(tree: Callable[..., Path], monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> config.Bootstrap:
    monkeypatch.setenv("TMPDIR", str(tmp_path / "tmp"))
    (tmp_path / "tmp").mkdir()
    monkeypatch.delenv(releases.LOCK_HELD_ENV, raising=False)
    cfg = config.load(tree())
    for number, version in enumerate(("v1", "v2", "v3", "v4")):
        _release(cfg.prefix, version, age=(4 - number) * 1000)
    _link(cfg.prefix, "current", "v4")
    _link(cfg.prefix, "previous", "v3")
    return cfg


def _run(cfg: config.Bootstrap, *argv: str) -> int:
    return cli.main(["--config", str(cfg.path), "release", *argv])


def _audit(cfg: config.Bootstrap) -> list[dict]:
    path = cfg.log_dir / releases.AUDIT
    return [json.loads(line) for line in path.read_text().splitlines()] if path.exists() else []


def test_list_names_each_release_and_its_role(
    pod: config.Bootstrap, capsys: pytest.CaptureFixture[str]
) -> None:
    (pod.prefix / "not-a-release").mkdir()  # a folder of somebody else's: never listed, never removed
    assert _run(pod, "list", "--json") == 0
    found = {r["version"]: r for r in json.loads(capsys.readouterr().out)["releases"]}
    assert set(found) == {"v1", "v2", "v3", "v4"}
    assert found["v4"]["role"] == "current" and found["v3"]["role"] == "previous"
    assert found["v1"]["role"] == "old" and found["v4"]["schema_head"] == "r1"
    assert found["v4"]["bytes"] >= 1024


def test_prune_keeps_current_and_one_previous_and_is_audited(
    pod: config.Bootstrap, capsys: pytest.CaptureFixture[str]
) -> None:
    assert _run(pod, "prune") == 0
    assert "kept v4, v3; removed 2 item(s)" in capsys.readouterr().out
    left = {p.name for p in pod.prefix.iterdir() if (p / "BUNDLE.env").exists() and not p.is_symlink()}
    assert left == {"v3", "v4"}
    [record] = _audit(pod)
    assert record["action"] == "prune" and record["kept"] == ["v4", "v3"]
    assert sorted(Path(r["path"]).name for r in record["removed"]) == ["v1", "v2"]
    assert record["freed_bytes"] >= 2048
    # Again: nothing left to remove, still audited.
    assert _run(pod, "prune") == 0
    assert _audit(pod)[-1]["removed"] == []


def test_prune_keep_n_and_dry_run(pod: config.Bootstrap, capsys: pytest.CaptureFixture[str]) -> None:
    assert _run(pod, "prune", "--keep", "2", "--dry-run") == 0
    assert "would remove" in capsys.readouterr().out
    assert (pod.prefix / "v1").exists() and _audit(pod) == []
    assert _run(pod, "prune", "--keep", "2") == 0
    assert not (pod.prefix / "v1").exists() and (pod.prefix / "v2").exists()
    assert _run(pod, "prune", "--keep", "0") == 1
    assert "rollback target is always kept" in capsys.readouterr().err


def test_prune_never_removes_the_running_release_or_the_rollback_target(pod: config.Bootstrap) -> None:
    # After a rollback the running release is the older one: both links survive whatever their age.
    _link(pod.prefix, "current", "v1")
    _link(pod.prefix, "previous", "v2")
    assert _run(pod, "prune") == 0
    assert {"v1", "v2"} <= {p.name for p in pod.prefix.iterdir()}
    assert not (pod.prefix / "v3").exists() and not (pod.prefix / "v4").exists()
    with pytest.raises(releases.ReleaseError):
        _link(pod.prefix, "current", "gone")
        releases.plan(pod, 1)


def test_prune_takes_interrupted_leftovers_and_never_data(pod: config.Bootstrap, tmp_path: Path) -> None:
    _release(pod.prefix, "v5", age=10, complete=False)  # an install cut off half-way
    (pod.prefix / ".current.new").symlink_to("v5")
    (pod.path.parent / ".check-v5.toml").write_text("x")
    var = pod.prefix / "var"
    for keep in ("pgdata", "backups", "objects", "media", "log"):
        (var / keep).mkdir(parents=True, exist_ok=True)
        (var / keep / "file").write_text("keep me")
    (var / ".media-old" / "clips").mkdir(parents=True)
    (var / ".cache" / "pip").mkdir(parents=True)
    old_kit = tmp_path / "tmp" / "onvizit-bundle.AAAA"
    (old_kit / "onvizit-v9").mkdir(parents=True)
    (old_kit / "onvizit-v9" / "BUNDLE.env").write_text("VERSION=v9\n")
    os.utime(old_kit, (time.time() - 7200, time.time() - 7200))
    fresh_kit = tmp_path / "tmp" / "onvizit-bundle.BBBB"  # an extraction that may still be running
    (fresh_kit / "onvizit-v9").mkdir(parents=True)
    (fresh_kit / "onvizit-v9" / "BUNDLE.env").write_text("VERSION=v9\n")
    other = tmp_path / "tmp" / "onvizit-bundle.CCCC"  # not a bundle: left alone
    other.mkdir()
    os.utime(other, (time.time() - 7200, time.time() - 7200))

    assert _run(pod, "prune") == 0
    for gone in ("v5", ".current.new", "var/.media-old", "var/.cache/pip", "etc/.check-v5.toml"):
        assert not (pod.prefix / gone).exists(), gone
    assert not old_kit.exists() and fresh_kit.exists() and other.exists()
    for keep in ("pgdata", "backups", "objects", "media", "log"):
        assert (var / keep / "file").read_text() == "keep me"
    assert (pod.prefix / "etc" / "secrets.env").exists() and (pod.prefix / "etc" / "onvizit.toml").exists()


def test_prune_refuses_while_an_installer_runs(pod: config.Bootstrap, tmp_path: Path) -> None:
    import fcntl

    with (tmp_path / "tmp" / "onvizit-install.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        assert _run(pod, "prune") == 1
        assert (pod.prefix / "v1").exists()


def test_rollback_runs_the_current_release_installer_and_is_audited(pod: config.Bootstrap) -> None:
    script = pod.prefix / "v4" / "install.sh"
    script.write_text(
        "#!/bin/sh\n"
        'printf "%s\\n" "$@" > "$(dirname "$0")/../args.txt"\n'
        'cd "$(dirname "$0")/.." && ln -sfn v3 current && ln -sfn v4 previous\n'
    )
    script.chmod(0o755)
    assert _run(pod, "rollback") == 0
    args = (pod.prefix / "args.txt").read_text().split()
    assert args[:4] == ["--rollback", "--prefix", str(pod.prefix), "--non-interactive"]
    assert _audit(pod)[-1] == {**_audit(pod)[-1], "action": "rollback", "from": "v4", "to": "v3", "exit": 0,
                               "current": "v3"}  # fmt: skip
    assert _run(pod, "rollback", "--to", "nope") == 1
