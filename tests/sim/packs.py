"""Read-only view of the signed packs for the simulator: item ids, red-flag items and the rule oracle.

The oracle is the signed rule set itself (``onvizit_protocols.triage``) over confirmed answers, so the
simulator never carries a second copy of a clinical rule.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import yaml
from onvizit_protocols import triage
from onvizit_protocols.registry import PackRegistry

REPO = Path(__file__).resolve().parents[2]
PACKS_DIR = REPO / "content" / "packs"
PHRASES_FILE = REPO / "content" / "phrases" / "ui_phrases_tr.yaml"


@lru_cache(maxsize=1)
def registry() -> PackRegistry:
    return PackRegistry.load(PACKS_DIR)


def has(department: str) -> bool:
    return registry().has(department)


def item_ids(department: str) -> set[str]:
    return set(registry().pack(department).items)


def red_flag_items(department: str) -> list[str]:
    """Every yes/no red-flag item of the department, in pack order."""
    pack = registry().pack(department)
    return [i for i in pack.item_order if pack.items[i].red_flag and pack.items[i].kind == "yes_no"]


def always_required_red_flags(department: str) -> list[str]:
    """Red-flag items that belong to no module: they are due in every visit, whatever the complaint."""
    pack = registry().pack(department)
    return [i for i in red_flag_items(department) if pack.items[i].module is None]


def item_text(department: str, item_id: str) -> str:
    return registry().pack(department).items[item_id].text_tr


def item_label(department: str, item_id: str) -> str:
    return registry().pack(department).items[item_id].label_tr


def rule_red(department: str, confirmed: dict[str, Any]) -> bool | None:
    """True when a signed RED rule is satisfied by ``confirmed``; None for a department with no pack."""
    if not has(department):
        return None
    return triage.evaluate(registry().pack(department), confirmed).level == "RED"


@lru_cache(maxsize=1)
def narrative_prompt() -> str:
    """The signed opening question (phrase ``narrative_prompt``)."""
    doc = yaml.safe_load(PHRASES_FILE.read_text(encoding="utf-8"))
    for phrase in _walk(doc):
        if phrase.get("id") == "narrative_prompt":
            return str(phrase["text_tr"])
    raise LookupError("phrase narrative_prompt not found")


def _walk(node: Any) -> Any:
    if isinstance(node, dict):
        if "id" in node and "text_tr" in node:
            yield node
        for value in node.values():
            yield from _walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from _walk(value)
