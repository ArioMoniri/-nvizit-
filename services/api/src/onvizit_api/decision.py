"""The booth's decision model (``ONVIZIT_DECISION_MODEL``): the signed decision tables of
``content/decision`` checked against the loaded packs. See ``onvizit_protocols.decision_model``."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from onvizit_protocols import ddx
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
            # Sim review r23 C1: with the packs, an alert row that can alert no staff is logged.
            loaded = load_tables(decision_dir(settings), registry)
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


def ddx_weights_path(settings: Settings) -> Path:
    if settings.ddx_weights:
        return Path(settings.ddx_weights)
    return ddx.default_weights_path(Path(settings.packs_dir).parent)


class DdxWeights:
    """The signed DDx weights (``ONVIZIT_DDX_SCORER``, default on), or none.

    Loaded only when the flag is on and the file is signed and fits every department pack it names
    (a feature on an item a department does not ask is inert there). Anything else leaves the scorer
    off, logged without detail: the booth then orders as before (decision model, planner, ranker,
    static order). The model is only ever asked for a next item (:func:`ddx.choose`)."""

    def __init__(self, model: ddx.DdxModel | None) -> None:
        self.model = model

    @classmethod
    def build(cls, settings: Settings, registry: Any) -> DdxWeights:
        if not settings.ddx_scorer:
            return cls(None)
        try:
            model = ddx.load_model(ddx_weights_path(settings))
        except (OSError, ValueError):
            logger.warning("ddx_weights_unavailable")
            return cls(None)
        # Every department whose pack holds a set's complaint item ("follow the complaint", revision 11).
        try:
            codes = [d.code for d in registry.departments()]
        except AttributeError:
            codes = sorted({code for cs in model.sets for code in cs.departments})
        for code in codes:
            try:
                pack = registry.pack(code)
            except (KeyError, AttributeError):
                continue
            if not isinstance(pack, CompiledPack):
                return cls(None)  # a registry without compiled packs
            if ddx.validate_model(model, pack, strict=False):
                logger.warning("ddx_weights_rejected department=%s", code)
                return cls(None)
        return cls(model)
