from __future__ import annotations

import copy
from pathlib import Path
from typing import Any

import pytest
import yaml

from onvizit_protocols import PackRegistry

FIXTURE_PACKS = Path(__file__).parent / "fixtures" / "packs"
REPO_PACKS = Path(__file__).resolve().parents[3] / "content" / "packs"


def load_raw(name: str) -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load((FIXTURE_PACKS / f"{name}.yaml").read_text(encoding="utf-8"))
    return copy.deepcopy(data)


@pytest.fixture(scope="session")
def registry() -> PackRegistry:
    return PackRegistry.load(FIXTURE_PACKS)
