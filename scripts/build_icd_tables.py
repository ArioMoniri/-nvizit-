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
import sys
from pathlib import Path

from onvizit_protocols import icd_import, icd_tables
from onvizit_protocols.icd_import import BuildError
from onvizit_protocols.icd_tables import MANIFEST, SYSTEMS, IcdTableError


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


def _listed(path: Path, renames: dict[str, str]) -> list[tuple[str, dict[str, str]]]:
    return [(f"{path.name}:{line}", row) for line, row in read_list(path, renames)]


def map_rows(path: Path, renames: dict[str, str], codes: dict[str, set[str]]) -> list[list[str]]:
    out: list[list[str]] = []
    for line, row in read_list(path, renames):
        pair = [icd_tables.normalise(system, row.get(system, "")) for system in SYSTEMS]
        if pair[0] not in codes["icd10"] or pair[1] not in codes["icd11"]:
            raise BuildError(f"{path.name}:{line}: a code of this link is not in the lists")
        if pair not in out:
            out.append([str(pair[0]), str(pair[1])])
    return sorted(out)


def build(args: argparse.Namespace) -> str:
    tables = {
        "icd10": icd_import.table_rows("icd10", _listed(Path(args.icd10), _renames(args.columns10))),
        "icd11": icd_import.table_rows("icd11", _listed(Path(args.icd11), _renames(args.columns11))),
    }
    codes = {system: {row[0] for row in rows} for system, rows in tables.items()}
    links = map_rows(Path(args.map), _renames(args.columns_map), codes) if args.map else None
    attached: dict[str, bytes] = {}
    for name in args.attach or []:
        source = Path(name)
        if source.name in attached or source.name == MANIFEST:
            raise BuildError(f"{source.name}: an attachment needs a name of its own")
        try:
            attached[source.name] = source.read_bytes()
        except OSError:
            raise BuildError(f"{source.name}: cannot be read") from None
    out = Path(args.out)
    icd_import.build_directory(
        out,
        tables=tables,
        links=links,
        editions={system: getattr(args, f"edition{system[3:]}") for system in SYSTEMS},
        sources={system: getattr(args, f"source{system[3:]}") or args.source for system in SYSTEMS},
        attachments=attached,
        synthetic=bool(args.synthetic),
    )
    return icd_import.report(out)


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
            print(icd_import.report(Path(args.check)))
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
