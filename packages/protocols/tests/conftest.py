from __future__ import annotations

import copy
import os
from pathlib import Path
from typing import Any

import pytest
import yaml

from onvizit_protocols import PackRegistry

FIXTURE_PACKS = Path(__file__).parent / "fixtures" / "packs"


def _find_repo_packs() -> Path:
    """content/packs of the repository; works from a mutmut copy of the tests too."""
    env = os.environ.get("ONVIZIT_PACKS_DIR")
    if env:
        return Path(env)
    for parent in Path(__file__).resolve().parents:
        candidate = parent / "content" / "packs"
        if (candidate / "common.yaml").is_file():
            return candidate
    raise FileNotFoundError("content/packs not found; set ONVIZIT_PACKS_DIR")


REPO_PACKS = _find_repo_packs()


def load_raw(name: str) -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load((FIXTURE_PACKS / f"{name}.yaml").read_text(encoding="utf-8"))
    return copy.deepcopy(data)


@pytest.fixture(scope="session")
def registry() -> PackRegistry:
    return PackRegistry.load(FIXTURE_PACKS)
