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
directory under DIR and refuses it when the sha256 is not the pinned one. The reading, the checks and
the table building are :mod:`onvizit_protocols.icd_import`, the importer the admin panel uses too;
this file is its command line. It prints counts, never a title. Exit 2 when a source cannot be used.
"""

from __future__ import annotations

import argparse
import dataclasses
import datetime as dt
import json
import sys
from pathlib import Path

from onvizit_protocols import icd_import, icd_tables
from onvizit_protocols.icd_import import (
    LIST10,
    LIST11,
    SIDE_COLUMNS,
    TIERS,
    WHO_FILES,
    Part,
    SourceError,
    Statement,
)

ROOT = Path(__file__).resolve().parents[1]
CODES = ROOT / "knowledge" / "codes"
WHO11 = CODES / "who-icd11-mms-2026-01"  # the committed ICD-11 list, its source record and licence
SIDE = CODES / "side" / "side_relevant_icd10.tsv"


def _source(args: argparse.Namespace, kind: str) -> Path:
    if getattr(args, "download", None):
        path = icd_import.download(kind, Path(args.download))
        print(f"downloaded: {path.name} sha256 {WHO_FILES[kind]['sha256']}")
        return path
    if not args.source:
        raise SourceError("give --source FILE or --download DIR")
    return Path(args.source)


def cmd_icd11(args: argparse.Namespace) -> None:
    path = _source(args, "icd11")
    rows, counts = icd_import.icd11_list(path)
    out = Path(args.out)
    icd_import.write_list(out / "icd11.list.tsv", LIST11, rows)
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
        "licence": icd_import.LICENCE11,
        "list": {"file": "icd11.list.tsv", "sha256": icd_tables.sha256_file(out / "icd11.list.tsv")},
        "counts": {k: v for k, v in counts.items() if k != "release"},
    }
    (out / "SOURCE.json").write_text(
        json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print("\n".join(f"{key}: {value}" for key, value in counts.items()))


def cmd_icd10(args: argparse.Namespace) -> None:
    rows, counts = icd_import.icd10_list(Path(args.source), args.columns, args.encoding)
    icd_import.write_list(Path(args.out), LIST10, rows)
    print("\n".join(f"{key}: {value}" for key, value in counts.items()))


def cmd_map(args: argparse.Namespace) -> None:
    codes10 = {row["code"] for row in icd_import.read_list(Path(args.icd10), LIST10)}
    codes11 = {row["code"] for row in icd_import.read_list(Path(args.icd11), LIST11)}
    links, counts = icd_import.map_links(_source(args, "map"), codes10, codes11)
    icd_import.write_list(Path(args.out), icd_tables.MAP_COLUMNS, links)
    print("\n".join(f"{key}: {value}" for key, value in counts.items()))


def cmd_side(args: argparse.Namespace) -> None:
    rows = icd_import.side_list(Path(args.source))
    icd_import.write_list(Path(args.out), SIDE_COLUMNS, rows)
    for tier, meaning in TIERS.items():
        print(f"tier {tier} ({meaning}): {sum(1 for r in rows if r[1] == tier)}")


def _bytes(path: Path) -> bytes:
    try:
        return path.read_bytes()
    except OSError:
        raise SourceError(f"{path.name}: cannot be read") from None


def cmd_tables(args: argparse.Namespace) -> None:
    permission = (args.icd10_permission or "").strip()
    review = (args.side_review or "").strip()
    if review and not args.side_tiers:
        raise SourceError("--side-review names a review of side marks, but --side-tiers asks for none")
    by_command = "platform_operator"  # the command line records its sources as free text
    if args.icd11:
        if not args.source11:
            raise SourceError("--icd11 needs --source11 (publisher, release, URL, date fetched, licence)")
        rows11, counts11 = icd_import.icd11_list(Path(args.icd11))
        release = str(counts11["release"]) or Path(args.icd11).name
        part11 = Part(
            "icd11",
            rows11,
            Statement(args.source11, release, args.source11, by_command),
            args.edition11 or f"ICD-11 MMS ({release})",
        )
        text11 = args.source11
    else:
        part11 = icd_import.builtin_part(WHO11)
        if args.edition11:
            part11 = dataclasses.replace(part11, edition=args.edition11)
        text11 = icd_import.source11(icd_import.who11(WHO11)[1])
    rows10, counts10 = icd_import.icd10_list(Path(args.icd10), args.columns10, args.encoding)
    part10 = Part(
        "icd10",
        rows10,
        Statement(args.source10, args.edition10, permission or "no permission on record", by_command),
        args.edition10,
    )
    links = None
    map_path = icd_import.download("map", Path(args.download_map)) if args.download_map else args.map
    if map_path:
        links = icd_import.map_part(
            _bytes(Path(map_path)), Path(map_path).name, statement=icd_import.who_map_statement()
        )
    # Side marks hold a suggestion back, so they count as real only with a clinician's review on record.
    source10 = args.source10 + (f"; permission: {permission}" if permission else "; no permission on record")
    if args.side_tiers:
        source10 += f"; side marks: tiers {args.side_tiers}, " + (
            f"clinician review: {review}" if review else "no clinician review on record"
        )
    summary = icd_import.compose(
        Path(args.out),
        icd11=part11,
        icd10=part10,
        links=links,
        side=icd_import.side_categories(Path(args.side), args.side_tiers) if args.side_tiers else set(),
        side_tiers=args.side_tiers,
        side_review=review,
        permission=permission,
        sources={"icd10": source10, "icd11": text11},
    )
    sided = summary["needs_side"]
    unreviewed = bool(sided["icd10"] or sided["icd11"]) and not review
    print(icd_import.report(Path(args.out)))
    print("icd10 list: " + ", ".join(f"{k} {v}" for k, v in counts10.items()))
    if summary["map"]:
        print("map: " + ", ".join(f"{k} {v}" for k, v in summary["map"].items() if k != "coverage"))
        print(f"map coverage of the ICD-10 list: {summary['map']['coverage'] or 0:.1%}")
    else:
        print("map: none (every suggestion will carry one code)")
    print(f"needs a side: icd10 {sided['icd10']}, icd11 {sided['icd11']} (tiers {args.side_tiers or 'none'})")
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
