"""Turn published ICD source files into the table directory :mod:`onvizit_protocols.icd_tables` reads.

One importer for the command line (``scripts/fetch_icd_sources.py``, ``scripts/build_icd_tables.py``)
and for the admin panel (services/api, ``/admin/v1/icd``). ``knowledge/codes/SOURCES.md`` says which
file comes from where and under which terms.

A source file is data. It is read in memory and parsed, never executed and never unpacked to disk:

* a zip is refused when it is encrypted, holds too many members, or a member is larger than
  :data:`MAX_MEMBER_BYTES` or unpacks at more than :data:`MAX_RATIO` times its packed size; member
  names are only compared, never used as a path;
* a workbook is refused when it carries macros or a document type or entity declaration; a formula
  cell reads as empty (nothing is evaluated) and a title that begins like a formula is refused;
* a list is refused above :data:`MAX_ROWS` rows.

Titles are copied as published (leading outline dashes, zero-width marks and surrounding blanks
removed); nothing is translated here. A :class:`SourceError` names a file and a line, never a title,
and nothing in this module logs.

The three parts of a table directory (:class:`Part`): the ICD-10 list, the ICD-11 list and the map.
:func:`compose` writes a directory from them and :func:`parts_of` reads them back out of one, so that
one part can be replaced and the directory built again.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
import tempfile
import unicodedata
import urllib.request
import zipfile
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from xml.etree import ElementTree  # noqa: S405 - guarded: a document with a DTD or an entity is refused

from onvizit_protocols import icd_tables
from onvizit_protocols.icd_tables import COLUMNS, MANIFEST, MAP_COLUMNS, SYSTEMS, URI_COLUMNS, URI_FILE

LICENCE11 = "CC BY-ND 3.0 IGO (https://icd.who.int/en/docs/icd11-license.pdf)"
#: What is shown next to ICD-11 content (section 1.2 of the WHO licence: attribution, no emblem).
WHO_CITATION = (
    "International Classification of Diseases, Eleventh Revision (ICD-11), World Health Organization "
    "(WHO) 2019, https://icd.who.int/browse11. Licensed under CC BY-ND 3.0 IGO."
)
WHO_LICENCE_URL = "https://icd.who.int/en/docs/icd11-license.pdf"
# The WHO release files this importer knows, with the sha256 they had when they were reviewed.
WHO_FILES = {
    "icd11": {
        "url": "https://icdcdn.who.int/static/releasefiles/2026-01/SimpleTabulation-ICD-11-MMS-tr.zip",
        "sha256": "c96fba63ea3fb36de63e151ce375b3081870485137c046a75c01f7eae0348168",
        "directory": "who-icd11-mms-2026-01-tr",
    },
    "map": {
        "url": "https://icdcdn.who.int/static/releasefiles/2026-01/mapping.zip",
        "sha256": "2eb158cf2a0d53690d6e9baf0956f7617e1315e4f2a44dfc3db3be8f49193a1d",
        "directory": "who-icd11-mapping-2026-01",
    },
}
MAX_SOURCE_BYTES = 64 << 20  # of an upload and of a download
MAX_MEMBER_BYTES = 256 << 20  # of one unzipped member
MAX_ZIP_MEMBERS = 2000
MAX_RATIO = 250  # unpacked size over packed size of one member
MAX_ROWS = 400_000
MAP_MEMBER = "10To11MapToOneCategory"
# Chapters of the ICD-11 file that hold no stem code: V (functioning assessment), X (extension codes).
NOT_STEM = frozenset({"V", "X"})
LIST11 = ("code", "title_tr", "title_en", "parent", "chapter", "uri")
LIST10 = ("code", "title_tr", "title_en")
SIDE_COLUMNS = ("icd10_category", "tier", "cm_codes", "cm_codes_naming_side")
TIERS = {"A": "asked", "B": "optional"}
#: The review under which tier A of the side list is applied (recorded by role, never by name).
SIDE_REVIEW = "owner approval of 2026-12-19 (clinician and pharmacist roles)"
FILES = {"icd10": "icd10.tsv", "icd11": "icd11.tsv", "map_10_11": "map_10_11.tsv"}
PARTS_FILE = "PARTS.json"  # what each part came from: read back by parts_of
PAIRS_FILE = "map_pairs.tsv"  # every link of the map source, before the two lists narrow it
#: Per-code marks an ICD-10 list may carry (the hospital's export): asks for a side, notifiable.
MARKS_FILE = "icd10_marks.tsv"
MARKS_COLUMNS = ("code", "needs_side", "notifiable")
#: The map's own terms where its source states them (a department-forms export's catalogue).
MAP_TERMS_FILE = "map_terms.tsv"
MAP_TERMS_COLUMNS = ("icd10", "icd11", "equivalence", "department_scope")
#: The JSON exports this importer reads: the hospital's ICD-10 list, and the ICD catalogue of a
#: department-forms export (``ehr_forms.SCHEMA_VERSION``).
EXPORT10 = "1.4-icd10-only"
FORMS_EXPORT = "1.2"
#: How an export writes "no side" (any other letter: the code asks for one).
_NO_SIDE = frozenset({"", "N", "0", "FALSE", "HAYIR", "YOK", "NO"})
KINDS = ("icd10", "icd11", "map")
#: Who handed a list over. A role, never a person.
SUPPLIER_ROLES = (
    "hospital_information_systems",
    "medical_records_and_coding",
    "medical_officer",
    "platform_operator",
    "publisher",
)
# The sign and symptom chapters: XVIII of ICD-10 (R00-R99) and 21 of ICD-11 (codes that start with M).
SYMPTOM_CHAPTERS = {"icd10": ["18"], "icd11": ["21"]}
# ICD-10 chapters by the three-character category (first, last, chapter).
_CHAPTERS10 = (
    ("A00", "B99", "01"), ("C00", "D48", "02"), ("D50", "D89", "03"), ("E00", "E90", "04"),
    ("F00", "F99", "05"), ("G00", "G99", "06"), ("H00", "H59", "07"), ("H60", "H95", "08"),
    ("I00", "I99", "09"), ("J00", "J99", "10"), ("K00", "K93", "11"), ("L00", "L99", "12"),
    ("M00", "M99", "13"), ("N00", "N99", "14"), ("O00", "O99", "15"), ("P00", "P96", "16"),
    ("Q00", "Q99", "17"), ("R00", "R99", "18"), ("S00", "T98", "19"), ("V01", "Y98", "20"),
    ("Z00", "Z99", "21"), ("U00", "U99", "22"),
)  # fmt: skip
# ICD-11 chapters by the first character of a stem code.
_CHAPTERS11 = {
    **{str(n): f"0{n}" for n in range(1, 10)},
    **dict(zip("ABCDEFGHJKLMNPQRS", (str(n) for n in range(10, 27)), strict=True)),
    "V": "V",
    "X": "X",
}

_MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_CELL_REF = re.compile(r"^([A-Z]{1,3})[0-9]+$")
_SHEET = re.compile(r"^xl/worksheets/sheet([0-9]+)\.xml$")
_OUTLINE = re.compile(r"^(?:-\s+)+")
_CATEGORY10 = re.compile(r"^[A-Z][0-9]{2}$")
_ATTACHMENT = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
_URI11_PREFIX = "http://id.who.int/icd/"  # WHO identifier namespace; never fetched
_URI11 = re.compile("^" + re.escape(_URI11_PREFIX) + r"[A-Za-z0-9/._-]{1,200}$")


class SourceError(Exception):
    """A source file cannot be used; the message names a file and a line, never a title."""


BuildError = SourceError  # the name the table builder used


class FetchError(SourceError):
    """The publisher's address could not be reached (nothing is wrong with a file)."""


# ---- reading


def _checked(data: bytes, name: str) -> bytes:
    if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise SourceError(f"{name}: a spreadsheet with a document type or entity declaration is refused")
    return data


def _archive(data: bytes, label: str) -> zipfile.ZipFile:
    try:
        archive = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise SourceError(f"{label}: not a readable zip") from None
    infos = archive.infolist()
    if len(infos) > MAX_ZIP_MEMBERS:
        raise SourceError(f"{label}: more files in the zip than this importer reads")
    if any(info.flag_bits & 0x1 for info in infos):
        raise SourceError(f"{label}: an encrypted zip is refused")
    return archive


def _member(archive: zipfile.ZipFile, name: str, label: str) -> bytes:
    info = archive.getinfo(name)
    packed = max(1, info.compress_size)
    if info.file_size > MAX_MEMBER_BYTES or info.file_size / packed > MAX_RATIO:
        raise SourceError(f"{label}: a file in it is larger than this importer reads")
    try:
        with archive.open(info) as handle:  # the sizes in the header are a claim: read with a bound
            data = handle.read(MAX_MEMBER_BYTES + 1)
    except (zipfile.BadZipFile, OSError, RuntimeError):  # RuntimeError: a password or an unknown method
        raise SourceError(f"{label}: not a readable zip") from None
    if len(data) > MAX_MEMBER_BYTES:
        raise SourceError(f"{label}: a file in it is larger than this importer reads")
    return data


def _events(data: bytes) -> Iterator[ElementTree.Element]:
    for _, element in ElementTree.iterparse(io.BytesIO(data)):  # noqa: S314 - see _checked
        yield element


def xlsx_rows(data: bytes, label: str) -> Iterator[list[str]]:
    """The rows of the first sheet of a workbook as text cells (formula cells read as empty)."""
    try:
        with _archive(data, label) as book:
            names = book.namelist()
            if any(n.lower().endswith("vbaproject.bin") for n in names):
                raise SourceError(f"{label}: a workbook with macros is refused; save it as plain xlsx")
            sheets = sorted((int(m.group(1)), n) for n in names if (m := _SHEET.match(n)))
            if not sheets:
                raise SourceError(f"{label}: no worksheet")
            shared: list[str] = []
            if "xl/sharedStrings.xml" in names:
                strings = _checked(_member(book, "xl/sharedStrings.xml", label), label)
                for element in _events(strings):
                    if element.tag == f"{_MAIN}si":
                        shared.append("".join(t.text or "" for t in element.iter(f"{_MAIN}t")))
                        element.clear()
            sheet = _checked(_member(book, sheets[0][1], label), label)
    except (KeyError, ElementTree.ParseError):
        raise SourceError(f"{label}: not a readable xlsx workbook") from None
    try:
        for element in _events(sheet):
            if element.tag != f"{_MAIN}row":
                continue
            cells: dict[int, str] = {}
            for position, cell in enumerate(element.iter(f"{_MAIN}c")):
                ref = _CELL_REF.match(cell.get("r") or "")
                column = position
                if ref is not None:
                    column = -1
                    for letter in ref.group(1):
                        column = (column + 1) * 26 + ord(letter) - 65
                value = cell.find(f"{_MAIN}v")
                kind = cell.get("t")
                if kind == "s" and value is not None and value.text is not None:
                    text = shared[int(value.text)]
                elif kind == "inlineStr":
                    text = "".join(t.text or "" for t in cell.iter(f"{_MAIN}t"))
                else:
                    text = "" if value is None or cell.find(f"{_MAIN}f") is not None else value.text or ""
                cells[column] = text
            element.clear()
            yield [cells.get(i, "") for i in range(max(cells) + 1)] if cells else []
    except (ElementTree.ParseError, ValueError, IndexError):
        raise SourceError(f"{label}: the worksheet cannot be read") from None


def _text_rows(data: bytes, label: str, encoding: str, delimiter: str | None) -> Iterator[list[str]]:
    try:
        text = data.decode(encoding)
    except (UnicodeDecodeError, LookupError):
        raise SourceError(f"{label}: not {encoding} text; name the encoding (for example cp1254)") from None
    if delimiter is None:
        first = text.split("\n", 1)[0]
        delimiter = max("\t;,", key=first.count)
    quoting = csv.QUOTE_NONE if delimiter == "\t" else csv.QUOTE_MINIMAL
    try:
        yield from csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, quoting=quoting)
    except csv.Error:
        raise SourceError(f"{label}: not a readable delimited list") from None


def rows_of(
    data: bytes, name: str, *, member: str = "", encoding: str = "utf-8-sig"
) -> tuple[list[str], list[tuple[int, list[str]]]]:
    """(header, [(line number, cells)]) of an xlsx, csv, tsv or txt list held in ``data``, or of the
    member of a zip whose name starts with ``member`` (the xlsx when both forms are in the zip).
    ``name`` is the file's name: only its last part is kept, and only to tell the format and to
    name the file in an error. Cells are stripped."""
    label = Path(name.replace("\\", "/")).name or "file"
    if len(data) > MAX_SOURCE_BYTES:
        raise SourceError(f"{label}: larger than this importer reads")
    suffix = Path(label).suffix.lower()
    if suffix == ".zip":
        with _archive(data, label) as archive:
            wanted = sorted(
                (not n.lower().endswith(".xlsx"), n)
                for n in archive.namelist()
                if Path(n).name.startswith(member) and n.lower().endswith((".xlsx", ".txt"))
            )
            if not wanted:
                raise SourceError(f"{label}: no {member or 'list'} file in the zip")
            inner = wanted[0][1]
            data = _member(archive, inner, label)
        suffix = Path(inner).suffix.lower()
        label = f"{label}/{Path(inner).name}"
    if suffix == ".xlsx":
        rows: Iterator[list[str]] = xlsx_rows(data, label)
    elif suffix in {".csv", ".tsv", ".tab", ".txt"}:
        rows = _text_rows(data, label, encoding, "\t" if suffix in {".tsv", ".tab"} else None)
    else:
        raise SourceError(f"{label}: save the list as xlsx, csv or tsv")
    numbered: list[tuple[int, list[str]]] = []
    for n, cells in enumerate(rows, start=1):
        if n > MAX_ROWS:
            raise SourceError(f"{label}: more rows than this importer reads")
        stripped = [c.strip() for c in cells]
        if any(stripped):
            numbered.append((n, stripped))
    if not numbered:
        raise SourceError(f"{label}: empty")
    return numbered[0][1], numbered[1:]


def _flag01(value: Any) -> str:
    return "0" if str(value if value is not None else "").strip().upper() in _NO_SIDE else "1"


def json_rows(data: bytes, name: str, kind: str) -> tuple[list[str], list[tuple[int, list[str]]]]:
    """(header, [(row number, cells)]) of one list of a JSON export, in this importer's column names:
    the ICD-10 list of the hospital's export (``schemaVersion`` :data:`EXPORT10`: code, name, side,
    notifiable), or the ``icdCatalog`` of a department-forms export (its ICD-10 or ICD-11 codes, or
    its ICD-10 to ICD-11 mappings with their equivalence and department scope). Nothing else of the
    file is read: its origin and endpoints are dropped."""
    label = Path(name.replace("\\", "/")).name or "file"
    if len(data) > MAX_SOURCE_BYTES:
        raise SourceError(f"{label}: larger than this importer reads")
    try:
        raw = json.loads(data.decode("utf-8-sig"))
    except (UnicodeDecodeError, ValueError):
        raise SourceError(f"{label}: not a JSON file") from None
    version = raw.get("schemaVersion") if isinstance(raw, dict) else None
    catalogue = raw.get("icdCatalog") if isinstance(raw, dict) else None
    rows: list[list[str]] = []
    if version == EXPORT10 and kind == "icd10" and isinstance(raw.get("icd10"), dict):
        header = ["code", "title_tr", "needs_side", "notifiable"]
        for entry in raw["icd10"].values():
            if isinstance(entry, dict):
                rows.append(
                    [str(entry.get("code") or ""), str(entry.get("name") or ""), _flag01(entry.get("side")),
                     _flag01(entry.get("notifiable"))]
                )  # fmt: skip
    elif version == FORMS_EXPORT and isinstance(catalogue, dict) and kind in ("icd10", "icd11"):
        codes = (catalogue.get(kind) or {}).get("codes") if isinstance(catalogue.get(kind), dict) else None
        if not isinstance(codes, dict):
            raise SourceError(f"{label}: the ICD catalogue holds no {kind} codes")
        header = ["code", "title_tr", "billable"] if kind == "icd10" else ["code", "title_en", "uri"]
        for entry in codes.values():
            if isinstance(entry, dict):
                third = entry.get("billable") if kind == "icd10" else entry.get("foundationUri")
                rows.append([str(entry.get("code") or ""), str(entry.get("title") or ""), str(third or "")])
    elif version == FORMS_EXPORT and isinstance(catalogue, dict) and kind == "map":
        header = list(MAP_TERMS_COLUMNS)
        for entry in catalogue.get("mappings") or []:
            if not isinstance(entry, dict) or (entry.get("sourceSystem"), entry.get("targetSystem")) != (
                "ICD-10",
                "ICD-11",
            ):
                continue
            scope = entry.get("departmentScope") if isinstance(entry.get("departmentScope"), list) else []
            rows.append(
                [str(entry.get("sourceCode") or ""), str(entry.get("targetCode") or ""),
                 str(entry.get("equivalence") or ""), ",".join(str(code) for code in scope)]
            )  # fmt: skip
    else:
        raise SourceError(f"{label}: not an export this importer reads for {kind}")
    if len(rows) > MAX_ROWS:
        raise SourceError(f"{label}: more rows than this importer reads")
    if not rows:
        raise SourceError(f"{label}: empty")
    return header, [(n, [cell.strip() for cell in cells]) for n, cells in enumerate(rows, start=2)]


def _is_json(name: str) -> bool:
    return Path(name.replace("\\", "/")).suffix.lower() == ".json"


def read_rows(
    path: Path, *, member: str = "", encoding: str = "utf-8-sig"
) -> tuple[list[str], list[tuple[int, list[str]]]]:
    """:func:`rows_of` for a file on disk."""
    try:
        if path.stat().st_size > MAX_SOURCE_BYTES:
            raise SourceError(f"{path.name}: larger than this importer reads")
        data = path.read_bytes()
    except OSError:
        raise SourceError(f"{path.name}: cannot be read") from None
    return rows_of(data, path.name, member=member, encoding=encoding)


def _column(header: list[str], name: str, label: str, *, needed: bool = True) -> int | None:
    folded = [h.casefold().replace(" ", "") for h in header]
    key = name.casefold().replace(" ", "")
    if key in folded:
        return folded.index(key)
    if needed:
        raise SourceError(f"{label}: no column {name!r}; it has: {', '.join(h for h in header if h)}")
    return None


def _cell(cells: list[str], index: int | None) -> str:
    return cells[index] if index is not None and index < len(cells) else ""


def _title(text: str, where: str) -> str:
    visible = "".join(ch for ch in text if unicodedata.category(ch) != "Cf")  # zero-width marks
    title = " ".join(_OUTLINE.sub("", visible).split())
    if len(title) > icd_tables.MAX_TITLE or not all(ch.isprintable() for ch in title):
        raise SourceError(
            f"{where}: the title is longer than {icd_tables.MAX_TITLE} characters or unprintable"
        )
    if title[:1] in {"=", "+", "@"}:
        raise SourceError(f"{where}: the title begins like a spreadsheet formula")
    return title


def columns_of(spec: str | dict[str, str]) -> dict[str, str]:
    """``code=KOD,title_tr=TANIM`` (or the same as a mapping) → {"code": "KOD", "title_tr": "TANIM"}."""
    if isinstance(spec, dict):
        return {
            str(ours).strip(): str(theirs).strip() for ours, theirs in spec.items() if str(theirs).strip()
        }
    return {
        ours.strip(): theirs.strip()
        for ours, _, theirs in (part.partition("=") for part in spec.split(","))
        if ours.strip() and theirs.strip()
    }


def write_list(path: Path, header: tuple[str, ...], rows: list[list[str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_tsv(header, rows), encoding="utf-8")


def _tsv(header: tuple[str, ...], rows: Iterable[list[str]]) -> str:
    return "".join("\t".join(r) + "\n" for r in [list(header), *rows])


def _listed(text: str, header: tuple[str, ...], name: str) -> list[dict[str, str]]:
    lines = text.split("\n")
    if tuple(lines[0].split("\t")) != header:
        raise SourceError(f"{name}: not a list written by this importer")
    try:
        return [dict(zip(header, line.split("\t"), strict=True)) for line in lines[1:] if line]
    except ValueError:
        raise SourceError(f"{name}: not a list written by this importer") from None


def read_list(path: Path, header: tuple[str, ...]) -> list[dict[str, str]]:
    """One of this importer's own lists (tab-separated, the given header)."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        raise SourceError(f"{path.name}: cannot be read") from None
    return _listed(text, header, path.name)


def fetch(kind: str) -> bytes:
    """A WHO release file from its official address; refused when the sha256 is not the reviewed one."""
    spec = WHO_FILES[kind]
    request = urllib.request.Request(spec["url"], headers={"User-Agent": "icd-table-builder"})  # noqa: S310
    try:
        with urllib.request.urlopen(request, timeout=120) as response:  # noqa: S310 - a fixed https address
            data = response.read(MAX_SOURCE_BYTES + 1)
    except OSError as exc:
        raise FetchError(f"{spec['url']}: download failed ({type(exc).__name__})") from None
    digest = hashlib.sha256(data).hexdigest()
    if len(data) > MAX_SOURCE_BYTES or digest != spec["sha256"]:
        raise SourceError(
            f"{spec['url']}: sha256 {digest} is not the reviewed one; WHO changed the file. "
            "Nothing was kept: review the new file and its licence before using it"
        )
    return data


def download(kind: str, directory: Path) -> Path:
    """:func:`fetch` into a new directory under ``directory``."""
    spec = WHO_FILES[kind]
    target = directory / spec["directory"]
    if target.exists():
        raise SourceError(f"{target}: exists already; downloads go into a new directory")
    data = fetch(kind)
    target.mkdir(parents=True)
    path = target / spec["url"].rsplit("/", 1)[1]
    path.write_bytes(data)
    return path


# ---- ICD-11


def _icd11_rows(
    header: list[str], rows: list[tuple[int, list[str]]], label: str
) -> tuple[list[list[str]], dict[str, object]]:
    at = {name: _column(header, name, label) for name in ("Code", "Title", "ClassKind", "ChapterNo")}
    at["uri"] = _column(header, "Linearization URI", label)
    at["en"] = _column(header, "TitleEN", label, needed=False)
    stamp = next((h for h in header if h.casefold().startswith("version:")), "")
    counts = dict.fromkeys(("categories", "not_stem", "not_a_code", "no_turkish", "same_as_english"), 0)
    kept: dict[str, list[str]] = {}
    for line, cells in rows:
        where = f"{label}:{line}"
        if _cell(cells, at["ClassKind"]) != "category":
            continue
        counts["categories"] += 1
        chapter = _cell(cells, at["ChapterNo"])
        if chapter in NOT_STEM:
            counts["not_stem"] += 1
            continue
        raw = _cell(cells, at["Code"])
        code = icd_tables.normalise("icd11", raw)
        if code is None or code != raw:
            counts["not_a_code"] += 1
            continue
        title = _title(_cell(cells, at["Title"]), where)
        english = _title(_cell(cells, at["en"]), where) if at["en"] is not None else title
        turkish = title if at["en"] is not None else ""
        uri = _cell(cells, at["uri"])
        if not english and not turkish:
            raise SourceError(f"{where}: no title")
        if _URI11.match(uri) is None:
            raise SourceError(f"{where}: no linearization URI")
        if code in kept:
            raise SourceError(f"{where}: the code is listed twice")
        if at["en"] is not None and not turkish:
            counts["no_turkish"] += 1
        elif turkish == english:
            counts["same_as_english"] += 1
            turkish = ""
        kept[code] = [code, turkish, english, "", chapter, uri]
    _parents11(kept)
    counts["kept"] = len(kept)
    return [kept[code] for code in sorted(kept)], {"release": stamp, **counts}


def _parents11(kept: dict[str, list[str]]) -> None:
    """The parent is the next shorter code the list holds: NC72.3Z → NC72.3 → NC72."""
    for code, row in kept.items():
        candidates = [code[:-1]] if "." in code and len(code.split(".")[1]) > 1 else []
        candidates.append(code.split(".")[0])
        row[3] = next((c for c in candidates if c != code and c in kept), "")


def icd11_list(path: Path) -> tuple[list[list[str]], dict[str, object]]:
    """Rows (:data:`LIST11`) of the stem codes of a WHO ICD-11 MMS simple tabulation, and its counts.

    A translated file has the columns ``Title`` and ``TitleEN``; the English file only ``Title``. A
    Turkish title that is empty or letter for letter the English one is left empty (the English title
    is then the one shown): that is the mark of "no separate Turkish title". The URI kept is the
    linearization URI, which every category has (residual categories have no foundation URI).
    """
    header, rows = read_rows(path, member="SimpleTabulation")
    return _icd11_rows(header, rows, path.name)


def _icd11_plain(
    header: list[str], rows: list[tuple[int, list[str]]], label: str, names: dict[str, str]
) -> tuple[list[list[str]], dict[str, object]]:
    """Rows (:data:`LIST11`) of a one-row-per-code ICD-11 list in any layout; every code needs a URI."""
    if not {"code", "uri"} <= set(names) or not {"title_tr", "title_en"} & set(names):
        raise SourceError("the columns need code, uri and title_tr (or title_en)")
    at = {ours: _column(header, theirs, label) for ours, theirs in names.items() if ours in LIST11}
    counts = dict.fromkeys(("rows", "not_stem", "not_a_code", "no_title"), 0)
    kept: dict[str, list[str]] = {}
    for line, cells in rows:
        where = f"{label}:{line}"
        counts["rows"] += 1
        code = icd_tables.normalise("icd11", _cell(cells, at["code"]))
        if code is None:
            counts["not_a_code"] += 1
            continue
        if code[0] in NOT_STEM:
            counts["not_stem"] += 1
            continue
        titles = [_title(_cell(cells, at.get(name)), where) for name in ("title_tr", "title_en")]
        if not any(titles):
            counts["no_title"] += 1
            continue
        uri = _cell(cells, at["uri"])
        if _URI11.match(uri) is None:
            raise SourceError(f"{where}: no WHO URI; the licence asks for one with every code")
        if code in kept:
            raise SourceError(f"{where}: the code is listed twice")
        chapter = _cell(cells, at.get("chapter")) or _CHAPTERS11.get(code[0], "")
        if not chapter:
            raise SourceError(f"{where}: the chapter cannot be read")
        kept[code] = [code, *titles, "", chapter, uri]
    if not kept:
        raise SourceError(f"{label}: no ICD-11 code found; check the columns")
    _parents11(kept)
    counts["kept"] = len(kept)
    return [kept[code] for code in sorted(kept)], {"release": "", **counts}


def who11(directory: Path) -> tuple[list[dict[str, str]], dict[str, Any]]:
    """The committed ICD-11 list in ``directory``, after checking it against its source record."""
    try:
        record = json.loads((directory / "SOURCE.json").read_text(encoding="utf-8"))
        name, digest = str(record["list"]["file"]), record["list"]["sha256"]
    except (OSError, ValueError, KeyError, TypeError):
        raise SourceError(f"{directory.name}/SOURCE.json: cannot be read") from None
    path = directory / Path(name).name
    if not path.is_file() or icd_tables.sha256_file(path) != digest:
        raise SourceError(f"{directory.name}: the list is not the one its source record names")
    return read_list(path, LIST11), record


def source11(record: dict[str, object]) -> str:
    return (
        f"{record['publisher']}; {record['work']}; release {record['release']}; {record['url']}; "
        f"fetched {record['fetched']}; licence {record['licence']}; titles and codes unchanged, "
        "URIs in icd11_uri.tsv; the columns parent, is_leaf, chapter and needs_side are additions "
        "that do not originate from WHO"
    )


# ---- ICD-10


def _icd10_rows(
    header: list[str], rows: list[tuple[int, list[str]]], label: str, names: dict[str, str]
) -> tuple[list[list[str]], dict[str, int]]:
    if "code" not in names or not {"title_tr", "title_en"} & set(names):
        raise SourceError("the columns need code=<column> and title_tr=<column> (or title_en=<column>)")
    at = {ours: _column(header, theirs, label) for ours, theirs in names.items() if ours in LIST10}
    counts = dict.fromkeys(("rows", "not_a_code", "no_title", "repeated"), 0)
    kept: dict[str, list[str]] = {}
    for line, cells in rows:
        where = f"{label}:{line}"
        counts["rows"] += 1
        code = icd_tables.normalise("icd10", _cell(cells, at["code"]))
        if code is None:
            counts["not_a_code"] += 1
            continue
        titles = [_title(_cell(cells, at.get(name)), where) for name in ("title_tr", "title_en")]
        if not any(titles):
            counts["no_title"] += 1
            continue
        if code in kept:
            if kept[code][1:] != titles:
                raise SourceError(f"{where}: the code is listed twice with different titles")
            counts["repeated"] += 1
            continue
        kept[code] = [code, *titles]
    counts["kept"] = len(kept)
    if not kept:
        raise SourceError(f"{label}: no ICD-10 code found; check the columns")
    return [kept[code] for code in sorted(kept)], counts


def icd10_list(path: Path, columns: str, encoding: str) -> tuple[list[list[str]], dict[str, int]]:
    """Rows (:data:`LIST10`) of an ICD-10 list in any layout. ``columns`` maps ours=theirs."""
    header, rows = read_rows(path, encoding=encoding)
    return _icd10_rows(header, rows, path.name, columns_of(columns))


# ---- the map


def _who_pairs(
    header: list[str], rows: list[tuple[int, list[str]]], label: str
) -> Iterator[tuple[str | None, str]]:
    """(ICD-10 code or None, the ICD-11 cell as written) of every coded row of the WHO map."""
    kind = _column(header, "10ClassKind", label)
    ten, eleven = _column(header, "icd10Code", label), _column(header, "icd11Code", label)
    for _, cells in rows:
        if _cell(cells, kind) in {"category", "modifiedcategory"}:  # chapters and blocks carry no code
            yield icd_tables.normalise("icd10", _cell(cells, ten)), _cell(cells, eleven)


def map_links(path: Path, codes10: set[str], codes11: set[str]) -> tuple[list[list[str]], dict[str, int]]:
    """Links (icd10, icd11) of the WHO one-category map between codes both lists hold."""
    header, rows = read_rows(path, member=MAP_MEMBER)
    counts = dict.fromkeys(
        ("categories", "icd10_not_in_list", "no_icd11_code", "cluster", "icd11_not_in_list"), 0
    )
    links: set[tuple[str, str]] = set()
    for code10, raw11 in _who_pairs(header, rows, path.name):
        counts["categories"] += 1
        if code10 not in codes10:
            counts["icd10_not_in_list"] += 1
        elif not raw11:
            counts["no_icd11_code"] += 1
        elif icd_tables.normalise("icd11", raw11) is None:
            counts["cluster"] += 1  # several codes joined (post-coordination): not one stem code
        elif raw11 not in codes11:
            counts["icd11_not_in_list"] += 1
        else:
            links.add((str(code10), raw11))
    counts["links"] = len(links)
    counts["icd10_codes"] = len(codes10)
    counts["icd10_codes_with_a_link"] = len({a for a, _ in links})
    return [list(link) for link in sorted(links)], counts


def _pairs(
    header: list[str], rows: list[tuple[int, list[str]]], label: str, names: dict[str, str] | None
) -> tuple[list[list[str]], dict[str, int]]:
    """Every link of a map source between two codes that are codes by form: the WHO one-category
    map, or (with ``names``) a list with one ICD-10 and one ICD-11 column."""
    counts = dict.fromkeys(("rows", "not_a_code", "no_icd11_code", "cluster"), 0)
    if names is None:
        found: Iterable[tuple[str | None, str]] = _who_pairs(header, rows, label)
    else:
        if not {"icd10", "icd11"} <= set(names):
            raise SourceError("the columns need icd10=<column> and icd11=<column>")
        ten, eleven = _column(header, names["icd10"], label), _column(header, names["icd11"], label)
        found = ((icd_tables.normalise("icd10", _cell(c, ten)), _cell(c, eleven)) for _, c in rows)
    pairs: set[tuple[str, str]] = set()
    for code10, raw11 in found:
        counts["rows"] += 1
        code11 = icd_tables.normalise("icd11", raw11)
        if code10 is None:
            counts["not_a_code"] += 1
        elif not raw11:
            counts["no_icd11_code"] += 1
        elif code11 is None or code11[0] in NOT_STEM:
            counts["cluster"] += 1
        else:
            pairs.add((code10, code11))
    counts["kept"] = len(pairs)
    if not pairs:
        raise SourceError(f"{label}: no link between two codes found")
    return [list(pair) for pair in sorted(pairs)], counts


# ---- side


def side_list(path: Path) -> list[list[str]]:
    """The side list (:data:`SIDE_COLUMNS`) from the derived research list: the three-character
    ICD-10 categories whose codes name a side in the US clinical modification, with the tier and the
    two counts. Columns that came from other sources (titles, an ICD-11 code) are left behind."""
    header, rows = read_rows(path)
    label = path.name
    at = [_column(header, name, label) for name in ("icd10_cat3", "tier", "cm_codes", "cm_codes_naming_side")]
    out: dict[str, list[str]] = {}
    for line, cells in rows:
        category, tier, total, naming = (_cell(cells, i) for i in at)
        good = (
            _CATEGORY10.match(category)
            and tier in TIERS
            and total.isdigit()
            and naming.isdigit()
            and 0 < int(naming) <= int(total)
            and category not in out
        )
        if not good:
            raise SourceError(f"{label}:{line}: not a row of the side list")
        out[category] = [category, tier, total, naming]
    return [out[c] for c in sorted(out)]


def side_categories(path: Path, tiers: str) -> set[str]:
    return {row["icd10_category"] for row in read_list(path, SIDE_COLUMNS) if row["tier"] in tiers}


def side_by_map(links: list[list[str]], side10: set[str], codes11: set[str]) -> set[str]:
    """The ICD-11 codes that ask for a side, carried over the map: a code does when every ICD-10 code
    linked to it does, or when that holds for its whole four-character category (so that the category
    and its other subdivisions follow the ones the map names)."""
    own: dict[str, set[str]] = {}
    family: dict[str, set[str]] = {}
    for code10, code11 in links:
        own.setdefault(code11, set()).add(code10)
        family.setdefault(code11.split(".")[0], set()).update({code10})
    sided = {code for code, linked in own.items() if linked <= side10}
    whole = {stem for stem, linked in family.items() if linked <= side10}
    return sided | {code for code in codes11 if code.split(".")[0] in whole}


# ---- writing a table directory


def chapter_of(system: str, code: str) -> str | None:
    if system == "icd11":
        return _CHAPTERS11.get(code[0])
    category = code[:3]
    return next((ch for first, last, ch in _CHAPTERS10 if first <= category <= last), None)


def _flag(value: str | None) -> str | None:
    if value is None or value == "":
        return None
    low = value.lower()
    if low in {"1", "true", "evet", "yes"}:
        return "1"
    if low in {"0", "false", "hayır", "hayir", "no"}:
        return "0"
    return "?"


def table_rows(system: str, listed: Iterable[tuple[str, dict[str, str]]]) -> list[list[str]]:
    """Rows in the table's columns from (where, row) pairs of a list. What a list leaves out is
    derived: the parent is the code before the dot when the list holds it, a leaf is a code no other
    row names as its parent, and the chapter follows the code's first characters."""
    seen: dict[str, dict[str, str]] = {}
    for where, row in listed:
        code = icd_tables.normalise(system, row.get("code", ""))
        if code is None:
            raise SourceError(f"{where}: not a code of {system}")
        if code in seen:
            raise SourceError(f"{where}: the code is listed twice")
        title_tr, title_en = row.get("title_tr", ""), row.get("title_en", "")
        if "\t" in title_tr + title_en or not (title_tr or title_en):
            raise SourceError(f"{where}: no usable title")
        parent = row.get("parent", "")
        if parent and icd_tables.normalise(system, parent) is None:
            raise SourceError(f"{where}: the parent is not a code of {system}")
        leaf, side = _flag(row.get("is_leaf")), _flag(row.get("needs_side"))
        chapter = row.get("chapter") or chapter_of(system, code)
        if "?" in {leaf, side} or not chapter:
            raise SourceError(f"{where}: is_leaf, needs_side or chapter cannot be read")
        seen[code] = {
            "title_tr": title_tr,
            "title_en": title_en,
            "parent": icd_tables.normalise(system, parent) or "",
            "leaf": leaf or "",
            "chapter": chapter,
            "side": side or "0",
            "explicit_parent": "1" if "parent" in row else "",
        }
    for code, row in seen.items():
        if not row["explicit_parent"] and "." in code and code.split(".")[0] in seen:
            row["parent"] = code.split(".")[0]
    parents = {row["parent"] for row in seen.values() if row["parent"]}
    out = []
    for code in sorted(seen):
        row = seen[code]
        leaf = "0" if code in parents else (row["leaf"] or "1")
        out.append([code, row["title_tr"], row["title_en"], row["parent"], leaf, row["chapter"], row["side"]])
    return out


def _put(path: Path, header: tuple[str, ...], rows: list[list[str]]) -> dict[str, object]:
    path.write_text(_tsv(header, rows), encoding="utf-8")
    return {"file": path.name, "sha256": icd_tables.sha256_file(path), "rows": len(rows)}


def build_directory(
    out: Path,
    *,
    tables: dict[str, list[list[str]]],
    links: list[list[str]] | None,
    editions: dict[str, str],
    sources: dict[str, str],
    attachments: dict[str, bytes] | None = None,
    synthetic: bool = False,
) -> icd_tables.IcdTables:
    """Write the tables, the manifest and the attachments into ``out`` and load the result as the
    service will. ``tables`` holds rows in the table's columns per system (``icd11`` always, ``icd10``
    when there is one). Built beside the target and moved in last, so a failed build leaves nothing
    half done."""
    if "icd11" not in tables or (links is not None and "icd10" not in tables):
        raise SourceError("a table directory needs the ICD-11 list, and a map needs the ICD-10 list")
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        work = Path(tmp)
        specs: dict[str, object] = {}
        for system in SYSTEMS:
            if system not in tables:
                continue
            spec = _put(work / FILES[system], COLUMNS, tables[system])
            specs[system] = {
                "file": spec["file"],
                "edition": editions[system],
                "source": sources[system],
                "sha256": spec["sha256"],
                "rows": spec["rows"],
                "symptom_chapters": SYMPTOM_CHAPTERS[system],
            }
        if links is not None:
            specs["map_10_11"] = _put(work / FILES["map_10_11"], MAP_COLUMNS, links)
        manifest: dict[str, object] = {"format": 1, "synthetic": bool(synthetic), "tables": specs}
        attached = []
        for name, data in (attachments or {}).items():
            taken = {MANIFEST, *FILES.values()}
            if _ATTACHMENT.match(name) is None or name in taken or (work / name).exists():
                raise SourceError(f"{Path(name).name}: an attachment needs a name of its own")
            (work / name).write_bytes(data)
            attached.append({"file": name, "sha256": hashlib.sha256(data).hexdigest()})
        if attached:
            manifest["attachments"] = attached
        (work / MANIFEST).write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        try:
            icd_tables.load(work)
        except icd_tables.IcdTableError as exc:
            raise SourceError(f"the built tables do not load ({exc})") from None
        for path in sorted(work.iterdir(), key=lambda p: p.name == MANIFEST):
            path.replace(out / path.name)
    return icd_tables.load(out)


def attachments(directory: Path) -> int:
    """How many attached files the manifest names; raises when one is missing or was changed."""
    listed = json.loads((directory / MANIFEST).read_text(encoding="utf-8")).get("attachments", [])
    for item in listed:
        path = directory / Path(str(item["file"])).name
        if not path.is_file() or icd_tables.sha256_file(path) != item["sha256"]:
            raise SourceError(f"{path.name}: the attachment is missing or not the one the manifest names")
    return len(listed)


def report(directory: Path) -> str:
    """Counts, editions and the manifest hash of a table directory; never a title."""
    tables = icd_tables.load(directory)
    attached = attachments(directory)
    links = sum(len(targets) for _, targets in tables.map_items())
    codes = "".join(
        f"{system}: {tables.rows(system)} codes ({tables.editions[system]})\n"
        if system in tables.systems
        else f"{system}: none\n"
        for system in SYSTEMS
    )
    return (
        f"{codes}map: {links} links\nattachments: {attached}\n"
        f"synthetic: {str(tables.synthetic).lower()}\nmanifest sha256: {tables.digest}"
    )


# ---- parts: what the admin panel uploads and replaces


@dataclass(frozen=True)
class Statement:
    """Where a list comes from and under which terms; recorded with every table built from it."""

    publisher: str
    release: str
    licence: str  # the licence, or the text of the permission
    supplied_by: str  # one of SUPPLIER_ROLES: a role, never a person

    def checked(self) -> Statement:
        limits = {"publisher": 200, "release": 400, "licence": 1000}
        values = {name: " ".join(str(getattr(self, name)).split()) for name in limits}
        for name, limit in limits.items():
            value = values[name]
            if not value or len(value) > limit or not all(ch.isprintable() for ch in value):
                raise SourceError(f"the source statement needs {name} (one line, at most {limit} characters)")
        if self.supplied_by not in SUPPLIER_ROLES:
            raise SourceError("the source statement names who supplied the list as a role")
        return Statement(supplied_by=self.supplied_by, **values)

    def as_dict(self) -> dict[str, str]:
        return {
            "publisher": self.publisher,
            "release": self.release,
            "licence": self.licence,
            "supplied_by": self.supplied_by,
        }

    def text(self) -> str:
        return (
            f"{self.publisher}; {self.release}; licence or permission: {self.licence}; "
            f"supplied by: {self.supplied_by}"
        )


@dataclass(frozen=True)
class Part:
    """One part of a table directory, in this importer's list form."""

    kind: str  # icd10 | icd11 | map
    rows: list[list[str]]  # LIST10 rows, LIST11 rows, or (icd10, icd11) links
    statement: Statement
    edition: str = ""  # of a code list; a map has none
    counts: dict[str, int] = field(default_factory=dict)
    source_sha256: str = ""
    extra: dict[str, bytes] = field(default_factory=dict)  # files that travel with the part

    def record(self) -> dict[str, Any]:
        return {
            "edition": self.edition,
            "statement": self.statement.as_dict(),
            "counts": dict(self.counts),
            "source_sha256": self.source_sha256,
            "rows": len(self.rows),
            "extra": sorted(self.extra),
        }


def _edition(text: str) -> str:
    edition = " ".join(text.split())
    if not edition or len(edition) > 120 or not all(ch.isprintable() for ch in edition):
        raise SourceError("the edition name is needed (one line, at most 120 characters)")
    return edition


def _counts(counts: dict[str, Any]) -> dict[str, int]:
    return {key: value for key, value in counts.items() if type(value) is int}


def icd10_part(
    data: bytes,
    name: str,
    *,
    columns: str | dict[str, str],
    edition: str,
    statement: Statement,
    encoding: str = "utf-8-sig",
) -> Part:
    """An ICD-10 list (xlsx, csv or tsv in any layout; ``columns`` names its code and title columns), or
    a JSON export (:func:`json_rows`; its columns are known). An export's side and notifiable marks
    travel with the list (:data:`MARKS_FILE`): a code marked with a side asks for one."""
    statement, edition = statement.checked(), _edition(edition)
    marks: dict[str, bytes] = {}
    if _is_json(name):
        header, rows = json_rows(data, name, "icd10")
        columns = {"code": "code", "title_tr": "title_tr"}
        if "needs_side" in header:
            kept = {}
            for _, cells in rows:
                code = icd_tables.normalise("icd10", cells[0])
                if code is not None:
                    kept[code] = [code, cells[2], cells[3]]
            marks[MARKS_FILE] = _tsv(MARKS_COLUMNS, (kept[c] for c in sorted(kept))).encode()
    else:
        header, rows = rows_of(data, name, encoding=encoding)
    listed, counts = _icd10_rows(header, rows, Path(name).name, columns_of(columns))
    return Part("icd10", listed, statement, edition, _counts(counts), hashlib.sha256(data).hexdigest(), marks)


def icd11_part(
    data: bytes,
    name: str,
    *,
    statement: Statement,
    edition: str = "",
    columns: str | dict[str, str] | None = None,
    encoding: str = "utf-8-sig",
) -> Part:
    """An ICD-11 list: a WHO simple tabulation (zip or xlsx) as published, or, with ``columns``, a
    one-row-per-code list that names its code, title and URI columns."""
    statement = statement.checked()
    names = columns_of(columns) if columns else {}
    label = Path(name).name
    if _is_json(name):
        header, rows = json_rows(data, name, "icd11")
        listed, counts = _icd11_plain(
            header, rows, label, {"code": "code", "title_en": "title_en", "uri": "uri"}
        )
    elif names:
        header, rows = rows_of(data, name, encoding=encoding)
        listed, counts = _icd11_plain(header, rows, label, names)
    else:
        header, rows = rows_of(data, name, member="SimpleTabulation", encoding=encoding)
        listed, counts = _icd11_rows(header, rows, label)
        if not listed:
            raise SourceError(f"{label}: no ICD-11 stem code found")
    release = str(counts.get("release") or "")
    edition = _edition(edition or (f"ICD-11 MMS ({release})" if release else ""))
    return Part("icd11", listed, statement, edition, _counts(counts), hashlib.sha256(data).hexdigest())


def map_part(
    data: bytes,
    name: str,
    *,
    statement: Statement,
    columns: str | dict[str, str] | None = None,
    encoding: str = "utf-8-sig",
) -> Part:
    """The ICD-10 to ICD-11 map: WHO's ``mapping.zip`` (or its one-category file) as published, or,
    with ``columns``, a list with one ICD-10 and one ICD-11 column."""
    statement = statement.checked()
    names = columns_of(columns) if columns else None
    terms: dict[str, bytes] = {}
    if _is_json(name):
        header, rows = json_rows(data, name, "map")
        names = {"icd10": "icd10", "icd11": "icd11"}
        terms[MAP_TERMS_FILE] = _tsv(MAP_TERMS_COLUMNS, (cells for _, cells in rows)).encode()
    else:
        header, rows = rows_of(data, name, member="" if names else MAP_MEMBER, encoding=encoding)
    pairs, counts = _pairs(header, rows, Path(name).name, names)
    return Part("map", pairs, statement, "", counts, hashlib.sha256(data).hexdigest(), terms)


def who_map_statement() -> Statement:
    return Statement(
        publisher="World Health Organization",
        release="ICD-11 mapping tables 2026-01 (10To11MapToOneCategory)",
        licence=(
            "no licence text in the file; section 1.2.4 of the ICD-11 licence leaves maps to a "
            "separate written agreement with WHO, so each installation fetches its own copy "
            f"({WHO_FILES['map']['url']}, sha256 {WHO_FILES['map']['sha256']})"
        ),
        supplied_by="publisher",
    )


def builtin_part(directory: Path) -> Part:
    """The committed WHO ICD-11 list (Turkish titles) with its notice and licence copy."""
    listed, record = who11(directory)
    extra = {}
    for name in ("NOTICE.md", "icd11-license.pdf"):
        try:
            extra[name] = (directory / name).read_bytes()
        except OSError:
            raise SourceError(f"{directory.name}/{name}: cannot be read") from None
    statement = Statement(
        publisher=str(record["publisher"]),
        release=(
            f"{record['work']}; release {record['release']}; {record['url']}; fetched {record['fetched']}"
        ),
        licence=str(record["licence"]),
        supplied_by="publisher",
    ).checked()
    return Part(
        "icd11",
        [[row[k] for k in LIST11] for row in listed],
        statement,
        "ICD-11 MMS 2026-01 (WHO, Türkçe)",
        _counts(record.get("counts", {})),
        str(record["source_sha256"]),
        extra,
    )


_ADDITIONS11 = (
    "titles and codes unchanged, URIs in icd11_uri.tsv; the columns parent, is_leaf, chapter and "
    "needs_side are additions that do not originate from WHO"
)


def compose(
    out: Path,
    *,
    icd11: Part,
    icd10: Part | None = None,
    links: Part | None = None,
    side: set[str] | None = None,
    side_tiers: str = "",
    side_review: str = "",
    permission: str | None = None,
    sources: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Write a table directory from its parts and return what the panel shows about it: row counts,
    how much of the ICD-10 list the map covers, what was left out, and the manifest hash.

    ``side`` holds the ICD-10 categories that ask for a side; ``side_review`` says where their review
    is on record (marks applied without one leave the tables test-only). ``permission`` is the
    command line's separate record of the ICD-10 permission: when it is given and empty the tables
    are test-only. ``sources`` overrides the manifest's source text per system (the command line
    writes its own)."""
    if icd11.kind != "icd11" or (icd10 and icd10.kind != "icd10") or (links and links.kind != "map"):
        raise SourceError("a part is not of the kind it is used as")
    side = side or set()
    list11 = [dict(zip(LIST11, row, strict=True)) for row in icd11.rows]
    codes11 = {row["code"] for row in list11}
    rows10 = icd10.rows if icd10 else []
    codes10 = {row[0] for row in rows10}
    kept: list[list[str]] | None = None
    left = {"icd10_not_in_list": 0, "icd11_not_in_list": 0}
    if links is not None and icd10 is not None:
        kept = []
        for code10, code11 in links.rows:
            if code10 not in codes10:
                left["icd10_not_in_list"] += 1
            elif code11 not in codes11:
                left["icd11_not_in_list"] += 1
            else:
                kept.append([code10, code11])
    marked = set()
    if icd10 is not None and MARKS_FILE in icd10.extra:
        listed_marks = _listed(icd10.extra[MARKS_FILE].decode(), MARKS_COLUMNS, MARKS_FILE)
        marked = {row["code"] for row in listed_marks if row["needs_side"] == "1"}
    side10 = {code for code in codes10 if code[:3] in side or code in marked}
    side11 = side_by_map(kept or [], side10, codes11)
    unreviewed = bool(side10 or side11) and not side_review.strip()
    synthetic = unreviewed or (permission is not None and not permission.strip())

    text = dict(sources or {})
    if icd10 is not None and "icd10" not in text:
        text["icd10"] = icd10.statement.text()
        if side_tiers:
            text["icd10"] += f"; side marks: tiers {side_tiers}, " + (
                f"review: {side_review.strip()}" if side_review.strip() else "no clinician review on record"
            )
    text.setdefault("icd11", f"{icd11.statement.text()}; {_ADDITIONS11}")

    tables = {
        "icd11": table_rows(
            "icd11",
            (
                (f"icd11 list:{n}", {**row, "needs_side": "1" if row["code"] in side11 else "0"})
                for n, row in enumerate(list11, start=2)
            ),
        )
    }
    editions = {"icd11": icd11.edition}
    if icd10 is not None:
        tables["icd10"] = table_rows(
            "icd10",
            (
                (
                    f"icd10 list:{n}",
                    {
                        "code": row[0],
                        "title_tr": row[1],
                        "title_en": row[2],
                        "needs_side": "1" if row[0] in side10 else "0",
                    },
                )
                for n, row in enumerate(rows10, start=2)
            ),
        )
        editions["icd10"] = icd10.edition
    parts = {p.kind: p for p in (icd10, icd11, links) if p is not None}
    attached: dict[str, bytes] = {
        URI_FILE: _tsv(URI_COLUMNS, ([row["code"], row["uri"]] for row in list11)).encode(),
        **icd11.extra,
        **(icd10.extra if icd10 is not None else {}),
        **(links.extra if links is not None else {}),
    }
    if links is not None:
        attached[PAIRS_FILE] = _tsv(MAP_COLUMNS, links.rows).encode()
    attached[PARTS_FILE] = (
        json.dumps({kind: part.record() for kind, part in parts.items()}, ensure_ascii=False, indent=2) + "\n"
    ).encode()
    loaded = build_directory(
        out,
        tables=tables,
        links=kept,
        editions=editions,
        sources=text,
        attachments=attached,
        synthetic=synthetic,
    )
    with_link = len({a for a, _ in kept}) if kept is not None else 0
    return {
        "manifest_sha256": loaded.digest,
        "synthetic": loaded.synthetic,
        "editions": dict(loaded.editions),
        "rows": {system: loaded.rows(system) for system in loaded.systems},
        "map": None
        if links is None
        else {
            "pairs": len(links.rows),
            "links": len(kept) if kept is not None else 0,
            "icd10_codes": len(codes10),
            "icd10_codes_with_a_link": with_link,
            "coverage": round(with_link / len(codes10), 4) if codes10 else None,
            **left,
        },
        "needs_side": {"icd10": len(side10), "icd11": len(side11)},
        "side_review": side_review.strip() if (side10 or side11) else "",
        "parts": {
            kind: {k: v for k, v in part.record().items() if k != "extra"} for kind, part in parts.items()
        },
    }


def parts_of(directory: Path) -> dict[str, Part]:
    """The parts a directory written by :func:`compose` was built from."""
    try:
        record = json.loads((directory / PARTS_FILE).read_text(encoding="utf-8"))
        manifest = json.loads((directory / MANIFEST).read_text(encoding="utf-8"))
        loaded = icd_tables.load(directory)
    except (OSError, ValueError, icd_tables.IcdTableError):
        raise SourceError("the table directory was not written by this importer") from None
    attachments(directory)
    out: dict[str, Part] = {}
    try:
        for kind, item in record.items():
            statement = Statement(**item["statement"])
            if kind in SYSTEMS:
                entries = loaded.entries(kind)
                if kind == "icd10":
                    rows = [[e.code, e.title_tr, e.title_en] for e in entries]
                else:
                    rows = [[e.code, e.title_tr, e.title_en, e.parent, e.chapter, e.uri] for e in entries]
            elif kind == "map":
                rows = [
                    [row["icd10"], row["icd11"]] for row in read_list(directory / PAIRS_FILE, MAP_COLUMNS)
                ]
            else:
                raise KeyError(kind)
            extra = {name: (directory / Path(name).name).read_bytes() for name in item.get("extra", [])}
            listed = {a["file"] for a in manifest.get("attachments", [])}
            if not set(extra) <= listed:
                raise KeyError("extra")
            out[kind] = Part(
                kind, rows, statement, item["edition"], _counts(item["counts"]), item["source_sha256"], extra
            )
    except (KeyError, TypeError, OSError):
        raise SourceError("the table directory was not written by this importer") from None
    if "icd11" not in out:
        raise SourceError("the table directory was not written by this importer")
    return out
