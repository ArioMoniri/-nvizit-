"""scripts/ci/check_no_raw_form.py: the raw examination-form extract stays out of the tree.

The guard knows the extract only by SHA-256 fingerprints, so neither the script nor this test holds a
vendor string. The detection tests therefore use made-up strings with their own fingerprints; the
shipped fingerprints are checked for shape and against the repository, and against the real extract
only where a developer has it (``ONVIZIT_RAW_FORM_PATH``; never in CI, the file is not in the tree).

Run: uv run pytest -q -o addopts="" scripts/tests/test_no_raw_form.py
"""

from __future__ import annotations

import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "ci" / "check_no_raw_form.py"
_spec = importlib.util.spec_from_file_location("check_no_raw_form", SCRIPT)
assert _spec and _spec.loader
guard = importlib.util.module_from_spec(_spec)
sys.modules["check_no_raw_form"] = guard
_spec.loader.exec_module(guard)

# Made-up stand-ins for a hospital system: a product name, a host, endpoint paths and extractor keys.
PRODUCT = "ornekhbys"
HOST = "ornekhbys20uat.ornek-hastane.example"
PATHS = ("/zz/muayene/kaydet", "/zz/muayene")
SHAPE_KEYS = ("alanTipi", "gonderilenAd", "gorunurMu", "eklentiSahibi", "cikarildigiYer")


@pytest.fixture
def prints() -> guard.Fingerprints:
    return guard.Fingerprints(
        file_sha256=frozenset(),
        stems=frozenset({(len(PRODUCT), guard.fingerprint(PRODUCT))}),
        hosts=frozenset({guard.fingerprint("ornek-hastane.example")}),
        paths=frozenset(guard.fingerprint(p) for p in PATHS),
        shape=frozenset(guard.fingerprint(k) for k in SHAPE_KEYS),
    )


def _tree(tmp_path: Path) -> Path:
    root = tmp_path / "tree"
    (root / "docs").mkdir(parents=True)
    (root / "docs" / "notes.md").write_text(
        "The field map holds ids, labels and option values.\nSee http://127.0.0.1:8790/v1/responses\n",
        encoding="utf-8",
    )
    (root / "content").mkdir()
    (root / "content" / "muayene_map.draft.yaml").write_text(
        "fields:\n  - id: 337_TC\n    label: Yakınma\n", encoding="utf-8"
    )
    return root


def _rules(findings: list[guard.Finding]) -> set[str]:
    return {f.rule for f in findings}


def test_a_tree_without_the_extract_passes(tmp_path: Path, prints: guard.Fingerprints) -> None:
    assert guard.scan(_tree(tmp_path), prints) == []


@pytest.mark.parametrize(
    ("name", "text", "rule"),
    [
        ("docs/pod.md", f"The form is served by {HOST} (UAT).", "host"),
        ("docs/pod.md", "see https://HBYS.Ornek-Hastane.example/login", "host"),
        ("apps/x.ts", f"const system = '{PRODUCT.upper()}Core';", "vendor-name"),
        ("docs/api.md", "POST /ZZ/Muayene/Kaydet?id=1 saves the complaint", "endpoint"),
        ("fixtures/f.json", json.dumps({"fields": [dict.fromkeys(SHAPE_KEYS[:4], "x")]}), "raw-shape"),
    ],
)
def test_a_planted_vendor_string_fails(
    tmp_path: Path, prints: guard.Fingerprints, name: str, text: str, rule: str
) -> None:
    root = _tree(tmp_path)
    target = root / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("first line\n" + text + "\n", encoding="utf-8")
    findings = guard.scan(root, prints)
    assert rule in _rules(findings)
    hit = next(f for f in findings if f.rule == rule)
    assert hit.path == name
    assert hit.line in (0, 2)


def test_three_extractor_keys_are_not_yet_the_shape(tmp_path: Path, prints: guard.Fingerprints) -> None:
    root = _tree(tmp_path)
    (root / "a.json").write_text(json.dumps(dict.fromkeys(SHAPE_KEYS[:3], 1)), encoding="utf-8")
    assert guard.scan(root, prints) == []


@pytest.mark.parametrize(
    "name",
    [
        "muayene-form.json",
        "docs/Muayene_Form (1).json",
        "fixtures/muayeneform-alanlari.JSON",
        "x/muayene-formu.json",
    ],
)
def test_a_planted_raw_file_fails_by_its_name(tmp_path: Path, prints: guard.Fingerprints, name: str) -> None:
    root = _tree(tmp_path)
    target = root / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text("{}", encoding="utf-8")
    assert _rules(guard.scan(root, prints)) == {"raw-file-name"}


def test_a_planted_raw_file_fails_by_its_content_under_any_name(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    body = b'{"_meta": {"a": 1}, "forms": {}}'
    (root / "docs" / "appendix.bin").write_bytes(body)
    prints = guard.Fingerprints(
        file_sha256=frozenset({guard.file_fingerprint(body)}),
        stems=frozenset(),
        hosts=frozenset(),
        paths=frozenset(),
        shape=frozenset(),
    )
    assert [(f.rule, f.path) for f in guard.scan(root, prints)] == [("raw-file", "docs/appendix.bin")]


def test_the_report_never_repeats_the_string(tmp_path: Path, prints: guard.Fingerprints, capsys) -> None:
    root = _tree(tmp_path)
    (root / "docs" / "pod.md").write_text(f"host {HOST}\npath {PATHS[0]}\n", encoding="utf-8")
    findings = guard.scan(root, prints)
    assert guard.report(findings) == 1
    out = capsys.readouterr()
    text = (out.out + out.err).lower()
    assert "docs/pod.md:1" in text and "docs/pod.md:2" in text
    assert PRODUCT not in text and "ornek-hastane" not in text and PATHS[1] not in text


def test_shipped_fingerprints_are_hashes_only() -> None:
    shipped = guard.SHIPPED
    assert shipped.file_sha256 and shipped.stems and shipped.hosts and shipped.paths
    assert len(shipped.shape) >= guard.SHAPE_THRESHOLD + 4
    every = set(shipped.file_sha256 | shipped.hosts | shipped.paths | shipped.shape) | {
        h for _, h in shipped.stems
    }
    assert all(re.fullmatch(r"[0-9a-f]{64}", h) for h in every)
    assert all(6 <= length <= 40 for length, _ in shipped.stems)
    source = SCRIPT.read_text(encoding="utf-8")
    assert not re.search(r"\b\d{1,3}\.\d{1,3}\.\d{1,3}\.\d{1,3}\b", source), "no address in the guard"


def test_the_repository_passes_the_shipped_guard() -> None:
    done = subprocess.run(  # noqa: S603
        [sys.executable, str(SCRIPT)], cwd=ROOT, capture_output=True, text=True, check=False
    )
    assert done.returncode == 0, done.stdout[-2000:] + done.stderr[-2000:]
    assert "check_no_raw_form: OK" in done.stdout


def test_cli_fails_on_a_planted_file_and_names_it(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    (root / "muayene-form.json").write_text("{}", encoding="utf-8")
    done = subprocess.run(  # noqa: S603
        [sys.executable, str(SCRIPT), "--root", str(root)], capture_output=True, text=True, check=False
    )
    assert done.returncode == 1
    assert "muayene-form.json" in done.stdout and "raw-file-name" in done.stdout


@pytest.mark.skipif(
    not os.environ.get("ONVIZIT_RAW_FORM_PATH"),
    reason="the raw extract is not in the tree; developer machines only",
)
def test_the_real_extract_trips_every_shipped_rule(tmp_path: Path) -> None:
    raw = Path(os.environ["ONVIZIT_RAW_FORM_PATH"])
    root = _tree(tmp_path)
    shutil.copy(raw, root / "docs" / "appendix.txt")
    rules = _rules(guard.scan(root, guard.SHIPPED))
    assert rules >= {"raw-file", "host", "vendor-name", "endpoint", "raw-shape"}
    # A re-saved copy (other bytes, other name) is still caught by what it says.
    (root / "docs" / "appendix.txt").write_text(
        json.dumps(json.loads(raw.read_text(encoding="utf-8")), indent=4), encoding="utf-8"
    )
    assert _rules(guard.scan(root, guard.SHIPPED)) >= {"host", "vendor-name", "endpoint", "raw-shape"}
