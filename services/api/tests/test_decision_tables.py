"""Loading the decision tables against the packs: invalid tables are left out, never fatal."""

from __future__ import annotations

import logging
from pathlib import Path

import pytest

from onvizit_api.config import Settings
from onvizit_api.decision import DecisionTables, decision_dir
from tests.engine_double import RegistryDouble

protocols = pytest.importorskip("onvizit_protocols")

CONTENT = Path(__file__).resolve().parents[3] / "content"
PACKS = CONTENT / "packs"
TABLES = CONTENT / "decision"


def settings(**values: object) -> Settings:
    return Settings(env="test", packs_dir=str(PACKS), **values)


@pytest.fixture(scope="module")
def registry():
    return protocols.PackRegistry.load(PACKS)


def test_tables_sit_beside_the_packs_unless_configured(tmp_path: Path) -> None:
    assert decision_dir(settings()) == TABLES
    assert decision_dir(settings(decision_dir=str(tmp_path))) == tmp_path


def test_every_department_table_loads_even_with_the_model_off(registry) -> None:
    """The alerts are a safety function: the tables load whatever ONVIZIT_DECISION_MODEL says."""
    tables = DecisionTables.build(settings(decision_model=False), registry)
    assert len(tables) == len(list(TABLES.glob("*.yaml")))
    table, pack = tables.get("kardiyoloji")
    assert table.department == pack.department_code == "kardiyoloji"
    assert tables.get(None) is None and tables.get("unknown") is None


def test_a_table_that_does_not_fit_its_pack_is_left_out(tmp_path: Path, registry, caplog) -> None:
    good = (TABLES / "kardiyoloji.yaml").read_text(encoding="utf-8")
    (tmp_path / "kardiyoloji.yaml").write_text(good, encoding="utf-8")
    bad = (TABLES / "noroloji.yaml").read_text(encoding="utf-8")
    (tmp_path / "noroloji.yaml").write_text(
        bad.replace("\n  seizure:\n", "\n  no_such_item:\n", 1), encoding="utf-8"
    )
    (tmp_path / "zz_unknown.yaml").write_text(
        good.replace("department: kardiyoloji", "department: zz_unknown", 1), encoding="utf-8"
    )
    with caplog.at_level(logging.WARNING, logger="onvizit.decision"):
        tables = DecisionTables.build(settings(decision_dir=str(tmp_path)), registry)
    assert len(tables) == 1 and tables.get("kardiyoloji") is not None
    assert "decision_table_rejected department=noroloji" in caplog.text


def test_a_malformed_table_or_a_registry_without_packs_gives_no_tables(tmp_path: Path, registry) -> None:
    (tmp_path / "kardiyoloji.yaml").write_text("department: kardiyoloji\nhypotheses: 3\n", encoding="utf-8")
    assert len(DecisionTables.build(settings(decision_dir=str(tmp_path)), registry)) == 0
    assert len(DecisionTables.build(settings(), RegistryDouble())) == 0
