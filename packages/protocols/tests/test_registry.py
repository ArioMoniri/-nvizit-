from __future__ import annotations

import shutil
from pathlib import Path

import pytest
from conftest import FIXTURE_PACKS

from onvizit_protocols import PackCompileError, PackRegistry
from onvizit_protocols.registry import DepartmentInfo


def copy_fixtures(tmp_path: Path) -> Path:
    for f in FIXTURE_PACKS.glob("*.yaml"):
        shutil.copy(f, tmp_path / f.name)
    return tmp_path


def test_departments_and_hash(registry: PackRegistry) -> None:
    assert registry.departments() == [DepartmentInfo(code="test_kardiyo", name_tr="Test Kardiyoloji")]
    assert registry.pack_hash("test_kardiyo") == registry.pack("test_kardiyo").hash
    assert registry.has("test_kardiyo") and not registry.has("genel")
    assert registry.resolve("x") is None
    assert len(registry.unsigned_values()) == len(registry.pack("test_kardiyo").unsigned_values())
    assert all(len(k) == 64 for k in registry.clip_manifest())


def test_pack_id_must_match_file_name(tmp_path: Path) -> None:
    d = copy_fixtures(tmp_path)
    (d / "test_kardiyo.yaml").rename(d / "other.yaml")
    with pytest.raises(PackCompileError, match="file name"):
        PackRegistry.load(d)


def test_schema_errors_name_the_file(tmp_path: Path) -> None:
    d = copy_fixtures(tmp_path)
    (d / "broken.yaml").write_text("dsl_version: 2\nkind: department\n", encoding="utf-8")
    with pytest.raises(PackCompileError, match="broken.yaml"):
        PackRegistry.load(d)


def test_duplicate_department_code_rejected(tmp_path: Path) -> None:
    d = copy_fixtures(tmp_path)
    text = (
        (d / "test_kardiyo.yaml")
        .read_text(encoding="utf-8")
        .replace("pack_id: test_kardiyo", "pack_id: twin")
    )
    (d / "twin.yaml").write_text(text, encoding="utf-8")
    with pytest.raises(PackCompileError, match="defined twice"):
        PackRegistry.load(d)


def test_empty_directory_rejected(tmp_path: Path) -> None:
    with pytest.raises(PackCompileError, match="no department packs"):
        PackRegistry.load(tmp_path)


def test_a_department_code_or_name_in_another_spelling_finds_its_own_pack() -> None:
    """A department written in capitals, with a stray space or by its display name must not silently
    get the general question set; only a department that has no pack does."""
    from conftest import REPO_PACKS

    repo = PackRegistry.load(REPO_PACKS)
    for spelling in ("kardiyoloji", "KARDIYOLOJI", "Kardiyoloji", " kardiyoloji ", "KARDİYOLOJİ"):
        assert repo.resolve(spelling) == "kardiyoloji"
    assert repo.resolve("Göğüs Hastalıkları") == "gogus_hastaliklari"
    assert repo.resolve("gogus-hastaliklari") == "gogus_hastaliklari"
    assert repo.resolve("Kulak Burun Boğaz") == "kulak_burun_bogaz"
    for unknown in ("Nükleer Tıp", "4700", "", "kardiyo"):
        assert repo.resolve(unknown) == "genel"
    assert not repo.has("KARDIYOLOJI")  # has() stays exact: it is the pack code that is stored
