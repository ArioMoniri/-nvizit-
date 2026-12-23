"""install.sh --media with a pack made for another clip manifest: a warning before anything changes that
names the pack the kit expects and how to fetch it (``move-kit.sh --media <id>``). No database, no root."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import tarfile
from pathlib import Path

INSTALL = Path(__file__).resolve().parents[1] / "install.sh"


def _bundle(tmp: Path, manifest_sha: str) -> Path:
    tree = tmp / "onvizit-t0"
    tree.mkdir()
    shutil.copy2(INSTALL, tree / "install.sh")
    (tree / "BUNDLE.env").write_text("VERSION=t0\n")
    info = {"clip_manifest_sha256": manifest_sha, "version": "t0"}
    (tree / "BUNDLE.json").write_text(json.dumps(info, indent=1))
    sums = "".join(
        f"{hashlib.sha256((tree / n).read_bytes()).hexdigest()}  {n}\n" for n in ("BUNDLE.env", "BUNDLE.json")
    )
    (tree / "SHA256SUMS").write_text(sums)
    return tree


def _pack(tmp: Path, manifest_sha: str) -> Path:
    folder = tmp / "pack" / f"onvizit-media-{manifest_sha[:12]}"
    folder.mkdir(parents=True)
    info = {"schema": 1, "clip_manifest_sha256": manifest_sha}
    (folder / "MEDIA.json").write_text(json.dumps(info, indent=1))
    pack = tmp / f"onvizit-media-{manifest_sha[:12]}.tar"
    with tarfile.open(pack, "w") as tar:
        tar.add(folder, arcname=folder.name)
    return pack


def _run(tree: Path, pack: Path, prefix: Path) -> subprocess.CompletedProcess[str]:
    # --upgrade with nothing installed stops right after the bundle check: nothing is written.
    return subprocess.run(  # noqa: S603
        ["bash", str(tree / "install.sh"), "--upgrade", "--prefix", str(prefix), "--media", str(pack)],  # noqa: S607
        capture_output=True, text=True, timeout=60, check=False,
    )  # fmt: skip


def test_a_pack_for_another_manifest_is_named_before_anything_changes(tmp_path: Path) -> None:
    want, have = "b" * 64, "a" * 64
    ran = _run(_bundle(tmp_path, want), _pack(tmp_path, have), tmp_path / "pod")
    assert ran.returncode == 2 and "nothing is installed" in ran.stderr, ran.stderr
    assert f"is for clip manifest {have[:12]}" in ran.stderr
    assert f"this kit expects media pack onvizit-media-{want[:12]}.tar" in ran.stderr
    assert f"scripts/ops/move-kit.sh --media {want[:12]}" in ran.stderr
    assert not (tmp_path / "pod").exists()


def test_the_pack_that_fits_draws_no_warning(tmp_path: Path) -> None:
    sha = "c" * 64
    ran = _run(_bundle(tmp_path, sha), _pack(tmp_path, sha), tmp_path / "pod")
    assert ran.returncode == 2 and "expects media pack" not in ran.stderr, ran.stderr
