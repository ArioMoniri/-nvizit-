"""Offline ICD-10 / ICD-11 tables: loader, hash-checked manifest, lookup, search and the 10-to-11 map.

The tables under ``knowledge/codes`` are a small synthetic fixture (a few rows written for these tests,
not a licensed edition). The licensed editions come from the owner and are built with
``scripts/build_icd_tables.py``.

Run: uv run pytest -q -o addopts="" packages/protocols/tests/test_icd_tables.py
"""

from __future__ import annotations

import hashlib
import json
import shutil
from pathlib import Path

import pytest

from onvizit_protocols import icd_tables
from onvizit_protocols.icd_tables import IcdTableError

ROOT = Path(__file__).resolve().parents[3]
CODES = ROOT / "knowledge" / "codes"


@pytest.fixture(scope="module")
def tables() -> icd_tables.IcdTables:
    return icd_tables.load(CODES)


@pytest.fixture
def copy(tmp_path: Path) -> Path:
    target = tmp_path / "codes"
    shutil.copytree(CODES, target)
    return target


def _rehash(directory: Path, key: str) -> None:
    """Make the manifest agree with an edited file, so that the row checks are what fails."""
    path = directory / "MANIFEST.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    entry = manifest["tables"][key]
    raw = (directory / entry["file"]).read_bytes()
    entry["sha256"] = hashlib.sha256(raw).hexdigest()
    entry["rows"] = raw.count(b"\n") - 1
    path.write_text(json.dumps(manifest), encoding="utf-8")


def _code_of(exc: pytest.ExceptionInfo[IcdTableError]) -> str:
    return exc.value.code


# ---- lookup


def test_known_codes_resolve_with_the_table_titles(tables):
    chest = tables.lookup("icd10", "R07.4")
    assert chest is not None and chest.title == "Göğüs ağrısı, tanımlanmamış"
    assert chest.is_leaf and chest.parent == "R07" and chest.chapter == "18"
    chest11 = tables.lookup("icd11", "MD30.Z")
    assert chest11 is not None and chest11.title == "Göğüs ağrısı, tanımlanmamış"
    assert tables.lookup("icd10", "R07").is_leaf is False


def test_codes_are_normalised_before_the_lookup(tables):
    assert tables.lookup("icd10", " r07.4 ").code == "R07.4"
    assert tables.lookup("icd10", "ı10").code == "I10"  # Turkish dotless i is the letter I
    assert tables.lookup("icd10", "R074").code == "R07.4"  # the dot left out
    assert tables.lookup("icd11", "md30.z").code == "MD30.Z"


@pytest.mark.parametrize(
    ("system", "code"),
    [
        ("icd10", ""),
        ("icd10", "R7.4"),
        ("icd10", "R07.4.1"),
        ("icd10", "R07.4; DROP TABLE"),
        ("icd10", "U99.9Z"),
        ("icd10", "Göğüs ağrısı"),
        ("icd10", "MD30.Z"),  # the other system's code
        ("icd11", "R07.4"),
        ("icd11", "MD30.Z&XK9K"),  # stem codes only: no post-coordination
        ("icd11", "MD3"),
        ("icd11", "M" * 40),
        ("icd9", "R07.4"),
    ],
)
def test_malformed_or_foreign_codes_return_nothing(tables, system, code):
    assert tables.lookup(system, code) is None
    assert icd_tables.normalise(system, code) is None or tables.lookup(system, code) is None


def test_a_well_formed_code_that_is_not_in_the_table_returns_nothing(tables):
    assert icd_tables.normalise("icd10", "Z99.9") == "Z99.9"
    assert tables.lookup("icd10", "Z99.9") is None
    assert tables.lookup("icd11", "ZZ99.Z") is None


# ---- titles


def test_a_model_title_must_share_a_content_word_with_the_table_title(tables):
    chest = tables.lookup("icd10", "R07.4")
    assert icd_tables.title_matches(chest, "Göğüs ağrısı")
    assert icd_tables.title_matches(chest, "gogus agrisi (tanimlanmamis)")  # folded spelling
    assert icd_tables.title_matches(chest, "Chest pain, unspecified")  # the English title counts
    assert not icd_tables.title_matches(chest, "Baş ağrısı")  # only "ağrı": a generic word
    assert not icd_tables.title_matches(chest, "Esansiyel hipertansiyon")
    assert not icd_tables.title_matches(chest, "tanımlanmamış")  # a qualifier is not content
    assert not icd_tables.title_matches(chest, "")


# ---- search


def test_search_finds_by_turkish_and_english_title_words(tables):
    assert tables.search("icd10", "göğüs ağrım var", 5)[0].code in {"R07.4", "R07"}
    assert "R51" in [e.code for e in tables.search("icd10", "baş ağrısı", 5)]
    assert "MD30.Z" in [e.code for e in tables.search("icd11", "chest pain", 5)]
    assert tables.search("icd10", "", 5) == []
    assert tables.search("icd10", "xyzzy qwerty", 5) == []
    assert len(tables.search("icd10", "ağrı", 2)) <= 2


def test_search_can_be_limited_to_chapters(tables):
    hits = tables.search("icd10", "hipertansiyon", 5)
    assert [e.code for e in hits][0] == "I10"
    assert tables.search("icd10", "hipertansiyon", 5, chapters=tables.symptom_chapters("icd10")) == []


def test_search_is_deterministic(tables):
    assert tables.search("icd10", "ağrı", 10) == tables.search("icd10", "ağrı", 10)


# ---- structure


def test_symptom_chapters_come_from_the_manifest(tables):
    assert tables.is_symptom(tables.lookup("icd10", "R51"))
    assert not tables.is_symptom(tables.lookup("icd10", "I10"))
    assert tables.is_symptom(tables.lookup("icd11", "MD30.Z"))
    assert not tables.is_symptom(tables.lookup("icd11", "BA00.Z"))


def test_the_map_links_an_icd10_code_to_its_icd11_codes(tables):
    assert tables.mapped("R07.4") == ("MD30.Z",)
    assert tables.mapped("Z99.9") == ()
    assert tables.mapped("not a code") == ()
    for code10, codes11 in tables.map_items():
        assert tables.lookup("icd10", code10) is not None
        assert all(tables.lookup("icd11", c) is not None for c in codes11)


def test_editions_rows_and_the_synthetic_mark_are_read_from_the_manifest(tables):
    assert set(tables.editions) == {"icd10", "icd11"}
    assert all(tables.editions.values())
    assert tables.synthetic is True  # the fixture must never pass for a licensed edition
    assert tables.rows("icd10") >= 20 and tables.rows("icd11") >= 20
    assert len(tables.digest) == 64


def test_every_parent_is_in_its_table(tables):
    for system in icd_tables.SYSTEMS:
        for entry in tables.entries(system):
            if entry.parent:
                parent = tables.lookup(system, entry.parent)
                assert parent is not None and parent.is_leaf is False


# ---- integrity


def test_a_tampered_table_fails_the_hash_check(copy):
    path = copy / "icd10.tsv"
    path.write_text(path.read_text(encoding="utf-8").replace("Göğüs", "Karın", 1), encoding="utf-8")
    with pytest.raises(IcdTableError) as exc:
        icd_tables.load(copy)
    assert _code_of(exc) == "hash_mismatch"


def test_a_tampered_map_fails_the_hash_check(copy):
    with (copy / "map_10_11.tsv").open("a", encoding="utf-8") as fh:
        fh.write("R51\tMD30.Z\n")
    with pytest.raises(IcdTableError) as exc:
        icd_tables.load(copy)
    assert _code_of(exc) == "hash_mismatch"


def test_a_missing_directory_manifest_or_file_is_reported_as_missing(copy, tmp_path):
    with pytest.raises(IcdTableError) as exc:
        icd_tables.load(tmp_path / "nowhere")
    assert _code_of(exc) == "missing"
    (copy / "icd11.tsv").unlink()
    with pytest.raises(IcdTableError) as exc:
        icd_tables.load(copy)
    assert _code_of(exc) == "missing"
    (copy / "MANIFEST.json").unlink()
    with pytest.raises(IcdTableError) as exc:
        icd_tables.load(copy)
    assert _code_of(exc) == "missing"


@pytest.mark.parametrize(
    "manifest",
    [
        "not json",
        "[]",
        '{"format": 2, "tables": {}}',
        '{"format": 1, "tables": {"icd10": {"file": "icd10.tsv"}}}',
        '{"format": 1, "synthetic": true, "tables": {"icd10": {"file": "../icd10.tsv", "edition": "x",'
        ' "sha256": "0", "symptom_chapters": ["18"]}}}',
    ],
)
def test_a_bad_manifest_is_refused(copy, manifest):
    (copy / "MANIFEST.json").write_text(manifest, encoding="utf-8")
    with pytest.raises(IcdTableError) as exc:
        icd_tables.load(copy)
    assert _code_of(exc) == "manifest_invalid"


@pytest.mark.parametrize(
    ("line", "code"),
    [
        ("R99.9\tBaşlık\tTitle\tR98\t1\t18\t0\n", "unknown_parent"),
        ("R07.4\tBaşlık\tTitle\tR07\t1\t18\t0\n", "duplicate_code"),
        ("r7\tBaşlık\tTitle\t\t1\t18\t0\n", "row_invalid"),
        ("R99\t\t\t\t1\t18\t0\n", "row_invalid"),  # no title in either language
        ("R99\tBaşlık\tTitle\t\tyes\t18\t0\n", "row_invalid"),
        ("R99\tBaşlık\tTitle\n", "row_invalid"),
    ],
)
def test_a_bad_row_is_refused_even_when_the_hash_agrees(copy, line, code):
    with (copy / "icd10.tsv").open("a", encoding="utf-8") as fh:
        fh.write(line)
    _rehash(copy, "icd10")
    with pytest.raises(IcdTableError) as exc:
        icd_tables.load(copy)
    assert _code_of(exc) == code


def test_a_map_row_to_an_unknown_code_is_refused(copy):
    with (copy / "map_10_11.tsv").open("a", encoding="utf-8") as fh:
        fh.write("R51\tZZ99.Z\n")
    _rehash(copy, "map_10_11")
    with pytest.raises(IcdTableError) as exc:
        icd_tables.load(copy)
    assert _code_of(exc) == "map_unknown_code"


def test_a_row_count_that_differs_from_the_manifest_is_refused(copy):
    path = copy / "MANIFEST.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["tables"]["icd10"]["rows"] += 1
    path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(IcdTableError) as exc:
        icd_tables.load(copy)
    assert _code_of(exc) == "manifest_invalid"


def test_errors_name_a_code_and_a_place_never_a_title(copy):
    with (copy / "icd10.tsv").open("a", encoding="utf-8") as fh:
        fh.write("r7\tGizli başlık\tSecret title\t\t1\t18\t0\n")
    _rehash(copy, "icd10")
    with pytest.raises(IcdTableError) as exc:
        icd_tables.load(copy)
    assert "Gizli" not in str(exc.value) and "Secret" not in str(exc.value)
    assert "icd10.tsv" in str(exc.value)


def test_the_shipped_fixture_is_marked_synthetic_and_names_no_licensed_edition():
    manifest = json.loads((CODES / "MANIFEST.json").read_text(encoding="utf-8"))
    assert manifest["synthetic"] is True
    for key in ("icd10", "icd11"):
        assert "SENTETIK" in manifest["tables"][key]["edition"].upper()


def test_a_typed_icd10_code_that_is_no_code_maps_to_no_condition():
    from onvizit_protocols import icd10

    assert icd10.condition_of("not a code") is None and icd10.valid_code("not a code") is False
    assert icd10.condition_of("e11.9") == icd10.condition_of("E11") is not None
    assert icd10.valid_code("Z99") and icd10.condition_of("Z99") is None  # a code no condition is listed for
