"""One examination-form map per department.

``content/forms`` holds one general map and, for a department whose examination form has fields of its
own, one more file: either a department extension (``extends: <the general map's version>``, the
department codes and the parts the department adds) or a whole map that lists its departments. The
registry selects the map by department code; every department without a file uses the general map.

A department file is made from the form the owner hands over by ``scripts/form_to_field_map.py`` and
holds, like every map, only ids, labels, option values and fill rules
(docs/ops/department-form-maps.md).
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

import yaml
from pydantic import ValidationError

from . import form_map
from .form_map import Field, FieldMap, FieldMapError, Obstetric, Part

__all__ = ["Coverage", "Extension", "FormMapRegistry", "compose", "coverage", "read", "source_items"]


class Extension(form_map._Model):
    """What a department's form adds to the map it extends."""

    version: str
    status: Literal["draft", "signed"]
    extends: str
    departments: list[str]
    parts: list[Part] = []
    obstetric: Obstetric | None = None


def read(text: str) -> FieldMap | Extension:
    """A map file: a department extension when it has ``extends``, else a whole map."""
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError:
        raise FieldMapError("the field map is not YAML") from None
    if not (isinstance(data, dict) and "extends" in data):
        return form_map.loads(text)
    try:
        return Extension.model_validate(data)
    except ValidationError as exc:
        raise form_map.shape_error(exc) from None


def compose(base: FieldMap, extension: Extension) -> FieldMap:
    """The department's map: the general map's parts and rules, then the department's parts."""
    if not extension.departments:
        raise FieldMapError("a department extension names no department")
    composed = base.model_copy(
        update={
            "version": extension.version,
            "status": "signed" if "draft" not in (base.status, extension.status) else "draft",
            "departments": list(extension.departments),
            "base": base.version,
            "parts": [*base.parts, *extension.parts],
            "obstetric": extension.obstetric or base.obstetric,
        }
    )
    return form_map.check(composed)


class FormMapRegistry:
    """The maps of a directory: exactly one general map, and at most one map per department."""

    def __init__(self, maps: Iterable[FieldMap]) -> None:
        self._by_version: dict[str, FieldMap] = {}
        self._by_department: dict[str, FieldMap] = {}
        general: list[FieldMap] = []
        for one in maps:
            if one.version in self._by_version:
                raise FieldMapError(f"version {one.version} is used twice")
            self._by_version[one.version] = one
            if not one.departments:
                general.append(one)
            for code in one.departments:
                if code in self._by_department:
                    raise FieldMapError(f"department {code} has more than one map")
                self._by_department[code] = one
        if len(general) != 1:
            raise FieldMapError(
                "a form directory holds exactly one general map (a whole map with no departments)"
            )
        self.general = general[0]

    @classmethod
    def load(cls, directory: Path, *, allow_draft: bool = False, pattern: str = "*.yaml") -> FormMapRegistry:
        """Every map of ``directory``. A draft is refused unless ``allow_draft`` (tests, the converter's
        own check): what the booth writes with is signed."""
        whole: list[FieldMap] = []
        extensions: list[tuple[str, Extension]] = []
        for path in sorted(directory.glob(pattern)):
            try:
                found = read(path.read_text(encoding="utf-8"))
            except FieldMapError as exc:
                raise FieldMapError(f"{path.name}: {exc}") from None
            if found.status != "signed" and not allow_draft:
                raise FieldMapError(f"{path.name}: a map in use must be signed")
            if isinstance(found, Extension):
                extensions.append((path.name, found))
            else:
                whole.append(found)
        bases = {one.version: one for one in whole}
        for name, extension in extensions:
            base = bases.get(extension.extends)
            if base is None:
                raise FieldMapError(f"{name}: extends a map that is not here")
            try:
                whole.append(compose(base, extension))
            except FieldMapError as exc:
                raise FieldMapError(f"{name}: {exc}") from None
        return cls(whole)

    def select(self, department_code: str | None) -> FieldMap:
        """The map of this department; the general map for a department that has none of its own."""
        return self._by_department.get(department_code or "", self.general)

    def by_version(self, version: str) -> FieldMap:
        """The map a stored ``form_map_version`` names (KeyError when it is not loaded)."""
        return self._by_version[version]

    def versions(self) -> list[str]:
        return sorted(self._by_version)

    def departments(self) -> dict[str, str]:
        """Department code to the version of its own map, for the departments that have one."""
        return {code: one.version for code, one in sorted(self._by_department.items())}


# ---------------------------------------------------------------- where each pack item goes


@dataclass(frozen=True)
class Coverage:
    """How a map and a department's pack fit together."""

    #: Pack item to the fields it can fill (the story field for a declared measurement).
    placed: Mapping[str, tuple[str, ...]]
    #: Pack items with no field: they reach the form only as a sentence of the story field.
    text_only: tuple[str, ...]
    #: Items the map reads that this pack does not have.
    absent: tuple[str, ...]
    #: Fields the booth is meant to fill that no item of this pack can reach.
    unreachable: tuple[str, ...]
    #: Fields whose every item in this pack is one the booth never asks: they fill only when the
    #: patient tells the fact unasked.
    unasked: tuple[str, ...] = ()


def _feeds(field: Field, field_map: FieldMap) -> list[str]:
    source = field.source
    if source is None:
        return []
    if source.rule == "flags":
        return list(source.options)
    if source.rule == "facts":
        return list(source.items)
    if source.rule != "onset":
        return [source.item] if source.item else []
    onset = field_map.onset
    first = onset.unit_item if source.slot == "unit" else onset.amount_item
    return [first, *onset.count_items, onset.category_item]


def source_items(field_map: FieldMap) -> dict[str, tuple[str, ...]]:
    """Booth item to the ids of the fields it feeds, in the map's order."""
    out: dict[str, list[str]] = {}
    fields = list(field_map.fields())
    story = next(f.id for f in fields if f.source is not None and f.source.rule == "story")
    for field in fields:
        for item in _feeds(field, field_map):
            out.setdefault(item, []).append(field.id)
        if field.source is not None and field.source.other_field:
            out.setdefault(field.source.item, []).append(field.source.other_field)
    for entry in field_map.declared.items:
        out.setdefault(entry.item, []).append(story)
    return {item: tuple(ids) for item, ids in out.items()}


def coverage(field_map: FieldMap, pack_items: Collection[str], never_asked: Collection[str] = ()) -> Coverage:
    """Where each item of a pack goes with this map, and what of the map the pack cannot reach.
    ``never_asked`` are the pack's items the booth does not ask (the doctor completes them)."""
    feeds = source_items(field_map)
    placed = {item: feeds[item] for item in pack_items if item in feeds}
    reached = {field for ids in placed.values() for field in ids}
    asked = {field for item, ids in placed.items() if item not in never_asked for field in ids}
    wanted = [f.id for f in field_map.fields() if f.fill != "never" and _feeds(f, field_map)]
    return Coverage(
        placed=placed,
        text_only=tuple(item for item in pack_items if item not in feeds),
        absent=tuple(sorted(set(feeds) - set(pack_items))),
        unreachable=tuple(f for f in wanted if f not in reached),
        unasked=tuple(f for f in wanted if f in reached and f not in asked),
    )
