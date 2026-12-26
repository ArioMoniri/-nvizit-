"""The kit ships only what an on-prem server runs: ``bundle_tools.py contents`` (an allow/deny list) passes a
clean tree and names every development-only path that comes back. ``build_bundle.sh`` runs it, so a bundle
with such a path is never built; the installer tests build real bundles through it."""

from __future__ import annotations

import io
import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

BUNDLE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BUNDLE))
import bundle_tools  # noqa: E402

CLEAN = (
    "BUNDLE.env", "BUNDLE.json", "SHA256SUMS", "README-install.md", "install.sh",
    "installer/install_helper.py", "config/onvizit.example.toml",
    "docs/RUNBOOK-onprem.md", "docs/kiosk-access.md", "docs/admin-sign-in.md",
    "knowledge/KNOWLEDGE.json", "knowledge/content/packs/genel.yaml", "knowledge/content/packs/SIGNOFF.md",
    "knowledge/codes/who-icd11-mms-2026-01/NOTICE.md", "knowledge/evals/onvizit_evals/runner.py",
    "media/clips/" + "a" * 64 + ".mp3", "media/mascot/lines/index.json",
    "postgres/bin/postgres", "postgres/COPYRIGHT", "postgres/NOTICE",
    "runtime/NOTICE", "runtime/bin/python3.12", "runtime/lib/python3.12/LICENSE.txt",
    "runtime/lib/python3.12/ensurepip/_bundled/pip-25.0.1-py3-none-any.whl",
    "runtime/lib/python3.12/unittest/mock.py", "runtime/lib/python3.12/lib-dynload/_ssl.cpython-312.so",
    "web/patient/index.html", "web/patient/_next/static/chunks/main.js",
    "web/patient/stage/fonts/LICENSE.txt",
    "web/admin/index.txt", "wheels/requirements.txt",
)  # fmt: skip


def _wheel(path: Path, members: dict[str, bytes]) -> None:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, body in members.items():
            archive.writestr(name, body)
    path.write_bytes(buffer.getvalue())


def _tree(root: Path, *extra: str) -> Path:
    for rel in (*CLEAN, *extra):
        target = root / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            target.write_bytes(b"x")
    (root / "BUNDLE.json").write_text(json.dumps({"stand_ins": False}))
    _wheel(root / "wheels" / "onvizit_api-0.1.0-py3-none-any.whl", {"onvizit_api/app.py": b""})
    _wheel(root / "wheels" / "httpx-0.28.1-py3-none-any.whl", {"httpx/tests/x.py": b""})  # not ours: left be
    return root


def test_a_clean_kit_passes(tmp_path: Path) -> None:
    assert bundle_tools.contents(_tree(tmp_path)) == []


@pytest.mark.parametrize("report", [None, '{"status": "ok"}', '{"status": "not_run"}'])
def test_the_dependency_scan_report_is_allowed_at_the_root_only(tmp_path: Path, report: str | None) -> None:
    """#412: a kit built with or without --no-dep-scan carries DEPENDENCY-SCAN.json at its root (or none)."""
    root = _tree(tmp_path)
    if report is not None:
        (root / "DEPENDENCY-SCAN.json").write_text(report, encoding="utf-8")
    assert bundle_tools.contents(root) == []
    (root / "installer" / "DEPENDENCY-SCAN.json").write_text("{}", encoding="utf-8")
    assert bundle_tools.contents(root) == [("installer/DEPENDENCY-SCAN.json", "not-in-allow-list")]


@pytest.mark.parametrize(
    ("path", "rule"),
    [
        ("web/patient/_next/static/chunks/main.js.map", "sourcemap"),
        ("web/patient/src/page.tsx", "typescript-source"),
        ("web/admin/types.d.ts", "typescript-source"),
        ("web/patient/node_modules/react/index.js", "node-dev"),
        ("web/patient/package.json", "node-dev"),
        ("knowledge/content/tests/case.yaml", "test-path"),
        ("knowledge/evals/onvizit_evals/conftest.py", "test-path"),
        ("knowledge/fixtures/form.json", "test-path"),
        ("web/patient/app.test.js", "test-path"),
        ("knowledge/evals/onvizit_evals/__pycache__/runner.cpython-312.pyc", "build-cache"),
        ("web/patient/.next/cache/x", "build-cache"),
        ("knowledge/.git/HEAD", "vcs-or-os"),
        ("web/patient/._index.html", "vcs-or-os"),
        ("config/keycloak/realm.json", "not-in-allow-list"),
        ("knowledge/caddy/Caddyfile", "cloud-only"),
        ("knowledge/glitchtip.yaml", "cloud-only"),
        ("knowledge/docker-compose.yml", "cloud-only"),
        ("media/onvizit-media-0123456789ab.tar", "extra-media"),
        ("media/mascot/old/speaking.mp4", "extra-media"),
        ("runtime/include/python3.12/Python.h", "runtime-dev"),
        ("runtime/share/terminfo/x/xterm", "runtime-dev"),
        ("runtime/lib/libpython3.12.so.1.0", "runtime-dev"),
        ("runtime/lib/tk9.0/tk.tcl", "runtime-dev"),
        ("runtime/lib/python3.12/test/test_os.py", "test-path"),
        ("runtime/lib/python3.12/idlelib/idle.py", "runtime-dev"),
        ("runtime/lib/python3.12/site-packages/pip/__init__.py", "runtime-dev"),
        ("runtime/lib/python3.12/lib-dynload/_testcapi.cpython-312.so", "runtime-dev"),
        ("runtime/bin/pip3", "runtime-dev"),
        ("runtime/bin/python3.12-config", "runtime-dev"),
        ("wheels/.gitignore", "not-in-allow-list"),
        ("wheels/pytest-8.3.0-py3-none-any.whl", "dev-package"),
        ("wheels/ruff-0.6.0-py3-none-manylinux_2_17_x86_64.whl", "dev-package"),
        ("wheels/dspy-3.0.0-py3-none-any.whl", "dev-package"),
        ("wheels/onvizit_devtools-0.1.0-py3-none-any.whl", "dev-package"),
        ("installer/tests/test_x.py", "not-in-allow-list"),
        ("docs/ROADMAP.md", "not-in-allow-list"),
        ("CONTRIBUTING.md", "not-in-allow-list"),
        ("dist/old.run", "not-in-allow-list"),
    ],
)
def test_a_dev_only_path_is_named(tmp_path: Path, path: str, rule: str) -> None:
    findings = bundle_tools.contents(_tree(tmp_path, path))
    assert findings and all(path.startswith(rel.rstrip("/")) for rel, _rule in findings), findings
    assert rule in {r for _rel, r in findings}, findings


def test_tests_inside_our_own_wheels_are_named(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    _wheel(root / "wheels" / "onvizit_ctl-0.1.0-py3-none-any.whl", {"onvizit_ctl/tests/test_cli.py": b""})
    assert bundle_tools.contents(root) == [
        ("wheels/onvizit_ctl-0.1.0-py3-none-any.whl!onvizit_ctl/tests/test_cli.py", "dev-path-in-our-wheel")
    ]


def test_stand_ins_are_allowed_when_the_bundle_says_so(tmp_path: Path) -> None:
    root = _tree(tmp_path)
    _wheel(root / "wheels" / "onvizit_devtools-0.1.0-py3-none-any.whl", {"onvizit_devtools/stub.py": b""})
    (root / "BUNDLE.json").write_text(json.dumps({"stand_ins": True}))
    assert bundle_tools.contents(root) == []


def test_the_command_line_fails_on_a_finding(tmp_path: Path) -> None:
    root = _tree(tmp_path / "ok")
    ok = subprocess.run(  # noqa: S603
        [sys.executable, str(BUNDLE / "bundle_tools.py"), "contents", str(root)],
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    assert ok.returncode == 0 and "contents: ok" in ok.stdout
    bad = _tree(tmp_path / "bad", "web/patient/main.js.map")
    done = subprocess.run(  # noqa: S603
        [sys.executable, str(BUNDLE / "bundle_tools.py"), "contents", str(bad)],
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    assert done.returncode == 1 and "sourcemap: web/patient/main.js.map" in done.stderr


def test_the_build_runs_the_contents_check_and_prunes_the_runtime() -> None:
    script = (BUNDLE / "build_bundle.sh").read_text(encoding="utf-8")
    assert 'bundle_tools.py contents "$tree"' in script
    for part in ("lib2to3", "pydoc_data", "libpython3*.so*", "include", "site-packages/pip", "tk[0-9]*"):
        assert part in script, part


REPO = BUNDLE.parents[1]


def test_no_content_file_is_ever_flagged(tmp_path: Path) -> None:
    """The kit's knowledge/content is the repository's content/ as it is: signed packs, every translation,
    lexicons, phrases. None of it may ever be named as dev-only (never pruned as dead)."""
    root = _tree(tmp_path)
    shutil.copytree(REPO / "content", root / "knowledge" / "content", dirs_exist_ok=True)
    assert bundle_tools.contents(root) == []


def test_every_supported_language_loads_from_the_kit_layout(tmp_path: Path) -> None:
    """The phrases and pack translations of every booth language load from where the kit puts them."""
    from onvizit_protocols.i18n import load_translation
    from onvizit_protocols.phrases import load_phrases

    content = tmp_path / "knowledge" / "content"
    shutil.copytree(REPO / "content", content)
    languages = sorted(
        p.stem.removeprefix("ui_phrases_") for p in (content / "phrases").glob("ui_phrases_*.yaml")
    )
    assert {"tr", "en", "ar", "ru"} <= set(languages), languages
    for language in languages:
        assert load_phrases(content / "phrases", language).language == language
    translated = sorted(p.name for p in (content / "packs" / "i18n").iterdir() if p.is_dir())
    assert translated == sorted(set(languages) - {"tr"}), translated
    for language in translated:
        files = sorted((content / "packs" / "i18n" / language).glob("*.yaml"))
        assert files, language
        for path in files:
            load_translation(path)
