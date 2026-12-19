#!/usr/bin/env python3
"""A department's examination form, as the owner hands it over, to a neutral field map file.

The raw form is a working file that names the system it came from. It is never committed, never
copied into the tree and never printed: this script reads it from outside the repository and writes
only what a neutral map may hold (docs/ops/department-form-maps.md):

* part ids and labels, field ids and labels, the kind of each field, option values and labels, a
  maximum length;
* nothing else: no address, no script, no key of the raw file, no hidden field.

Every field is written ``fill: never`` with no source. Which fields the booth may fill, and from which
booth item, is decided afterwards by a person and signed; nothing is guessed here. Fields the general
map already has are left out, so the result is a department extension (``extends: <general map>``).

The names of the raw file's keys are not known to this script and are not written into it: they are
given on the command line.

    uv run --no-sync python scripts/form_to_field_map.py /path/outside/repo/form.json \\
        --department kardiyoloji --version muayene-kardiyoloji-1 \\
        --base content/forms/muayene.yaml --out content/forms/kardiyoloji.yaml \\
        --id-key KEY --label-key KEY --type-key KEY --options-key KEY --value-key KEY \\
        --option-label-key KEY --children-key KEY [--hidden-key KEY] [--max-length-key KEY] \\
        [--multi-type WORD ...] [--date-type WORD ...]

The owner's department-forms export (schema 1.2, ``onvizit_protocols.ehr_forms``) needs no key names:
``--service CODE`` picks the department and the result is that department's whole map (the general
fields its form has, then its own fields), as the admin panel's import makes it, but as a draft:

    uv run --no-sync python scripts/form_to_field_map.py /path/outside/repo/export.json --service 33 \\
        --department kardiyoloji --version muayene-kardiyoloji-1 \\
        --base content/forms/muayene.yaml --out content/forms/kardiyoloji.yaml

The result is a draft. It prints counts only. Exit 0 when the file was written and loads with its base.
"""

from __future__ import annotations

import argparse
import html
import importlib.util
import json
import re
import sys
from collections.abc import Iterator
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml
from onvizit_protocols import ehr_forms, form_map, form_maps

ROOT = Path(__file__).resolve().parents[1]
_ID = re.compile(r"[A-Za-z0-9_]{1,64}")
_TAG = re.compile(r"<[^>]*>")
HEADER = (
    "# DRAFT department map of the examination form. Made by scripts/form_to_field_map.py from a form\n"
    "# the owner handed over; the form itself is not in this repository. A department field is\n"
    "# fill: never until a person decides which booth item feeds it and the map is signed.\n"
)


@dataclass
class Keys:
    id: str
    label: str
    type: str
    options: str
    value: str
    option_label: str
    children: str
    hidden: str = ""
    max_length: str = ""
    multi_types: tuple[str, ...] = ()
    date_types: tuple[str, ...] = ()


@dataclass
class Report:
    parts: int = 0
    fields: int = 0
    skipped: dict[str, int] = field(default_factory=dict)

    def skip(self, why: str) -> None:
        self.skipped[why] = self.skipped.get(why, 0) + 1


class ConversionError(ValueError):
    """The form cannot be turned into a neutral map. The message never quotes the form."""


def _text(value: Any) -> str:
    """A label as plain text on one line: no markup, no entity."""
    return " ".join(html.unescape(_TAG.sub(" ", str(value))).split()) if isinstance(value, str | int) else ""


def _kind(node: dict[str, Any], options: list[dict[str, str]], keys: Keys) -> str:
    kind = str(node.get(keys.type, "")).lower()
    identifier = str(node.get(keys.id, ""))
    if options:
        multi = any(word in kind for word in keys.multi_types) or identifier.endswith("_LM")
        return "multi" if multi else "single"
    return "date" if any(word in kind for word in keys.date_types) else "text"


def _options(node: dict[str, Any], keys: Keys, report: Report) -> list[dict[str, str]]:
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    raw = node.get(keys.options)
    for option in raw if isinstance(raw, list) else []:
        if not isinstance(option, dict):
            continue
        value, label = _text(option.get(keys.value)), _text(option.get(keys.option_label))
        if not value or not label or value in seen:
            report.skip("option without a value or a label, or a value listed twice")
            continue
        seen.add(value)
        out.append({"value": value, "label": label})
    return out


def _is_field(node: dict[str, Any], keys: Keys) -> bool:
    return isinstance(node.get(keys.id), str) and not isinstance(node.get(keys.children), list)


def _fields(node: Any, keys: Keys) -> Iterator[dict[str, Any]]:
    """Every field under ``node``, through groups that are not parts themselves."""
    if isinstance(node, list):
        for child in node:
            yield from _fields(child, keys)
    elif isinstance(node, dict):
        if _is_field(node, keys):
            yield node
        else:
            yield from _fields(node.get(keys.children), keys)


def _parts(node: Any, keys: Keys) -> Iterator[dict[str, Any]]:
    """The outermost containers that carry an id and children: the form's parts."""
    if isinstance(node, list):
        for child in node:
            yield from _parts(child, keys)
    elif isinstance(node, dict):
        if isinstance(node.get(keys.id), str) and isinstance(node.get(keys.children), list):
            yield node
        else:
            for value in node.values():
                yield from _parts(value, keys)


def convert(
    raw: Any, keys: Keys, *, department: str, version: str, base: form_map.FieldMap
) -> tuple[dict[str, Any], Report]:
    """The department extension of ``base`` for the raw form, as plain data, and what was left out."""
    report = Report()
    known = {f.id for f in base.fields()} | {p.id for p in base.parts}
    parts: list[dict[str, Any]] = []
    for container in _parts(raw, keys):
        part_id = container[keys.id]
        if not _ID.fullmatch(part_id) or part_id in known:
            report.skip("part whose id is not a plain id or is already in the general map")
            continue
        fields: list[dict[str, Any]] = []
        for node in _fields(container.get(keys.children), keys):
            field_id, label = node[keys.id], _text(node.get(keys.label))
            if keys.hidden and node.get(keys.hidden):
                report.skip("hidden field")
            elif not _ID.fullmatch(field_id) or not label:
                report.skip("field without a plain id or a label")
            elif field_id in known:
                report.skip("field the general map already has")
            else:
                known.add(field_id)
                options = _options(node, keys, report)
                entry: dict[str, Any] = {"id": field_id, "label": label, "kind": _kind(node, options, keys)}
                length = node.get(keys.max_length) if keys.max_length else None
                if (
                    entry["kind"] == "text"
                    and isinstance(length, int)
                    and not isinstance(length, bool)
                    and length > 0
                ):
                    entry["max_length"] = length
                entry["fill"] = "never"
                if options:
                    entry["options"] = options
                fields.append(entry)
        if fields:
            known.add(part_id)
            parts.append(
                {"id": part_id, "label": _text(container.get(keys.label)) or part_id, "fields": fields}
            )
            report.fields += len(fields)
    report.parts = len(parts)
    if not parts:
        raise ConversionError("no part with fields was found: check the key names given")
    data = {
        "version": version,
        "status": "draft",
        "extends": base.version,
        "departments": [department],
        "parts": parts,
    }
    return data, report


def _guard(name: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, ROOT / "scripts" / "ci" / f"{name}.py")
    if spec is None or spec.loader is None:
        raise ImportError(name)
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


def render(data: dict[str, Any], base: form_map.FieldMap) -> str:
    """The file text, checked: it reads as a department extension, fits ``base``, and the raw-form
    guards find nothing of the raw form in it."""
    text = HEADER + yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=100)
    try:
        found = form_maps.read(text)
        if isinstance(found, form_maps.Extension):
            form_maps.compose(base, found)
        elif not found.departments:
            raise ConversionError("the result names no department")
    except form_map.FieldMapError as exc:
        # The map's own message names ids and rules of the neutral shape, never a value of the form.
        raise ConversionError(f"the result is not a neutral map: {exc}") from None
    if _guard("check_field_map").scan_text(text):
        raise ConversionError("the result still carries a marker of the raw form")
    return text


def convert_export(
    raw: Any, service: str, *, department: str, version: str, base: form_map.FieldMap
) -> dict[str, Any]:
    """The whole draft map of one department of the owner's export, as the admin panel's import makes it."""
    try:
        form = next((f for f in ehr_forms.parse(raw) if f.service_code == service), None)
        if form is None:
            raise ConversionError("the export has no department with that service code")
        mapped = ehr_forms.field_map(form, base, version=version)
    except ehr_forms.FormsError as exc:
        raise ConversionError(str(exc)) from None
    data = mapped.model_dump(mode="json", exclude_defaults=True)
    return {**data, "status": "draft", "departments": [department]}


def _inside_repository(path: Path) -> bool:
    return ROOT in path.resolve().parents


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=(__doc__ or "").splitlines()[0])
    parser.add_argument("raw", type=Path, help="the raw form (JSON), kept outside the repository")
    parser.add_argument("--department", required=True, help="department code (the pack code)")
    parser.add_argument("--version", required=True, help="version of the new map, e.g. muayene-kardiyoloji-1")
    parser.add_argument("--base", required=True, type=Path, help="the general map this one extends")
    parser.add_argument("--out", required=True, type=Path, help="the .yaml file to write")
    parser.add_argument("--service", default="", help="service code, for the owner's department-forms export")
    for name in ("id", "label", "type", "options", "value", "option-label", "children"):
        parser.add_argument(f"--{name}-key", default="")
    parser.add_argument("--hidden-key", default="")
    parser.add_argument("--max-length-key", default="")
    parser.add_argument("--multi-type", action="append", default=[], help="a word of a multi-choice type")
    parser.add_argument("--date-type", action="append", default=[], help="a word of a date type")
    args = parser.parse_args(argv)
    if _inside_repository(args.raw):
        print("form_to_field_map: keep the raw form outside the repository", file=sys.stderr)
        return 2
    if args.out.suffix != ".yaml":
        print("form_to_field_map: the result is a .yaml field map", file=sys.stderr)
        return 2
    named = (args.id_key, args.label_key, args.type_key, args.options_key, args.value_key)
    if not args.service and not all((*named, args.option_label_key, args.children_key)):
        print("form_to_field_map: give the key names, or --service for the owner's export", file=sys.stderr)
        return 2
    keys = Keys(
        id=args.id_key,
        label=args.label_key,
        type=args.type_key,
        options=args.options_key,
        value=args.value_key,
        option_label=args.option_label_key,
        children=args.children_key,
        hidden=args.hidden_key,
        max_length=args.max_length_key,
        multi_types=tuple(word.lower() for word in args.multi_type),
        date_types=tuple(word.lower() for word in args.date_type),
    )
    try:
        base = form_map.load(args.base)
        raw = json.loads(args.raw.read_text(encoding="utf-8"))
        if args.service:
            data = convert_export(
                raw, args.service, department=args.department, version=args.version, base=base
            )
            report = Report(parts=len(data["parts"]), fields=sum(len(p["fields"]) for p in data["parts"]))
        else:
            data, report = convert(raw, keys, department=args.department, version=args.version, base=base)
        text = render(data, base)
    except (OSError, json.JSONDecodeError):
        print("form_to_field_map: the raw form or the base map cannot be read", file=sys.stderr)
        return 2
    except (ConversionError, form_map.FieldMapError) as exc:
        print(f"form_to_field_map: {exc}", file=sys.stderr)
        return 2
    args.out.write_text(text, encoding="utf-8")
    filled = "general rules kept" if args.service else "all fill: never"
    print(f"form_to_field_map: wrote {report.parts} parts, {report.fields} fields, {filled} (draft)")
    for why, count in sorted(report.skipped.items()):
        print(f"  left out: {count} x {why}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
