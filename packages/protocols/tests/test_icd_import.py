"""The ICD importer (``onvizit_protocols.icd_import``): what it refuses to read, and the table directory
it writes from parts. Every list here is made up for the test: invented titles, a handful of codes.

Run: cd packages/protocols && uv run pytest -q -o addopts="" tests/test_icd_import.py
"""

from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import pytest

from onvizit_protocols import icd_import, icd_tables
from onvizit_protocols.icd_import import Part, SourceError, Statement

ROOT = Path(__file__).resolve().parents[3]
WHO11 = ROOT / "knowledge" / "codes" / "who-icd11-mms-2026-01"
URI = "http://id.who.int/icd/release/11/mms/"
NS = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
STATEMENT = Statement("Uydurma Yayıncı", "deneme 2099", "yazılı izin: deneme", "medical_officer")
ROWS11 = [
    ["FA01", "Uydurma diz", "Made-up knee", "", "15", URI + "4"],
    ["FA01.Z", "Uydurma diz, tanımlanmamış", "Made-up knee, unspecified", "FA01", "15", URI + "5"],
    ["MD12", "Uydurma öksürük", "Made-up cough", "", "21", URI + "1"],
    ["MD30", "Uydurma göğüs ağrısı", "Made-up chest pain", "", "21", URI + "2"],
    ["MD30.Z", "", "Made-up chest pain, unspecified", "MD30", "21", URI + "3"],
]
ROWS10 = [
    ["M17", "Uydurma diz artrozu", ""],
    ["M17.9", "Uydurma diz artrozu, tanımlanmamış", ""],
    ["R05", "Uydurma öksürük", ""],
    ["R07", "Uydurma boğaz ve göğüs ağrısı", ""],
    ["R07.4", "Uydurma göğüs ağrısı, tanımlanmamış", ""],
]
PAIRS = [["A00", "MD12"], ["M17.9", "FA01.Z"], ["R05", "MD12"], ["R07.4", "MD30.Z"], ["R07.4", "ZZ99"]]


def icd11() -> Part:
    return Part("icd11", ROWS11, STATEMENT, "Deneme 11")


def icd10() -> Part:
    return Part("icd10", ROWS10, STATEMENT, "Deneme 10")


def links() -> Part:
    return Part("map", PAIRS, STATEMENT)


def book(sheet: str, extra: dict[str, bytes] | None = None) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("xl/worksheets/sheet1.xml", f'<?xml version="1.0"?><worksheet {NS}>{sheet}</worksheet>')
        for name, data in (extra or {}).items():
            z.writestr(name, data)
    return out.getvalue()


def cell(ref: str, text: str, formula: str = "") -> str:
    f = f"<f>{formula}</f>" if formula else ""
    return (
        f'<c r="{ref}" t="inlineStr">{f}<is><t>{text}</t></is></c>'
        if not formula
        else (f'<c r="{ref}">{f}<v>{text}</v></c>')
    )


def sheet(*rows: list[str]) -> str:
    body = "".join(
        f'<row r="{r}">' + "".join(c for c in row) + "</row>" for r, row in enumerate(rows, start=1)
    )
    return f"<sheetData>{body}</sheetData>"


# ---- what is refused


def test_a_formula_is_never_evaluated_and_a_macro_workbook_is_refused():
    rows = sheet([cell("A1", "KOD"), cell("B1", "AD")], [cell("A2", "R05"), cell("B2", "9", "1+8")])
    header, data = icd_import.rows_of(book(rows), "liste.xlsx")
    assert header == ["KOD", "AD"] and data == [(2, ["R05", ""])]  # the formula cell reads as empty
    with pytest.raises(SourceError, match="macros"):
        icd_import.rows_of(book(rows, {"xl/vbaProject.bin": b"x"}), "liste.xlsx")
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("xl/worksheets/sheet1.xml", f'<!DOCTYPE a [<!ENTITY b "c">]><worksheet {NS}/>')
    declared = out.getvalue()
    with pytest.raises(SourceError, match="document type"):
        icd_import.rows_of(declared, "liste.xlsx")


def test_a_title_that_begins_like_a_formula_is_refused():
    for start in ("=", "+", "@"):
        with pytest.raises(SourceError, match="icd10.csv:2.*formula"):
            icd_import.icd10_part(
                f"KOD;AD\nR05;{start}cmd\n".encode(),
                "icd10.csv",
                columns={"code": "KOD", "title_tr": "AD"},
                edition="Deneme",
                statement=STATEMENT,
            )


def test_zip_bombs_are_refused_before_they_are_unpacked(monkeypatch):
    def packed(members: dict[str, bytes]) -> bytes:
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for name, data in members.items():
                z.writestr(name, data)
        return out.getvalue()

    with pytest.raises(SourceError, match="larger than"):  # the ratio of one member
        icd_import.rows_of(packed({"liste.txt": b"a\tb\n" * (1 << 20)}), "kaynak.zip")
    monkeypatch.setattr(icd_import, "MAX_ZIP_MEMBERS", 3)
    with pytest.raises(SourceError, match="more files"):
        icd_import.rows_of(packed({f"{n}.txt": b"x" for n in range(4)}), "kaynak.zip")
    monkeypatch.setattr(icd_import, "MAX_MEMBER_BYTES", 16)
    with pytest.raises(SourceError, match="larger than"):
        icd_import.rows_of(packed({"liste.txt": bytes(range(256)) * 2}), "kaynak.zip")
    monkeypatch.setattr(icd_import, "MAX_SOURCE_BYTES", 8)
    with pytest.raises(SourceError, match="larger than"):
        icd_import.rows_of(b"KOD;AD\nR05;a\n", "liste.csv")
    with pytest.raises(SourceError, match="not a readable zip"):
        icd_import.rows_of(b"PK\x03\x04", "x.zip")


def test_a_member_name_is_never_used_as_a_path(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("../../../liste.txt", "KOD\tAD\nR05\tUydurma\n")
    header, rows = icd_import.rows_of(out.getvalue(), "../../kaynak.zip")
    assert header == ["KOD", "AD"] and rows == [(2, ["R05", "Uydurma"])]
    assert list(tmp_path.iterdir()) == [] and not (tmp_path.parent / "liste.txt").exists()


def test_a_list_above_the_row_limit_is_refused(monkeypatch):
    monkeypatch.setattr(icd_import, "MAX_ROWS", 2)
    with pytest.raises(SourceError, match="more rows"):
        icd_import.rows_of(b"KOD;AD\nR05;a\nR06;b\n", "liste.csv")


def test_only_list_formats_are_read():
    for name in ("liste.xls", "liste.xlsm", "liste.exe", "liste", "liste.json"):
        with pytest.raises(SourceError, match="xlsx, csv or tsv"):
            icd_import.rows_of(b"KOD;AD\nR05;a\n", name)


def test_a_source_statement_is_complete_and_names_a_role():
    assert STATEMENT.checked() == STATEMENT
    assert "supplied by: medical_officer" in STATEMENT.text()
    for bad in (
        Statement("", "r", "l", "medical_officer"),
        Statement("p", "r", " ", "medical_officer"),
        Statement("p", "r\x00", "l", "medical_officer"),
        Statement("p", "r", "l" * 1001, "medical_officer"),
        Statement("p", "r", "l", "Deneme Kişi"),
        Statement("p", "r", "l", ""),
    ):
        with pytest.raises(SourceError):
            bad.checked()
    with pytest.raises(SourceError, match="statement needs publisher"):
        icd_import.map_part(b"a,b\nR05,MD12\n", "m.csv", statement=Statement("", "r", "l", "publisher"))


def test_a_plain_icd11_list_needs_the_who_uri_of_every_code():
    columns = {"code": "KOD", "title_tr": "AD", "uri": "ADRES"}
    good = f"KOD;AD;ADRES\nMD12;Uydurma öksürük;{URI}1\nMD30.Z;Uydurma ağrı;{URI}3\nXK9K;Sağ;{URI}9\n"
    part = icd_import.icd11_part(good.encode(), "l.csv", statement=STATEMENT, edition="D", columns=columns)
    assert [r[0] for r in part.rows] == ["MD12", "MD30.Z"] and part.rows[1][4] == "21"
    assert part.counts["not_stem"] == 1 and part.rows[0][5] == URI + "1"
    for uri in ("", "http://127.0.0.1/icd/1", "https://example.invalid/icd/1"):
        bad = f"KOD;AD;ADRES\nMD12;Uydurma öksürük;{uri}\n"
        with pytest.raises(SourceError, match="l.csv:2: no WHO URI"):
            icd_import.icd11_part(bad.encode(), "l.csv", statement=STATEMENT, edition="D", columns=columns)
    with pytest.raises(SourceError, match="code, uri and title"):
        icd_import.icd11_part(
            good.encode(), "l.csv", statement=STATEMENT, edition="D", columns={"code": "KOD"}
        )


def test_a_map_keeps_links_between_single_codes_only():
    text = "ON;ONBIR\nr05;MD12\nR07.4;MD30.Z&XK9K\nR09;\nblok;MD12\nM17.9;XK9K\nR05;MD12\n"
    part = icd_import.map_part(
        text.encode(), "m.csv", statement=STATEMENT, columns={"icd10": "ON", "icd11": "ONBIR"}
    )
    assert part.rows == [["R05", "MD12"]]
    assert part.counts == {"rows": 6, "not_a_code": 1, "no_icd11_code": 1, "cluster": 2, "kept": 1}
    with pytest.raises(SourceError, match="no link"):
        icd_import.map_part(b"ON;ONBIR\nx;y\n", "m.csv", statement=STATEMENT, columns="icd10=ON,icd11=ONBIR")


# ---- the table directory


def test_icd11_alone_is_a_real_table_set_with_a_uri_for_every_code(tmp_path):
    summary = icd_import.compose(tmp_path / "t", icd11=icd11())
    assert summary["rows"] == {"icd11": 5} and summary["editions"] == {"icd11": "Deneme 11"}
    assert summary["map"] is None and summary["synthetic"] is False
    loaded = icd_tables.load(tmp_path / "t")
    assert (
        loaded.systems == ("icd11",)
        and loaded.rows("icd10") == 0
        and loaded.digest == summary["manifest_sha256"]
    )
    entry = loaded.lookup("icd11", "MD30.Z")
    assert (entry.uri, entry.title, entry.parent, entry.is_leaf) == (
        URI + "3",
        "Made-up chest pain, unspecified",
        "MD30",
        True,
    )
    assert loaded.lookup("icd10", "R05") is None and loaded.mapped("R05") == ()
    assert loaded.search("icd10", "öksürük") == [] and loaded.search("icd11", "öksürük")[0].code == "MD12"
    manifest = json.loads((tmp_path / "t" / "MANIFEST.json").read_text(encoding="utf-8"))
    assert set(manifest["tables"]) == {"icd11"}
    assert "do not originate from WHO" in manifest["tables"]["icd11"]["source"]
    assert "icd11: 5 codes" in icd_import.report(tmp_path / "t") and "icd10: none" in icd_import.report(
        tmp_path / "t"
    )


def test_the_three_parts_make_paired_tables_and_report_the_map_coverage(tmp_path):
    summary = icd_import.compose(
        tmp_path / "t",
        icd11=icd11(),
        icd10=icd10(),
        links=links(),
        side={"M17"},
        side_tiers="A",
        side_review=icd_import.SIDE_REVIEW,
    )
    assert summary["map"] == {
        "pairs": 5,
        "links": 3,
        "icd10_codes": 5,
        "icd10_codes_with_a_link": 3,
        "coverage": 0.6,
        "icd10_not_in_list": 1,
        "icd11_not_in_list": 1,
    }
    assert summary["needs_side"] == {"icd10": 2, "icd11": 2} and summary["synthetic"] is False
    loaded = icd_tables.load(tmp_path / "t")
    assert loaded.mapped("R07.4") == ("MD30.Z",) and loaded.lookup("icd11", "FA01").needs_side
    manifest = json.loads((tmp_path / "t" / "MANIFEST.json").read_text(encoding="utf-8"))
    assert manifest["tables"]["icd10"]["source"].endswith(
        "side marks: tiers A, review: owner approval of 2026-12-19 (clinician and pharmacist roles)"
    )
    # Side marks without a review on record leave the tables test-only.
    unreviewed = icd_import.compose(
        tmp_path / "u", icd11=icd11(), icd10=icd10(), side={"M17"}, side_tiers="A"
    )
    assert unreviewed["synthetic"] is True


def test_a_directory_gives_its_parts_back_so_one_can_be_replaced(tmp_path):
    icd_import.compose(tmp_path / "a", icd11=icd11(), links=links())  # a map kept before any ICD-10 list
    parts = icd_import.parts_of(tmp_path / "a")
    assert set(parts) == {"icd11", "map"} and parts["map"].rows == PAIRS
    assert parts["icd11"].rows == ROWS11 and parts["icd11"].statement == STATEMENT
    summary = icd_import.compose(tmp_path / "b", icd11=parts["icd11"], icd10=icd10(), links=parts["map"])
    assert summary["map"]["links"] == 3
    again = icd_import.parts_of(tmp_path / "b")
    assert again["icd10"].rows == ROWS10 and again["icd10"].edition == "Deneme 10"
    # A directory that was changed by hand, or was not written by the importer, gives nothing back.
    (tmp_path / "b" / "map_pairs.tsv").write_text("icd10\ticd11\n", encoding="utf-8")
    with pytest.raises(SourceError):
        icd_import.parts_of(tmp_path / "b")
    with pytest.raises(SourceError):
        icd_import.parts_of(ROOT / "knowledge" / "codes")


def test_the_same_parts_always_give_the_same_manifest(tmp_path):
    first = icd_import.compose(tmp_path / "a", icd11=icd11(), icd10=icd10(), links=links())
    second = icd_import.compose(tmp_path / "b", icd11=icd11(), icd10=icd10(), links=links())
    assert first["manifest_sha256"] == second["manifest_sha256"]


def test_the_committed_who_list_builds_the_default_table_set(tmp_path):
    part = icd_import.builtin_part(WHO11)
    assert (
        part.statement.publisher == "World Health Organization" and part.statement.supplied_by == "publisher"
    )
    assert set(part.extra) == {"NOTICE.md", "icd11-license.pdf"}
    summary = icd_import.compose(tmp_path / "t", icd11=part)
    assert summary["rows"] == {"icd11": 18375} and summary["synthetic"] is False
    loaded = icd_tables.load(tmp_path / "t")
    assert all(e.uri.startswith(URI) for e in loaded.entries("icd11"))
    assert len(list(loaded.entries("icd11"))) == 18375 and (tmp_path / "t" / "icd11-license.pdf").is_file()


# ---- what the loader refuses


def _manifest(directory: Path) -> tuple[Path, dict]:
    path = directory / "MANIFEST.json"
    return path, json.loads(path.read_text(encoding="utf-8"))


def test_real_tables_do_not_load_without_the_uri_of_every_icd11_code(tmp_path):
    icd_import.compose(tmp_path / "t", icd11=icd11())
    path, manifest = _manifest(tmp_path / "t")
    manifest["attachments"] = [a for a in manifest["attachments"] if a["file"] != icd_tables.URI_FILE]
    path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(icd_tables.IcdTableError) as refused:
        icd_tables.load(tmp_path / "t")
    assert refused.value.code == "uri_invalid"
    manifest["synthetic"] = True  # test tables may come without
    path.write_text(json.dumps(manifest), encoding="utf-8")
    assert icd_tables.load(tmp_path / "t").lookup("icd11", "MD12").uri == ""


@pytest.mark.parametrize(
    ("line", "code"),
    [
        ("ZZ99\thttp://id.who.int/icd/release/11/mms/9\n", "uri_invalid"),  # a code the table does not hold
        ("MD12\thttp://id.who.int/icd/release/11/mms/9\n", "uri_invalid"),  # a code listed twice
        ("", "hash_mismatch"),
    ],
)
def test_a_changed_uri_list_is_refused(tmp_path, line, code):
    import hashlib

    icd_import.compose(tmp_path / "t", icd11=icd11())
    listed = tmp_path / "t" / icd_tables.URI_FILE
    text = listed.read_text(encoding="utf-8") + (line or "x")
    listed.write_text(text, encoding="utf-8")
    if line:
        path, manifest = _manifest(tmp_path / "t")
        for item in manifest["attachments"]:
            if item["file"] == icd_tables.URI_FILE:
                item["sha256"] = hashlib.sha256(text.encode()).hexdigest()
        path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(icd_tables.IcdTableError) as refused:
        icd_tables.load(tmp_path / "t")
    assert refused.value.code == code


def test_a_uri_must_be_a_who_address(tmp_path):
    rows = [[*ROWS11[2][:5], "http://127.0.0.1/icd/1"]]
    with pytest.raises(SourceError, match="do not load"):
        icd_import.compose(tmp_path / "t", icd11=Part("icd11", rows, STATEMENT, "Deneme 11"))


def test_a_map_without_an_icd10_table_is_no_manifest(tmp_path):
    icd_import.compose(tmp_path / "t", icd11=icd11(), icd10=icd10(), links=links())
    path, manifest = _manifest(tmp_path / "t")
    del manifest["tables"]["icd10"]
    path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(icd_tables.IcdTableError) as refused:
        icd_tables.load(tmp_path / "t")
    assert refused.value.code == "manifest_invalid"
    del manifest["tables"]["icd11"]
    path.write_text(json.dumps(manifest), encoding="utf-8")
    with pytest.raises(icd_tables.IcdTableError):
        icd_tables.load(tmp_path / "t")


# ---- the owner's JSON exports (made up in the owner's shapes: fixtures/ehr)

EHR = Path(__file__).parent / "fixtures" / "ehr"


def test_the_hospitals_icd10_export_keeps_its_side_and_notifiable_marks(tmp_path: Path) -> None:
    data = (EHR / "icd10_export.sample.json").read_bytes()
    ten = icd_import.icd10_part(data, "icd10.json", columns={}, edition="Uydurma ICD-10", statement=STATEMENT)
    assert [row[0] for row in ten.rows] == ["A00", "M17.9", "R07", "R07.4"]
    marks = ten.extra[icd_import.MARKS_FILE].decode().splitlines()
    assert marks[0] == "code\tneeds_side\tnotifiable"
    assert "M17.9\t1\t0" in marks and "A00\t0\t1" in marks
    eleven = icd_import.icd11_part(
        (EHR / "departments_export.sample.json").read_bytes(),
        "icd11.json",
        statement=STATEMENT,
        edition="MMS",
    )
    summary = icd_import.compose(tmp_path / "t", icd11=eleven, icd10=ten, side_review="deneme")
    assert summary["needs_side"]["icd10"] == 1  # M17.9, from its own mark
    tables = icd_tables.load(tmp_path / "t")
    assert [e.code for e in tables.entries("icd10") if e.needs_side] == ["M17.9"]
    assert icd_import.parts_of(tmp_path / "t")["icd10"].extra == ten.extra  # the marks travel with it


def test_the_icd_catalogue_of_a_forms_export_is_three_parts_with_its_mapping_terms(tmp_path: Path) -> None:
    data = (EHR / "departments_export.sample.json").read_bytes()
    ten = icd_import.icd10_part(data, "c.json", columns={}, edition="Uydurma", statement=STATEMENT)
    eleven = icd_import.icd11_part(data, "c.json", statement=STATEMENT, edition="MMS")
    links = icd_import.map_part(data, "c.json", statement=STATEMENT)
    assert [row[0] for row in ten.rows] == ["N20.0", "R07.4"]
    assert [(row[0], row[5]) for row in eleven.rows] == [
        ("GB70.Z", "http://id.who.int/icd/entity/900002"),
        ("MD30.Z", "http://id.who.int/icd/entity/900001"),
    ]
    assert links.rows == [["N20.0", "GB70.Z"], ["R07.4", "MD30.Z"]]  # the ICD-11 to ICD-10 row is not a link
    terms = links.extra[icd_import.MAP_TERMS_FILE].decode().splitlines()
    assert terms == [
        "icd10\ticd11\tequivalence\tdepartment_scope",
        "R07.4\tMD30.Z\tequivalent\t33",
        "N20.0\tGB70.Z\twider\t35",
    ]
    summary = icd_import.compose(tmp_path / "t", icd11=eleven, icd10=ten, links=links)
    assert summary["map"]["links"] == 2 and summary["map"]["coverage"] == 1.0
    assert "his.example.invalid" not in "".join(
        p.read_text() for p in (tmp_path / "t").iterdir() if p.suffix in (".tsv", ".json")
    )


def test_a_json_file_that_is_not_an_export_is_refused() -> None:
    with pytest.raises(SourceError, match="not an export"):
        icd_import.icd10_part(
            b'{"schemaVersion": "9"}', "x.json", columns={}, edition="e", statement=STATEMENT
        )
    with pytest.raises(SourceError, match="not a JSON file"):
        icd_import.map_part(b"\xff", "x.json", statement=STATEMENT)
