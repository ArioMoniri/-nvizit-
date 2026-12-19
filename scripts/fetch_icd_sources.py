#!/usr/bin/env python3
"""Turn published ICD source files into the table directory the suggestion lane reads.

``knowledge/codes/SOURCES.md`` says which file comes from where and under which terms. In short:
the WHO ICD-11 list (Turkish) is in this repository; the ICD-10 list with Turkish titles is supplied
by the hospital at install time; the WHO ICD-10 to ICD-11 map is fetched from WHO, never committed.

One command builds everything (it works offline when ``--map`` names a local file or is left out)::

    uv run python scripts/fetch_icd_sources.py tables \\
        --icd10 <the hospital's ICD-10 export: xlsx, csv or tsv> \\
        --columns10 code=<their code column>,title_tr=<their title column> \\
        --edition10 "<edition>" --source10 "<publisher, release, URL, date fetched, licence>" \\
        --map <mapping.zip from WHO> --out <table directory>

The single steps, for a look at what each source gives::

    fetch_icd_sources.py icd11 --source SimpleTabulation-ICD-11-MMS-tr.zip --out <directory>
    fetch_icd_sources.py icd10 --source <export> --columns code=KOD,title_tr=TANIM --out icd10.list.tsv
    fetch_icd_sources.py map   --source mapping.zip --icd10 icd10.list.tsv --icd11 icd11.list.tsv \\
        --out map.tsv
    fetch_icd_sources.py side  --source <derived list> --out side_relevant_icd10.tsv

``--download DIR`` in place of ``--source`` fetches the WHO file from its official address into a new
directory under DIR and refuses it when the sha256 is not the pinned one. A downloaded file is data:
it is unzipped in memory and parsed, never executed. Titles are copied as published (leading outline
dashes, zero-width marks and surrounding blanks removed); nothing is translated here. It prints counts,
never a title.
Exit 2 when a source cannot be used.
"""

from __future__ import annotations

import argparse
import csv
import datetime as dt
import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import urllib.request
import zipfile
from collections.abc import Iterator
from pathlib import Path
from xml.etree import ElementTree  # noqa: S405 - guarded: a document with a DTD or an entity is refused

from onvizit_protocols import icd_tables

ROOT = Path(__file__).resolve().parents[1]
BUILD = Path(__file__).resolve().with_name("build_icd_tables.py")
CODES = ROOT / "knowledge" / "codes"
WHO11 = CODES / "who-icd11-mms-2026-01"  # the committed ICD-11 list, its source record and licence
SIDE = CODES / "side" / "side_relevant_icd10.tsv"

LICENCE11 = "CC BY-ND 3.0 IGO (https://icd.who.int/en/docs/icd11-license.pdf)"
# The WHO release files this script knows, with the sha256 they had when they were reviewed.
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
MAX_BYTES = 256 << 20  # of a download and of one unzipped member
MAP_MEMBER = "10To11MapToOneCategory"
# Chapters of the ICD-11 file that hold no stem code: V (functioning assessment), X (extension codes).
NOT_STEM = frozenset({"V", "X"})
LIST11 = ("code", "title_tr", "title_en", "parent", "chapter", "uri")
LIST10 = ("code", "title_tr", "title_en")
SIDE_COLUMNS = ("icd10_category", "tier", "cm_codes", "cm_codes_naming_side")
TIERS = {"A": "asked", "B": "optional"}
URI_FILE = "icd11_uri.tsv"

_MAIN = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
_CELL_REF = re.compile(r"^([A-Z]{1,3})[0-9]+$")
_SHEET = re.compile(r"^xl/worksheets/sheet([0-9]+)\.xml$")
_OUTLINE = re.compile(r"^(?:-\s+)+")
_CATEGORY10 = re.compile(r"^[A-Z][0-9]{2}$")


class SourceError(Exception):
    """A source file cannot be used; the message names a file and a line, never a title."""


# ---- reading


def _checked(data: bytes, name: str) -> bytes:
    if b"<!DOCTYPE" in data or b"<!ENTITY" in data:
        raise SourceError(f"{name}: a spreadsheet with a document type or entity declaration is refused")
    return data


def _member(archive: zipfile.ZipFile, name: str, label: str) -> bytes:
    info = archive.getinfo(name)
    if info.file_size > MAX_BYTES:
        raise SourceError(f"{label}: {name} is larger than this script reads")
    return archive.read(info)


def _events(data: bytes) -> Iterator[ElementTree.Element]:
    for _, element in ElementTree.iterparse(io.BytesIO(data)):  # noqa: S314 - see _checked
        yield element


def xlsx_rows(data: bytes, label: str) -> Iterator[list[str]]:
    """The rows of the first sheet of a workbook as text cells (formula cells read as empty)."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as book:
            names = book.namelist()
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
    except (zipfile.BadZipFile, KeyError, ElementTree.ParseError):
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
        raise SourceError(
            f"{label}: not {encoding} text; name the encoding with --encoding (for example cp1254)"
        ) from None
    if delimiter is None:
        first = text.split("\n", 1)[0]
        delimiter = max("\t;,", key=first.count)
    quoting = csv.QUOTE_NONE if delimiter == "\t" else csv.QUOTE_MINIMAL
    try:
        yield from csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, quoting=quoting)
    except csv.Error:
        raise SourceError(f"{label}: not a readable delimited list") from None


def read_rows(
    path: Path, *, member: str = "", encoding: str = "utf-8-sig"
) -> tuple[list[str], list[tuple[int, list[str]]]]:
    """(header, [(line number, cells)]) of an xlsx, csv, tsv or txt list, or of the member of a zip
    whose name starts with ``member`` (the xlsx when both forms are in the zip). Cells are stripped."""
    label = path.name
    try:
        data = path.read_bytes()
    except OSError:
        raise SourceError(f"{label}: cannot be read") from None
    suffix = path.suffix.lower()
    if suffix == ".zip":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                wanted = sorted(
                    (not n.lower().endswith(".xlsx"), n)
                    for n in archive.namelist()
                    if Path(n).name.startswith(member) and n.lower().endswith((".xlsx", ".txt"))
                )
                if not wanted:
                    raise SourceError(f"{label}: no {member or 'list'} file in the zip")
                name = wanted[0][1]
                data = _member(archive, name, label)
        except zipfile.BadZipFile:
            raise SourceError(f"{label}: not a readable zip") from None
        suffix = Path(name).suffix.lower()
        label = f"{label}/{Path(name).name}"
    if suffix == ".xlsx":
        rows: Iterator[list[str]] = xlsx_rows(data, label)
    elif suffix in {".csv", ".tsv", ".tab", ".txt"}:
        rows = _text_rows(data, label, encoding, "\t" if suffix in {".tsv", ".tab"} else None)
    else:
        raise SourceError(f"{label}: save the list as xlsx, csv or tsv")
    numbered = [(n, [c.strip() for c in cells]) for n, cells in enumerate(rows, start=1)]
    numbered = [(n, cells) for n, cells in numbered if any(cells)]
    if not numbered:
        raise SourceError(f"{label}: empty")
    return numbered[0][1], numbered[1:]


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
    return title


def _write(path: Path, header: tuple[str, ...], rows: list[list[str]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join("\t".join(r) + "\n" for r in [list(header), *rows]), encoding="utf-8")


def _read_list(path: Path, header: tuple[str, ...]) -> list[dict[str, str]]:
    """One of this script's own lists (tab-separated, the given header)."""
    try:
        lines = path.read_text(encoding="utf-8").split("\n")
    except (OSError, UnicodeDecodeError):
        raise SourceError(f"{path.name}: cannot be read") from None
    if tuple(lines[0].split("\t")) != header:
        raise SourceError(f"{path.name}: not a list written by this script")
    return [dict(zip(header, line.split("\t"), strict=True)) for line in lines[1:] if line]


def download(kind: str, directory: Path) -> Path:
    """Fetch a WHO release file into a new directory under ``directory``; refuse another sha256."""
    spec = WHO_FILES[kind]
    target = directory / spec["directory"]
    if target.exists():
        raise SourceError(f"{target}: exists already; downloads go into a new directory")
    request = urllib.request.Request(spec["url"], headers={"User-Agent": "icd-table-builder"})  # noqa: S310
    try:
        with urllib.request.urlopen(request, timeout=120) as response:  # noqa: S310 - a fixed https address
            data = response.read(MAX_BYTES + 1)
    except OSError as exc:
        raise SourceError(f"{spec['url']}: download failed ({type(exc).__name__})") from None
    digest = hashlib.sha256(data).hexdigest()
    if len(data) > MAX_BYTES or digest != spec["sha256"]:
        raise SourceError(
            f"{spec['url']}: sha256 {digest} is not the reviewed one; WHO changed the file. "
            "Nothing was kept: review the new file and its licence before using it"
        )
    target.mkdir(parents=True)
    path = target / spec["url"].rsplit("/", 1)[1]
    path.write_bytes(data)
    return path


def _source(args: argparse.Namespace, kind: str) -> Path:
    if getattr(args, "download", None):
        path = download(kind, Path(args.download))
        print(f"downloaded: {path.name} sha256 {WHO_FILES[kind]['sha256']}")
        return path
    if not args.source:
        raise SourceError("give --source FILE or --download DIR")
    return Path(args.source)


# ---- ICD-11


def icd11_list(path: Path) -> tuple[list[list[str]], dict[str, object]]:
    """Rows (:data:`LIST11`) of the stem codes of a WHO ICD-11 MMS simple tabulation, and its counts.

    A translated file has the columns ``Title`` and ``TitleEN``; the English file only ``Title``. A
    Turkish title that is empty or letter for letter the English one is left empty (the English title
    is then the one shown): that is the mark of "no separate Turkish title". The URI kept is the
    linearization URI, which every category has (residual categories have no foundation URI).
    """
    header, rows = read_rows(path, member="SimpleTabulation")
    label = path.name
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
        if not uri.startswith("http://id.who.int/icd/") or "\t" in uri:
            raise SourceError(f"{where}: no linearization URI")
        if code in kept:
            raise SourceError(f"{where}: the code is listed twice")
        if at["en"] is not None and not turkish:
            counts["no_turkish"] += 1
        elif turkish == english:
            counts["same_as_english"] += 1
            turkish = ""
        kept[code] = [code, turkish, english, "", chapter, uri]
    for code, row in kept.items():
        # The parent is the next shorter code the list holds: NC72.3Z → NC72.3 → NC72.
        candidates = [code[:-1]] if "." in code and len(code.split(".")[1]) > 1 else []
        candidates.append(code.split(".")[0])
        row[3] = next((c for c in candidates if c != code and c in kept), "")
    counts["kept"] = len(kept)
    return [kept[code] for code in sorted(kept)], {"release": stamp, **counts}


def cmd_icd11(args: argparse.Namespace) -> None:
    path = _source(args, "icd11")
    rows, counts = icd11_list(path)
    out = Path(args.out)
    _write(out / "icd11.list.tsv", LIST11, rows)
    spec = WHO_FILES["icd11"]
    record = {
        "publisher": "World Health Organization",
        "work": "ICD-11 for Mortality and Morbidity Statistics (MMS), Turkish titles",
        "release": counts["release"],
        "url": spec["url"],
        "source_file": path.name,
        "source_sha256": icd_tables.sha256_file(path),
        "source_sha256_reviewed": icd_tables.sha256_file(path) == spec["sha256"],
        "fetched": args.fetched or dt.datetime.now(dt.UTC).date().isoformat(),
        "licence": LICENCE11,
        "list": {"file": "icd11.list.tsv", "sha256": icd_tables.sha256_file(out / "icd11.list.tsv")},
        "counts": {k: v for k, v in counts.items() if k != "release"},
    }
    (out / "SOURCE.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print("\n".join(f"{key}: {value}" for key, value in counts.items()))


def who11() -> tuple[list[dict[str, str]], dict[str, object]]:
    """The committed ICD-11 list, after checking it against its source record."""
    try:
        record = json.loads((WHO11 / "SOURCE.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise SourceError(f"{WHO11.name}/SOURCE.json: cannot be read") from None
    path = WHO11 / record["list"]["file"]
    if not path.is_file() or icd_tables.sha256_file(path) != record["list"]["sha256"]:
        raise SourceError(f"{WHO11.name}: the list is not the one its source record names")
    return _read_list(path, LIST11), record


def source11(record: dict[str, object]) -> str:
    return (
        f"{record['publisher']}; {record['work']}; release {record['release']}; {record['url']}; "
        f"fetched {record['fetched']}; licence {record['licence']}; titles and codes unchanged, "
        "URIs in icd11_uri.tsv; the columns parent, is_leaf, chapter and needs_side are additions "
        "that do not originate from WHO"
    )


# ---- ICD-10


def icd10_list(path: Path, columns: str, encoding: str) -> tuple[list[list[str]], dict[str, int]]:
    """Rows (:data:`LIST10`) of an ICD-10 list in any layout. ``columns`` maps ours=theirs."""
    names = dict(part.split("=", 1) for part in columns.split(",") if "=" in part)
    if "code" not in names or not {"title_tr", "title_en"} & set(names):
        raise SourceError("--columns needs code=<column> and title_tr=<column> (or title_en=<column>)")
    header, rows = read_rows(path, encoding=encoding)
    label = path.name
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
        raise SourceError(f"{label}: no ICD-10 code found; check --columns")
    return [kept[code] for code in sorted(kept)], counts


def cmd_icd10(args: argparse.Namespace) -> None:
    rows, counts = icd10_list(Path(args.source), args.columns, args.encoding)
    _write(Path(args.out), LIST10, rows)
    print("\n".join(f"{key}: {value}" for key, value in counts.items()))


# ---- the map


def map_links(path: Path, codes10: set[str], codes11: set[str]) -> tuple[list[list[str]], dict[str, int]]:
    """Links (icd10, icd11) of the WHO one-category map between codes both lists hold."""
    header, rows = read_rows(path, member=MAP_MEMBER)
    label = path.name
    kind = _column(header, "10ClassKind", label)
    ten, eleven = _column(header, "icd10Code", label), _column(header, "icd11Code", label)
    counts = dict.fromkeys(
        ("categories", "icd10_not_in_list", "no_icd11_code", "cluster", "icd11_not_in_list"), 0
    )
    links: set[tuple[str, str]] = set()
    for _, cells in rows:
        if _cell(cells, kind) not in {"category", "modifiedcategory"}:
            continue  # chapters and blocks carry no code
        counts["categories"] += 1
        code10 = icd_tables.normalise("icd10", _cell(cells, ten))
        raw11 = _cell(cells, eleven)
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


def cmd_map(args: argparse.Namespace) -> None:
    codes10 = {row["code"] for row in _read_list(Path(args.icd10), LIST10)}
    codes11 = {row["code"] for row in _read_list(Path(args.icd11), LIST11)}
    links, counts = map_links(_source(args, "map"), codes10, codes11)
    _write(Path(args.out), icd_tables.MAP_COLUMNS, links)
    print("\n".join(f"{key}: {value}" for key, value in counts.items()))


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


def cmd_side(args: argparse.Namespace) -> None:
    rows = side_list(Path(args.source))
    _write(Path(args.out), SIDE_COLUMNS, rows)
    for tier, meaning in TIERS.items():
        print(f"tier {tier} ({meaning}): {sum(1 for r in rows if r[1] == tier)}")


def side_categories(path: Path, tiers: str) -> set[str]:
    return {row["icd10_category"] for row in _read_list(path, SIDE_COLUMNS) if row["tier"] in tiers}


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


# ---- everything


def cmd_tables(args: argparse.Namespace) -> None:
    out = Path(args.out)
    if args.icd11:
        rows11, counts11 = icd11_list(Path(args.icd11))
        list11 = [dict(zip(LIST11, row, strict=True)) for row in rows11]
        release = str(counts11["release"]) or Path(args.icd11).name
        if not args.source11:
            raise SourceError("--icd11 needs --source11 (publisher, release, URL, date fetched, licence)")
        text11, edition11 = args.source11, args.edition11 or f"ICD-11 MMS ({release})"
    else:
        list11, record = who11()
        text11, edition11 = source11(record), args.edition11 or "ICD-11 MMS 2026-01 (WHO, Türkçe)"
    rows10, counts10 = icd10_list(Path(args.icd10), args.columns10, args.encoding)
    sided = side_categories(Path(args.side), args.side_tiers) if args.side_tiers else set()
    side10 = {row[0] for row in rows10 if row[0][:3] in sided}
    codes10, codes11 = {row[0] for row in rows10}, {row["code"] for row in list11}
    links: list[list[str]] | None = None
    counts_map: dict[str, int] = {}
    map_path = download("map", Path(args.download_map)) if args.download_map else args.map
    if map_path:
        links, counts_map = map_links(Path(map_path), codes10, codes11)
    side11 = side_by_map(links or [], side10, codes11)
    permission = (args.icd10_permission or "").strip()
    review = (args.side_review or "").strip()
    if review and not args.side_tiers:
        raise SourceError("--side-review names a review of side marks, but --side-tiers asks for none")
    # Side marks hold a suggestion back, so they count as real only with a clinician's review on record.
    unreviewed = bool(args.side_tiers) and not review
    source10 = args.source10 + (f"; permission: {permission}" if permission else "; no permission on record")
    if args.side_tiers:
        source10 += f"; side marks: tiers {args.side_tiers}, " + (
            f"clinician review: {review}" if review else "no clinician review on record"
        )
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        _write(
            work / "icd10.tsv",
            (*LIST10, "needs_side"),
            [[*row, "1" if row[0] in side10 else "0"] for row in rows10],
        )
        _write(
            work / "icd11.tsv",
            (*LIST11[:5], "needs_side"),
            [
                [*(r[k] for k in LIST11[:5]), "1" if r["code"] in side11 else "0"]
                for r in list11
            ],
        )  # fmt: skip
        _write(work / URI_FILE, ("code", "uri"), [[r["code"], r["uri"]] for r in list11])
        command = [
            sys.executable, str(BUILD),
            "--icd10", str(work / "icd10.tsv"), "--icd11", str(work / "icd11.tsv"),
            "--edition10", args.edition10, "--edition11", edition11,
            "--source10", source10, "--source11", text11,
            "--attach", str(work / URI_FILE), "--out", str(out),
        ]  # fmt: skip
        if links is not None:
            _write(work / "map.tsv", icd_tables.MAP_COLUMNS, links)
            command += ["--map", str(work / "map.tsv")]
        if not args.icd11:
            for name in ("NOTICE.md", "icd11-license.pdf"):
                shutil.copyfile(WHO11 / name, work / name)
                command += ["--attach", str(work / name)]
        if not permission or unreviewed:
            command.append("--synthetic")
        done = subprocess.run(command, capture_output=True, text=True, check=False)  # noqa: S603
    if done.returncode != 0:
        raise SourceError(done.stderr.strip() or "the build failed")
    print(done.stdout.strip())
    print("icd10 list: " + ", ".join(f"{k} {v}" for k, v in counts10.items()))
    if counts_map:
        print("map: " + ", ".join(f"{k} {v}" for k, v in counts_map.items()))
        share = counts_map["icd10_codes_with_a_link"] / max(1, counts_map["icd10_codes"])
        print(f"map coverage of the ICD-10 list: {share:.1%}")
    else:
        print("map: none (every suggestion will carry one code)")
    print(f"needs a side: icd10 {len(side10)}, icd11 {len(side11)} (tiers {args.side_tiers or 'none'})")
    if not permission:
        print(
            "marked test-only: no --icd10-permission was given, so the service will not show these "
            "tables to a doctor"
        )
    if unreviewed:
        print(
            "marked test-only: side marks were applied without --side-review, so the service will not "
            "show these tables to a doctor"
        )


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=(__doc__ or "").split("\n\n")[0])
    sub = p.add_subparsers(dest="command", required=True)

    s = sub.add_parser("icd11", help="a WHO ICD-11 MMS simple tabulation → icd11.list.tsv and SOURCE.json")
    s.add_argument("--source", help="SimpleTabulation-ICD-11-MMS-<language>.zip or the xlsx in it")
    s.add_argument("--download", metavar="DIR", help="fetch the reviewed Turkish release under DIR")
    s.add_argument("--fetched", help="the day the file was fetched (YYYY-MM-DD; today when left out)")
    s.add_argument("--out", required=True, help="the directory to write")
    s.set_defaults(run=cmd_icd11)

    s = sub.add_parser("icd10", help="an ICD-10 list in any layout → icd10.list.tsv")
    s.add_argument("--source", required=True, help="the list: xlsx, csv, tsv or txt with a header row")
    s.add_argument("--columns", required=True, help="code=<column>,title_tr=<column>[,title_en=<column>]")
    s.add_argument("--encoding", default="utf-8-sig", help="of a csv, tsv or txt list")
    s.add_argument("--out", required=True)
    s.set_defaults(run=cmd_icd10)

    s = sub.add_parser("map", help="the WHO ICD-10 to ICD-11 map → links between the two lists")
    s.add_argument("--source", help="mapping.zip from WHO, or its 10To11MapToOneCategory file")
    s.add_argument("--download", metavar="DIR", help="fetch the reviewed mapping.zip under DIR")
    s.add_argument("--icd10", required=True, help="icd10.list.tsv of this script")
    s.add_argument("--icd11", required=True, help="icd11.list.tsv of this script")
    s.add_argument("--out", required=True)
    s.set_defaults(run=cmd_map)

    s = sub.add_parser("side", help="the derived side list → the committed form (codes, tier, counts)")
    s.add_argument("--source", required=True)
    s.add_argument("--out", required=True)
    s.set_defaults(run=cmd_side)

    s = sub.add_parser("tables", help="all of it: the lists, the map and the side marks → a table directory")
    s.add_argument("--icd10", required=True, help="the ICD-10 list with Turkish titles (xlsx, csv, tsv)")
    s.add_argument("--columns10", required=True, help="code=<column>,title_tr=<column>[,title_en=<column>]")
    s.add_argument("--encoding", default="utf-8-sig", help="of a csv, tsv or txt ICD-10 list")
    s.add_argument("--edition10", required=True, help="the ICD-10 edition as every stored row names it")
    s.add_argument("--source10", required=True, help="publisher, release, URL, date fetched, licence")
    s.add_argument(
        "--icd10-permission",
        help="where the written permission to use the ICD-10 list is on record; without it the "
        "tables are marked test-only and never reach a doctor",
    )
    s.add_argument("--icd11", help="another WHO simple tabulation in place of the committed list")
    s.add_argument("--edition11", help="the ICD-11 release name (set for the committed list)")
    s.add_argument("--source11", help="needed with --icd11: publisher, release, URL, date fetched, licence")
    s.add_argument("--map", help="mapping.zip from WHO (left out: no map)")
    s.add_argument("--download-map", metavar="DIR", help="fetch the reviewed mapping.zip under DIR")
    s.add_argument("--side", default=str(SIDE), help="the side list (the committed one by default)")
    s.add_argument(
        "--side-tiers",
        default="",
        choices=("A", "AB", ""),
        help="tiers of the side list that ask for a side; none by default, because the list is an "
        "unreviewed derivation and a mark holds a suggestion back when no side is known",
    )
    s.add_argument(
        "--side-review",
        help="where the clinician's review of the side list is on record; side marks applied without "
        "it leave the tables test-only",
    )
    s.add_argument("--out", required=True, help="the table directory to write")
    s.set_defaults(run=cmd_tables)

    args = p.parse_args(argv)
    try:
        args.run(args)
    except (SourceError, icd_tables.IcdTableError) as exc:
        print(f"fetch_icd_sources: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
