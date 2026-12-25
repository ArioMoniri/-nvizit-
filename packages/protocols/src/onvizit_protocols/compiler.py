"""Pack compiler: merges includes, validates structure and safety rules, hashes content and clips."""

from __future__ import annotations

import hashlib
import json
import re
import unicodedata
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .dsl import (
    Budget,
    Group,
    Item,
    Module,
    OrderLast,
    PackSpec,
    Page,
    Predicate,
    Protection,
    RedRule,
    Section,
    Signed,
    StaffLine,
    TextVariant,
    TriageTexts,
    Trigger,
    YellowRule,
)
from .spoken_i18n import to_spoken

__all__ = [
    "ClipText",
    "CompiledPack",
    "PackCompileError",
    "UnsignedValue",
    "clip_sha256",
    "compile_pack",
    "derived_sources",
    "load_pack_file",
    "normalise_clip_text",
]

_CHOICE_KINDS = {"single_choice", "multi_choice"}
_NUMERIC_KINDS = {"number", "scale"}
_YES_NO_VALUES = {"yes", "no", "unknown"}
_WS = re.compile(r"\s+")


class PackCompileError(ValueError):
    """A pack failed validation. The message names the pack and the offending element."""


@dataclass(frozen=True)
class ClipText:
    """One verbatim text and the normalised spoken form whose sha256 keys its TTS clip."""

    text_tr: str
    spoken_tr: str
    sha256: str


@dataclass(frozen=True)
class UnsignedValue:
    """A numeric value still waiting for physician sign-off (listed in the ops console)."""

    pack_id: str
    source_pack_id: str
    path: str
    value: float


@dataclass(frozen=True)
class CompiledPack:
    pack_id: str
    version: str
    department_code: str
    name_tr: str
    budget: Budget
    triage_texts: TriageTexts
    sections: tuple[Section, ...]
    groups: Mapping[str, Group]
    modules: Mapping[str, Module]
    items: Mapping[str, Item]
    item_order: tuple[str, ...]
    triggers: tuple[Trigger, ...]
    predecessors: Mapping[str, tuple[str, ...]]
    clarify: Mapping[str, str]
    red_rules: tuple[RedRule, ...]
    yellow_rules: tuple[YellowRule, ...]
    red_scripts: Mapping[str, str]
    hash: str
    clips: Mapping[str, ClipText]
    #: Pack ids this department pack is built from (includes first, then itself).
    source_pack_ids: tuple[str, ...] = ()
    #: The items written in the department pack itself, not in the common or differential packs it includes
    #: (owner decision 177: Vida asks the department's prepared follow-up questions, ``voices.asker``).
    own_items: frozenset[str] = frozenset()
    #: ``(before, after)`` → the yes/no items whose "yes" (answered or told) lifts that precedence row
    #: (``Precedence.unless_told``, pack revision 10).
    precedence_waivers: Mapping[tuple[str, str], tuple[str, ...]] = field(default_factory=dict)
    #: Conditionally required items (``protected`` rows of every part, pack revision 12).
    protections: tuple[Protection, ...] = ()
    #: Pack revision 15: the tiers whose RED-completing items are asked first (``red_completion``).
    red_completion_tiers: frozenset[str] = frozenset()
    #: Pack revision 15: the ``order_last`` rows that apply in this department.
    order_last: tuple[OrderLast, ...] = ()
    #: Pack revision 15: plain-language wordings (``text_simple_tr``) and conditional wordings
    #: (``text_variants``) by item id.
    simple: Mapping[str, str] = field(default_factory=dict)
    variants: Mapping[str, tuple[TextVariant, ...]] = field(default_factory=dict)
    #: Pack revision 15: items asked directly when the story told them, although a closed module holds
    #: them: their module is opened by a trigger on the item itself (the bleeding screen).
    self_opening: frozenset[str] = frozenset()
    #: Pack revision 18 (sign-off item 4): the staff-only "Doktor dikkatine" lines of every part.
    staff_lines: tuple[StaffLine, ...] = ()
    #: Pack revision 41 (owner decision 214): the one-screen pages, by their gate item.
    pages: Mapping[str, Page] = field(default_factory=dict)
    _unsigned: tuple[UnsignedValue, ...] = field(repr=False, default=())

    def unsigned_values(self) -> list[UnsignedValue]:
        return list(self._unsigned)

    def derived_items(self, source: str) -> tuple[str, ...]:
        """Items filled only from the values an answer to ``source`` states (never asked)."""
        return tuple(i for i in self.item_order if source in derived_sources(self.items[i]))

    def is_derived(self, item_id: str) -> bool:
        item = self.items.get(item_id)
        return item is not None and item.derived_from is not None

    def order_index(self, item_id: str) -> int:
        return self.item_order.index(item_id)

    def cost_s(self, item_id: str) -> float:
        item = self.items[item_id]
        signed = item.cost_s if item.cost_s is not None else self.budget.tier_costs[item.tier]
        return float(signed.value)


def derived_sources(item: Item) -> tuple[str, ...]:
    """The items an answer to which may record ``item`` (``derived_from`` and ``derived_also_from``)."""
    if item.derived_from is None:
        return ()
    return (item.derived_from, *(item.derived_also_from or ()))


def normalise_clip_text(text: str, language: str = "tr") -> str:
    """NFC, numerals expanded to words, whitespace collapsed: the text a clip is synthesised from."""
    return _WS.sub(" ", to_spoken(unicodedata.normalize("NFC", text), language)).strip()


def clip_sha256(spoken: str, language: str = "tr") -> str:
    """Clip key. Turkish keys are sha256(spoken) (the signed manifest predates other languages);
    every other language is domain-separated: sha256("<lang>:" + spoken)."""
    data = spoken if language == "tr" else f"{language}:{spoken}"
    return hashlib.sha256(data.encode("utf-8")).hexdigest()


#: The characters whose own clips are keyed apart from Viva's (owner decisions 177, 181, 202).
OWN_KEY_SPEAKERS = frozenset({"vida", "vela"})


def speaker_clip_sha256(spoken: str, language: str = "tr", speaker: str = "viva") -> str:
    """The clip key of a character's own clip of a text. Viva's is :func:`clip_sha256`. Vida's and Vela's
    have keys of their own, so Viva's clip of the same text stays hers: sha256("<speaker>:" + the same
    data), the data being ``spoken`` in Turkish and ``"<lang>:" + spoken`` in any other language
    (``sha256("vida:" + spoken)``, ``sha256("vida:en:" + spoken)``). Owner decision 202: Vida's told
    confirmations, generated live on the pod, are kept there under this key."""
    if speaker not in OWN_KEY_SPEAKERS:
        return clip_sha256(spoken, language)
    data = spoken if language == "tr" else f"{language}:{spoken}"
    return hashlib.sha256(f"{speaker}:{data}".encode()).hexdigest()


def _clip(text: str) -> ClipText:
    spoken = normalise_clip_text(text)
    return ClipText(text_tr=text, spoken_tr=spoken, sha256=clip_sha256(spoken))


def load_pack_file(path: Path) -> PackSpec:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return PackSpec.model_validate(data)


def _unique(pack_id: str, what: str, ids: Iterable[str]) -> None:
    seen: set[str] = set()
    for i in ids:
        if i in seen:
            raise PackCompileError(f"{pack_id}: duplicate {what} id '{i}'")
        seen.add(i)


def _walk_predicate(p: Predicate, path: str) -> Iterator[tuple[Predicate, str]]:
    yield p, path
    for name, children in (("all", p.all_), ("any", p.any_)):
        for i, child in enumerate(children or []):
            yield from _walk_predicate(child, f"{path}.{name}[{i}]")
    if p.not_ is not None:
        yield from _walk_predicate(p.not_, f"{path}.not")


def _check_predicate(pack_id: str, owner: str, pred: Predicate, items: Mapping[str, Item]) -> None:
    for p, _ in _walk_predicate(pred, owner):
        if p.item is None:
            continue
        item = items.get(p.item)
        if item is None:
            raise PackCompileError(f"{pack_id}: {owner} references unknown item '{p.item}'")
        (op,) = p.operators()
        if op == "answered":
            continue
        if op in {"gte", "gt", "lte", "lt"}:
            if item.kind not in _NUMERIC_KINDS:
                raise PackCompileError(f"{pack_id}: {owner} uses a numeric comparison on '{item.id}'")
            continue
        values = {"eq": [p.eq], "ne": [p.ne], "in_": p.in_, "contains": [p.contains]}[op] or []
        if op != "contains" and values and all(v == "unknown" for v in values):
            continue
        if op == "contains":
            if item.kind != "multi_choice":
                raise PackCompileError(f"{pack_id}: {owner} uses contains on non multi_choice '{item.id}'")
        elif item.kind not in {"yes_no", "single_choice"}:
            raise PackCompileError(f"{pack_id}: {owner} compares '{item.id}' of kind {item.kind} by value")
        allowed = _YES_NO_VALUES if item.kind == "yes_no" else {o.code for o in item.options} | {"unknown"}
        bad = [v for v in values if v not in allowed]
        if bad:
            raise PackCompileError(f"{pack_id}: {owner} uses unknown value(s) {bad} for '{item.id}'")


def _check_item(
    pack_id: str, item: Item, sections: set[str], modules: set[str], groups: Mapping[str, Group]
) -> None:
    where = f"{pack_id}: item '{item.id}'"
    if item.section not in sections:
        raise PackCompileError(f"{where} names unknown section '{item.section}'")
    if item.module is not None and item.module not in modules:
        raise PackCompileError(f"{where} names unknown module '{item.module}'")
    if item.group_id is not None and item.group_id not in groups:
        raise PackCompileError(f"{where} names unknown group '{item.group_id}'")
    if item.kind in _CHOICE_KINDS:
        if len(item.options) < 2:
            raise PackCompileError(f"{where} needs at least two options")
        _unique(pack_id, f"option (item {item.id})", (o.code for o in item.options))
    elif item.options:
        raise PackCompileError(f"{where}: options are only allowed on choice items")
    if item.unit is not None and item.kind not in _NUMERIC_KINDS:
        raise PackCompileError(f"{where}: unit is only allowed on number or scale items")
    if item.kind == "scale" and (item.min is None or item.max is None):
        raise PackCompileError(f"{where}: a scale item needs min and max")
    if item.min is not None and item.max is not None and item.min > item.max:
        raise PackCompileError(f"{where}: min must not exceed max")
    if item.red_flag:
        group = groups.get(item.group_id) if item.group_id else None
        if item.kind == "multi_choice" or (group is not None and group.multi_select):
            raise PackCompileError(f"{where}: P14 red-flag items may not be multi-select")
        if item.tier == "T2":
            raise PackCompileError(f"{where}: red-flag items must be tier T0 or T1")
        if item.allow_skip:
            raise PackCompileError(f"{where}: red-flag items may not allow skip")
    # Pack revision 33 (owner decision 152): a confirmation confirms a told "yes", so only a yes/no item has
    # one, and a relative's confirmation only beside the patient's.
    if (item.text_told_tr or item.text_told_proxy_tr) and item.kind != "yes_no":
        raise PackCompileError(f"{where}: a told confirmation (text_told_tr) is only for yes/no items")
    if item.text_told_proxy_tr and not item.text_told_tr:
        raise PackCompileError(f"{where}: text_told_proxy_tr needs text_told_tr")
    # Finding 13: the duration-part check sits beside the whole check, a relative's beside the patient's.
    if item.text_told_duration_tr and not item.text_told_tr:
        raise PackCompileError(f"{where}: text_told_duration_tr needs text_told_tr")
    if item.text_told_duration_proxy_tr and not (item.text_told_duration_tr and item.text_told_proxy_tr):
        raise PackCompileError(
            f"{where}: text_told_duration_proxy_tr needs text_told_duration_tr and text_told_proxy_tr"
        )
    # Finding 12: a relative's restated check beside the patient's.
    if item.text_told_restated_proxy_tr and not item.text_told_restated_tr:
        raise PackCompileError(f"{where}: text_told_restated_proxy_tr needs text_told_restated_tr")


def _check_derived(
    pack_id: str, items: Mapping[str, Item], triggers: Iterable[Trigger], edges: Iterable[tuple[str, str]]
) -> None:
    """A derived item is never asked: no module, group, red flag, trigger or precedence may make it
    a question, and its source is another item of the pack."""
    derived = {i.id for i in items.values() if i.derived_from is not None}
    for item in items.values():
        if item.derived_from is None and (item.derived_also_from or item.staff_only):
            raise PackCompileError(
                f"{pack_id}: item '{item.id}': derived_also_from and staff_only need derived_from"
            )
        if item.derived_from is not None and (
            item.text_simple_tr or item.text_variants or item.text_proxy_tr
        ):
            raise PackCompileError(f"{pack_id}: derived item '{item.id}' is never asked: no other wording")
    for item_id in sorted(derived):
        item = items[item_id]
        where = f"{pack_id}: derived item '{item_id}'"
        for source in derived_sources(item):
            if source == item_id:
                raise PackCompileError(f"{where} is derived from itself")
            if source not in items:
                raise PackCompileError(f"{where} names unknown item '{source}'")
            if items[source].derived_from is not None:
                raise PackCompileError(f"{where} is derived from another derived item")
        if item.module is not None or item.group_id is not None:
            raise PackCompileError(f"{where} may not sit in a module or group (it is never asked)")
        if item.red_flag:
            raise PackCompileError(f"{where} may not be a red flag (red flags are always asked)")
    for t in triggers:
        if derived & set(t.activate_items):
            raise PackCompileError(f"{pack_id}: trigger '{t.id}' activates a derived item")
    for before, after in edges:
        if before in derived or after in derived:
            raise PackCompileError(f"{pack_id}: precedence names a derived item '{before}'/'{after}'")


def _predecessors(
    pack_id: str, spec_edges: Iterable[tuple[str, str]], items: Mapping[str, Item], order: tuple[str, ...]
) -> dict[str, tuple[str, ...]]:
    preds: dict[str, list[str]] = {i: [] for i in order}
    for before, after in spec_edges:
        if before not in items or after not in items:
            raise PackCompileError(f"{pack_id}: precedence references unknown item '{before}'/'{after}'")
        preds[after].append(before)
    state: dict[str, int] = {}

    def visit(node: str) -> None:
        state[node] = 1
        for nxt in preds[node]:
            if state.get(nxt) == 1:
                raise PackCompileError(f"{pack_id}: precedence cycle through '{node}' and '{nxt}'")
            if nxt not in state:
                visit(nxt)
        state[node] = 2

    for node in order:
        if node not in state:
            visit(node)
    return {k: tuple(v) for k, v in preds.items() if v}


def _unsigned(pack_id: str, source: str, path: str, s: Signed | None) -> list[UnsignedValue]:
    if s is None or s.signed:
        return []
    return [UnsignedValue(pack_id=pack_id, source_pack_id=source, path=path, value=float(s.value))]


def _collect_unsigned(dept: PackSpec, parts: list[PackSpec]) -> tuple[UnsignedValue, ...]:
    out: list[UnsignedValue] = []
    pid = dept.pack_id
    budget = dept.budget
    assert budget is not None
    for name in ("time_cap_s", "t2_coverage_target", "fatigue_max_questions"):
        out += _unsigned(pid, pid, f"budget.{name}", getattr(budget, name))
    for tier, signed in sorted(budget.tier_costs.items()):
        out += _unsigned(pid, pid, f"budget.tier_costs.{tier}", signed)
    for part in parts:
        for item in part.items:
            out += _unsigned(pid, part.pack_id, f"items.{item.id}.cost_s", item.cost_s)
        owners: list[tuple[str, Predicate]] = [(f"triggers.{t.id}.when", t.when) for t in part.triggers]
        owners += [(f"red_rules.{r.id}.when", r.when) for r in part.red_rules]
        owners += [(f"yellow_rules.{r.id}.when", r.when) for r in part.yellow_rules]
        owners += [(f"protected.{r.id}.when", r.when) for r in part.protected or ()]
        owners += [(f"order_last.{r.id}.when", r.when) for r in part.order_last or ()]
        for line in part.staff_lines or ():
            owners.append((f"staff_lines.{line.id}.when", line.when))
            owners += [
                (f"staff_lines.{line.id}.qualifiers[{n}].when", q.when)
                for n, q in enumerate(line.qualifiers or ())
            ]
        owners += [
            (f"items.{item.id}.text_variants[{n}].when", v.when)
            for item in part.items
            for n, v in enumerate(item.text_variants or ())
        ]
        for owner, pred in owners:
            for p, path in _walk_predicate(pred, owner):
                for op in ("gte", "gt", "lte", "lt"):
                    out += _unsigned(pid, part.pack_id, f"{path}.{op}", getattr(p, op))
    return tuple(out)


def _canonical_hash(parts: list[PackSpec], dept: PackSpec) -> str:
    payload = {
        "department": dept.model_dump(mode="json", by_alias=True, exclude_none=True),
        "includes": [
            p.model_dump(mode="json", by_alias=True, exclude_none=True) for p in parts if p is not dept
        ],
    }
    canonical = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def compile_pack(spec: PackSpec, commons: Mapping[str, PackSpec]) -> CompiledPack:
    """Validate a department pack together with its included common packs and compile it."""
    pid = spec.pack_id
    if spec.kind != "department":
        raise PackCompileError(f"{pid}: common packs are compiled only as includes of a department pack")
    parts: list[PackSpec] = []
    for inc in spec.includes:
        if inc not in commons:
            raise PackCompileError(f"{pid}: include '{inc}' not found")
        parts.append(commons[inc])
    parts.append(spec)

    sections = [s for p in parts for s in p.sections]
    groups_l = [g for p in parts for g in p.groups]
    modules_l = [m for p in parts for m in p.modules]
    items_l = [i for p in parts for i in p.items]
    overrides = {o.item: o for o in spec.tier_overrides or ()}
    if len(overrides) != len(spec.tier_overrides or ()):
        raise PackCompileError(f"{pid}: duplicate tier_overrides item")
    known = {i.id for i in items_l}
    for item_id in sorted(overrides):
        if item_id not in known:
            raise PackCompileError(f"{pid}: tier_overrides names unknown item '{item_id}'")

    def overridden(i: Item) -> Item:
        o = overrides[i.id]
        update: dict[str, Any] = {"tier": o.tier}
        if o.ask_always:
            update["module"] = None
        if o.doctor_completes is not None:
            update["doctor_completes"] = o.doctor_completes
        return i.model_copy(update=update)

    items_l = [overridden(i) if i.id in overrides else i for i in items_l]
    triggers = [t for p in parts for t in p.triggers]
    red_rules = [r for p in parts for r in p.red_rules]
    yellow_rules = [r for p in parts for r in p.yellow_rules]
    scripts = [s for p in parts for s in p.red_scripts]
    clarify_l = [c for p in parts for c in p.clarify_templates]
    edges = [(e.before, e.after) for p in parts for e in p.precedence]
    protections = [r for p in parts for r in p.protected or ()]
    completions = [r for p in parts for r in p.red_completion or ()]
    last_rows = [r for p in parts for r in p.order_last or ()]
    staff_lines = [r for p in parts for r in p.staff_lines or ()]

    _unique(pid, "section", (s.id for s in sections))
    _unique(pid, "group", (g.id for g in groups_l))
    _unique(pid, "module", (m.id for m in modules_l))
    _unique(pid, "item", (i.id for i in items_l))
    _unique(pid, "trigger", (t.id for t in triggers))
    _unique(pid, "rule", [r.id for r in red_rules] + [r.id for r in yellow_rules])
    _unique(pid, "red script", (s.id for s in scripts))
    _unique(pid, "protected row", (r.id for r in protections))
    _unique(pid, "clarify template", (c.item_id for c in clarify_l))
    _unique(pid, "red_completion row", (r.id for r in completions))
    _unique(pid, "order_last row", (r.id for r in last_rows))
    _unique(pid, "staff line", (r.id for r in staff_lines))

    groups = {g.id: g for g in groups_l}
    modules = {m.id: m for m in modules_l}
    items = {i.id: i for i in items_l}
    section_ids = {s.id for s in sections}
    for item in items_l:
        _check_item(pid, item, section_ids, set(modules), groups)

    for t in triggers:
        _check_predicate(pid, f"trigger '{t.id}'", t.when, items)
        for m in t.activate_modules:
            if m not in modules:
                raise PackCompileError(f"{pid}: trigger '{t.id}' activates unknown module '{m}'")
        for i in t.activate_items:
            if i not in items:
                raise PackCompileError(f"{pid}: trigger '{t.id}' activates unknown item '{i}'")
    script_text = {s.id: s.text_tr for s in scripts}
    for r in red_rules:
        _check_predicate(pid, f"red rule '{r.id}'", r.when, items)
        if r.script_id not in script_text:
            raise PackCompileError(f"{pid}: red rule '{r.id}' names unknown script '{r.script_id}'")
    for y in yellow_rules:
        _check_predicate(pid, f"yellow rule '{y.id}'", y.when, items)
    for line in staff_lines:
        _check_predicate(pid, f"staff line '{line.id}'", line.when, items)
        if line.told_in_red:
            # Pack revision 22 (sign-off item SC6): a told value may only add the line.
            for p, where in _walk_predicate(line.when, f"staff line '{line.id}'"):
                if p.not_ is not None or p.ne is not None or p.answered is False or p.eq in ("no", "unknown"):
                    raise PackCompileError(
                        f"{pid}: {where}: told_in_red takes no not, ne, answered: false or eq no/unknown"
                    )
        for q in line.qualifiers or ():
            _check_predicate(pid, f"staff line '{line.id}' qualifier", q.when, items)
    rule_inputs = {
        p.item
        for r in [*red_rules, *yellow_rules]
        for p, _ in _walk_predicate(r.when, r.id)
        if p.item is not None
    }
    for item in items_l:
        if item.doctor_completes and (item.red_flag or item.id in rule_inputs):
            raise PackCompileError(
                f"{pid}: item '{item.id}' is a red flag or a triage-rule input and cannot be doctor_completes"
            )
    for r in protections:
        _check_predicate(pid, f"protected row '{r.id}'", r.when, items)
        for i in r.items:
            if i not in items:
                raise PackCompileError(f"{pid}: protected row '{r.id}' protects unknown item '{i}'")
            if items[i].derived_from is not None or items[i].doctor_completes:
                raise PackCompileError(f"{pid}: protected row '{r.id}' names '{i}', which is never asked")
    for c in clarify_l:
        if c.item_id not in items:
            raise PackCompileError(f"{pid}: clarify template for unknown item '{c.item_id}'")
    for r in last_rows:
        _check_predicate(pid, f"order_last row '{r.id}'", r.when, items)
        for i in r.items:
            if i not in items or items[i].derived_from is not None:
                raise PackCompileError(f"{pid}: order_last row '{r.id}' names '{i}', not an asked item")
            if items[i].red_flag:
                raise PackCompileError(f"{pid}: order_last row '{r.id}' names red flag '{i}' (P6)")
    for item in items_l:
        for n, v in enumerate(item.text_variants or ()):
            _check_predicate(pid, f"item '{item.id}' text variant {n}", v.when, items)
    last_here = tuple(
        r
        for r in last_rows
        if spec.department is None or spec.department.code not in (r.except_departments or ())
    )
    self_opening = frozenset(
        i.id
        for i in items_l
        if i.module is not None
        and any(
            i.module in t.activate_modules and i.id in {p.item for p, _ in _walk_predicate(t.when, t.id)}
            for t in triggers
        )
    )

    _check_derived(pid, items, triggers, edges)
    order = tuple(i.id for i in items_l)
    predecessors = _predecessors(pid, edges, items, order)
    waivers: dict[tuple[str, str], tuple[str, ...]] = {}
    for part in parts:
        for e in part.precedence:
            for told in e.unless_told or ():
                if told not in items or items[told].kind != "yes_no":
                    raise PackCompileError(f"{pid}: precedence unless_told names '{told}' (a yes/no item)")
            if e.unless_told:
                waivers[(e.before, e.after)] = tuple(e.unless_told)

    clips: dict[str, ClipText] = {}
    for item in items_l:
        clips[f"item:{item.id}:text"] = _clip(item.text_tr)
        if item.help_tr:
            clips[f"item:{item.id}:help"] = _clip(item.help_tr)
        if item.why_tr:
            clips[f"item:{item.id}:why"] = _clip(item.why_tr)
        if item.text_simple_tr:
            clips[f"item:{item.id}:simple"] = _clip(item.text_simple_tr)
        for n, v in enumerate(item.text_variants or ()):
            clips[f"item:{item.id}:variant:{n}"] = _clip(v.text_tr)
        if item.text_told_tr:
            # Pack revision 33 (owner decision 152): the confirmation of a told "yes".
            clips[f"item:{item.id}:told"] = _clip(item.text_told_tr)
        if item.text_told_proxy_tr:
            clips[f"item:{item.id}:told_proxy"] = _clip(item.text_told_proxy_tr)
        if item.text_told_duration_tr:
            # Finding 13: the check of a told duration part ("… söylediniz. Dinlenirken mi başladı?").
            clips[f"item:{item.id}:told_duration"] = _clip(item.text_told_duration_tr)
        if item.text_told_duration_proxy_tr:
            clips[f"item:{item.id}:told_proxy_duration"] = _clip(item.text_told_duration_proxy_tr)
        if item.text_told_restated_tr:
            # Finding 12: the check of a stated "no" answer («Hamile olduğunuzu söylediniz. …»).
            clips[f"item:{item.id}:told_restated"] = _clip(item.text_told_restated_tr)
        if item.text_told_restated_proxy_tr:
            clips[f"item:{item.id}:told_proxy_restated"] = _clip(item.text_told_restated_proxy_tr)
        if item.text_proxy_tr:
            # Pack revision 19 (sign-off item 7): the relative's wording; pack revision 20 (sign-off item
            # 7): asked in a relative's session (``SessionEngine._text_key``).
            clips[f"item:{item.id}:proxy"] = _clip(item.text_proxy_tr)
        for o in item.options:
            clips[f"item:{item.id}:option:{o.code}"] = _clip(o.text_tr)
    for c in clarify_l:
        clips[f"clarify:{c.item_id}"] = _clip(c.text_tr)
    pages = {pg.gate: pg for p in parts for pg in p.pages or ()}
    for pg in pages.values():
        gate = items.get(pg.gate)
        if gate is None or gate.kind != "yes_no":
            raise PackCompileError(f"{pid}: page '{pg.id}' gate '{pg.gate}' is not a yes/no item")
        for i in pg.items:
            if i not in items or items[i].kind != "number" or i not in pg.labels_tr:
                raise PackCompileError(f"{pid}: page '{pg.id}' item '{i}' is not a labelled number item")
        clips[f"page:{pg.id}:text"] = _clip(pg.text_tr)
        for i in pg.items:
            clips[f"page:{pg.id}:label:{i}"] = _clip(pg.labels_tr[i])
        if pg.help_tr:
            clips[f"page:{pg.id}:help"] = _clip(pg.help_tr)
    for s in scripts:
        clips[f"red:{s.id}"] = _clip(s.text_tr)

    assert spec.department is not None and spec.budget is not None and spec.triage_texts is not None
    return CompiledPack(
        pack_id=pid,
        version=spec.version,
        department_code=spec.department.code,
        name_tr=spec.department.name_tr,
        budget=spec.budget,
        triage_texts=spec.triage_texts,
        sections=tuple(sections),
        groups=groups,
        modules=modules,
        items=items,
        item_order=order,
        triggers=tuple(triggers),
        predecessors=predecessors,
        precedence_waivers=waivers,
        protections=tuple(protections),
        red_completion_tiers=frozenset(t for r in completions for t in r.tiers),
        order_last=last_here,
        simple={i.id: i.text_simple_tr for i in items_l if i.text_simple_tr},
        variants={i.id: tuple(i.text_variants) for i in items_l if i.text_variants},
        self_opening=self_opening,
        staff_lines=tuple(staff_lines),
        pages=pages,
        clarify={c.item_id: c.text_tr for c in clarify_l},
        red_rules=tuple(red_rules),
        yellow_rules=tuple(yellow_rules),
        red_scripts=script_text,
        hash=_canonical_hash(parts, spec),
        clips=clips,
        source_pack_ids=tuple(p.pack_id for p in parts),
        own_items=frozenset(i.id for i in spec.items),
        _unsigned=_collect_unsigned(spec, parts),
    )
