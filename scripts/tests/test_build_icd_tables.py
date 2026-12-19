"""scripts/build_icd_tables.py: the owner's code lists become the hash-checked table directory.

Run: uv run pytest -q -o addopts="" scripts/tests/test_build_icd_tables.py
"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from onvizit_protocols import icd_tables

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "build_icd_tables.py"
CODES = ROOT / "knowledge" / "codes"


def run(*args: str | Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603
        [sys.executable, str(SCRIPT), *map(str, args)], capture_output=True, text=True, check=False
    )


def sources(tmp_path: Path) -> tuple[Path, Path, Path]:
    """Lists as an owner might hand them over: own column names, no parent, leaf or chapter column."""
    ten = tmp_path / "ten.csv"
    ten.write_text(
        "KOD,TANIM,TITLE\nr07,Boğaz ve göğüs ağrısı,Pain in throat and chest\n"
        'R07.4,"Göğüs ağrısı, tanımlanmamış","Chest pain, unspecified"\nI10,Hipertansiyon,Hypertension\n',
        encoding="utf-8",
    )
    eleven = tmp_path / "eleven.tsv"
    eleven.write_text(
        "code\ttitle_en\nMD30\tPain in chest\nMD30.Z\tChest pain, unspecified\n"
        "BA00\tEssential hypertension\n",
        encoding="utf-8",
    )
    links = tmp_path / "map.csv"
    links.write_text("icd10,icd11\nR07.4,MD30.Z\nI10,BA00\n", encoding="utf-8")
    return ten, eleven, links


def build(tmp_path: Path, *extra: str, uris: bool = True) -> tuple[subprocess.CompletedProcess[str], Path]:
    tmp_path.mkdir(exist_ok=True)
    ten, eleven, links = sources(tmp_path)
    out = tmp_path / "out"
    if uris:  # the URI of every ICD-11 code travels with real tables (made-up numbers here)
        listed = tmp_path / "icd11_uri.tsv"
        base = "http://id.who.int/icd/release/11/mms/"
        listed.write_text(f"code\turi\nMD30\t{base}1\nMD30.Z\t{base}2\nBA00\t{base}3\n", encoding="utf-8")
        extra = (*extra, "--attach", listed)
    done = run(
        "--icd10", ten, "--columns10", "code=KOD,title_tr=TANIM,title_en=TITLE",
        "--icd11", eleven, "--map", links,
        "--edition10", "Deneme 10", "--edition11", "Deneme 11", "--source", "test",
        "--out", out, *extra,
    )  # fmt: skip
    return done, out


def test_it_builds_tables_that_load_and_derives_what_the_lists_leave_out(tmp_path):
    done, out = build(tmp_path)
    assert done.returncode == 0, done.stderr
    tables = icd_tables.load(out)
    assert tables.synthetic is False
    assert tables.editions == {"icd10": "Deneme 10", "icd11": "Deneme 11"}
    leaf = tables.lookup("icd10", "R07.4")
    assert leaf.parent == "R07" and leaf.is_leaf and leaf.chapter == "18"
    assert leaf.title == "Göğüs ağrısı, tanımlanmamış"
    assert tables.lookup("icd10", "R07").is_leaf is False
    assert tables.lookup("icd10", "I10").chapter == "09" and tables.lookup("icd10", "I10").is_leaf
    eleven = tables.lookup("icd11", "MD30.Z")
    assert eleven.parent == "MD30" and eleven.chapter == "21" and eleven.title == "Chest pain, unspecified"
    assert tables.lookup("icd11", "BA00").chapter == "11"
    assert tables.is_symptom(leaf) and tables.is_symptom(eleven)
    assert tables.mapped("R07.4") == ("MD30.Z",)
    assert "3" in done.stdout and "Göğüs" not in done.stdout  # counts, never titles


def test_real_tables_carry_the_uri_of_every_icd11_code(tmp_path):
    done, out = build(tmp_path)
    assert done.returncode == 0, done.stderr
    assert icd_tables.load(out).lookup("icd11", "MD30.Z").uri == "http://id.who.int/icd/release/11/mms/2"
    # Without the URI list only test tables build: the WHO licence asks for code, title and URI together.
    done, _ = build(tmp_path / "bare", uris=False)
    assert done.returncode == 2 and "uri_invalid" in done.stderr
    done, out = build(tmp_path / "test-only", "--synthetic", uris=False)
    assert done.returncode == 0 and icd_tables.load(out).lookup("icd11", "MD30.Z").uri == ""


def test_the_synthetic_mark_is_only_set_on_request(tmp_path):
    done, out = build(tmp_path, "--synthetic")
    assert done.returncode == 0, done.stderr
    assert icd_tables.load(out).synthetic is True


def test_a_bad_code_stops_the_build_and_names_the_line_not_the_title(tmp_path):
    ten, eleven, links = sources(tmp_path)
    ten.write_text(ten.read_text(encoding="utf-8") + "R7,Gizli başlık,Secret\n", encoding="utf-8")
    out = tmp_path / "out"
    done = run(
        "--icd10", ten, "--columns10", "code=KOD,title_tr=TANIM,title_en=TITLE", "--icd11", eleven,
        "--edition10", "a", "--edition11", "b", "--source", "test", "--out", out,
    )  # fmt: skip
    assert done.returncode == 2
    assert "ten.csv:5" in done.stderr and "Gizli" not in done.stderr and "Secret" not in done.stderr
    assert not (out / "MANIFEST.json").exists()


def test_a_map_row_to_a_code_outside_the_lists_stops_the_build(tmp_path):
    ten, eleven, links = sources(tmp_path)
    links.write_text("icd10,icd11\nR07.4,ZZ99.Z\n", encoding="utf-8")
    out = tmp_path / "out"
    done = run(
        "--icd10", ten, "--columns10", "code=KOD,title_tr=TANIM,title_en=TITLE", "--icd11", eleven,
        "--map", links, "--edition10", "a", "--edition11", "b", "--source", "test", "--out", out,
    )  # fmt: skip
    assert done.returncode == 2 and "map.csv:2" in done.stderr
    assert not (out / "MANIFEST.json").exists()


def test_check_reports_a_directory_without_printing_titles(tmp_path):
    done = run("--check", CODES)
    assert done.returncode == 0 and "synthetic" in done.stdout and "Göğüs" not in done.stdout
    assert run("--check", tmp_path / "nowhere").returncode == 2


def test_the_shipped_fixture_is_what_the_script_builds_from_it(tmp_path):
    manifest = json.loads((CODES / "MANIFEST.json").read_text(encoding="utf-8"))
    t = manifest["tables"]
    out = tmp_path / "out"
    done = run(
        "--icd10", CODES / "icd10.tsv", "--icd11", CODES / "icd11.tsv", "--map", CODES / "map_10_11.tsv",
        "--edition10", t["icd10"]["edition"], "--edition11", t["icd11"]["edition"],
        "--source", t["icd10"]["source"], "--synthetic", "--attach", CODES / "icd11_uri.tsv", "--out", out,
    )  # fmt: skip
    assert done.returncode == 0, done.stderr
    for name in ("MANIFEST.json", "icd10.tsv", "icd11.tsv", "map_10_11.tsv", "icd11_uri.tsv"):
        assert (out / name).read_bytes() == (CODES / name).read_bytes(), name
