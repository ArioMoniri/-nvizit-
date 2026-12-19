#!/usr/bin/env python3
"""Build the offline ICD table directory (``knowledge/codes``) from the owner's code lists.

The licensed ICD-10 and ICD-11 editions are not in this repository. The owner supplies one list per
system (CSV or TSV with a header) and, where the publisher has one, the ICD-10 to ICD-11 map. This
script writes them in the one format :mod:`onvizit_protocols.icd_tables` reads, with a manifest that
pins the edition and the sha256 of every file, then loads the result to prove it is usable.

    uv run python scripts/build_icd_tables.py \\
        --icd10 lists/icd10.csv --columns10 code=KOD,title_tr=TANIM \\
        --icd11 lists/icd11.tsv --map lists/map.csv \\
        --edition10 "<edition>" --edition11 "<release>" --source "<who supplied it, when>" \\
        --out knowledge/codes

    uv run python scripts/build_icd_tables.py --check knowledge/codes

Columns of a list: ``code`` and at least one of ``title_tr`` / ``title_en``; optional ``parent``,
``is_leaf``, ``chapter``, ``needs_side`` (1 when the examination form wants a side with the code).
What a list leaves out is derived: the parent is the code before the dot when the list holds it, a
leaf is a code no other row names as its parent, and the chapter follows the code's first characters.
A map list has the columns ``icd10`` and ``icd11``, one link per row.

``--source10`` / ``--source11`` name a source per table where the two lists come from different
publishers. ``--attach FILE`` (repeatable) puts a file that has to travel with the tables into the
directory (a licence, a notice, the URI list of a classification) and pins its sha256 in the manifest
under ``attachments``; ``--check`` verifies those too.

It prints counts and hashes only, never a title. Exit 2 on a bad row (file and line are named).
"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
import sys
import tempfile
from pathlib import Path

from onvizit_protocols import icd_tables
from onvizit_protocols.icd_tables import COLUMNS, MANIFEST, MAP_COLUMNS, SYSTEMS, IcdTableError

FILES = {"icd10": "icd10.tsv", "icd11": "icd11.tsv", "map_10_11": "map_10_11.tsv"}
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


class BuildError(Exception):
    """A list cannot be used; the message names a file and a line, never a title."""


def chapter_of(system: str, code: str) -> str | None:
    if system == "icd11":
        return _CHAPTERS11.get(code[0])
    category = code[:3]
    return next((ch for first, last, ch in _CHAPTERS10 if first <= category <= last), None)


def _renames(spec: str) -> dict[str, str]:
    """``code=KOD,title_tr=TANIM`` → {"KOD": "code", "TANIM": "title_tr"}."""
    out: dict[str, str] = {}
    for part in filter(None, (p.strip() for p in spec.split(","))):
        ours, _, theirs = part.partition("=")
        if not ours or not theirs:
            raise BuildError(f"bad column mapping {part!r}; write ours=theirs")
        out[theirs.strip()] = ours.strip()
    return out


def read_list(path: Path, renames: dict[str, str]) -> list[tuple[int, dict[str, str]]]:
    """(line number, row) of a CSV or TSV list with a header; cells are stripped."""
    delimiter = "\t" if path.suffix.lower() in {".tsv", ".tab", ".txt"} else ","
    try:
        with path.open(encoding="utf-8-sig", newline="") as fh:
            reader = csv.reader(fh, delimiter=delimiter)
            header = [renames.get(h.strip(), h.strip()) for h in next(reader, [])]
            rows = []
            for cells in reader:
                if not any(c.strip() for c in cells):
                    continue
                rows.append((reader.line_num, dict(zip(header, (c.strip() for c in cells), strict=False))))
    except (OSError, UnicodeDecodeError, csv.Error) as exc:
        raise BuildError(f"{path.name}: cannot be read ({type(exc).__name__})") from None
    return rows


def _flag(value: str | None) -> str | None:
    if value is None or value == "":
        return None
    low = value.lower()
    if low in {"1", "true", "evet", "yes"}:
        return "1"
    if low in {"0", "false", "hayır", "hayir", "no"}:
        return "0"
    return "?"


def table_rows(system: str, path: Path, renames: dict[str, str]) -> list[list[str]]:
    seen: dict[str, dict[str, str]] = {}
    for line, row in read_list(path, renames):
        where = f"{path.name}:{line}"
        code = icd_tables.normalise(system, row.get("code", ""))
        if code is None:
            raise BuildError(f"{where}: not a code of {system}")
        if code in seen:
            raise BuildError(f"{where}: the code is listed twice")
        title_tr, title_en = row.get("title_tr", ""), row.get("title_en", "")
        if "\t" in title_tr + title_en or not (title_tr or title_en):
            raise BuildError(f"{where}: no usable title")
        parent = row.get("parent", "")
        if parent and icd_tables.normalise(system, parent) is None:
            raise BuildError(f"{where}: the parent is not a code of {system}")
        leaf, side = _flag(row.get("is_leaf")), _flag(row.get("needs_side"))
        chapter = row.get("chapter") or chapter_of(system, code)
        if "?" in {leaf, side} or not chapter:
            raise BuildError(f"{where}: is_leaf, needs_side or chapter cannot be read")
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


def map_rows(path: Path, renames: dict[str, str], codes: dict[str, set[str]]) -> list[list[str]]:
    out: list[list[str]] = []
    for line, row in read_list(path, renames):
        pair = [icd_tables.normalise(system, row.get(system, "")) for system in SYSTEMS]
        if pair[0] not in codes["icd10"] or pair[1] not in codes["icd11"]:
            raise BuildError(f"{path.name}:{line}: a code of this link is not in the lists")
        if pair not in out:
            out.append([str(pair[0]), str(pair[1])])
    return sorted(out)


def _write(path: Path, header: tuple[str, ...], rows: list[list[str]]) -> dict[str, object]:
    path.write_text("".join("\t".join(r) + "\n" for r in [list(header), *rows]), encoding="utf-8")
    return {"file": path.name, "sha256": icd_tables.sha256_file(path), "rows": len(rows)}


def build(args: argparse.Namespace) -> str:
    tables = {
        "icd10": table_rows("icd10", Path(args.icd10), _renames(args.columns10)),
        "icd11": table_rows("icd11", Path(args.icd11), _renames(args.columns11)),
    }
    codes = {system: {row[0] for row in rows} for system, rows in tables.items()}
    links = map_rows(Path(args.map), _renames(args.columns_map), codes) if args.map else None
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    # Build beside the target and move the files in last, so a failed build leaves nothing half done.
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        work = Path(tmp)
        manifest: dict[str, object] = {"format": 1, "synthetic": bool(args.synthetic)}
        specs: dict[str, object] = {}
        for system in SYSTEMS:
            spec = _write(work / FILES[system], COLUMNS, tables[system])
            specs[system] = {
                "file": spec["file"],
                "edition": getattr(args, f"edition{system[3:]}"),
                "source": getattr(args, f"source{system[3:]}") or args.source,
                "sha256": spec["sha256"],
                "rows": spec["rows"],
                "symptom_chapters": SYMPTOM_CHAPTERS[system],
            }
        if links is not None:
            specs["map_10_11"] = _write(work / FILES["map_10_11"], MAP_COLUMNS, links)
        manifest["tables"] = specs
        attached = []
        for name in args.attach or []:
            source = Path(name)
            if source.name in {MANIFEST, *FILES.values()} or (work / source.name).exists():
                raise BuildError(f"{source.name}: an attachment needs a name of its own")
            try:
                shutil.copyfile(source, work / source.name)
            except OSError:
                raise BuildError(f"{source.name}: cannot be read") from None
            attached.append({"file": source.name, "sha256": icd_tables.sha256_file(work / source.name)})
        if attached:
            manifest["attachments"] = attached
        (work / MANIFEST).write_text(
            json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
        icd_tables.load(work)
        for path in sorted(work.iterdir(), key=lambda p: p.name == MANIFEST):
            path.replace(out / path.name)
    return report(out)


def attachments(directory: Path) -> int:
    """How many attached files the manifest names; raises when one is missing or was changed."""
    listed = json.loads((directory / MANIFEST).read_text(encoding="utf-8")).get("attachments", [])
    for item in listed:
        path = directory / Path(str(item["file"])).name
        if not path.is_file() or icd_tables.sha256_file(path) != item["sha256"]:
            raise BuildError(f"{path.name}: the attachment is missing or not the one the manifest names")
    return len(listed)


def report(directory: Path) -> str:
    tables = icd_tables.load(directory)
    attached = attachments(directory)
    links = sum(len(targets) for _, targets in tables.map_items())
    return (
        f"icd10: {tables.rows('icd10')} codes ({tables.editions['icd10']})\n"
        f"icd11: {tables.rows('icd11')} codes ({tables.editions['icd11']})\n"
        f"map: {links} links\nattachments: {attached}\n"
        f"synthetic: {str(tables.synthetic).lower()}\nmanifest sha256: {tables.digest}"
    )


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--check", metavar="DIR", help="load a table directory and print its counts")
    p.add_argument("--icd10", help="the ICD-10 list (CSV or TSV with a header)")
    p.add_argument("--icd11", help="the ICD-11 list of stem codes (CSV or TSV with a header)")
    p.add_argument("--map", help="the ICD-10 to ICD-11 map (columns icd10, icd11)")
    p.add_argument("--columns10", default="", help="column names of the ICD-10 list: ours=theirs,…")
    p.add_argument("--columns11", default="", help="column names of the ICD-11 list: ours=theirs,…")
    p.add_argument("--columns-map", default="", help="column names of the map: ours=theirs,…")
    p.add_argument("--edition10", help="the ICD-10 edition as the manifest and every stored row name it")
    p.add_argument("--edition11", help="the ICD-11 release")
    p.add_argument("--source", help="who supplied the lists and under which licence")
    p.add_argument("--source10", help="the same for the ICD-10 list alone (in place of --source)")
    p.add_argument("--source11", help="the same for the ICD-11 list alone (in place of --source)")
    p.add_argument("--attach", action="append", metavar="FILE", help="a file that travels with the tables")
    p.add_argument("--synthetic", action="store_true", help="mark as test data (never shown to a doctor)")
    p.add_argument("--out", help="the table directory to write")
    args = p.parse_args(argv)
    try:
        if args.check:
            print(report(Path(args.check)))
            return 0
        needed = ["icd10", "icd11", "edition10", "edition11", "out"]
        needed += [] if args.source else ["source10", "source11"]
        if missing := [name for name in needed if not getattr(args, name)]:
            p.error("missing: " + ", ".join("--" + name for name in missing))
        print(build(args))
    except (BuildError, IcdTableError) as exc:
        print(f"build_icd_tables: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
