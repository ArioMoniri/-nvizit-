"""Neutral field map of the Muayene Formu, the form JSON builder and its validator.

The map (``content/forms/``, signed; a draft lives under the tests) holds only field ids, labels,
option values, the booth item that feeds each field, option translations and the fill policy. The
builder turns confirmed answers into the form JSON grouped by the form's own parts and keyed by its
own field ids (docs/contracts/onprem-v1.md, section 10). It is pure: no I/O, no clock, no model.

Rules the builder keeps and the validator enforces:

* never-fill fields (physical examination, vitals, measured height and weight, laboratory, plan)
  stay empty; what the patient declared goes into the story text as declared;
* a structured negative that lowers vigilance is not written (fall risk is positive only);
* an onset without a count leaves the start date empty and lists it as owed: a date is never
  invented. The one exception is the same-day category ("today"), where the start date is the visit
  date itself and nothing else;
* the general form's diagnosis rows and code field are always empty; a department form's diagnosis
  list holds only ICD suggestions, each marked ``suggestion`` (the doctor decides);
* a multi-choice value is in the form's own option order, so the same answers always give the same
  JSON whatever order the patient named them in;
* what the form has no place for is a sentence under one of the story field's fixed sub-headings,
  and only when the story does not state that fact already.

Nothing here logs, and a :class:`Problem` carries a code and a path, never a value.
"""

from __future__ import annotations

import calendar
import dataclasses
import math
import re
import unicodedata
from collections.abc import Callable, Collection, Iterator, Mapping, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, ValidationError

from .story import CATEGORY, NOTE_HEADINGS

SCHEMA_ID = "onvizit.previsit/1"
EXTRAS_KEY = "_onvizit"
SOURCE_STATUSES = frozenset({"answered", "told_confirmed", "derived", "model", "template"})
#: A "don't know" is an answer, not an option code: it fills nothing and is not a gap of the map.
NOT_OPTIONS = frozenset({"unknown"})
#: Owner decision 221, C-MED condition 1: an answered "Bilmiyorum" is an answer, never an empty cell. A
#: text field says it in the EHR's word ("Bilmiyor", as ehr_map.yaml); an option field takes the map's own
#: option for ``unknown`` where its form has one, else stays empty and the query answer lists it
#: (``summary.unanswered``, reason ``bilmiyor``). Only an unasked or unreached item is empty.
UNKNOWN_TEXT = "Bilmiyor"
UNKNOWN = "unknown"
#: The length of a field that takes the patient's own words for an "other" answer, where the map gives
#: the field none: what a patient said is never written whole into a field without a bound.
OTHER_TEXT_MAX = 200

_CODE = re.compile(r"[a-z0-9_]{1,48}")
_VERSION = re.compile(r"[a-z0-9][a-z0-9._-]{0,47}")
_DIGITS = re.compile(r"[0-9]{1,6}")
_COUNT = re.compile(r"[1-9][0-9]{0,4}")
_DECIMAL = re.compile(r"[0-9]{1,3}(?:[.,][0-9])?")
_DATE = re.compile(r"([0-9]{2})\.([0-9]{2})\.([0-9]{4})")
# Anything that looks like an address, a selector or script does not belong in a neutral map.
_NOT_NEUTRAL = re.compile(
    r"://|https?:|www\.|\$\(|[<>{}\\]|\b[a-z0-9-]+\.(?:com|net|org|gov|edu|local|internal|tr)\b"
    r"|\b[0-9]{1,3}(?:\.[0-9]{1,3}){3}\b|queryselector|getelementbyid|\bselector\b|(?-i:\b(?:POST|GET)\b)",
    re.IGNORECASE,
)
_ONSET_KINDS = {"count": "text", "unit": "single", "date": "date"}
#: The story sub-headings a structured history field of a department form can take whole.
SECTION_HEADINGS = ("past", "medicines", "allergies", "family", "social")
#: The keys of one entry of a ``list`` diagnosis block (a suggestion, never a diagnosis).
ENTRY_KEYS = frozenset({"status", "icd10", "icd11", "mapping", "side"})
_ENTRY_SIDES = ("", "Sağ", "Sol", "Bilateral")


class FieldMapError(ValueError):
    """The field map is not a neutral, consistent map."""


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Option(_Model):
    value: str
    label: str


class Translation(_Model):
    """A booth option code as the form takes it: an option value and, where the form has no exact
    option, the text that keeps the patient's word."""

    value: str
    text: str = ""


class Condition(_Model):
    field: str
    value: str


class Source(_Model):
    """Where a field's value comes from.

    Besides the general form's rules, three serve department forms: ``text`` writes a text field from
    an option code through ``values`` (the map's own text per code) or, with ``free_text``, from the
    patient's reply on one line; ``flags`` ticks the option of every yes/no item of ``options`` that
    was answered "yes"; ``date`` writes a date the patient gave, never one after the visit. ``section``
    serves a form with a structured history field (Özgeçmiş, Soygeçmiş, medicines, allergies, habits):
    the story's line under ``heading`` moves into that field whole, so it is written once.

    From the general map ``muayene-2`` on (draft, docs/review/signoff-r31-forms.md): ``facts`` fills a text
    field with the story's sentences of ``items`` (the allergies, the medicines, the operations, smoking,
    alcohol), and the story keeps them; a ``multi`` rule may name ``other_value``, the option ticked
    whenever ``other_field`` gets words, and ``regions``, the option of each body-map region the patient
    tapped (RB-59)."""

    rule: Literal[
        "complaint",
        "story",
        "onset",
        "choice",
        "number",
        "multi",
        "days_ago",
        "text",
        "flags",
        "date",
        "section",
        "facts",
    ]
    item: str = ""
    #: The items of a ``facts`` field: their sentences of the story fill it.
    items: list[str] = []
    slot: Literal["", "count", "unit", "date"] = ""
    values: dict[str, str] = {}
    not_written: list[str] = []
    options: dict[str, Translation] = {}
    other_field: str = ""
    #: The option ticked whenever ``other_field`` holds words (a description of the "other" answer).
    other_value: str = ""
    #: Body-map region code (RB-59) to the option, and the words kept, of a tapped region.
    regions: dict[str, Translation] = {}
    max: int = 0
    free_text: bool = False
    #: The story sub-heading a note of this field is filed under; empty: the item's own, else symptoms.
    heading: Literal["", "complaint", "symptoms", "past", "medicines", "allergies", "family", "social"] = ""


class Field(_Model):
    id: str
    label: str
    kind: Literal["text", "single", "multi", "date"]
    fill: Literal["always", "obstetric", "never"]
    options: list[Option] = []
    writable: list[str] = []
    max_length: int | None = None
    required: bool = False
    only_if: Condition | None = None
    source: Source | None = None


class Part(_Model):
    id: str
    label: str
    fields: list[Field]


class OnsetCategory(_Model):
    count: int | None = None
    unit: str = ""
    text: str = ""


class Onset(_Model):
    amount_item: str
    unit_item: str
    units: dict[str, str]
    count_items: dict[str, str]
    limits: dict[str, int]
    steps: dict[str, Literal["day", "week", "month", "year"]]
    category_item: str
    categories: dict[str, OnsetCategory]
    note_label: str


class Diagnosis(_Model):
    """Where the form takes diagnoses. ``popup``: the general form's block, whose rows and code stay
    empty. ``list``: a department form's diagnosis list, whose rows are the ICD suggestions as entries
    marked ``suggestion`` (:func:`diagnosis_entry_ok`); ``versions`` are its coding systems, the
    active one first, and it has no code field."""

    part: str
    version_field: str
    versions: list[str]
    rows_field: str
    code_field: str = ""
    kind: Literal["popup", "list"] = "popup"


class DeclaredItem(_Model):
    item: str
    label: str
    unit: str


class Declared(_Model):
    heading: str
    suffix: str
    items: list[DeclaredItem]


class Obstetric(_Model):
    """When a visit is obstetric, so the ``fill: obstetric`` fields are filled: the department is one
    of ``departments`` or an answer is one of ``when``, and no answer is one of ``never``."""

    departments: list[str] = []
    when: dict[str, list[str]] = {}
    never: dict[str, list[str]] = {}


class HistoryTopic(_Model):
    """One history topic the row carries as a value of its own (``_onvizit.history``): the story's
    sentences of its items."""

    id: Literal["allergies", "medicines", "surgeries", "smoking", "alcohol"]
    items: list[str]


class History(_Model):
    topics: list[HistoryTopic]


class Followups(_Model):
    """How the answer to a model-phrased follow-up question (an "ek soru") is filed in the story text:
    ``<label>: <question> <answer>.`` under the heading of the fact it followed from, else ``heading``."""

    label: str
    heading: Literal["complaint", "symptoms", "past", "medicines", "allergies", "family", "social"] = (
        "symptoms"
    )


class FieldMap(_Model):
    version: str
    status: Literal["draft", "signed"]
    #: Department codes this map is for; empty: the general map every other department uses.
    departments: list[str] = []
    #: The version of the map this one was composed on (``form_maps.compose``); empty for a whole map.
    base: str = ""
    parts: list[Part]
    onset: Onset
    diagnosis: Diagnosis
    declared: Declared
    obstetric: Obstetric | None = None
    #: From ``muayene-2`` on: the history topics written as values of their own, and the follow-ups.
    history: History | None = None
    followups: Followups | None = None

    def fields(self) -> Iterator[Field]:
        for part in self.parts:
            yield from part.fields


def text_limit(field: Field, field_map: FieldMap) -> int | None:
    """The most characters ``field`` may hold: the map's own ``max_length``, or :data:`OTHER_TEXT_MAX`
    for a field that takes the patient's words for an "other" answer; None for no bound."""
    if field.max_length is not None:
        return field.max_length
    takes_words = any(f.source is not None and f.source.other_field == field.id for f in field_map.fields())
    return OTHER_TEXT_MAX if takes_words else None


@dataclass(frozen=True)
class Problem:
    """Why a form JSON is refused: a code and the path of the field. Never the value."""

    code: str
    path: str


@dataclass(frozen=True)
class FormBuild:
    content: dict[str, Any]
    #: Lines the builder added to the story text because the form has no structured place for them.
    notes: tuple[str, ...]
    #: (item, option code) pairs the map has no rule for; nothing was guessed for them.
    unmapped: tuple[tuple[str, str], ...]


# ---------------------------------------------------------------- loading


def load(path: Path) -> FieldMap:
    return loads(path.read_text(encoding="utf-8"))


def loads(text: str) -> FieldMap:
    try:
        field_map = FieldMap.model_validate(yaml.safe_load(text))
    except yaml.YAMLError:
        raise FieldMapError("the field map is not YAML") from None
    except ValidationError as exc:
        raise shape_error(exc) from None
    return check(field_map)


def check(field_map: FieldMap) -> FieldMap:
    """``field_map`` itself when it is a consistent neutral map; :class:`FieldMapError` otherwise."""
    problems = _map_problems(field_map)
    if problems:
        raise FieldMapError("; ".join(problems))
    return field_map


def shape_error(exc: ValidationError) -> FieldMapError:
    where = sorted(
        {".".join(str(step) for step in error["loc"]) + ": " + error["type"] for error in exc.errors()}
    )
    return FieldMapError("the field map does not have the neutral shape: " + "; ".join(where))


def _strings(node: Any) -> Iterator[str]:
    if isinstance(node, str):
        yield node
    elif isinstance(node, dict):
        for key, value in node.items():
            yield from _strings(key)
            yield from _strings(value)
    elif isinstance(node, list):
        for value in node:
            yield from _strings(value)


def _rule(field: Field) -> tuple[str, str]:
    return ("", "") if field.source is None else (field.source.rule, field.source.slot)


def _other_ok(name: str, by_id: Mapping[str, Field]) -> bool:
    target = by_id.get(name)
    return name == "" or (target is not None and target.kind == "text" and target.source is None)


_RuleCheck = Callable[[Field, Source, set[str], Mapping[str, Field]], bool]
_RULE_FITS: dict[str, _RuleCheck] = {
    "complaint": lambda f, s, allowed, by_id: f.kind == "text" and bool(s.item),
    "story": lambda f, s, allowed, by_id: f.kind == "text",
    "onset": lambda f, s, allowed, by_id: _ONSET_KINDS.get(s.slot) == f.kind,
    "choice": lambda f, s, allowed, by_id: (
        f.kind == "single" and bool(s.item) and bool(s.values) and set(s.values.values()) <= allowed
    ),
    "number": lambda f, s, allowed, by_id: (
        bool(s.item)
        and (f.kind == "text" or (f.kind == "single" and {str(n) for n in range(s.max + 1)} <= allowed))
    ),
    "multi": lambda f, s, allowed, by_id: (
        f.kind == "multi"
        and bool(s.item)
        and {t.value for t in [*s.options.values(), *s.regions.values()]} <= allowed
        and _other_ok(s.other_field, by_id)
        and (not s.other_value or (s.other_value in allowed and bool(s.other_field)))
    ),
    "days_ago": lambda f, s, allowed, by_id: f.kind == "date" and bool(s.item) and s.max > 0,
    "text": lambda f, s, allowed, by_id: f.kind == "text" and bool(s.item) and s.free_text != bool(s.values),
    "flags": lambda f, s, allowed, by_id: (
        f.kind == "multi"
        and not s.item
        and bool(s.options)
        and {t.value for t in s.options.values()} <= allowed
        and not any(t.text for t in s.options.values())
    ),
    "date": lambda f, s, allowed, by_id: f.kind == "date" and bool(s.item),
    "section": lambda f, s, allowed, by_id: f.kind == "text" and not s.item and s.heading in SECTION_HEADINGS,
    "facts": lambda f, s, allowed, by_id: f.kind == "text" and not s.item and bool(s.items),
}


def _field_problems(
    field: Field, seen: Mapping[str, Field], by_id: Mapping[str, Field], targets: set[str]
) -> list[str]:
    values = [option.value for option in field.options]
    out: list[str] = []
    if (field.kind in ("single", "multi")) != bool(values) or len(set(values)) != len(values):
        out.append("options must be listed once each, and only for choice fields")
    if not set(field.writable) <= set(values):
        out.append("writable is not among the options")
    condition = field.only_if
    if condition is not None and condition.value not in {
        option.value for option in getattr(seen.get(condition.field), "options", [])
    }:
        out.append("only_if must name an option of an earlier field")
    source = field.source
    if source is None:
        if field.fill != "never" and field.id not in targets:
            out.append("no source for a field the booth fills")
        return out
    if field.fill == "never":
        out.append("never-fill field has a source")
    if not _RULE_FITS[source.rule](field, source, set(field.writable or values), by_id):
        out.append(
            f"the {source.rule} rule does not fit: it needs an item, a field of the right kind, values among"
            " the writable options and a free-text other_field"
        )
    return out


def _bad_category(category: OnsetCategory, unit_values: set[str]) -> bool:
    return (
        (category.count is None) == (category.text == "")
        or bool(category.unit) != bool(category.count)
        or (category.count or 0) < 0
        or (category.unit != "" and category.unit not in unit_values)
    )


def _map_problems(field_map: FieldMap) -> list[str]:
    out: list[str] = []
    if any(_NOT_NEUTRAL.search(text) for text in _strings(field_map.model_dump())):
        out.append("not neutral: a value looks like an address, a selector or script")
    fields = list(field_map.fields())
    ids = (
        [part.id for part in field_map.parts]
        + [f.id for f in fields]
        + [field_map.diagnosis.part, EXTRAS_KEY]
    )
    if len(set(ids)) != len(ids):
        out.append("duplicate id")
    by_id = {f.id: f for f in fields}
    targets = {f.source.other_field for f in fields if f.source is not None}
    seen: dict[str, Field] = {}
    for field in fields:
        out += [f"{field.id}: {problem}" for problem in _field_problems(field, seen, by_id, targets)]
        seen[field.id] = field
    rules = [_rule(f) for f in fields]
    for wanted in (
        ("complaint", ""),
        ("story", ""),
        ("onset", "count"),
        ("onset", "unit"),
        ("onset", "date"),
    ):
        if rules.count(wanted) != 1:
            out.append(f"exactly one field must carry {' '.join(wanted).strip()}")
    onset = field_map.onset
    unit_values = {option.value for f in fields if _rule(f) == ("onset", "unit") for option in f.options}
    if not (set(onset.units.values()) | set(onset.count_items.values())) <= unit_values:
        out.append("onset units must be options of the unit field")
    if set(onset.limits) != unit_values or set(onset.steps) != unit_values:
        out.append("onset limits and steps must name every unit")
    if any(_bad_category(category, unit_values) for category in onset.categories.values()):
        out.append("onset categories: each is a count (with its unit unless zero) or a text")
    if not field_map.diagnosis.versions:
        out.append("diagnosis: no ICD version listed")
    if (field_map.diagnosis.kind == "popup") != bool(field_map.diagnosis.code_field):
        out.append("diagnosis: a popup block has a code field, a list has none")
    if not _VERSION.fullmatch(field_map.version):
        out.append("version must be a short name of lower-case letters, digits, dash and dot")
    codes = field_map.departments
    if not all(_CODE.fullmatch(code) for code in codes) or len(set(codes)) != len(codes):
        out.append("departments must be department codes, each once")
    if field_map.history is not None:
        topics = [topic.id for topic in field_map.history.topics]
        if (
            not topics
            or len(set(topics)) != len(topics)
            or not all(t.items for t in field_map.history.topics)
        ):
            out.append("history: each topic once, each with its items")
    return out


# ---------------------------------------------------------------- reading answers


def _codes(value: Any) -> list[str]:
    raw = [value] if isinstance(value, str) else value if isinstance(value, list | tuple) else []
    return [
        code for code in raw if isinstance(code, str) and _CODE.fullmatch(code) and code not in NOT_OPTIONS
    ]


def _first(value: Any) -> str:
    return next(iter(_codes(value)), "")


def _as_int(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, float) and value.is_integer():
        value = int(value)  # the pack's number kind may hand a whole number over as 3.0
    if isinstance(value, int):
        return value if value >= 0 else None
    if isinstance(value, str) and _DIGITS.fullmatch(value):
        return int(value)
    return None


def _declared_number(value: Any) -> str:
    if isinstance(value, bool):
        return ""
    if isinstance(value, int | float):
        return format(value, "g").replace(".", ",") if math.isfinite(value) and 0 <= value < 1000 else ""
    return value.replace(".", ",") if isinstance(value, str) and _DECIMAL.fullmatch(value) else ""


def _given_date(value: Any) -> date | None:
    """A date the patient gave, as ``DD.MM.YYYY`` or ``YYYY-MM-DD``; anything else is no date."""
    if not isinstance(value, str):
        return None
    try:
        return _parse(value) or date.fromisoformat(value)
    except ValueError:
        return None


def _one_line(value: Any) -> str:
    return " ".join(value.split()) if isinstance(value, str) else ""


def _fold(text: str) -> str:
    return text.replace("İ", "i").replace("I", "ı").lower()


def _fmt(day: date) -> str:
    return f"{day.day:02d}.{day.month:02d}.{day.year:04d}"


def _parse(text: str) -> date | None:
    match = _DATE.fullmatch(text)
    if match is None:
        return None
    try:
        return date(int(match[3]), int(match[2]), int(match[1]))
    except ValueError:
        return None


def _back(day: date, count: int, step: str) -> date:
    """`day` minus `count` steps; months and years are calendar steps, clamped to the month's end."""
    if step == "day":
        return day - timedelta(days=count)
    if step == "week":
        return day - timedelta(weeks=count)
    year, month0 = divmod(day.year * 12 + day.month - 1 - count * (12 if step == "year" else 1), 12)
    return date(year, month0 + 1, min(day.day, calendar.monthrange(year, month0 + 1)[1]))


def _holds(condition: Condition | None, flat: Mapping[str, Any]) -> bool:
    return condition is None or flat.get(condition.field) == condition.value


def _unfilled(flat: Mapping[str, Any], field_map: FieldMap) -> list[str]:
    return [f.id for f in field_map.fields() if f.required and _holds(f.only_if, flat) and not flat.get(f.id)]


# ---------------------------------------------------------------- building


@dataclass(frozen=True)
class _Note:
    step: str
    label: str
    text: str
    item: str


@dataclass(frozen=True)
class _Onset:
    count: str = ""
    unit: str = ""
    start: str = ""
    item: str = ""
    note: str = ""
    #: The item the unit was read from (the unit question, or the count item that implies it).
    unit_item: str = ""


def _resolve_onset(answers: Mapping[str, Any], field_map: FieldMap, visit: date) -> _Onset:
    onset = field_map.onset
    labels = {
        o.value: o.label for f in field_map.fields() if _rule(f) == ("onset", "unit") for o in f.options
    }
    amount_unit = onset.units.get(_first(answers.get(onset.unit_item)), "")
    for item, unit in [(onset.amount_item, amount_unit), *onset.count_items.items()]:
        given = answers.get(item)
        count = _as_int(given)
        if unit and count is None and (part := _declared_number(given)):
            # "1,5 hafta": not a count the form takes, and not to be replaced by a vaguer phrase.
            return _Onset(note=f"{part} {labels[unit]}", item=item)
        if not count or not unit:
            continue
        if count > onset.limits[unit]:
            return _Onset(note=f"{count} {labels[unit]}", item=item)
        unit_item = onset.unit_item if item == onset.amount_item else item
        return _Onset(
            str(count), unit, _fmt(_back(visit, count, onset.steps[unit])), item, unit_item=unit_item
        )
    category = onset.categories.get(_first(answers.get(onset.category_item)))
    if category is None:
        return _Onset()
    item = onset.category_item
    if category.count is None:
        return _Onset(note=category.text, item=item)
    if not category.unit:
        return _Onset(start=_fmt(visit), item=item)
    start = _fmt(_back(visit, category.count, onset.steps[category.unit]))
    return _Onset(str(category.count), category.unit, start, item, unit_item=item)


@dataclass(frozen=True)
class _Cell:
    value: Any
    item: str = ""
    status: str = ""
    notes: tuple[_Note, ...] = ()
    unmapped: tuple[tuple[str, str], ...] = ()
    other: tuple[str, str] = ("", "")


@dataclass(frozen=True)
class _Context:
    answers: Mapping[str, Any]
    visit: date
    complaint: str
    placed_status: str
    onset: _Onset
    pending: dict[str, tuple[str, str]]
    other_texts: Mapping[str, str]
    #: The story's sentences: (the facts each states, its text), in the story's order.
    sentences: Sequence[tuple[Collection[str], str]] = ()
    #: Item to the body-map regions the patient tapped for it (RB-59).
    regions: Mapping[str, Sequence[str]] = dataclasses.field(default_factory=dict)


def _note(field: Field, source: Source, text: str) -> _Note:
    return _Note(source.heading or CATEGORY.get(source.item, "symptoms"), field.label, text, source.item)


def _in_form_order(values: Collection[str], field: Field) -> list[str]:
    return [option.value for option in field.options if option.value in values]


def _said_unknown(answer: Any) -> bool:
    raw = [answer] if isinstance(answer, str) else answer if isinstance(answer, list | tuple) else []
    return UNKNOWN in raw


def _fill_text(field: Field, source: Source, answer: Any) -> _Cell:
    if source.free_text:
        text = _one_line(answer)
        return _Cell(UNKNOWN_TEXT if text in NOT_OPTIONS else text[: field.max_length].rstrip(), source.item)
    codes = _codes(answer)
    texts = dict.fromkeys(source.values[code] for code in codes if code in source.values)
    if _said_unknown(answer) and not texts:
        texts = {source.values.get(UNKNOWN, UNKNOWN_TEXT): None}
    unknown = tuple(
        (source.item, code) for code in codes if code not in source.values and code not in source.not_written
    )
    return _Cell("; ".join(texts)[: field.max_length].rstrip(), source.item, unmapped=unknown)


def _fill_multi(field: Field, source: Source, ctx: _Context) -> _Cell:
    values: set[str] = set()
    texts: list[str] = []
    unmapped: list[tuple[str, str]] = []
    said = [(code, source.options) for code in _codes(ctx.answers.get(source.item))]
    if not said and _said_unknown(ctx.answers.get(source.item)) and UNKNOWN in source.options:
        said = [(UNKNOWN, source.options)]
    # A tapped region of the body map (RB-59) is one more answer, through the map's own region table.
    if source.regions:
        said += [(code, source.regions) for code in _codes(ctx.regions.get(source.item))]
    for code, table in said:
        translation = table.get(code)
        if translation is None:
            if code not in source.not_written:
                unmapped.append((source.item, code))
            continue
        values.add(translation.value)
        if translation.text and translation.text not in texts:
            texts.append(translation.text)
    # The patient's own words for an "other" answer go beside the option, where the form has a field.
    spoken = _one_line(ctx.other_texts.get(source.item)) if source.other_field and values else ""
    joined = ", ".join([*texts, *([spoken] if spoken else [])])
    if joined and source.other_value:
        values.add(source.other_value)  # a description is never written without its "other" option
    notes = (_note(field, source, joined),) if joined and not source.other_field else ()
    return _Cell(
        _in_form_order(values, field),
        source.item,
        notes=notes,
        unmapped=tuple(unmapped),
        other=(source.other_field, joined),
    )


def _topic_text(
    items: Collection[str], sentences: Sequence[tuple[Collection[str], str]], limit: int | None
) -> str:
    """The story's sentences that state one of ``items``, on one line, as many whole sentences as
    ``limit`` allows: the story keeps every one of them, so nothing is lost when one does not fit."""
    out = ""
    for ids, text in sentences:
        sentence = _one_line(text)
        joined = f"{out} {sentence}".strip()
        if set(ids) & set(items) and sentence and (limit is None or len(joined) <= limit):
            out = joined
    return out


def _fill_facts(field: Field, source: Source, ctx: _Context) -> _Cell:
    text = _topic_text(source.items, ctx.sentences, field.max_length)
    item = next((i for ids, _ in ctx.sentences for i in ids if i in source.items), "")
    return _Cell(text, item if text else "")


# Kit 3f.2e (owner check): «başım ağrıyor, Dün başladı, artarak devam etti» put the onset and the course
# in the complaint field; they belong to the story (and the onset fields). A later clause about when it
# started or how it went is dropped from the complaint; the first clause is always kept.
_COURSE = re.compile(
    r"(?:basla|devam|seyr|artarak|azalarak|giderek|beri\b|\bonce\b|gundur|haftadir|aydir|yildir|"
    r"sabahtan|aksamdan|dun\b|bugun\b|gecen\b)"
)
_CLAUSE = re.compile(r"\s*[,;.]\s*")


def _ascii(text: str) -> str:
    folded = unicodedata.normalize("NFKD", _fold(text))
    return "".join(ch for ch in folded if not unicodedata.combining(ch)).replace("ı", "i")


def complaint_only(text: str) -> str:
    """The complaint without trailing onset or course clauses («başım ağrıyor, dün başladı, artarak devam
    etti» → «başım ağrıyor»). A single clause («Üç gündür göğüs ağrısı») is kept as written."""
    clauses = [c for c in _CLAUSE.split(text.strip()) if c]
    if len(clauses) < 2:
        return text.strip()
    kept = [clauses[0]]
    for clause in clauses[1:]:
        if _COURSE.search(_ascii(clause)):
            break
        kept.append(clause)
    return ", ".join(kept)


def _fill(field: Field, ctx: _Context) -> _Cell:
    source = field.source
    if source is None:
        text, item = ctx.pending.get(field.id, ("", ""))
        return _Cell(text[: field.max_length or OTHER_TEXT_MAX].rstrip(), item)
    answer = ctx.answers.get(source.item)
    if source.rule == "complaint":
        text = complaint_only(ctx.complaint)
        return _Cell(text[: field.max_length], source.item, ctx.placed_status)
    if source.rule in ("story", "section"):
        return _Cell("")  # placed from the finished story text (:func:`_place_sections`)
    if source.rule == "facts":
        return _fill_facts(field, source, ctx)
    if source.rule == "onset":
        value = {"count": ctx.onset.count, "unit": ctx.onset.unit, "date": ctx.onset.start}[source.slot]
        item = ctx.onset.unit_item if source.slot == "unit" else ctx.onset.item
        return _Cell(value, item, "derived" if source.slot == "date" else "")
    if source.rule == "choice":
        codes = _codes(answer)
        found = {source.values[code] for code in codes if code in source.values}
        if not found and _said_unknown(answer) and UNKNOWN in source.values:
            found = {source.values[UNKNOWN]}
        unknown = tuple(
            (source.item, code)
            for code in codes
            if code not in source.values and code not in source.not_written
        )
        return _Cell(found.pop() if len(found) == 1 else "", source.item, unmapped=unknown)
    if source.rule == "number":
        number = _as_int(answer)
        if number is None:
            return _Cell("")
        if number > source.max:
            return _Cell("", notes=(_note(field, source, str(number)),))
        return _Cell(str(number), source.item)
    if source.rule == "days_ago":
        days = _as_int(answer)
        if days is None or days > source.max:
            return _Cell("")
        return _Cell(_fmt(ctx.visit - timedelta(days=days)), source.item)
    if source.rule == "text":
        return _fill_text(field, source, answer)
    if source.rule == "date":
        day = _given_date(answer)
        return _Cell("" if day is None or day > ctx.visit else _fmt(day), source.item)
    if source.rule == "flags":
        said = [(item, t.value) for item, t in source.options.items() if ctx.answers.get(item) == "yes"]
        return _Cell(_in_form_order({value for _, value in said}, field), said[0][0] if said else "")
    return _fill_multi(field, source, ctx)


def _carried(story: str, sentence: str) -> bool:
    """Whether a line of ``story`` holds ``sentence`` as a whole sentence. Looking for the bare text
    would let any story that happens to hold the same digits or word swallow the answer."""
    wanted = re.escape(_fold(sentence.rstrip(".")))
    return re.search(rf"(?m)(?:^|\s){wanted}\s*(?:\.|$)", _fold(story)) is not None


def _file(story: str, heading: str, sentence: str) -> str:
    """``story`` with ``sentence`` under ``heading``: on that heading's line, or on a new line at the
    heading's place in the fixed order when the story has none."""
    order = list(dict.fromkeys(NOTE_HEADINGS.values()))
    lines = story.splitlines()

    def head(line: str) -> str:
        return line.split(":", 1)[0].strip() if ":" in line else ""

    for n, line in enumerate(lines):
        if head(line) == heading:
            lines[n] = f"{line.rstrip()} {sentence}"
            return "\n".join(lines)
    rank = order.index(heading) if heading in order else len(order)
    at = max(
        (
            n + 1
            for n, line in enumerate(lines)
            if (order.index(head(line)) if head(line) in order else -1) <= rank
        ),
        default=0,
    )
    lines.insert(at, f"{heading}: {sentence}")
    return "\n".join(lines)


def _place_sections(text: str, field_map: FieldMap, content: dict[str, Any], flat: dict[str, Any]) -> str:
    """``text`` without the lines a ``section`` field takes: each such line moves whole into its field.
    A line longer than the field's bound stays in the story, so nothing is cut."""
    lines = text.splitlines()
    for part in field_map.parts:
        for field in part.fields:
            if _rule(field)[0] != "section" or field.source is None:
                continue
            heading = NOTE_HEADINGS[field.source.heading]
            for n, line in enumerate(lines):
                head, _, body = line.partition(": ")
                if head == heading and body and (field.max_length is None or len(body) <= field.max_length):
                    content[part.id][field.id] = flat[field.id] = body
                    del lines[n]
                    break
    return "\n".join(lines)


def obstetric_visit(answers: Mapping[str, Any], department: str, field_map: FieldMap) -> bool:
    """Whether the ``fill: obstetric`` fields are filled for this visit, by the map's own rule. A map
    without the rule never fills them."""
    rule = field_map.obstetric
    if rule is None:
        return False

    def holds(table: Mapping[str, list[str]]) -> bool:
        return any(set(_codes(answers.get(item))) & set(codes) for item, codes in table.items())

    return not holds(rule.never) and (department in rule.departments or holds(rule.when))


def _followup_sentences(
    followups: Sequence[tuple[str, str, str]], rule: Followups | None
) -> list[tuple[str, str]]:
    """(sentence, sub-heading) of each answered follow-up: ``<label>: <question> <answer>.`` under the
    heading of the fact it followed from, else the rule's own. None without the rule."""
    out: list[tuple[str, str]] = []
    if rule is None:
        return out
    for step, question, answer in followups:
        said = _one_line(answer).rstrip(" .")
        if said:
            heading = NOTE_HEADINGS.get(step) or NOTE_HEADINGS[rule.heading]
            out.append((f"{rule.label}: {_one_line(question)} {said}.", heading))
    return out


#: Form audit 2026-12-24 (C-FORM item 4): the items whose "yes" makes the complaint a pain (as
#: ``told_derivations._PAIN_COMPLAINTS``).
_PAIN_YES_ITEMS = ("pain_present", "headache_present", "chest_pain_present", "abdominal_pain")


#: C-MED ruling 2026-12-24: the confirmed statuses a severity may have to be copied into the pain score.
_CONFIRMED = ("answered", "told_confirmed")
#: Pain word stems (folded) of the opening complaint: the complaint is the pain.
_PAIN_WORDS = ("agri", "aci", "sanci", "sizla", "zonkl")


def _complaint_is_pain(complaint: str) -> bool:
    """C-MED ruling 2026-12-24: the opening complaint names a pain ("başım ağrıyor", "kalçam çok acıyor")."""
    from .understand import tokens

    return any(w.startswith(_PAIN_WORDS) for w in tokens(complaint))


def _pain_score_from_severity(
    answers: Mapping[str, Any], how: Mapping[str, str], complaint: str = ""
) -> tuple[Mapping[str, Any], Mapping[str, str]]:
    """Form audit 2026-12-24 (C-FORM item 4): the 0-10 pain score (``4229_LS``) left empty while the
    patient gave the complaint's 0-10 severity ("Şiddetini 10 üzerinden 5 olarak veriyor") and the
    opening complaint is the pain and the severity is confirmed (C-MED ruling 2026-12-24): the form writes
    that number, with the severity's own status. Form only: the
    answers the triage reads are not changed. A pain score of its own, "bilmiyorum", or a severity that
    is no whole number 0-10, or no pain: nothing."""
    severity = answers.get("severity")
    if (
        answers.get("pain_score") not in (None, "")
        or isinstance(severity, bool)
        or not isinstance(severity, int | float)
        or severity != int(severity)
        or not 0 <= severity <= 10
        or not any(answers.get(i) == "yes" for i in _PAIN_YES_ITEMS)
        or how.get("severity", "answered") not in _CONFIRMED
        or not _complaint_is_pain(complaint)
    ):
        return answers, how
    statuses = {**how, "pain_score": how.get("severity", "answered")}
    return {**answers, "pain_score": int(severity)}, statuses


def build_form(
    answers: Mapping[str, Any],
    *,
    visit_date: date,
    field_map: FieldMap,
    complaint: str = "",
    story: str = "",
    obstetric: bool = False,
    statuses: Mapping[str, str] | None = None,
    placed_status: str = "model",
    icd_version: str = "11",
    stated: Collection[str] = (),
    other_texts: Mapping[str, str] | None = None,
    sentences: Sequence[tuple[Collection[str], str]] = (),
    followups: Sequence[tuple[str, str, str]] = (),
    regions: Mapping[str, Sequence[str]] | None = None,
) -> FormBuild:
    """Form JSON from confirmed answers.

    `answers` maps a booth item id to its confirmed coded value: an option code, a list of option
    codes, ``"yes"``/``"no"`` or a number. `complaint` and `story` are the two written texts, already
    validated by their own stage; they are only placed. `obstetric` says the obstetric module ran.
    `statuses` says how an item was confirmed (default ``answered``). `stated` names the items the
    story text already states: nothing is added to the story for them. `other_texts` holds the
    patient's own words for an item's "other" answer.

    Read only by a map that has the rule (``muayene-2`` on): `sentences` are the story's sentences as
    (the facts each states, its text), for a ``facts`` field and ``_onvizit.history``; `followups` are
    the answered follow-up questions as (the story step of the fact each followed from, the question,
    the answer); `regions` maps an item to the body-map regions the patient tapped for it.
    """
    if field_map.diagnosis.kind == "popup" and icd_version not in field_map.diagnosis.versions:
        raise ValueError("icd_version is not one the form knows")
    how = statuses or {}
    answers, how = _pain_score_from_severity(answers, how, complaint)
    onset = _resolve_onset(answers, field_map, visit_date)
    ctx = _Context(
        answers, visit_date, complaint, placed_status, onset, {}, other_texts or {}, sentences, regions or {}
    )
    flat: dict[str, Any] = {}
    sources: dict[str, dict[str, str]] = {}
    notes = [_Note("complaint", field_map.onset.note_label, onset.note, onset.item)] if onset.note else []
    unmapped: set[tuple[str, str]] = set()
    content: dict[str, Any] = {"schema": SCHEMA_ID, "form_map_version": field_map.version}
    for part in field_map.parts:
        block: dict[str, Any] = {}
        content[part.id] = block
        for field in part.fields:
            cell = _Cell([] if field.kind == "multi" else "")
            if (
                field.fill != "never"
                and (field.fill != "obstetric" or obstetric)
                and _holds(field.only_if, flat)
            ):
                cell = _fill(field, ctx)
            block[field.id] = flat[field.id] = cell.value
            ctx.pending[cell.other[0]] = (cell.other[1], cell.item)
            notes += cell.notes
            unmapped.update(cell.unmapped)
            if cell.value and cell.item:
                sources[field.id] = {
                    "item": cell.item,
                    "status": cell.status or how.get(cell.item, "answered"),
                }

    # What the form has no place for is a sentence under its fixed sub-heading, unless the story states
    # that fact already (`stated`) or carries the very sentence.
    text = story.strip()
    added: list[str] = []
    for note in notes:
        sentence = f"{note.label}: {note.text}."
        if note.item not in stated and not _carried(text, sentence):
            text = _file(text, NOTE_HEADINGS[note.step], sentence)
            added.append(sentence)
    declared = [
        f"{entry.label} {number} {entry.unit}"
        for entry in field_map.declared.items
        if entry.item not in stated and (number := _declared_number(answers.get(entry.item)))
    ]
    if declared:
        sentence = f"{', '.join(declared)} {field_map.declared.suffix}."
        sentence = ("İ" if sentence[0] == "i" else sentence[0].upper()) + sentence[1:]
        if not _carried(text, sentence):
            text = _file(text, field_map.declared.heading, sentence)
            added.append(sentence)
    # The answer to a follow-up question ("ek soru") is a sentence under the heading of the fact it
    # followed from; only a map with the rule files it.
    for sentence, heading in _followup_sentences(followups, field_map.followups):
        if not _carried(text, sentence):
            text = _file(text, heading, sentence)
            added.append(sentence)
    story_part, story_field = next(
        (p.id, f.id) for p in field_map.parts for f in p.fields if _rule(f)[0] == "story"
    )
    content[story_part][story_field] = _place_sections(text, field_map, content, flat)

    diagnosis = field_map.diagnosis
    if diagnosis.kind == "list":
        content[diagnosis.part] = {diagnosis.version_field: diagnosis.versions[0], diagnosis.rows_field: []}
    else:
        content[diagnosis.part] = {
            diagnosis.version_field: icd_version,
            diagnosis.rows_field: [],
            diagnosis.code_field: "",
        }
    content[EXTRAS_KEY] = {"unfilled_required": _unfilled(flat, field_map), "sources": sources}
    if field_map.history is not None:
        # The general form has no field of its own for these: each is a value of its own beside the
        # story, which keeps its sentences.
        content[EXTRAS_KEY]["history"] = {
            topic.id: _topic_text(topic.items, sentences, None) for topic in field_map.history.topics
        }
    return FormBuild(content, tuple(added), tuple(sorted(unmapped)))


# ---------------------------------------------------------------- validating


def _value_problems(
    field: Field, value: Any, flat: dict[str, Any], visit: date | None, limit: int | None
) -> list[str]:
    if field.kind == "multi":
        if not (isinstance(value, list) and all(isinstance(entry, str) for entry in value)):
            return ["wrong_type"]
    elif not isinstance(value, str):
        return ["wrong_type"]
    flat[field.id] = value
    if not value:
        return []
    if field.fill == "never":
        return ["never_fill"]
    out: list[str] = []
    if not _holds(field.only_if, flat):
        out.append("dependent_without_parent")
    allowed = [option.value for option in field.options]
    if field.kind == "multi":
        if not set(value) <= set(allowed):
            out.append("unknown_option")
        if len(set(value)) != len(value):
            out.append("duplicate_option")
    elif field.kind == "single":
        if value not in allowed:
            out.append("unknown_option")
        elif field.writable and value not in field.writable:
            out.append("not_writable")
    elif field.kind == "date":
        day = _parse(value)
        if day is None:
            out.append("bad_date")
        elif visit is not None and day > visit:
            out.append("future_date")
    else:
        if limit is not None and len(value) > limit:
            out.append("too_long")
        if _rule(field)[0] == "number" and not _DIGITS.fullmatch(value):
            out.append("not_a_number")
    return out


def _onset_problems(field_map: FieldMap, flat: Mapping[str, Any], visit: date | None) -> list[Problem]:
    paths = {
        _rule(f)[1]: (f"{p.id}.{f.id}", f.id)
        for p in field_map.parts
        for f in p.fields
        if _rule(f)[0] == "onset"
    }
    count, unit, start = (flat.get(paths[slot][1], "") for slot in ("count", "unit", "date"))
    count_path, date_path = paths["count"][0], paths["date"][0]
    if bool(count) != bool(unit):
        return [Problem("count_without_unit", count_path)]
    if not count:
        # No count was given, so the only start date that is not invented is the visit date
        # itself, and only where the map has a same-day category.
        same_day = any(c.count == 0 for c in field_map.onset.categories.values())
        if start and not (same_day and (visit is None or _parse(start) == visit)):
            return [Problem("date_without_count", date_path)]
        return []
    limit = field_map.onset.limits.get(unit)
    if limit is None:
        return []
    if not _COUNT.fullmatch(count):
        return [Problem("bad_count", count_path)]
    if int(count) > limit:
        return [Problem("count_over_limit", count_path)]
    if not start:
        return [Problem("count_without_date", date_path)]
    if visit is not None and _parse(start) != _back(visit, int(count), field_map.onset.steps[unit]):
        return [Problem("date_mismatch", date_path)]
    return []


def _other_problems(field_map: FieldMap, flat: Mapping[str, Any]) -> list[Problem]:
    """A description of an "other" answer is never written without the option the map ticks for it."""
    return [
        Problem("other_without_option", f"{part.id}.{f.id}")
        for part in field_map.parts
        for f in part.fields
        if f.source is not None
        and f.source.other_value
        and flat.get(f.source.other_field)
        and f.source.other_value not in (flat.get(f.id) or [])
    ]


def _history_ok(found: Any, field_map: FieldMap) -> bool:
    if field_map.history is None:
        return found is None
    wanted = {topic.id for topic in field_map.history.topics}
    return (
        isinstance(found, Mapping)
        and set(found) == wanted
        and all(isinstance(text, str) and "\n" not in text for text in found.values())
    )


def _code_ok(entry: Any, keys: tuple[str, ...]) -> bool:
    return (
        isinstance(entry, Mapping)
        and set(entry) == set(keys)
        and all(isinstance(entry[key], str) and entry[key] for key in keys)
    )


def diagnosis_entry_ok(entry: Any) -> bool:
    """One row of a ``list`` diagnosis block: an ICD suggestion for the doctor, never a diagnosis. An
    ICD-10 code with its title, an ICD-11 code with its title and WHO URI, or both; with both, the
    mapping between them in the department form's own terms."""
    if not (isinstance(entry, Mapping) and set(entry) == ENTRY_KEYS and entry["status"] == "suggestion"):
        return False
    ten, eleven, mapping = entry["icd10"], entry["icd11"], entry["mapping"]
    ok10 = ten is None or _code_ok(ten, ("code", "title"))
    ok11 = eleven is None or (
        _code_ok(eleven, ("code", "title", "foundationUri"))
        and eleven["foundationUri"].replace("https://", "http://", 1).startswith("http://id.who.int/icd/")
    )
    both = ten is not None and eleven is not None
    ok_map = (mapping is None and not both) or (
        both
        and _code_ok(mapping, ("sourceSystem", "sourceCode", "targetSystem", "targetCode", "equivalence"))
        and (mapping["sourceCode"], mapping["targetCode"]) == (ten["code"], eleven["code"])
    )
    return (
        ok10 and ok11 and ok_map and (ten is not None or eleven is not None) and entry["side"] in _ENTRY_SIDES
    )


def _diagnosis_problems(block: Any, diagnosis: Diagnosis) -> list[Problem]:
    if not isinstance(block, Mapping):
        return [Problem("missing_part", diagnosis.part)]
    if diagnosis.kind == "list":
        known_list = (diagnosis.version_field, diagnosis.rows_field)
        out = [Problem("unknown_field", f"{diagnosis.part}.{key}") for key in block if key not in known_list]
        if block.get(diagnosis.version_field) not in diagnosis.versions:
            out.append(Problem("bad_icd_version", f"{diagnosis.part}.{diagnosis.version_field}"))
        rows = block.get(diagnosis.rows_field)
        if not (isinstance(rows, list) and all(diagnosis_entry_ok(entry) for entry in rows)):
            out.append(Problem("diagnosis_row", f"{diagnosis.part}.{diagnosis.rows_field}"))
        return out
    known = (diagnosis.version_field, diagnosis.rows_field, diagnosis.code_field)
    out = [Problem("unknown_field", f"{diagnosis.part}.{key}") for key in block if key not in known]
    if block.get(diagnosis.version_field) not in diagnosis.versions:
        out.append(Problem("bad_icd_version", f"{diagnosis.part}.{diagnosis.version_field}"))
    if block.get(diagnosis.rows_field) != []:
        out.append(Problem("diagnosis_row", f"{diagnosis.part}.{diagnosis.rows_field}"))
    if block.get(diagnosis.code_field) != "":
        out.append(Problem("diagnosis_code", f"{diagnosis.part}.{diagnosis.code_field}"))
    return out


def _source_ok(source: Any) -> bool:
    return (
        isinstance(source, Mapping)
        and set(source) == {"item", "status"}
        and isinstance(source["item"], str)
        and source["item"] != ""
        and isinstance(source["status"], str)
        and source["status"] in SOURCE_STATUSES
    )


def _extras_problems(extras: Any, flat: Mapping[str, Any], field_map: FieldMap) -> list[Problem]:
    if not isinstance(extras, Mapping):
        return [Problem("missing_part", EXTRAS_KEY)]
    out: list[Problem] = []
    if not _history_ok(extras.get("history"), field_map):
        out.append(Problem("bad_history", f"{EXTRAS_KEY}.history"))
    owed = extras.get("unfilled_required")
    if not isinstance(owed, list) or sorted(str(entry) for entry in owed) != sorted(
        _unfilled(flat, field_map)
    ):
        out.append(Problem("unfilled_required_mismatch", f"{EXTRAS_KEY}.unfilled_required"))
    sources = extras.get("sources", {})
    if not isinstance(sources, Mapping):
        return [*out, Problem("bad_source", f"{EXTRAS_KEY}.sources")]
    return out + [
        Problem("bad_source", f"{EXTRAS_KEY}.sources.{key}")
        for key, source in sources.items()
        if not (flat.get(key) and _source_ok(source))
    ]


def validate(
    content: Mapping[str, Any], field_map: FieldMap, *, visit_date: date | None = None
) -> list[Problem]:
    """Every reason `content` may not be written; an empty list means it may.

    With `visit_date` the dates are also checked against it: none in the future, and the start date
    equal to the visit date minus the count.
    """
    if not isinstance(content, Mapping):
        return [Problem("not_an_object", "")]
    out: list[Problem] = []
    if content.get("schema") != SCHEMA_ID:
        out.append(Problem("schema", "schema"))
    if content.get("form_map_version") != field_map.version:
        out.append(Problem("map_version", "form_map_version"))
    known = {
        "schema",
        "form_map_version",
        EXTRAS_KEY,
        field_map.diagnosis.part,
        *(p.id for p in field_map.parts),
    }
    out += [Problem("unknown_part", str(key)) for key in content if key not in known]
    flat: dict[str, Any] = {}
    for part in field_map.parts:
        block = content.get(part.id)
        if not isinstance(block, Mapping):
            out.append(Problem("missing_part", part.id))
            continue
        ids = {field.id for field in part.fields}
        out += [Problem("unknown_field", f"{part.id}.{key}") for key in block if key not in ids]
        for field in part.fields:
            path = f"{part.id}.{field.id}"
            if field.id not in block:
                out.append(Problem("missing_field", path))
                continue
            limit = text_limit(field, field_map)
            out += [
                Problem(code, path)
                for code in _value_problems(field, block[field.id], flat, visit_date, limit)
            ]
    out += _onset_problems(field_map, flat, visit_date)
    out += _other_problems(field_map, flat)
    out += _diagnosis_problems(content.get(field_map.diagnosis.part), field_map.diagnosis)
    out += _extras_problems(content.get(EXTRAS_KEY), flat, field_map)
    return out
