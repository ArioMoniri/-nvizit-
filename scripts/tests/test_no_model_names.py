"""scripts/ci/check_no_model_names.py: no model name in the tracked files (the repository is public).

The guard knows the names only by SHA-256 fingerprints, so neither the script nor this test holds one.
The detection tests use made-up names with their own fingerprints; the shipped fingerprints are checked
for shape and against the repository.

Run: uv run pytest -q -o addopts="" scripts/tests/test_no_model_names.py
"""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "ci" / "check_no_model_names.py"
_spec = importlib.util.spec_from_file_location("check_no_model_names", SCRIPT)
assert _spec and _spec.loader
guard = importlib.util.module_from_spec(_spec)
sys.modules["check_no_model_names"] = guard
_spec.loader.exec_module(guard)

# Made-up stand-ins: a model family, a checkpoint publisher and a pinned revision.
FAMILY = "zorblax"
PUBLISHER = "quuxlabs"
REVISION = "0123abcd"


@pytest.fixture
def prints() -> frozenset[str]:
    return frozenset(guard.fingerprint(t) for t in (FAMILY, PUBLISHER, REVISION))


def _tree(tmp_path: Path, files: dict[str, str | bytes]) -> Path:
    for name, body in files.items():
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(body if isinstance(body, bytes) else body.encode("utf-8"))
    return tmp_path


def test_shipped_fingerprints_are_sha256_and_hold_no_name() -> None:
    assert guard.SHIPPED and all(re.fullmatch(r"[0-9a-f]{64}", h) for h in guard.SHIPPED)
    assert all(f.path != SCRIPT.name for f in guard.scan(SCRIPT.parent, guard.SHIPPED))


@pytest.mark.parametrize(
    "line",
    [
        f"served as `{FAMILY.capitalize()}/{FAMILY.capitalize()}3-30B-Instruct`",  # family + version suffix
        f"the designated {FAMILY.upper()} model",  # any case
        f"{PUBLISHER}/some-checkpoint-4bit",  # publisher token
        f"checkpoint@{REVISION}",  # pinned revision
        f'name = "{FAMILY}2.5-7b"',
    ],
)
def test_a_name_in_any_form_is_found(tmp_path: Path, prints: frozenset[str], line: str) -> None:
    root = _tree(tmp_path, {"docs/a.md": f"intro\n{line}\n"})
    assert guard.scan(root, prints) == [guard.Finding("docs/a.md", 2)]


def test_neutral_wording_and_lookalikes_pass(tmp_path: Path, prints: frozenset[str]) -> None:
    root = _tree(
        tmp_path,
        {
            "a.md": "the designated on-prem model\nserved as designated-model\n",
            "b.json": f'{{"sha": "{REVISION}ffff00001111"}}\n',  # the revision inside a longer hash
            "c.txt": f"{FAMILY}ish words are not the token\n",
        },
    )
    assert guard.scan(root, prints) == []


def test_binary_files_are_checked_by_path_only(tmp_path: Path, prints: frozenset[str]) -> None:
    root = _tree(tmp_path, {"img.png": b"\0\0" + FAMILY.encode(), f"{FAMILY}-notes/x.md": "fine\n"})
    found = guard.scan(root, prints)
    assert found == [guard.Finding(f"{FAMILY}-notes/x.md", 0, "model-name-in-path")]


def test_report_names_the_file_and_line_never_the_token(
    tmp_path: Path, prints: frozenset[str], capsys: pytest.CaptureFixture[str]
) -> None:
    root = _tree(tmp_path, {"x.py": f'MODEL = "{FAMILY}"\n'})
    assert guard.report(guard.scan(root, prints)) == 1
    out = capsys.readouterr().out
    assert "x.py:1: model-name" in out and FAMILY not in out.lower()


def test_fingerprint_is_of_the_lowercase_token() -> None:
    assert guard.fingerprint(FAMILY.upper()) == guard.fingerprint(FAMILY)
    assert guard.main(["--fingerprint", FAMILY]) == 0


def test_the_repository_has_no_model_name() -> None:
    findings = guard.scan(ROOT, guard.SHIPPED, use_git=True)
    assert findings == [], "\n".join(f"{f.path}:{f.line}: {f.rule}" for f in findings)
