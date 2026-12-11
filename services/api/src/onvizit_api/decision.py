"""The booth's decision model (``ONVIZIT_DECISION_MODEL``): the signed decision tables of
``content/decision`` checked against the loaded packs. See ``onvizit_protocols.decision_model``."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from onvizit_protocols.compiler import CompiledPack
from onvizit_protocols.decision_model import DecisionError, DecisionTable, load_tables, validate_table

from onvizit_api.config import Settings

logger = logging.getLogger("onvizit.decision")


def decision_dir(settings: Settings) -> Path:
    return (
        Path(settings.decision_dir) if settings.decision_dir else Path(settings.packs_dir).parent / "decision"
    )


class DecisionTables:
    """Department → (table, compiled pack), for the departments whose table matches their pack.

    A table that fails validation is left out (its department falls back to the planner, the ranker
    and static order) and logged by department code only. The tables load whatever
    ``ONVIZIT_DECISION_MODEL`` says: their red-flag alerts end an AI wait at once (a safety
    function); the flag only decides whether they pick questions."""

    def __init__(self, tables: dict[str, tuple[DecisionTable, CompiledPack]]) -> None:
        self._tables = tables

    @classmethod
    def build(cls, settings: Settings, registry: Any) -> DecisionTables:
        try:
            loaded = load_tables(decision_dir(settings))
        except DecisionError:
            logger.warning("decision_tables_invalid")
            return cls({})
        usable: dict[str, tuple[DecisionTable, CompiledPack]] = {}
        for code, table in loaded.items():
            try:
                pack = registry.pack(code)
            except (KeyError, AttributeError):
                continue
            if not isinstance(pack, CompiledPack):
                continue  # a registry without compiled packs (no decision model)
            if validate_table(table, pack):
                logger.warning("decision_table_rejected department=%s", code)
                continue
            usable[code] = (table, pack)
        return cls(usable)

    def get(self, department: str | None) -> tuple[DecisionTable, CompiledPack] | None:
        return self._tables.get(department or "")

    def __len__(self) -> int:
        return len(self._tables)
