"""The lexicon folder is found from where the code is installed, never from the working directory, and
every service can check at start that it reads its content (onvizit_protocols.content_check)."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from onvizit_protocols import content_check, medicines

REPO = Path(__file__).resolve().parents[3]
LEXICON = REPO / "content" / "lexicon"


def test_the_checkout_s_lexicons_load(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("ONVIZIT_LEXICON_DIR", "ONVIZIT_PACKS_DIR"):
        monkeypatch.delenv(name, raising=False)
    assert medicines.default_lexicon_dir() == LEXICON
    assert content_check.check() == []


def test_a_release_s_lexicons_are_found_beside_its_venv_whatever_the_working_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The pod: ``<release>/venv`` runs the code and ``<release>/knowledge/content/lexicon`` holds the
    files; the process has no folder variable and its working directory is somewhere else."""
    release = tmp_path / "t2"
    shutil.copytree(LEXICON, release / "knowledge" / "content" / "lexicon")
    (release / "venv").mkdir()
    for name in ("ONVIZIT_LEXICON_DIR", "ONVIZIT_PACKS_DIR"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(medicines, "_checkout_lexicon_dir", lambda: None)
    monkeypatch.setattr(sys, "prefix", str(release / "venv"))
    monkeypatch.chdir(tmp_path)
    assert medicines.default_lexicon_dir() == release / "knowledge" / "content" / "lexicon"
    assert content_check.check() == []


def test_an_installed_copy_finds_the_knowledge_folder_of_its_release(tmp_path: Path) -> None:
    """``_checkout_lexicon_dir`` walks up from the installed module to ``knowledge/content/lexicon``."""
    module = tmp_path / "t2" / "venv" / "lib" / "site-packages" / "onvizit_protocols" / "medicines.py"
    module.parent.mkdir(parents=True)
    (tmp_path / "t2" / "knowledge" / "content" / "lexicon").mkdir(parents=True)
    here = Path(medicines.__file__)
    try:
        medicines.__file__ = str(module)
        assert medicines._checkout_lexicon_dir() == tmp_path / "t2" / "knowledge" / "content" / "lexicon"
    finally:
        medicines.__file__ = str(here)


def test_the_self_check_names_the_unreadable_file_and_its_error_class(tmp_path: Path) -> None:
    lexicon = tmp_path / "lexicon"
    shutil.copytree(LEXICON, lexicon)
    (lexicon / "body_sites_tr.yaml").unlink()
    problems = content_check.check(lexicon_dir=lexicon)
    assert [(p.file, p.error) for p in problems] == [("lexicon/body_sites_tr.yaml", "FileNotFoundError")]
    assert content_check.check(lexicon_dir=tmp_path / "missing") == [
        content_check.Problem("lexicon/", "FileNotFoundError")
    ]
    done = subprocess.run(  # noqa: S603
        [sys.executable, "-I", "-m", "onvizit_protocols.content_check", "--no-packs", "--json"],
        capture_output=True, text=True, check=False, cwd="/",
        env={"ONVIZIT_LEXICON_DIR": str(lexicon), "PATH": "/usr/bin:/bin"},
    )  # fmt: skip
    assert done.returncode == 1
    assert json.loads(done.stdout) == {
        "ok": False,
        "problems": [{"file": "lexicon/body_sites_tr.yaml", "error": "FileNotFoundError"}],
    }
