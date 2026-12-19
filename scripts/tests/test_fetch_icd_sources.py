"""scripts/fetch_icd_sources.py: published source files become the lists and the table directory.

Every source file here is made up for the test (a few invented rows in the layout of the real
files). The last tests read the committed ICD-11 list and the side list.

Run: uv run pytest -q -o addopts="" scripts/tests/test_fetch_icd_sources.py
"""

from __future__ import annotations

import hashlib
import importlib.util
import io
import json
import subprocess
import sys
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

import pytest
import yaml
from onvizit_protocols import icd_import, icd_tables

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "scripts" / "fetch_icd_sources.py"
BUILD = ROOT / "scripts" / "build_icd_tables.py"

_spec = importlib.util.spec_from_file_location("fetch_icd_sources", SCRIPT)
assert _spec is not None and _spec.loader is not None
fetch = importlib.util.module_from_spec(_spec)
sys.modules["fetch_icd_sources"] = fetch
_spec.loader.exec_module(fetch)

NS = 'xmlns:x="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
URI = "http://id.who.int/icd/release/11/mms/"
TABULATION = "SimpleTabulation-ICD-11-MMS-tr"
HEADER11 = ["Foundation URI", "Linearization URI", "Code", "BlockId", "TitleEN", "Title", "ClassKind",
            "DepthInKind", "IsResidual", "ChapterNo", "BrowserLink", "isLeaf",
            "Version:2099 Jan 01"]  # fmt: skip


def xlsx(rows: list[list[str]], *, prolog: str = "") -> bytes:
    """A workbook as the WHO files are written: shared strings, a prefixed namespace, one sheet."""
    strings: list[str] = []
    body = []
    for r, row in enumerate(rows, start=1):
        cells = []
        for c, value in enumerate(row):
            if value == "":
                continue  # an empty cell is left out, as a spreadsheet program does
            if value not in strings:
                strings.append(value)
            cells.append(f'<x:c r="{chr(65 + c)}{r}" t="s"><x:v>{strings.index(value)}</x:v></x:c>')
        body.append(f'<x:row r="{r}">{"".join(cells)}</x:row>')
    data = f"<x:sheetData>{''.join(body)}</x:sheetData>"
    sheet = f'<?xml version="1.0"?>{prolog}<x:worksheet {NS}>{data}</x:worksheet>'
    shared = f'<?xml version="1.0"?><x:sst {NS}>' + "".join(
        f"<x:si><x:t>{escape(s)}</x:t></x:si>" for s in strings
    )
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as book:
        book.writestr("xl/sharedStrings.xml", shared + "</x:sst>")
        book.writestr("xl/worksheets/sheet1.xml", sheet)
    return out.getvalue()


def zipped(path: Path, name: str, data: bytes) -> Path:
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("readme.txt", "made up for a test")
        archive.writestr(name, data)
    return path


def row11(code: str, english: str, turkish: str, kind: str = "category", chapter: str = "21") -> list[str]:
    number = str(abs(hash(code)) % 10**9)
    return ["", URI + number, code, "", english, turkish, kind, "1", "False", chapter, "", "True", ""]


ROWS11 = [
    HEADER11,
    row11("", "Made-up chapter", "Uydurma bölüm", kind="chapter"),
    row11("", "- Made-up block", "- Uydurma blok", kind="block"),
    row11("MD12", "- - Made-up cough", "- - Uydurma öksürük"),
    row11("MD30", "- - Made-up chest pain", "- - Uydurma göğüs ağrısı"),
    row11("MD30.Z", "- - - Made-up chest pain, unspecified",
          "- - - Uydurma göğüs ağrısı,\u200b tanımlanmamış"),
    row11("MD30.ZZ", "- - - - Made-up deeper row", "- - - - Uydurma alt satır"),
    row11("MB48.0", "- - - Vertigo", "- - - Vertigo"),
    row11("FA01", "- - Made-up knee", "- - Uydurma diz", chapter="15"),
    row11("FA01.Z", "- - - Made-up knee, unspecified", "- - - Uydurma diz, tanımlanmamış", chapter="15"),
    row11("FA02", "- - Made-up hip", "", chapter="15"),
    row11("XK9K", "Right", "Sağ", chapter="X"),
    row11("XA0000", "Made-up extension", "Uydurma ek", chapter="X"),
    row11("VA00", "Made-up functioning", "Uydurma işlev", chapter="V"),
]  # fmt: skip

MAP_ROWS = [
    ["10ClassKind", "10DepthInKind", "icd10Code", "icd10Chapter", "icd10Title", "11ClassKind",
     "11DepthInKind", "ICD-11 FoundationURI", "Linearization (releaseURI)", "icd11Code"],
    ["chapter", "1", "XVIII", "XVIII", "Made-up chapter", "category", "1", "", "", "MD12"],
    ["block", "1", "R00-R09", "XVIII", "Made-up block", "category", "1", "", "", "MD12"],
    ["category", "1", "R05", "XVIII", "Made-up cough", "category", "1", "", "", "MD12"],
    ["category", "2", "R07.4", "XVIII", "Made-up chest pain", "category", "2", "", "", "MD30.Z"],
    ["category", "1", "M17", "XIII", "Made-up knee", "category", "2", "", "", "FA01.Z"],
    ["modifiedcategory", "2", "M17.9", "XIII", "Made-up knee", "category", "2", "", "", "FA01.Z"],
    ["category", "2", "R10.4", "XVIII", "Made-up cluster", "category", "2", "", "", "MD30.Z&XK9K"],
    ["category", "2", "R09.8", "XVIII", "Made-up empty", "category", "", "", "", ""],
    ["category", "1", "A00", "I", "Made-up, not in the list", "category", "1", "", "", "MD12"],
    ["category", "1", "I10", "IX", "Made-up, target not in the list", "category", "1", "", "", "BA00"],
]  # fmt: skip

ICD10_CSV = (
    "SIRA;ICD KODU;TANI\n"
    "1;R05;Uydurma öksürük\n"
    "2;R07;Uydurma boğaz ve göğüs ağrısı\n"
    "3;r074;Uydurma  göğüs ağrısı, tanımlanmamış\n"
    "4;R09.8;Uydurma bulgu\n"
    "5;R10.4;Uydurma karın ağrısı\n"
    "6;M17;Uydurma diz artrozu\n"
    "7;M17.9;Uydurma diz artrozu, tanımlanmamış\n"
    "8;I10;Uydurma tansiyon\n"
    "9;R00-R09;Uydurma blok başlığı\n"
    "10;R05;Uydurma öksürük\n"
    "11;R06;\n"
)
SIDE_SOURCE = (
    "icd10_cat3\twho_icd10_title\ticd11_code\ticd11_title\tcm_codes\tcm_codes_naming_side\tshare\ttier\n"
    "M17\tMade-up knee\tFA01.Z\tMade-up knee\t11\t10\t0.91\tA\n"
    "R10\tMade-up abdomen\tMD81.4\tMade-up abdomen\t42\t8\t0.19\tB\n"
)


def run(*args: str | Path) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603
        [sys.executable, str(SCRIPT), *map(str, args)], capture_output=True, text=True, check=False
    )


@pytest.fixture
def made_up(tmp_path: Path) -> dict[str, Path]:
    files = {
        "icd11": zipped(tmp_path / f"{TABULATION}.zip", f"{TABULATION}.xlsx", xlsx(ROWS11)),
        "map": zipped(tmp_path / "mapping.zip", "10To11MapToOneCategory.xlsx", xlsx(MAP_ROWS)),
        "icd10": tmp_path / "export.csv",
        "side_source": tmp_path / "derived.tsv",
        "side": tmp_path / "side.tsv",
    }  # fmt: skip
    files["icd10"].write_text(ICD10_CSV, encoding="utf-8")
    files["side_source"].write_text(SIDE_SOURCE, encoding="utf-8")
    assert run("side", "--source", files["side_source"], "--out", files["side"]).returncode == 0
    return files


def tables(made_up: dict[str, Path], out: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    return run(
        "tables", "--icd10", made_up["icd10"], "--columns10", "code=ICD KODU,title_tr=TANI",
        "--edition10", "Deneme 10", "--source10", "made up for a test",
        "--icd11", made_up["icd11"], "--source11", "made up for a test",
        "--map", made_up["map"], "--side", made_up["side"], "--out", out, *extra,
    )  # fmt: skip


# ---- ICD-11


def test_the_icd11_list_keeps_stem_codes_with_code_title_and_uri(made_up, tmp_path):
    done = run("icd11", "--source", made_up["icd11"], "--fetched", "2099-01-02", "--out", tmp_path / "o")
    assert done.returncode == 0, done.stderr
    rows = {r["code"]: r for r in icd_import.read_list(tmp_path / "o" / "icd11.list.tsv", icd_import.LIST11)}
    # Chapters, blocks, the extension chapter and the functioning chapter hold no stem code.
    assert sorted(rows) == ["FA01", "FA01.Z", "FA02", "MB48.0", "MD12", "MD30", "MD30.Z", "MD30.ZZ"]
    assert rows["MD12"]["title_tr"] == "Uydurma öksürük" and rows["MD12"]["title_en"] == "Made-up cough"
    # The outline dashes and a zero-width mark go; the words stay as published.
    assert rows["MD30.Z"]["title_tr"] == "Uydurma göğüs ağrısı, tanımlanmamış"
    assert all(r["uri"].startswith(URI) for r in rows.values())
    assert rows["MD30.Z"]["parent"] == "MD30" and rows["MD30.ZZ"]["parent"] == "MD30.Z"
    assert rows["MB48.0"]["parent"] == "" and rows["FA01"]["chapter"] == "15"


def test_a_code_without_a_turkish_title_of_its_own_keeps_the_english_one_only(made_up, tmp_path):
    done = run("icd11", "--source", made_up["icd11"], "--out", tmp_path / "o")
    rows = {r["code"]: r for r in icd_import.read_list(tmp_path / "o" / "icd11.list.tsv", icd_import.LIST11)}
    assert rows["FA02"]["title_tr"] == "" and rows["FA02"]["title_en"] == "Made-up hip"  # no translation
    assert rows["MB48.0"]["title_tr"] == "" and rows["MB48.0"]["title_en"] == "Vertigo"  # the same word
    assert "no_turkish: 1" in done.stdout and "same_as_english: 1" in done.stdout


def test_the_source_record_names_release_address_day_licence_and_hashes(made_up, tmp_path):
    out = tmp_path / "o"
    done = run("icd11", "--source", made_up["icd11"], "--fetched", "2099-01-02", "--out", out)
    record = json.loads((out / "SOURCE.json").read_text(encoding="utf-8"))
    assert record["publisher"] == "World Health Organization" and record["fetched"] == "2099-01-02"
    assert record["release"] == "Version:2099 Jan 01" and record["url"].startswith("https://icdcdn.who.int/")
    assert "CC BY-ND 3.0 IGO" in record["licence"] and "icd11-license.pdf" in record["licence"]
    assert record["source_sha256"] == icd_tables.sha256_file(made_up["icd11"])
    assert record["source_sha256_reviewed"] is False  # a made-up file is not the reviewed release
    assert record["list"]["sha256"] == icd_tables.sha256_file(out / "icd11.list.tsv")
    assert "Uydurma" not in done.stdout and "Made-up" not in done.stdout


def test_an_english_tabulation_gives_english_titles_and_no_turkish_ones(tmp_path):
    header = [h for h in HEADER11 if h != "TitleEN"]
    rows = [header, ["", URI + "1", "MD12", "", "- - Made-up cough", "category", "1", "False", "21"]]
    path = tmp_path / "en.xlsx"
    path.write_bytes(xlsx(rows))
    listed, counts = icd_import.icd11_list(path)
    assert listed == [["MD12", "", "Made-up cough", "", "21", URI + "1"]] and counts["kept"] == 1


def test_a_workbook_with_a_document_type_is_refused(tmp_path):
    path = tmp_path / "bad.xlsx"
    path.write_bytes(xlsx(ROWS11, prolog='<!DOCTYPE x [<!ENTITY a "aaaa">]>'))
    done = run("icd11", "--source", path, "--out", tmp_path / "o")
    assert done.returncode == 2 and "refused" in done.stderr and not (tmp_path / "o").exists()


def test_a_file_that_is_no_tabulation_is_refused_with_its_column_names(tmp_path):
    path = tmp_path / "other.xlsx"
    path.write_bytes(xlsx([["Kod", "Ad"], ["MD12", "Uydurma"]]))
    done = run("icd11", "--source", path, "--out", tmp_path / "o")
    assert done.returncode == 2 and "no column 'Code'" in done.stderr and "Uydurma" not in done.stderr


# ---- ICD-10


def test_an_icd10_export_in_its_own_layout_becomes_the_list(made_up, tmp_path):
    out = tmp_path / "icd10.list.tsv"
    done = run(
        "icd10", "--source", made_up["icd10"], "--columns", "code=ICD KODU,title_tr=TANI", "--out", out
    )
    assert done.returncode == 0, done.stderr
    rows = {r["code"]: r for r in icd_import.read_list(out, icd_import.LIST10)}
    assert sorted(rows) == ["I10", "M17", "M17.9", "R05", "R07", "R07.4", "R09.8", "R10.4"]
    assert rows["R07.4"]["title_tr"] == "Uydurma göğüs ağrısı, tanımlanmamış"  # r074 → R07.4, blanks joined
    # The block heading is no code, R06 has no title, R05 is there twice with the same title.
    assert "not_a_code: 1" in done.stdout and "no_title: 1" in done.stdout and "repeated: 1" in done.stdout
    assert "Uydurma" not in done.stdout


def test_an_xlsx_export_reads_the_same_as_the_csv(made_up, tmp_path):
    book = tmp_path / "export.xlsx"
    book.write_bytes(xlsx([line.split(";") for line in ICD10_CSV.splitlines()]))
    from_book, _ = icd_import.icd10_list(book, "code=ICD KODU,title_tr=TANI", "utf-8-sig")
    from_csv, _ = icd_import.icd10_list(made_up["icd10"], "code=ICD KODU,title_tr=TANI", "utf-8-sig")
    assert from_book == from_csv


def test_a_code_listed_twice_with_different_titles_stops_the_import(tmp_path):
    path = tmp_path / "export.csv"
    path.write_text("KOD,TANIM\nR05,Uydurma bir\nR05,Uydurma iki\n", encoding="utf-8")
    done = run("icd10", "--source", path, "--columns", "code=KOD,title_tr=TANIM", "--out", tmp_path / "o.tsv")
    assert done.returncode == 2 and "export.csv:3" in done.stderr and "Uydurma" not in done.stderr


def test_another_encoding_is_named_not_guessed(tmp_path):
    path = tmp_path / "export.csv"
    path.write_bytes("KOD;TANIM\nR05;Uydurma öksürük\n".encode("cp1254"))
    args = ("icd10", "--source", path, "--columns", "code=KOD,title_tr=TANIM", "--out", tmp_path / "o.tsv")
    assert run(*args).returncode == 2
    assert run(*args, "--encoding", "cp1254").returncode == 0
    assert icd_import.read_list(tmp_path / "o.tsv", icd_import.LIST10)[0]["title_tr"] == "Uydurma öksürük"


# ---- the map and the side list


def test_the_map_keeps_links_between_codes_both_lists_hold(made_up, tmp_path):
    run("icd11", "--source", made_up["icd11"], "--out", tmp_path / "o")
    run(
        "icd10",
        "--source",
        made_up["icd10"],
        "--columns",
        "code=ICD KODU,title_tr=TANI",
        "--out",
        tmp_path / "ten.tsv",
    )
    done = run(
        "map", "--source", made_up["map"], "--icd10", tmp_path / "ten.tsv",
        "--icd11", tmp_path / "o" / "icd11.list.tsv", "--out", tmp_path / "map.tsv",
    )  # fmt: skip
    assert done.returncode == 0, done.stderr
    assert (tmp_path / "map.tsv").read_text(encoding="utf-8").splitlines() == [
        "icd10\ticd11", "M17\tFA01.Z", "M17.9\tFA01.Z", "R05\tMD12", "R07.4\tMD30.Z",
    ]  # fmt: skip
    for count in ("icd10_not_in_list: 1", "no_icd11_code: 1", "cluster: 1", "icd11_not_in_list: 1"):
        assert count in done.stdout
    assert "icd10_codes_with_a_link: 4" in done.stdout and "icd10_codes: 8" in done.stdout


def test_the_side_list_keeps_codes_tier_and_counts_and_drops_the_titles(made_up):
    text = made_up["side"].read_text(encoding="utf-8")
    assert text == "icd10_category\ttier\tcm_codes\tcm_codes_naming_side\nM17\tA\t11\t10\nR10\tB\t42\t8\n"


def test_a_side_row_that_cannot_be_read_stops_the_conversion(tmp_path):
    path = tmp_path / "derived.tsv"
    path.write_text(SIDE_SOURCE.replace("\tA\n", "\tC\n"), encoding="utf-8")
    done = run("side", "--source", path, "--out", tmp_path / "side.tsv")
    assert done.returncode == 2 and "derived.tsv:2" in done.stderr


# ---- the one command


def test_one_command_builds_a_directory_the_service_loads(made_up, tmp_path):
    out = tmp_path / "tables"
    done = tables(made_up, out)
    assert done.returncode == 0, done.stderr
    loaded = icd_tables.load(out)
    assert loaded.rows("icd10") == 8 and loaded.rows("icd11") == 8
    assert loaded.mapped("R07.4") == ("MD30.Z",) and loaded.mapped("R10.4") == ()
    assert loaded.lookup("icd11", "MB48.0").title == "Vertigo"
    assert loaded.is_symptom(loaded.lookup("icd10", "R05")) and loaded.is_symptom(
        loaded.lookup("icd11", "MD12")
    )
    assert "map coverage of the ICD-10 list: 50.0%" in done.stdout
    assert "Uydurma" not in done.stdout and "Made-up" not in done.stdout


def test_no_code_asks_for_a_side_unless_a_tier_is_named(made_up, tmp_path):
    out = tmp_path / "tables"
    done = tables(made_up, out, "--icd10-permission", "letter of 2099-01-01, on file")
    assert done.returncode == 0 and "(tiers none)" in done.stdout
    loaded = icd_tables.load(out)
    assert not any(e.needs_side for s in icd_tables.SYSTEMS for e in loaded.entries(s))
    assert loaded.synthetic is False
    manifest = json.loads((out / "MANIFEST.json").read_text(encoding="utf-8"))
    assert "side marks" not in manifest["tables"]["icd10"]["source"]


def test_side_marks_without_a_recorded_review_leave_the_tables_test_only(made_up, tmp_path):
    permission = ("--icd10-permission", "letter of 2099-01-01, on file")
    out = tmp_path / "tables"
    done = tables(made_up, out, *permission, "--side-tiers", "A")
    assert done.returncode == 0 and "without --side-review" in done.stdout
    loaded = icd_tables.load(out)
    assert loaded.lookup("icd10", "M17").needs_side and loaded.synthetic is True
    manifest = json.loads((out / "MANIFEST.json").read_text(encoding="utf-8"))
    assert manifest["tables"]["icd10"]["source"].endswith("tiers A, no clinician review on record")
    reviewed = tmp_path / "reviewed"
    done = tables(made_up, reviewed, *permission, "--side-tiers", "A", "--side-review", "minutes 2099-02")
    assert done.returncode == 0 and "without --side-review" not in done.stdout
    loaded = icd_tables.load(reviewed)
    assert loaded.lookup("icd10", "M17").needs_side and loaded.synthetic is False
    manifest = json.loads((reviewed / "MANIFEST.json").read_text(encoding="utf-8"))
    assert manifest["tables"]["icd10"]["source"].endswith("tiers A, clinician review: minutes 2099-02")
    # A review named for marks that are not applied is a mistake, not a silent no-op.
    done = tables(made_up, tmp_path / "odd", *permission, "--side-review", "minutes 2099-02")
    assert done.returncode == 2 and "--side-tiers" in done.stderr


def test_a_side_is_asked_for_the_tier_a_categories_and_what_the_map_links_to_them(made_up, tmp_path):
    out = tmp_path / "tables"
    assert tables(made_up, out, "--side-tiers", "A").returncode == 0
    loaded = icd_tables.load(out)
    assert loaded.lookup("icd10", "M17").needs_side and loaded.lookup("icd10", "M17.9").needs_side
    assert not loaded.lookup("icd10", "R10.4").needs_side  # tier B is offered, not asked
    # FA01.Z by its links; FA01 because its whole category is linked to side codes only.
    assert loaded.lookup("icd11", "FA01.Z").needs_side and loaded.lookup("icd11", "FA01").needs_side
    assert not loaded.lookup("icd11", "MD30.Z").needs_side and not loaded.lookup("icd11", "FA02").needs_side
    both = tmp_path / "both"
    assert tables(made_up, both, "--side-tiers", "AB").returncode == 0
    assert icd_tables.load(both).lookup("icd10", "R10.4").needs_side
    none = tmp_path / "none"
    assert tables(made_up, none, "--side-tiers", "").returncode == 0
    assert not any(e.needs_side for s in icd_tables.SYSTEMS for e in icd_tables.load(none).entries(s))


def test_tables_without_a_recorded_permission_are_test_only(made_up, tmp_path):
    out = tmp_path / "tables"
    done = tables(made_up, out)
    assert icd_tables.load(out).synthetic is True and "test-only" in done.stdout
    manifest = json.loads((out / "MANIFEST.json").read_text(encoding="utf-8"))
    assert manifest["tables"]["icd10"]["source"].endswith("no permission on record")
    allowed = tmp_path / "allowed"
    done = tables(made_up, allowed, "--icd10-permission", "letter of 2099-01-01, on file")
    assert done.returncode == 0 and icd_tables.load(allowed).synthetic is False
    manifest = json.loads((allowed / "MANIFEST.json").read_text(encoding="utf-8"))
    assert manifest["tables"]["icd10"]["source"].endswith("permission: letter of 2099-01-01, on file")
    assert manifest["tables"]["icd11"]["source"] == "made up for a test"


def test_the_uris_travel_with_the_tables_and_a_changed_attachment_fails_the_check(made_up, tmp_path):
    out = tmp_path / "tables"
    assert tables(made_up, out).returncode == 0
    lines = (out / "icd11_uri.tsv").read_text(encoding="utf-8").splitlines()
    assert lines[0] == "code\turi" and len(lines) == 9 and all(URI in line for line in lines[1:])
    manifest = json.loads((out / "MANIFEST.json").read_text(encoding="utf-8"))
    # The URI list, every link of the map source and the record of the parts (read back on a rebuild).
    assert [a["file"] for a in manifest["attachments"]] == ["icd11_uri.tsv", "map_pairs.tsv", "PARTS.json"]
    check = [sys.executable, str(BUILD), "--check", str(out)]
    done = subprocess.run(check, capture_output=True, text=True, check=False)  # noqa: S603
    assert done.returncode == 0 and "attachments: 3" in done.stdout
    (out / "icd11_uri.tsv").write_text("code\turi\n", encoding="utf-8")
    done = subprocess.run(check, capture_output=True, text=True, check=False)  # noqa: S603
    assert done.returncode == 2 and "icd11_uri.tsv" in done.stderr


def test_without_a_map_the_tables_build_and_nothing_is_fetched(made_up, tmp_path):
    out = tmp_path / "tables"
    done = run(
        "tables", "--icd10", made_up["icd10"], "--columns10", "code=ICD KODU,title_tr=TANI",
        "--edition10", "Deneme 10", "--source10", "made up for a test",
        "--icd11", made_up["icd11"], "--source11", "made up for a test",
        "--side", made_up["side"], "--side-tiers", "A", "--out", out,
    )  # fmt: skip
    assert done.returncode == 0 and "map: none" in done.stdout
    loaded = icd_tables.load(out)
    assert loaded.mapped("R05") == () and loaded.lookup("icd10", "M17").needs_side
    assert not any(e.needs_side for e in loaded.entries("icd11"))  # no map, no side carried over


# ---- downloads


class _Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_a_download_with_another_sha256_is_refused_and_not_kept(tmp_path, monkeypatch):
    monkeypatch.setattr(
        icd_import.urllib.request, "urlopen", lambda *a, **k: _Response(b"not the reviewed file")
    )
    with pytest.raises(icd_import.SourceError, match="not the reviewed one"):
        icd_import.download("map", tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_a_download_with_the_pinned_sha256_lands_in_a_new_directory(tmp_path, monkeypatch):
    data = b"made-up release file"
    monkeypatch.setitem(icd_import.WHO_FILES["map"], "sha256", hashlib.sha256(data).hexdigest())
    asked = []
    monkeypatch.setattr(
        icd_import.urllib.request,
        "urlopen",
        lambda request, **k: asked.append(request.full_url) or _Response(data),
    )
    path = icd_import.download("map", tmp_path)
    assert path.read_bytes() == data and path.parent.name == "who-icd11-mapping-2026-01"
    assert asked == ["https://icdcdn.who.int/static/releasefiles/2026-01/mapping.zip"]
    with pytest.raises(icd_import.SourceError, match="exists already"):
        icd_import.download("map", tmp_path)


# ---- what is committed


def test_the_committed_icd11_list_is_the_one_its_source_record_names():
    listed, record = icd_import.who11(fetch.WHO11)
    assert record["source_sha256"] == icd_import.WHO_FILES["icd11"]["sha256"]
    assert record["source_sha256_reviewed"]
    assert len(listed) == record["counts"]["kept"] == 18375
    assert all(row["code"] and row["title_en"] and row["uri"].startswith(URI) for row in listed)
    assert all(icd_tables.normalise("icd11", row["code"]) == row["code"] for row in listed)
    assert {row["chapter"] for row in listed} == {f"{n:02d}" for n in range(1, 27)}
    by_code = {row["code"]: row for row in listed}
    assert all(row["parent"] == "" or row["parent"] in by_code for row in listed)
    # Every symptom-chapter code starts with M, which is what the manifest's chapter 21 stands for.
    assert all((row["chapter"] == "21") == row["code"].startswith("M") for row in listed)
    for name in ("NOTICE.md", "icd11-license.pdf"):
        assert (fetch.WHO11 / name).is_file()
    text = icd_import.source11(record)
    assert "World Health Organization" in text and "CC BY-ND 3.0 IGO" in text


def test_every_icd11_code_of_the_eval_set_is_in_the_committed_list():
    by_code = {row["code"] for row in icd_import.who11(fetch.WHO11)[0]}
    cases = yaml.safe_load((ROOT / "evals" / "datasets" / "icd_tr.yaml").read_text(encoding="utf-8"))["cases"]
    expected = {code for case in cases for code in case["expect"].get("icd11", [])}
    assert expected and expected <= by_code


def test_the_committed_side_list_has_the_reviewed_counts_and_no_titles():
    rows = icd_import.read_list(fetch.SIDE, icd_import.SIDE_COLUMNS)
    assert [sum(1 for r in rows if r["tier"] == t) for t in "AB"] == [224, 87]
    tier_a = icd_import.side_categories(fetch.SIDE, "A")
    assert len(tier_a) == 224 and len(icd_import.side_categories(fetch.SIDE, "AB")) == 311
    assert "M17" in tier_a
    # Taken out after review (side/NOTICE.md): categories whose codes mostly have no side.
    assert not tier_a & {"G81", "H52", "H81", "I70", "M06", "M10", "M80"}
    notice = (fetch.SIDE.parent / "NOTICE.md").read_text(encoding="utf-8")
    assert all(category in notice for category in ("G81", "H52", "H81", "I70", "M06", "M10", "M80"))


def test_the_manifest_template_names_every_part_of_a_built_directory():
    template = json.loads(
        (ROOT / "knowledge" / "codes" / "MANIFEST.template.json").read_text(encoding="utf-8")
    )
    assert set(template["tables"]) == {"icd10", "icd11", "map_10_11"}
    assert [a["file"] for a in template["attachments"]] == [
        "icd11_uri.tsv",
        "NOTICE.md",
        "icd11-license.pdf",
        "map_pairs.tsv",
        "PARTS.json",
    ]
    for system in icd_tables.SYSTEMS:
        assert {"file", "edition", "source", "sha256", "rows", "symptom_chapters"} <= set(
            template["tables"][system]
        )
