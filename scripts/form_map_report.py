#!/usr/bin/env python3
"""Which map each department uses and where each of its pack items goes.

For every department pack: the form map selected for it, how many items can fill a field, how many
reach the form only as a sentence of the story field, the items the map reads that the pack does not
have, the fields the booth is meant to fill that this pack can never reach and the fields whose items
the booth never asks (the pack leaves them to the doctor). Item and field ids only.

    uv run --no-sync python scripts/form_map_report.py                      # every department
    uv run --no-sync python scripts/form_map_report.py --department pediatri --items
    uv run --no-sync python scripts/form_map_report.py --schema kardiyoloji  # JSON Schema of its content_json

``--forms`` is the map directory (default content/forms, signed maps only); ``--drafts`` also loads
drafts, e.g. to look at a converted file before sign-off.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from onvizit_protocols import PackRegistry, form_maps, form_schema
from onvizit_protocols.form_map import FieldMapError

ROOT = Path(__file__).resolve().parents[1]


def report(packs: PackRegistry, maps: form_maps.FormMapRegistry, departments: list[str], items: bool) -> str:
    lines = []
    for code in departments:
        pack = packs.pack(code)
        field_map = maps.select(code)
        never = {item_id for item_id, item in pack.items.items() if item.doctor_completes}
        found = form_maps.coverage(field_map, pack.items, never)
        own = "own map" if code in maps.departments() else "general map"
        lines.append(
            f"{code}: {field_map.version} ({own}); {len(found.placed)} items to fields,"
            f" {len(found.text_only)} text only, {len(found.absent)} read but not in the pack,"
            f" {len(found.unreachable)} fields out of reach"
        )
        if found.unreachable:
            lines.append(f"  fields out of reach: {', '.join(found.unreachable)}")
        if found.unasked:
            lines.append(f"  fields whose items the booth never asks: {', '.join(found.unasked)}")
        if items:
            lines += [f"  {item} -> {', '.join(fields)}" for item, fields in found.placed.items()]
            lines.append(f"  text only: {', '.join(found.text_only)}")
            lines.append(f"  not in the pack: {', '.join(found.absent)}")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("--packs", type=Path, default=ROOT / "content" / "packs")
    parser.add_argument("--forms", type=Path, default=ROOT / "content" / "forms")
    parser.add_argument("--pattern", default="*.yaml")
    parser.add_argument("--drafts", action="store_true")
    parser.add_argument("--department")
    parser.add_argument("--items", action="store_true")
    parser.add_argument("--schema", metavar="DEPARTMENT")
    args = parser.parse_args(argv)
    packs = PackRegistry.load(args.packs)
    try:
        maps = form_maps.FormMapRegistry.load(args.forms, allow_draft=args.drafts, pattern=args.pattern)
    except FieldMapError as exc:
        print(f"form_map_report: {exc}", file=sys.stderr)
        return 2
    if args.schema:
        print(json.dumps(form_schema.content_schema(maps.select(args.schema)), ensure_ascii=False, indent=2))
        return 0
    known = [info.code for info in packs.departments()]
    wanted = [args.department] if args.department else known
    if not set(wanted) <= set(known):
        print("form_map_report: no pack for that department", file=sys.stderr)
        return 2
    print(report(packs, maps, wanted, args.items))
    return 0


if __name__ == "__main__":
    sys.exit(main())
