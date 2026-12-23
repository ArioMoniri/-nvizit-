"""Department examination forms as the owner exports them (schema 1.2), turned into field maps.

The export holds, per service code, the form's fields as the EHR page has them: question, type, id,
name, CSS selector, options (each with its value and selector), the calendar's date format and the
diagnosis list. :func:`parse` reads it into :class:`DepartmentForm` values and keeps nothing else: the
source system's origin and endpoints, the page's action links, hidden state fields and any answer are
dropped here and never stored.

From one form, :func:`field_map` makes the department's neutral map (ids, labels, kinds, option values
and the fill rules of the general map) and :func:`selector_map` the filler's map (field key to its
selector, its option selectors and its date format): the content written for the department is keyed
and valued exactly as its form takes it, and the owner's filler places it with the selector map.

Pure: no I/O. A :class:`FormsError` names a service code, a field key or a rule, never a label or a
value of the form.
"""

from __future__ import annotations

import hashlib
import html
import json
import re
import unicodedata
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from . import form_map
from .form_map import _NOT_NEUTRAL, Diagnosis, FieldMap, FieldMapError

__all__ = [
    "CHECKED",
    "SCHEMA_VERSION",
    "DepartmentForm",
    "EhrField",
    "FormsError",
    "default_department",
    "field_map",
    "general_selectors",
    "map_version",
    "parse",
    "selector_map",
]

SCHEMA_VERSION = "1.2"
#: The value a ticked single checkbox takes in the content (an empty string: not ticked).
CHECKED = "true"
DATE_FORMATS = frozenset({"dd.mm.yyyy"})
DEPARTMENT_PART = "muayeneFormu"
MAX_DEPARTMENTS = 500
MAX_FIELDS = 2000
_KINDS = {
    "text": "text",
    "textarea": "text",
    "radio_group": "single",
    "select": "single",
    "checkbox": "single",
    "checkbox_group": "multi",
    "calendar": "date",
}
DIAGNOSIS_TYPE = "icd_diagnosis_list"
_PLACEHOLDERS = frozenset({"", "-1"})
_KEY = re.compile(r"[A-Za-z0-9_]{1,64}")
_SERVICE = re.compile(r"[A-Za-z0-9]{1,8}")
_SYSTEM = re.compile(r"ICD-1[01]")
# A CSS selector of the page: ids, names, attribute tests. No address, no script, no markup.
_SELECTOR = re.compile(r"""[A-Za-z0-9_#.\[\]="' :()-]{1,300}""")
_TAG = re.compile(r"<[^>]*>")
_NOT_LABEL = re.compile(r"[<>{}\\]")
#: Folded label words of a structured history field, and the story sub-heading it takes whole.
_HISTORY = (
    (("soygecmis", "aile oykusu", "aile hikayesi", "aile anamnezi"), "family"),
    (("ozgecmis", "gecirilmis hastalik", "kronik hastalik"), "past"),
    (("alerji", "allerji"), "allergies"),
    (("kullandigi ilac", "ilac oykusu", "kullanilan ilac"), "medicines"),
    (("aliskanlik", "sigara", "alkol"), "social"),
)
#: From the general map ``muayene-2`` on (it has a ``history`` block): folded label words of a field for
#: one history topic of the map, which takes the story's sentences of the topic's items (rule ``facts``)
#: while the story keeps them. A field for a whole sub-heading (Özgeçmiş, Soygeçmiş, Alışkanlıklar)
#: still takes its line (rule ``section``).
_TOPICS = (
    (("alerji", "allerji"), "allergies"),
    (("kullandigi ilac", "ilac oykusu", "kullanilan ilac", "ilaclar"), "medicines"),
    (("ameliyat", "operasyon", "cerrahi oyku"), "surgeries"),
    (("sigara", "tutun"), "smoking"),
    (("alkol",), "alcohol"),
)
_WHOLE = (("soygecmis", "aile oykusu", "aile hikayesi", "aile anamnezi"), ("ozgecmis",), ("aliskanlik",))


class FormsError(ValueError):
    """The export cannot be read as department forms. Never quotes a label or a value."""


@dataclass(frozen=True)
class EhrField:
    key: str  # the id, else the name: what the content is keyed by
    label: str
    type: str
    id: str = ""
    name: str = ""
    selector: str = ""
    options: tuple[tuple[str, str, str], ...] = ()  # (value, label, selector)
    date_format: str = ""
    systems: tuple[str, ...] = ()  # a diagnosis list's coding systems, the active one first


@dataclass(frozen=True)
class DepartmentForm:
    service_code: str
    service_name: str
    medical_service_id: str
    title: str
    fields: tuple[EhrField, ...]
    #: What was left out, by reason (counts only).
    skipped: Mapping[str, int] = field(default_factory=dict)

    def sha256(self) -> str:
        data = {
            "service": [self.service_code, self.service_name, self.medical_service_id, self.title],
            "fields": [
                list(map(str, (f.key, f.label, f.type, f.id, f.name, f.selector, f.date_format)))
                for f in self.fields
            ],
            "options": [[list(o) for o in f.options] for f in self.fields],
            "systems": [list(f.systems) for f in self.fields],
        }
        return hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def _text(value: Any, limit: int = 300) -> str:
    """A label on one line: no markup, no entity, nothing a neutral map refuses (else empty)."""
    if not isinstance(value, str | int) or isinstance(value, bool):
        return ""
    text = " ".join(_NOT_LABEL.sub(" ", html.unescape(_TAG.sub(" ", str(value)))).split())[:limit].rstrip()
    return "" if _NOT_NEUTRAL.search(text) else text


def _selector(value: Any) -> str:
    return value if isinstance(value, str) and _SELECTOR.fullmatch(value) and "//" not in value else ""


def _options(node: Mapping[str, Any], label: str) -> tuple[tuple[str, str, str], ...] | None:
    raw = node.get("options")
    pairs: list[tuple[str, str, str]] = []
    if node.get("type") == "checkbox":
        return ((CHECKED, label, ""),)
    if isinstance(raw, Mapping):  # a select: value -> label
        pairs = [(str(v), _text(t), "") for v, t in raw.items() if str(v) not in _PLACEHOLDERS]
    elif isinstance(raw, list):
        for option in raw:
            if not isinstance(option, Mapping):
                return None
            pairs.append(
                (
                    _text(option.get("value"), 64),
                    _text(option.get("label")),
                    _selector(option.get("selector")),
                )
            )
    values = [value for value, _, _ in pairs]
    if not pairs or len(set(values)) != len(values) or not all(v and t for v, t, _ in pairs):
        return None
    return tuple(pairs)


def _field(node: Any, skipped: dict[str, int]) -> EhrField | None:
    def skip(why: str) -> None:
        skipped[why] = skipped.get(why, 0) + 1

    if not isinstance(node, Mapping):
        skip("not a field")
        return None
    kind = str(node.get("type") or "")
    ident = node.get("id") if isinstance(node.get("id"), str) else ""
    name = node.get("name") if isinstance(node.get("name"), str) else ""
    key = ident or name
    label = _text(node.get("question"))
    if not _KEY.fullmatch(key or "") or not label:
        skip("field without a plain id or name, or without a question")
        return None
    if kind == DIAGNOSIS_TYPE:
        listed = node.get("supportedSystems")
        active = node.get("activeSystem")
        systems = (
            [s for s in listed if isinstance(s, str) and _SYSTEM.fullmatch(s)]
            if isinstance(listed, list)
            else []
        )
        if active in systems:
            systems.remove(active)
            systems.insert(0, active)
        if not systems:
            skip("diagnosis list without a coding system")
            return None
        return EhrField(
            key, label, kind, ident, name, _selector(node.get("selector")), systems=tuple(systems)
        )
    if kind not in _KINDS:
        skip("field of an unknown type")
        return None
    options: tuple[tuple[str, str, str], ...] = ()
    if _KINDS[kind] != "text" and kind != "calendar":
        found = _options(node, label)
        if found is None and kind == "select" and node.get("options") in ({}, None):
            found = ()  # filled by the page itself (a list loaded later): kept, as an empty text field
        if found is None:
            skip("choice field without usable options")
            return None
        options = found
    date_format = ""
    if kind == "calendar":
        date_format = str(node.get("dateFormat") or "").lower()
        if date_format not in DATE_FORMATS:
            skip("calendar with a date format the booth does not write")
            return None
    return EhrField(key, label, kind, ident, name, _selector(node.get("selector")), options, date_format)


def parse(raw: Any) -> list[DepartmentForm]:
    """The department forms of an export (``schemaVersion`` 1.2). Refused when it is not one."""
    if not isinstance(raw, Mapping) or raw.get("schemaVersion") != SCHEMA_VERSION:
        raise FormsError(f"not a department-forms export of schema {SCHEMA_VERSION}")
    departments = raw.get("departments")
    if not isinstance(departments, Mapping) or not departments:
        raise FormsError("the export holds no departments")
    if len(departments) > MAX_DEPARTMENTS:
        raise FormsError("the export holds more departments than this importer reads")
    out: list[DepartmentForm] = []
    for code, entry in departments.items():
        if not (isinstance(code, str) and _SERVICE.fullmatch(code)):
            raise FormsError("a department key is not a service code")
        form = entry.get("muayeneFormu") if isinstance(entry, Mapping) else None
        nodes = form.get("fields") if isinstance(form, Mapping) else None
        if isinstance(nodes, Mapping):
            nodes = list(nodes.values())
        if not isinstance(nodes, list) or not nodes or len(nodes) > MAX_FIELDS:
            raise FormsError(f"service {code}: no examination form fields")
        skipped: dict[str, int] = {}
        fields: list[EhrField] = []
        seen: set[str] = set()
        for node in nodes:
            found = _field(node, skipped)
            if found is None:
                continue
            if found.key in seen:
                skipped["field key listed twice"] = skipped.get("field key listed twice", 0) + 1
                continue
            seen.add(found.key)
            fields.append(found)
        name = _text(entry.get("serviceName"), 120)
        if not name:
            raise FormsError(f"service {code}: no service name")
        out.append(
            DepartmentForm(
                service_code=code,
                service_name=name,
                medical_service_id=_text(entry.get("medicalServiceId"), 32),
                title=_text(form.get("formTitle"), 120) or "Muayene Formu",
                fields=tuple(fields),
                skipped=skipped,
            )
        )
    return out


# ---------------------------------------------------------------- the department's maps


def map_version(service_code: str, n: int) -> str:
    return f"form-{service_code.lower()}-{n}"


def _history_heading(label: str) -> str:
    folded = _fold(label)
    return next((heading for words, heading in _HISTORY if any(w in folded for w in words)), "")


def _topic_items(label: str, base: FieldMap) -> list[str]:
    """The items of the history topics a field's label names (``muayene-2`` on); empty for a field of a
    whole sub-heading, or with a map that has no history topics."""
    folded = _fold(label)
    if base.history is None or any(w in folded for words in _WHOLE for w in words):
        return []
    named = {topic for words, topic in _TOPICS if any(w in folded for w in words)}
    return [item for t in base.history.topics if t.id in named for item in t.items]


def _own_field(f: EhrField, base: FieldMap) -> dict[str, Any]:
    kind = _KINDS[f.type] if f.options or f.type == "calendar" else "text"
    entry: dict[str, Any] = {"id": f.key, "label": f.label, "kind": kind, "fill": "never"}
    if f.options:
        entry["options"] = [{"value": value, "label": label} for value, label, _ in f.options]
    items = _topic_items(f.label, base) if kind == "text" else []
    heading = _history_heading(f.label) if kind == "text" else ""
    if items:
        # r31 F1: the topic's sentences, the story keeping them.
        entry.update(fill="always", source={"rule": "facts", "items": items})
    elif heading:
        # A structured history field takes the story's line of that heading whole (decision 84/89).
        entry.update(fill="always", source={"rule": "section", "heading": heading})
    return entry


def field_map(form: DepartmentForm, base: FieldMap, *, version: str) -> FieldMap:
    """The department's map: the general map's fields the form has (with their signed rules), then the
    form's own fields in its order (``fill: never`` but for a structured history field), and the
    form's diagnosis list where it has one. Refused when the form lacks a field the general map needs
    for the complaint, the onset or the story."""
    keys = {f.key: f for f in form.fields}
    parts: list[dict[str, Any]] = []
    base_ids: set[str] = set()
    present = {f.id for f in base.fields() if f.id in keys}
    for part in base.parts:
        kept = []
        for f in part.fields:
            base_ids.add(f.id)
            if f.id not in present or (f.only_if is not None and f.only_if.field not in present):
                if f.source is not None and f.source.rule in ("complaint", "story", "onset"):
                    raise FormsError(f"service {form.service_code}: the form lacks the general field {f.id}")
                present.discard(f.id)
                continue
            entry = f.model_dump(exclude_defaults=True)
            if f.source is not None and f.source.other_field and f.source.other_field not in present:
                entry["source"].pop("other_field")
            kept.append(entry)
        if kept:
            parts.append({"id": part.id, "label": part.label, "fields": kept})
    if base.history is not None:
        parts = _page_values(parts, keys)
    own = [_own_field(f, base) for f in form.fields if f.key not in base_ids and f.type != DIAGNOSIS_TYPE]
    if own:
        parts.append({"id": DEPARTMENT_PART, "label": form.title, "fields": own})
    listed = next((f for f in form.fields if f.type == DIAGNOSIS_TYPE), None)
    diagnosis = (
        Diagnosis(
            part=listed.key,
            version_field="activeSystem",
            versions=list(listed.systems),
            rows_field="entries",
            kind="list",
        )
        if listed is not None and listed.key not in base_ids
        else base.diagnosis
    )
    data = {
        **base.model_dump(exclude={"parts", "diagnosis", "version", "departments", "base"}),
        "version": version,
        "status": "signed" if base.status == "signed" else "draft",
        "departments": [form.service_code.lower()],
        "base": base.version,
        "parts": parts,
        "diagnosis": diagnosis.model_dump(),
    }
    try:
        return form_map.check(FieldMap.model_validate(data))
    except ValidationError as exc:  # the shape, with field paths only
        raise FormsError(f"service {form.service_code}: {form_map.shape_error(exc)}") from None
    except FieldMapError as exc:
        raise FormsError(f"service {form.service_code}: {exc}") from None


def _translated(entry: dict[str, Any], to_page: Mapping[str, str]) -> dict[str, Any]:
    def one(value: str) -> str:
        return to_page.get(value, value)

    out = {**entry, "options": [{**o, "value": one(o["value"])} for o in entry["options"]]}
    if "writable" in entry:
        out["writable"] = [one(v) for v in entry["writable"]]
    source = dict(entry.get("source") or {})
    if source:
        if "values" in source:
            source["values"] = {code: one(v) for code, v in source["values"].items()}
        for table in ("options", "regions"):
            if table in source:
                source[table] = {code: {**t, "value": one(t["value"])} for code, t in source[table].items()}
        if "other_value" in source:
            source["other_value"] = one(source["other_value"])
        out["source"] = source
    return out


def _page_values(parts: list[dict[str, Any]], keys: Mapping[str, EhrField]) -> list[dict[str, Any]]:
    """r31 F5: a general field whose page lists the same option labels under other values ("Hayır" as
    ``0`` where the general form has ``2``) takes the page's values, in every rule that names them, so
    what is written is an option the page has. A page whose labels do not match one to one keeps the
    general values."""
    to_page: dict[str, dict[str, str]] = {}
    for part in parts:
        for entry in part["fields"]:
            page = keys[entry["id"]]
            labels = {_fold(label): value for value, label, _ in page.options}
            mine = {o["value"]: labels.get(_fold(o["label"])) for o in entry.get("options", [])}
            if mine and None not in mine.values() and len(set(mine.values())) == len(mine):
                to_page[entry["id"]] = {k: v for k, v in mine.items() if v is not None and k != v}
    out = []
    for part in parts:
        fields = []
        for entry in part["fields"]:
            if to_page.get(entry["id"]):
                entry = _translated(entry, to_page[entry["id"]])
            condition = entry.get("only_if")
            if condition and to_page.get(condition["field"]):
                value = condition["value"]
                entry = {
                    **entry,
                    "only_if": {**condition, "value": to_page[condition["field"]].get(value, value)},
                }
            fields.append(entry)
        out.append({**part, "fields": fields})
    return out


def _filler(f: EhrField) -> dict[str, Any]:
    entry: dict[str, Any] = {"type": f.type, "css": f.selector, "id": f.id, "name": f.name}
    if f.options and f.type != "select":
        entry["options"] = {value: selector for value, _, selector in f.options if selector}
    if f.date_format:
        entry["dateFormat"] = f.date_format
    if f.systems:
        entry["systems"] = list(f.systems)
    return entry


def selector_map(form: DepartmentForm, mapped: FieldMap) -> dict[str, dict[str, Any]]:
    """Field key to where the owner's filler writes it, for every field of ``mapped`` and its
    diagnosis list. Only selectors of the page: never an address."""
    wanted = {f.id for f in mapped.fields()} | {mapped.diagnosis.part}
    return {f.key: _filler(f) for f in form.fields if f.key in wanted}


def general_selectors(forms: Iterable[DepartmentForm], base: FieldMap) -> dict[str, dict[str, Any]]:
    """The selectors of the general map's fields, from the first form that has each: the general
    fields are the same on every department's page, so a department without a form of its own is
    filled with these."""
    wanted = {f.id for f in base.fields()}
    out: dict[str, dict[str, Any]] = {}
    for form in forms:
        for f in form.fields:
            if f.key in wanted and f.key not in out:
                out[f.key] = _filler(f)
    return out


# ---------------------------------------------------------------- service code to pack department


def _fold(text: str) -> str:
    text = text.replace("İ", "i").replace("I", "ı").lower()
    text = unicodedata.normalize("NFKD", text.replace("ı", "i"))
    return " ".join("".join(ch for ch in text if not unicodedata.combining(ch)).split())


def default_department(service_name: str, packs: Mapping[str, str], fallback: str) -> str:
    """The pack a service starts mapped to: the pack whose code or Turkish name is the service name
    (spelling aside); the children's pack for a children's service; else the pack whose name the
    service name holds, or that holds the service name (the longest); else ``fallback``. The panel can
    change it."""
    wanted = _fold(service_name)
    names = {code: _fold(name) for code, name in packs.items()}
    for code, name in names.items():
        if wanted in (_fold(code.replace("_", " ")), name):
            return code
    if wanted.startswith("cocuk") and "pediatri" in packs:
        return "pediatri"
    held = [(len(name), code) for code, name in names.items() if name and (name in wanted or wanted in name)]
    return max(held)[1] if held and wanted else fallback
