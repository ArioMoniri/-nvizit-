"""The inference image installs every first-party package the service imports.

The container is built from services/inference/Dockerfile with pip, not from the uv workspace, so a
package the code imports but the image does not install passes every test here and fails only at
start-up on the pod (onvizit_obs, 2026-12-20).
"""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
SERVICE = ROOT / "services" / "inference"
#: Workspace package directory of each first-party distribution.
PACKAGE_DIRS = {
    "onvizit-protocols": "packages/protocols",
    "onvizit-clinical-schemas": "packages/clinical-schemas",
    "onvizit-obs": "packages/observability",
}
IMPORT = re.compile(r"^\s*(?:from|import)\s+(onvizit_[a-z_]+)", re.MULTILINE)


def _imported_packages() -> set[str]:
    found: set[str] = set()
    for path in (SERVICE / "src").rglob("*.py"):
        found.update(IMPORT.findall(path.read_text(encoding="utf-8")))
    return found - {"onvizit_inference"}


def _distribution(module: str) -> str:
    return {"onvizit_obs": "onvizit-obs", "onvizit_clinical_schemas": "onvizit-clinical-schemas"}.get(
        module, module.replace("_", "-")
    )


def test_every_imported_first_party_package_is_a_dependency() -> None:
    declared = tomllib.loads((SERVICE / "pyproject.toml").read_text(encoding="utf-8"))["project"][
        "dependencies"
    ]
    names = {re.split(r"[<>=\[ ;]", d, maxsplit=1)[0] for d in declared}
    missing = {_distribution(m) for m in _imported_packages()} - names
    assert not missing, f"imported but not declared in services/inference/pyproject.toml: {sorted(missing)}"


def test_the_image_copies_and_installs_every_first_party_dependency() -> None:
    dockerfile = (SERVICE / "Dockerfile").read_text(encoding="utf-8")
    for module in _imported_packages():
        folder = PACKAGE_DIRS[_distribution(module)]
        assert f"COPY {folder} /src/{folder}" in dockerfile, f"{folder} is not copied into the image"
        assert f"/src/{folder}" in dockerfile.split("pip install", 1)[1], f"{folder} is not installed"
