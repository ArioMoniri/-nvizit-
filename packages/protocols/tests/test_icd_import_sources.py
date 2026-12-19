"""The ICD importer's readers and converters: each source layout it takes and each reason it refuses one.
Every list is made up for the test (invented titles, a handful of codes); nothing is fetched.

Run: cd packages/protocols && uv run pytest -q -o addopts="" tests/test_icd_import_sources.py
"""

from __future__ import annotations

import hashlib
import io
import json
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

import pytest

from onvizit_protocols import icd_import, icd_tables
from onvizit_protocols.icd_import import FetchError, Part, SourceError, Statement

URI = "http://id.who.int/icd/release/11/mms/"
NS = 'xmlns:x="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
STATEMENT = Statement("Uydurma Yayıncı", "deneme 2099", "yazılı izin: deneme", "publisher")
H11 = ["Foundation URI", "Linearization URI", "Code", "TitleEN", "Title", "ClassKind", "ChapterNo",
       "Version:2099 Jan 01"]  # fmt: skip
HMAP = ["10ClassKind", "icd10Code", "icd10Title", "11ClassKind", "icd11Code"]


def xlsx(rows: list[list[str]], *, shared: bool = True, sheet: str | None = None) -> bytes:
    """A workbook as a publisher writes one (shared strings, prefixed namespace), or with inline cells
    that carry no reference."""
    strings: list[str] = []
    body = []
    for r, row in enumerate(rows, start=1):
        cells = []
        for c, value in enumerate(row):
            if value == "":
                continue
            if shared:
                if value not in strings:
                    strings.append(value)
                cells.append(f'<x:c r="{chr(65 + c)}{r}" t="s"><x:v>{strings.index(value)}</x:v></x:c>')
            else:
                cells.append(f'<x:c t="inlineStr"><x:is><x:t>{escape(value)}</x:t></x:is></x:c>')
        body.append(f'<x:row r="{r}">{"".join(cells)}</x:row>')
    xml = sheet or f"<x:worksheet {NS}><x:dimension/><x:sheetData>{''.join(body)}</x:sheetData></x:worksheet>"
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as book:
        if shared:
            items = "".join(f"<x:si><x:t>{escape(s)}</x:t></x:si>" for s in strings)
            book.writestr("xl/sharedStrings.xml", f"<x:sst {NS}><x:other/>{items}</x:sst>")
        book.writestr("xl/worksheets/sheet1.xml", xml)
    return out.getvalue()


def sheet_of(cells: str) -> str:
    return f"<x:worksheet {NS}><x:sheetData><x:row>{cells}</x:row></x:sheetData></x:worksheet>"


SHEET = "xl/worksheets/sheet1.xml"


def zipped(members: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        for name, data in members.items():
            archive.writestr(name, data)
    return out.getvalue()


def row11(code: str, english: str, turkish: str, kind: str = "category", chapter: str = "21", n: int = 1):
    return ["", f"{URI}{n}" if n else "", code, english, turkish, kind, chapter, ""]


ROWS11 = [
    H11,
    row11("", "Made-up chapter", "Uydurma bölüm", kind="chapter"),
    row11("MD12", "- Made-up cough", "- Uydurma öksürük", n=1),
    row11("MD30", "- Made-up chest pain", "- Uydurma göğüs ağrısı", n=2),
    row11(
        "MD30.Z", "- - Made-up chest pain, unspecified", "- - Uydurma göğüs\u200b ağrısı, tanımlanmamış", n=3
    ),
    row11("MD30.ZZ", "- - - Made-up deeper row", "- - - Uydurma alt satır", n=4),
    row11("MB48.0", "- Vertigo", "- Vertigo", n=5),
    row11("FA02", "- Made-up hip", "", chapter="15", n=6),
    row11("md99", "- Lower case, not a code as written", "- Küçük harf", n=7),
    row11("XK9K", "Right", "Sağ", chapter="X", n=8),
]


# ---- reading


def test_a_workbook_reads_by_cell_reference_or_by_position():
    rows = [["KOD", "", "AD"], ["R05", "", "Uydurma öksürük"], ["", "", ""], ["R06", "", "Uydurma & nefes"]]
    header, data = icd_import.rows_of(xlsx(rows), "liste.xlsx")
    assert header == ["KOD", "", "AD"] and data == [
        (2, ["R05", "", "Uydurma öksürük"]),
        (4, ["R06", "", "Uydurma & nefes"]),
    ]
    # Inline strings without a reference take their place by order; an empty row is passed over.
    header, data = icd_import.rows_of(xlsx([["KOD", "AD"], ["R05", "Uydurma"]], shared=False), "liste.xlsx")
    assert header == ["KOD", "AD"] and data == [(2, ["R05", "Uydurma"])]
    # A number cell keeps its text.
    numbered = sheet_of('<x:c r="A1"><x:v>42</x:v></x:c><x:c r="AB1"><x:v>7</x:v></x:c>')
    header, data = icd_import.rows_of(xlsx([], shared=False, sheet=numbered), "liste.xlsx")
    assert header[0] == "42" and header[27] == "7" and data == []


@pytest.mark.parametrize(
    ("data", "reason"),
    [
        (zipped({"xl/workbook.xml": b"<a/>"}), "no worksheet"),
        (xlsx([], sheet="<x:worksheet"), "worksheet cannot be read"),
        (xlsx([["a"]], sheet=sheet_of('<x:c t="s"><x:v>9</x:v></x:c>')), "worksheet cannot be read"),
        (zipped({SHEET: b"<a/>", "xl/sharedStrings.xml": b"<broken"}), "not a readable xlsx"),
        (zipped({"xl/worksheets/sheet1.xml": b'<!DOCTYPE a [<!ENTITY b "c">]><a/>'}), "document type"),
        (zipped({SHEET: b"<a/>", "xl/sharedStrings.xml": b"<!ENTITY x><a/>"}), "document type"),
        (zipped({"xl/worksheets/sheet1.xml": b"<a/>", "xl/vbaProject.bin": b"x"}), "macros"),
        (b"not a zip at all", "not a readable zip"),
        (xlsx([["", ""]]), "empty"),
    ],
)  # fmt: skip
def test_a_workbook_that_cannot_be_trusted_or_read_is_refused(data, reason):
    with pytest.raises(SourceError, match=reason):
        icd_import.rows_of(data, "liste.xlsx")


def test_delimited_lists_in_their_layouts_and_encodings():
    assert icd_import.rows_of(b'\xef\xbb\xbfKOD,AD\nR05,"Uydurma, virgullu"\n', "l.csv") == (
        ["KOD", "AD"],
        [(2, ["R05", "Uydurma, virgullu"])],
    )
    assert icd_import.rows_of(
        "KOD;AD\n\nR05; Uydurma öksürük \n".encode("cp1254"), "l.csv", encoding="cp1254"
    )[1] == [(3, ["R05", "Uydurma öksürük"])]
    # A tab-separated list keeps a quote mark as text.
    assert icd_import.rows_of(b'KOD\tAD\nR05\t"Uydurma\n', "l.tsv")[1] == [(2, ["R05", '"Uydurma'])]
    assert icd_import.rows_of(b"KOD\tAD\nR05\tUydurma\n", "l.txt")[0] == ["KOD", "AD"]
    with pytest.raises(SourceError, match="not utf-8-sig text; name the encoding"):
        icd_import.rows_of("KOD;AD\nR05;öksürük\n".encode("cp1254"), "l.csv")
    with pytest.raises(SourceError, match="name the encoding"):
        icd_import.rows_of(b"KOD;AD\n", "l.csv", encoding="no-such-encoding")
    with pytest.raises(SourceError, match="not a readable delimited list"):
        icd_import.rows_of(b'KOD,AD\nR05,"' + b"a" * 200_000 + b"\n", "l.csv")
    with pytest.raises(SourceError, match="l.csv: empty"):
        icd_import.rows_of(b"\n\n", "l.csv")


def test_a_zip_gives_the_named_member_and_prefers_the_workbook():
    book = xlsx([["KOD", "AD"], ["R05", "Kitaptan"]])
    data = zipped({"readme.txt": b"x", "dir/Liste.txt": b"KOD\tAD\nR05\tMetinden\n", "dir/Liste.xlsx": book})
    header, rows = icd_import.rows_of(data, "kaynak.zip", member="Liste")
    assert rows == [(2, ["R05", "Kitaptan"])]
    assert icd_import.rows_of(zipped({"Liste.txt": b"KOD\tAD\nR05\tMetinden\n"}), "k.zip", member="Liste")[
        1
    ] == [(2, ["R05", "Metinden"])]
    with pytest.raises(SourceError, match="no Liste file in the zip"):
        icd_import.rows_of(zipped({"other.txt": b"x"}), "k.zip", member="Liste")
    with pytest.raises(SourceError, match="no list file in the zip"):
        icd_import.rows_of(zipped({"other.bin": b"x"}), "k.zip")
    with pytest.raises(SourceError, match="k.zip/Liste.xlsx: no worksheet"):
        icd_import.rows_of(zipped({"Liste.xlsx": zipped({"a": b"b"})}), "k.zip", member="Liste")


def test_an_encrypted_or_damaged_zip_is_refused():
    plain = zipped({"liste.txt": b"KOD\tAD\nR05\tUydurma\n"})
    # The encryption flag of the member, in its local header and in the central directory.
    local, central = plain.index(b"PK\x03\x04"), plain.index(b"PK\x01\x02")
    flagged = bytearray(plain)
    flagged[local + 6] |= 1
    flagged[central + 8] |= 1
    with pytest.raises(SourceError, match="encrypted zip is refused"):
        icd_import.rows_of(bytes(flagged), "k.zip")
    # A compression method this reader does not know.
    odd = bytearray(plain)
    odd[local + 8], odd[central + 10] = 99, 99
    with pytest.raises(SourceError, match="not a readable zip"):
        icd_import.rows_of(bytes(odd), "k.zip")
    # A zip whose end was damaged in transit.
    with pytest.raises(SourceError, match="not a readable zip"):
        icd_import.rows_of(plain[: local + 40] + plain[local + 40 :][::-1], "k.zip")


def test_files_on_disk_are_read_with_the_same_bounds(tmp_path, monkeypatch):
    path = tmp_path / "liste.csv"
    path.write_text("KOD;AD\nR05;Uydurma\n", encoding="utf-8")
    assert icd_import.read_rows(path)[1] == [(2, ["R05", "Uydurma"])]
    with pytest.raises(SourceError, match="yok.csv: cannot be read"):
        icd_import.read_rows(tmp_path / "yok.csv")
    monkeypatch.setattr(icd_import, "MAX_SOURCE_BYTES", 4)
    with pytest.raises(SourceError, match="liste.csv: larger than"):
        icd_import.read_rows(path)


def test_the_importers_own_lists_round_trip_and_reject_other_files(tmp_path):
    path = tmp_path / "deep" / "icd10.list.tsv"
    icd_import.write_list(path, icd_import.LIST10, [["R05", "Uydurma öksürük", ""]])
    assert icd_import.read_list(path, icd_import.LIST10) == [
        {"code": "R05", "title_tr": "Uydurma öksürük", "title_en": ""}
    ]
    with pytest.raises(SourceError, match="not a list written by this importer"):
        icd_import.read_list(path, icd_import.LIST11)
    path.write_text("code\ttitle_tr\ttitle_en\nR05\tonly two\n", encoding="utf-8")
    with pytest.raises(SourceError, match="not a list written by this importer"):
        icd_import.read_list(path, icd_import.LIST10)
    path.write_bytes(b"\xff\xfe\xfa")
    with pytest.raises(SourceError, match="cannot be read"):
        icd_import.read_list(path, icd_import.LIST10)
    with pytest.raises(SourceError, match="cannot be read"):
        icd_import.read_list(tmp_path / "yok.tsv", icd_import.LIST10)


def test_column_mappings_are_read_from_text_or_a_mapping():
    assert icd_import.columns_of("code = ICD KODU , title_tr=TANI,,bad,x=") == {
        "code": "ICD KODU",
        "title_tr": "TANI",
    }
    assert icd_import.columns_of({" code ": " KOD ", "title_tr": " ", "uri": 3}) == {
        "code": "KOD",
        "uri": "3",
    }


# ---- ICD-11


def test_a_who_tabulation_keeps_stem_codes_with_title_and_uri(tmp_path):
    path = tmp_path / "SimpleTabulation-ICD-11-MMS-tr.zip"
    path.write_bytes(zipped({"SimpleTabulation-ICD-11-MMS-tr.xlsx": xlsx(ROWS11)}))
    rows, counts = icd_import.icd11_list(path)
    by_code = {r[0]: r for r in rows}
    assert list(by_code) == ["FA02", "MB48.0", "MD12", "MD30", "MD30.Z", "MD30.ZZ"]
    assert by_code["MD30.Z"] == [
        "MD30.Z",
        "Uydurma göğüs ağrısı, tanımlanmamış",
        "Made-up chest pain, unspecified",
        "MD30",
        "21",
        URI + "3",
    ]
    assert by_code["MD30.ZZ"][3] == "MD30.Z" and by_code["MD12"][3] == ""
    assert by_code["MB48.0"][1] == "" and by_code["FA02"][1] == ""  # no Turkish title of their own
    assert counts == {
        "release": "Version:2099 Jan 01", "categories": 8, "not_stem": 1, "not_a_code": 1,
        "no_turkish": 1, "same_as_english": 1, "kept": 6,
    }  # fmt: skip
    part = icd_import.icd11_part(path.read_bytes(), path.name, statement=STATEMENT)
    assert part.edition == "ICD-11 MMS (Version:2099 Jan 01)" and part.counts["kept"] == 6
    assert part.source_sha256 == hashlib.sha256(path.read_bytes()).hexdigest()
    assert (
        icd_import.icd11_part(
            path.read_bytes(), path.name, statement=STATEMENT, edition=" Deneme  11 "
        ).edition
        == "Deneme 11"
    )


def test_an_english_tabulation_has_english_titles_only():
    header = [h for h in H11 if h != "TitleEN"]
    rows = [header, ["", URI + "1", "MD12", "- Made-up cough", "category", "21", ""]]
    part = icd_import.icd11_part(
        xlsx(rows), "SimpleTabulation-ICD-11-MMS-en.xlsx", statement=STATEMENT, edition="D"
    )
    assert part.rows == [["MD12", "", "Made-up cough", "", "21", URI + "1"]]


@pytest.mark.parametrize(
    ("rows", "reason"),
    [
        ([H11, row11("MD12", "", "")], "t.xlsx:2: no title"),
        ([H11, row11("MD12", "a", "b", n=0)], "t.xlsx:2: no linearization URI"),
        ([H11, row11("MD12", "a", "b"), row11("MD12", "a", "b")], "t.xlsx:3: the code is listed twice"),
        ([H11, row11("MD12", "a" * 301, "b")], "t.xlsx:2: the title is longer"),
        ([H11, row11("MD12", "a", "=b")], "t.xlsx:2: the title begins like a spreadsheet formula"),
        ([["Code", "Title"], ["MD12", "a"]], "no column 'ClassKind'; it has: Code, Title"),
        ([H11, row11("XK9K", "Right", "Sağ", chapter="X")], "no ICD-11 stem code found"),
    ],
)
def test_a_tabulation_that_cannot_be_used_names_the_line(rows, reason):
    with pytest.raises(SourceError, match=reason):
        icd_import.icd11_part(xlsx(rows), "t.xlsx", statement=STATEMENT, edition="D")


def test_a_plain_icd11_list_in_its_own_layout():
    columns = {"code": "KOD", "title_tr": "AD", "title_en": "NAME", "uri": "ADRES", "chapter": "BOLUM"}
    text = (
        "KOD;AD;NAME;ADRES;BOLUM\n"
        f"md30;Uydurma göğüs ağrısı;Made-up chest pain;{URI}2;\n"
        f"MD30.Z;;Made-up chest pain, unspecified;{URI}3;21\n"
        f"blok;Uydurma başlık;;{URI}4;\n"
        f"MD40;;;{URI}5;\n"
        f"VA00;Uydurma işlev;;{URI}6;\n"
    )
    part = icd_import.icd11_part(text.encode(), "l.csv", statement=STATEMENT, edition="D", columns=columns)
    assert part.rows == [
        ["MD30", "Uydurma göğüs ağrısı", "Made-up chest pain", "", "21", URI + "2"],
        ["MD30.Z", "", "Made-up chest pain, unspecified", "MD30", "21", URI + "3"],
    ]
    assert part.counts == {"rows": 5, "not_stem": 1, "not_a_code": 1, "no_title": 1, "kept": 2}
    twice = f"KOD;AD;NAME;ADRES;BOLUM\nMD30;a;;{URI}2;\nMD30;b;;{URI}2;\n"
    with pytest.raises(SourceError, match="l.csv:3: the code is listed twice"):
        icd_import.icd11_part(twice.encode(), "l.csv", statement=STATEMENT, edition="D", columns=columns)
    with pytest.raises(SourceError, match="no ICD-11 code found"):
        icd_import.icd11_part(
            b"KOD;AD;NAME;ADRES;BOLUM\nx;y;;;\n", "l.csv", statement=STATEMENT, edition="D", columns=columns
        )
    with pytest.raises(SourceError, match="edition name is needed"):
        icd_import.icd11_part(text.encode(), "l.csv", statement=STATEMENT, columns=columns)
    with pytest.raises(SourceError, match="no column 'YOK'"):
        icd_import.icd11_part(
            text.encode(), "l.csv", statement=STATEMENT, edition="D", columns={**columns, "uri": "YOK"}
        )


def test_the_committed_list_is_checked_against_its_record(tmp_path):
    with pytest.raises(SourceError, match="SOURCE.json: cannot be read"):
        icd_import.who11(tmp_path)
    (tmp_path / "SOURCE.json").write_text('{"list": {}}', encoding="utf-8")
    with pytest.raises(SourceError, match="SOURCE.json: cannot be read"):
        icd_import.who11(tmp_path)
    text = "\t".join(icd_import.LIST11) + f"\nMD12\tUydurma öksürük\tMade-up cough\t\t21\t{URI}1\n"
    (tmp_path / "icd11.list.tsv").write_text(text, encoding="utf-8")
    record = {
        "publisher": "World Health Organization", "work": "made up", "release": "2099", "url": "https://icdcdn.who.int/x.zip",
        "fetched": "2099-01-02", "licence": icd_import.LICENCE11, "source_sha256": "0" * 64, 
        "counts": {"kept": 1, "note": "x"},
        "list": {"file": "../icd11.list.tsv", "sha256": "0" * 64},
    }  # fmt: skip
    (tmp_path / "SOURCE.json").write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(SourceError, match="not the one its source record names"):
        icd_import.who11(tmp_path)
    record["list"]["sha256"] = hashlib.sha256(text.encode()).hexdigest()
    (tmp_path / "SOURCE.json").write_text(json.dumps(record), encoding="utf-8")
    listed, read = icd_import.who11(tmp_path)  # only the last part of the recorded name is used
    assert listed[0]["uri"] == URI + "1" and "CC BY-ND 3.0 IGO" in icd_import.source11(read)
    with pytest.raises(SourceError, match="NOTICE.md: cannot be read"):
        icd_import.builtin_part(tmp_path)
    (tmp_path / "NOTICE.md").write_text("notice", encoding="utf-8")
    (tmp_path / "icd11-license.pdf").write_bytes(b"%PDF")
    part = icd_import.builtin_part(tmp_path)
    assert part.counts == {"kept": 1} and part.extra["NOTICE.md"] == b"notice"
    assert part.statement.supplied_by == "publisher" and "fetched 2099-01-02" in part.statement.release


# ---- ICD-10


def test_an_icd10_export_in_its_own_layout(tmp_path):
    text = (
        "SIRA;ICD KODU;TANI;TITLE\n1;R05;Uydurma öksürük;Made-up cough\n2;r074;Uydurma  göğüs ağrısı;\n"
        "3;R00-R09;Uydurma blok;\n4;R05;Uydurma öksürük;Made-up cough\n5;R06;;\n"
        "6;R07,4;Uydurma göğüs ağrısı;\n"
    )
    columns = {"code": "icd kodu", "title_tr": "TANI", "title_en": "TITLE"}
    part = icd_import.icd10_part(
        text.encode(), "disa.csv", columns=columns, edition="Deneme 10", statement=STATEMENT
    )
    assert part.rows == [["R05", "Uydurma öksürük", "Made-up cough"], ["R07.4", "Uydurma göğüs ağrısı", ""]]
    assert part.counts == {"rows": 6, "not_a_code": 1, "no_title": 1, "repeated": 2, "kept": 2}
    path = tmp_path / "disa.csv"
    path.write_text(text, encoding="utf-8")
    assert icd_import.icd10_list(path, "code=ICD KODU,title_tr=TANI", "utf-8-sig")[0][0] == [
        "R05",
        "Uydurma öksürük",
        "",
    ]
    for bad, reason in (
        ({"title_tr": "TANI"}, "columns need code"),
        ({"code": "ICD KODU"}, "columns need code"),
        ({"code": "KOD", "title_tr": "TANI"}, "no column 'KOD'; it has: SIRA, ICD KODU, TANI, TITLE"),
    ):
        with pytest.raises(SourceError, match=reason):
            icd_import.icd10_part(text.encode(), "disa.csv", columns=bad, edition="D", statement=STATEMENT)
    with pytest.raises(SourceError, match="disa.csv:3: the code is listed twice with different titles"):
        icd_import.icd10_part(
            b"ICD KODU;TANI\nR05;a\nR05;b\n",
            "disa.csv",
            columns=columns | {"title_en": "TANI"},
            edition="D",
            statement=STATEMENT,
        )
    with pytest.raises(SourceError, match="no ICD-10 code found"):
        icd_import.icd10_part(
            b"ICD KODU;TANI;TITLE\nx;y;\n", "disa.csv", columns=columns, edition="D", statement=STATEMENT
        )
    for edition in ("", " ", "x" * 121, "a\x00b"):
        with pytest.raises(SourceError, match="edition name is needed"):
            icd_import.icd10_part(
                text.encode(), "disa.csv", columns=columns, edition=edition, statement=STATEMENT
            )


# ---- the map


MAP_ROWS = [
    HMAP,
    ["chapter", "XVIII", "Made-up chapter", "category", "MD12"],
    ["category", "R05", "Made-up cough", "category", "MD12"],
    ["modifiedcategory", "R07.4", "Made-up chest pain", "category", "MD30.Z"],
    ["category", "R10.4", "Made-up cluster", "category", "MD30.Z&XK9K"],
    ["category", "R09.8", "Made-up empty", "", ""],
    ["category", "A00", "Made-up, not in the list", "category", "MD12"],
    ["category", "I10", "Made-up, target not in the list", "category", "BA00"],
]


def test_the_who_map_keeps_links_between_codes_both_lists_hold(tmp_path):
    path = tmp_path / "mapping.zip"
    path.write_bytes(
        zipped({"10To11MapToOneCategory.xlsx": xlsx(MAP_ROWS), "11To10MapToOneCategory.xlsx": xlsx([["x"]])})
    )
    links, counts = icd_import.map_links(path, {"R05", "R07.4", "R10.4", "R09.8", "I10"}, {"MD12", "MD30.Z"})
    assert links == [["R05", "MD12"], ["R07.4", "MD30.Z"]]
    assert counts == {
        "categories": 6, "icd10_not_in_list": 1, "no_icd11_code": 1, "cluster": 1, "icd11_not_in_list": 1,
        "links": 2, "icd10_codes": 5, "icd10_codes_with_a_link": 2,
    }  # fmt: skip
    part = icd_import.map_part(path.read_bytes(), "mapping.zip", statement=STATEMENT)
    assert part.kind == "map" and part.edition == ""
    assert part.rows == [["A00", "MD12"], ["I10", "BA00"], ["R05", "MD12"], ["R07.4", "MD30.Z"]]
    assert part.counts == {"rows": 6, "not_a_code": 0, "no_icd11_code": 1, "cluster": 1, "kept": 4}
    with pytest.raises(SourceError, match="no column '10ClassKind'"):
        icd_import.map_part(
            zipped({"10To11MapToOneCategory.txt": b"a\tb\nc\td\n"}), "mapping.zip", statement=STATEMENT
        )
    with pytest.raises(SourceError, match="columns need icd10=<column> and icd11=<column>"):
        icd_import.map_part(b"a;b\nR05;MD12\n", "m.csv", statement=STATEMENT, columns={"icd10": "a"})
    statement = icd_import.who_map_statement().checked()
    assert statement.supplied_by == "publisher" and icd_import.WHO_FILES["map"]["sha256"] in statement.licence


# ---- downloads


class _Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc: object) -> bool:
        return False


def test_a_download_is_kept_only_with_the_reviewed_sha256(tmp_path, monkeypatch):
    data = b"a made-up release file"
    seen = []

    def opened(request, timeout):
        seen.append((request.full_url, timeout))
        return _Response(data)

    monkeypatch.setattr(icd_import.urllib.request, "urlopen", opened)
    with pytest.raises(SourceError, match="not the reviewed one") as refused:
        icd_import.download("map", tmp_path)
    assert not isinstance(refused.value, FetchError) and list(tmp_path.iterdir()) == []
    monkeypatch.setitem(icd_import.WHO_FILES["map"], "sha256", hashlib.sha256(data).hexdigest())
    path = icd_import.download("map", tmp_path)
    assert (
        path.read_bytes() == data
        and path.name == "mapping.zip"
        and path.parent.name == "who-icd11-mapping-2026-01"
    )
    assert seen[-1] == (icd_import.WHO_FILES["map"]["url"], 120)
    with pytest.raises(SourceError, match="exists already"):
        icd_import.download("map", tmp_path)
    monkeypatch.setattr(icd_import, "MAX_SOURCE_BYTES", 4)  # a larger answer is cut off and refused
    with pytest.raises(SourceError, match="not the reviewed one"):
        icd_import.fetch("map")

    def unreachable(request, timeout):
        raise OSError("no route")

    monkeypatch.setattr(icd_import.urllib.request, "urlopen", unreachable)
    with pytest.raises(FetchError, match=r"download failed \(OSError\)"):
        icd_import.fetch("icd11")


# ---- side


def test_the_side_list_keeps_category_tier_and_counts(tmp_path):
    source = tmp_path / "derived.tsv"
    head = "icd10_cat3\twho_title\tcm_codes\tcm_codes_naming_side\ttier\n"
    source.write_text(
        head + "R10\tMade-up abdomen\t42\t8\tB\nM17\tMade-up knee\t11\t10\tA\n", encoding="utf-8"
    )
    rows = icd_import.side_list(source)
    assert rows == [["M17", "A", "11", "10"], ["R10", "B", "42", "8"]]
    listed = tmp_path / "side.tsv"
    icd_import.write_list(listed, icd_import.SIDE_COLUMNS, rows)
    assert icd_import.side_categories(listed, "A") == {"M17"}
    assert (
        icd_import.side_categories(listed, "AB") == {"M17", "R10"}
        and icd_import.side_categories(listed, "") == set()
    )
    for bad in (
        "M17.9\tx\t11\t10\tA\n",  # not a category
        "M17\tx\t11\t10\tC\n",  # no such tier
        "M17\tx\tmany\t10\tA\n",
        "M17\tx\t11\t0\tA\n",  # a category on the list names a side at least once
        "M17\tx\t5\t10\tA\n",  # more codes naming a side than codes
        "M17\tx\t11\t10\tA\nM17\tx\t11\t10\tA\n",
    ):
        source.write_text(head + bad, encoding="utf-8")
        with pytest.raises(SourceError, match=r"derived.tsv:\d: not a row of the side list"):
            icd_import.side_list(source)


def test_a_side_is_carried_over_the_map_by_code_and_by_whole_category():
    links = [
        ["M17", "FA01"],
        ["M17.9", "FA01.Z"],
        ["R07.4", "MD30.Z"],
        ["M17.9", "MD30.Z"],
        ["M23", "FA33.2"],
        ["K40", "FA33.2"],
    ]
    codes11 = {"FA01", "FA01.Z", "FA01.0", "MD30", "MD30.Z", "FA33", "FA33.2"}
    # FA01.0 has no link of its own but its whole category is linked to side codes only.
    assert icd_import.side_by_map(links, {"M17", "M17.9", "M23"}, codes11) == {"FA01", "FA01.Z", "FA01.0"}
    assert icd_import.side_by_map([], {"M17"}, codes11) == set()


# ---- table rows and the directory


def test_table_rows_derive_what_a_list_leaves_out():
    listed = [
        ("l:2", {"code": "r07", "title_tr": "Uydurma ağrı"}),
        (
            "l:3",
            {
                "code": "R07.4",
                "title_tr": "",
                "title_en": "Made-up pain",
                "needs_side": "Evet",
                "is_leaf": "hayır",
            },
        ),
        (
            "l:4",
            {
                "code": "I10",
                "title_tr": "Uydurma tansiyon",
                "chapter": "99",
                "is_leaf": "no",
                "needs_side": "0",
            },
        ),
        ("l:5", {"code": "A00.1", "title_tr": "Uydurma", "parent": ""}),
    ]
    assert icd_import.table_rows("icd10", listed) == [
        ["A00.1", "Uydurma", "", "", "1", "01", "0"],
        ["I10", "Uydurma tansiyon", "", "", "0", "99", "0"],
        ["R07", "Uydurma ağrı", "", "", "0", "18", "0"],
        ["R07.4", "", "Made-up pain", "R07", "0", "18", "1"],
    ]
    assert (
        icd_import.table_rows("icd11", [("l:2", {"code": "MD30", "title_en": "x", "parent": ""})])[0][5]
        == "21"
    )
    assert icd_import.chapter_of("icd10", "U07") == "22" and icd_import.chapter_of("icd11", "8A80") == "08"
    assert icd_import.chapter_of("icd10", "E95") is None


@pytest.mark.parametrize(
    ("rows", "reason"),
    [
        ([{"code": "x", "title_tr": "a"}], "l:2: not a code of icd10"),
        (
            [{"code": "R05", "title_tr": "a"}, {"code": "r05", "title_tr": "b"}],
            "l:3: the code is listed twice",
        ),
        ([{"code": "R05"}], "l:2: no usable title"),
        ([{"code": "R05", "title_tr": "a\tb"}], "l:2: no usable title"),
        ([{"code": "R05", "title_tr": "a", "parent": "blok"}], "l:2: the parent is not a code"),
        ([{"code": "R05", "title_tr": "a", "is_leaf": "belki"}], "l:2: is_leaf, needs_side or chapter"),
        ([{"code": "R05", "title_tr": "a", "needs_side": "2"}], "l:2: is_leaf, needs_side or chapter"),
        ([{"code": "E95", "title_tr": "a"}], "l:2: is_leaf, needs_side or chapter"),
    ],
)
def test_a_list_row_that_cannot_become_a_table_row_names_its_line(rows, reason):
    with pytest.raises(SourceError, match=reason):
        icd_import.table_rows("icd10", [(f"l:{n}", row) for n, row in enumerate(rows, start=2)])


def _tables() -> dict[str, list[list[str]]]:
    return {
        "icd11": [["MD12", "Uydurma öksürük", "Made-up cough", "", "1", "21", "0"]],
        "icd10": [["R05", "Uydurma öksürük", "", "", "1", "18", "0"]],
    }


def test_a_directory_is_built_whole_or_not_at_all(tmp_path):
    kw = dict(editions={"icd10": "D10", "icd11": "D11"}, sources={"icd10": "test", "icd11": "test"})
    uris = {icd_tables.URI_FILE: f"code\turi\nMD12\t{URI}1\n".encode(), "NOTICE.md": b"notice"}
    out = tmp_path / "t"
    loaded = icd_import.build_directory(
        out, tables=_tables(), links=[["R05", "MD12"]], attachments=uris, **kw
    )
    assert loaded.mapped("R05") == ("MD12",) and loaded.lookup("icd11", "MD12").uri == URI + "1"
    assert icd_import.attachments(out) == 2
    assert icd_import.report(out).splitlines()[:4] == [
        "icd10: 1 codes (D10)", "icd11: 1 codes (D11)", "map: 1 links", "attachments: 2",
    ]  # fmt: skip
    (out / "NOTICE.md").write_bytes(b"changed")
    with pytest.raises(SourceError, match="NOTICE.md: the attachment is missing or not the one"):
        icd_import.attachments(out)
    for bad, reason in (
        (dict(tables={"icd10": _tables()["icd10"]}, links=None), "needs the ICD-11 list"),
        (dict(tables={"icd11": _tables()["icd11"]}, links=[["R05", "MD12"]]), "a map needs the ICD-10 list"),
        (dict(tables=_tables(), links=None, attachments={"MANIFEST.json": b"x"}), "needs a name of its own"),
        (dict(tables=_tables(), links=None, attachments={"icd10.tsv": b"x"}), "needs a name of its own"),
        (dict(tables=_tables(), links=None, attachments={"../x": b"x"}), "needs a name of its own"),
        (
            dict(tables=_tables(), links=[["R05", "ZZ99"]], attachments=uris),
            r"do not load \(map_unknown_code",
        ),
        (dict(tables=_tables(), links=None), r"do not load \(uri_invalid"),
    ):
        target = tmp_path / "bad"
        with pytest.raises(SourceError, match=reason):
            icd_import.build_directory(target, **{**kw, **bad})
        assert not target.exists() or list(target.iterdir()) == []  # nothing half done
    assert not (tmp_path / "x").exists()
    # Test tables may come without the URI list.
    assert icd_import.build_directory(
        tmp_path / "s", tables=_tables(), links=None, synthetic=True, **kw
    ).synthetic


# ---- parts


def test_parts_are_used_as_the_kind_they_are(tmp_path):
    eleven = Part(
        "icd11", [["MD12", "Uydurma öksürük", "Made-up cough", "", "21", URI + "1"]], STATEMENT, "D11"
    )
    ten = Part("icd10", [["R05", "Uydurma öksürük", ""]], STATEMENT, "D10")
    for kw in (dict(icd11=ten), dict(icd11=eleven, icd10=eleven), dict(icd11=eleven, links=ten)):
        with pytest.raises(SourceError, match="not of the kind it is used as"):
            icd_import.compose(tmp_path / "t", **kw)
    assert eleven.record() == {
        "edition": "D11", "statement": STATEMENT.as_dict(), "counts": {}, "source_sha256": "", "rows": 1,
        "extra": [],
    }  # fmt: skip
    # The command line's own record of the ICD-10 permission: empty leaves the tables test-only.
    summary = icd_import.compose(
        tmp_path / "a", icd11=eleven, icd10=ten, permission=" ", sources={"icd10": "own text"}
    )
    assert summary["synthetic"] is True and summary["side_review"] == ""
    manifest = json.loads((tmp_path / "a" / "MANIFEST.json").read_text(encoding="utf-8"))
    assert manifest["tables"]["icd10"]["source"] == "own text"
    assert (
        icd_import.compose(tmp_path / "b", icd11=eleven, icd10=ten, permission="on file")["synthetic"]
        is False
    )


def test_a_directory_whose_record_of_parts_was_changed_gives_nothing_back(tmp_path):
    eleven = Part(
        "icd11",
        [["MD12", "Uydurma öksürük", "Made-up cough", "", "21", URI + "1"]],
        STATEMENT,
        "D11",
        extra={"NOTICE.md": b"n"},
    )
    out = tmp_path / "t"
    icd_import.compose(out, icd11=eleven)
    assert icd_import.parts_of(out)["icd11"].extra == {"NOTICE.md": b"n"}

    def rewrite(change) -> None:
        record = json.loads((out / icd_import.PARTS_FILE).read_text(encoding="utf-8"))
        change(record)
        text = json.dumps(record)
        (out / icd_import.PARTS_FILE).write_text(text, encoding="utf-8")
        manifest = json.loads((out / "MANIFEST.json").read_text(encoding="utf-8"))
        for item in manifest["attachments"]:
            if item["file"] == icd_import.PARTS_FILE:
                item["sha256"] = hashlib.sha256(text.encode()).hexdigest()
        (out / "MANIFEST.json").write_text(json.dumps(manifest), encoding="utf-8")

    for change in (
        lambda r: r.update({"side": r["icd11"]}),  # a part of no known kind
        lambda r: r["icd11"].update({"extra": ["MANIFEST.json"]}),  # a file that is no attachment
        lambda r: r["icd11"].update({"extra": ["yok.md"]}),
        lambda r: r["icd11"].pop("statement"),
        lambda r: r.update({"icd10": r.pop("icd11")}),  # no ICD-11 part
    ):
        icd_import.compose(out, icd11=eleven)
        rewrite(change)
        with pytest.raises(SourceError, match="was not written by this importer"):
            icd_import.parts_of(out)
    with pytest.raises(SourceError, match="was not written by this importer"):
        icd_import.parts_of(tmp_path / "nowhere")


# ---- what the loader refuses in a directory that was changed after it was built


def _built(out: Path) -> Path:
    eleven = Part(
        "icd11", [["MD12", "Uydurma öksürük", "Made-up cough", "", "21", URI + "1"]], STATEMENT, "D11"
    )
    ten = Part(
        "icd10", [["R07", "Uydurma ağrı", ""], ["R07.4", "Uydurma göğüs ağrısı", ""]], STATEMENT, "D10"
    )
    icd_import.compose(out, icd11=eleven, icd10=ten, links=Part("map", [["R07.4", "MD12"]], STATEMENT))
    return out


def _rewrite(out: Path, key: str, data: bytes) -> None:
    """Replace a table file and pin its new sha256 and row count, as someone editing by hand would."""
    manifest = json.loads((out / "MANIFEST.json").read_text(encoding="utf-8"))
    spec = manifest["tables"][key]
    (out / spec["file"]).write_bytes(data)
    spec["sha256"], spec["rows"] = hashlib.sha256(data).hexdigest(), None
    (out / "MANIFEST.json").write_text(json.dumps(manifest), encoding="utf-8")


HEAD = "\t".join(icd_tables.COLUMNS) + "\n"


@pytest.mark.parametrize(
    ("key", "data", "code"),
    [
        ("icd10", b"\xff\xfe\xfa", "row_invalid"),  # not text
        ("icd10", b"", "row_invalid"),
        ("icd10", b"kod\tbaslik\nR07\tx\n", "row_invalid"),  # another header
        (
            "icd10",
            (HEAD + "R07\tUydurma\t\t\t1\t18\t0\nR07.4\tUydurma\t\tR07\t1\t18\t0\n").encode(),
            "row_invalid",
        ),
        ("icd10", (HEAD + "R07.4\tUydurma\t\tR07\t1\t18\t0\n").encode(), "unknown_parent"),
        ("map_10_11", b"icd10\ticd11\nR07.4\tMD12\textra\n", "row_invalid"),
        ("map_10_11", b"icd10\ticd11\nR07.4\tMD12\nR07.4\tMD12\n", "duplicate_code"),
        ("map_10_11", b"icd10\ticd11\nR07.4\tZZ99\n", "map_unknown_code"),
    ],
)
def test_a_table_file_changed_by_hand_is_refused_even_with_its_hash_pinned(tmp_path, key, data, code):
    out = _built(tmp_path / "t")
    _rewrite(out, key, data)
    with pytest.raises(icd_tables.IcdTableError) as refused:
        icd_tables.load(out)
    assert refused.value.code == code


def test_a_table_without_a_final_line_break_still_loads_and_a_bad_attachment_list_does_not(tmp_path):
    out = _built(tmp_path / "t")
    _rewrite(out, "map_10_11", b"icd10\ticd11\nR07.4\tMD12")
    assert icd_tables.load(out).mapped("R07.4") == ("MD12",)
    manifest = json.loads((out / "MANIFEST.json").read_text(encoding="utf-8"))
    for attachments in (
        "icd11_uri.tsv",
        [{"file": "../x", "sha256": "0" * 64}],
        [{"file": "a.tsv", "sha256": "x"}],
    ):
        (out / "MANIFEST.json").write_text(
            json.dumps(manifest | {"attachments": attachments}), encoding="utf-8"
        )
        with pytest.raises(icd_tables.IcdTableError) as refused:
            icd_tables.load(out)
        assert refused.value.code == "manifest_invalid"


def test_search_needs_a_word_and_keeps_words_that_only_start_alike_apart(tmp_path):
    loaded = icd_tables.load(_built(tmp_path / "t"))
    assert loaded.search("icd10", "a 1 ?") == []  # nothing to look for
    assert loaded.search("icd9", "ağrı") == [] and loaded.search("icd10", "ağrı", 0) == []
    # One shared word each: the shorter title first.
    assert [e.code for e in loaded.search("icd10", "ağrım var")] == ["R07", "R07.4"]
    assert [e.code for e in loaded.search("icd10", "göğüs ağrısı")] == ["R07.4", "R07"]
    # "uydular" starts like the title word "uydurma" and is another word.
    assert loaded.search("icd11", "uydular") == [] and loaded.search("icd11", "öksürüğüm")[0].code == "MD12"
