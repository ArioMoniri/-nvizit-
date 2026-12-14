"""Deterministic DDx scorer (``ddx.v0``): a hidden weighted differential per chief complaint that only
chooses the next targeted question.

Signed and on (pack revision 11, content/packs/SIGNOFF.md; owner decision of 2026-12-12). The weights are
``content/ddx/weights.yaml`` (``status: signed``); :func:`load_model` refuses a draft file unless the caller
passes ``allow_draft=True`` (tests only). ``ONVIZIT_DDX_SCORER`` defaults to on (:func:`enabled`); only
the exact value ``off`` switches it off. See docs/proposals/ddx-depth.md.

What it does. For each complaint set whose ``applies_when`` holds on the confirmed answers (for example
chest pain = yes), a small differential has a prior (natural-log prevalence) and features. A feature is
a positive-form predicate over confirmed answers with a signed weight (natural-log likelihood ratio)
per diagnosis. The score of a diagnosis is its prior plus the weights of every feature that holds,
recomputed from the confirmed answers at every step. The next question is the unasked candidate item
whose features best split the currently likely diagnoses (:func:`discrimination`), with can't-miss
diagnoses weighted up. That pick is the only output.

Never shown (owner decision of 2026-12-12, "no names"): the differential, its scores and the fired
features never reach the patient, the staff view, an API response, a log line or a metric. There is no
staff-label path: a weights file with ``staff_label_tr`` is refused. :func:`choose` returns an item id
or ``None``, nothing else.

Safety (docs/contracts/safety-properties.md):

* **P2 / P9.** Only confirmed answers count (a told fact still waiting for the patient's check does
  not move the differential), and an unasked or "unknown" item never counts as a negative: a feature
  predicate may use only ``eq``/``in``/``contains`` and the numeric comparisons (and ``all``/``any`` of
  those), never ``not``, ``ne``, ``answered`` or the value "unknown" (:func:`parse_model` rejects them);
  an absent item makes every such predicate false. A pertinent negative needs an explicit confirmed "no".
* **P6 / red flags first.** :func:`choose` yields (``None``) while any red flag, RED-rule input that
  must come first or unchecked story fact is eligible, so the existing lanes put those first; :func:`rank` and
  :func:`pick` keep priority items at the head in their incoming order.
* **P3.** :func:`pick` and :func:`choose` return a member of the candidate slice or ``None``.
* **P8.** The signed items are a question bank (owner decision 2026-12-12): :func:`choose` picks from
  every eligible item whatever its tier, but drops optional (T2) items from its pool once the required
  questions already fill the fatigue budget, and never drops a required item.
* **P15.** Pure and deterministic: no clock, no randomness, no I/O except :func:`load_model`; results
  do not depend on dict insertion order. The booth records each pick in ``question_presented`` with the
  model and the weights file's sha256 (:attr:`DdxModel.sha256`), so replay never recomputes it.
"""

from __future__ import annotations

import hashlib
import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from .compiler import CompiledPack, PackCompileError, _check_predicate, _walk_predicate
from .dsl import Predicate
from .frontier import order_last_items
from .triage import evaluate_predicate

__all__ = [
    "BASES",
    "ENV_FLAG",
    "MODEL",
    "ComplaintSet",
    "DdxError",
    "DdxModel",
    "Differential",
    "Feature",
    "Ranking",
    "active_sets",
    "choose",
    "complaint_active",
    "confirmed_values",
    "default_weights_path",
    "discrimination",
    "enabled",
    "fired_features",
    "load_model",
    "parse_model",
    "pick",
    "rank",
    "scores",
    "sets_for",
    "settled",
    "told_to_check",
    "validate_model",
]

MODEL = "ddx.v0"
#: Environment flag. Default on (signed weights, revision 11); only the exact value ``off`` disables it.
ENV_FLAG = "ONVIZIT_DDX_SCORER"
#: Where a weight comes from (see the weights file header).
BASES = frozenset({"lr", "points", "expert", "exclusion"})
_STATUSES = frozenset({"draft", "signed"})
_SIGNOFF_FIELDS = ("by", "role", "at")
#: Values that never count as an answer (P9): the item stays "not known", never negative.
_NO_VALUE = frozenset({"unknown", "not_understood"})
_IDENT = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
#: Keys a feature may not carry: nothing derived from the differential is ever shown (owner decision of
#: 2026-12-12), so there is no staff-label path.
_FORBIDDEN_FEATURE_KEYS = ("staff_label_tr", "label_tr", "staff_label")


class DdxError(ValueError):
    """A weights file failed validation, or a draft file was loaded without ``allow_draft``."""


@dataclass(frozen=True)
class Differential:
    id: str
    name: str
    cant_miss: bool
    prior: float


@dataclass(frozen=True)
class Feature:
    id: str
    when: Predicate
    weights: Mapping[str, float]
    basis: str
    source: str
    items: tuple[str, ...]


@dataclass(frozen=True)
class ComplaintSet:
    id: str
    departments: tuple[str, ...]
    applies_when: Predicate
    differentials: tuple[Differential, ...]
    features: tuple[Feature, ...]
    sources: tuple[str, ...]

    @property
    def ids(self) -> tuple[str, ...]:
        return tuple(d.id for d in self.differentials)


@dataclass(frozen=True)
class DdxModel:
    version: str
    status: str
    signoff: Mapping[str, Any] | None
    cant_miss_boost: float
    min_score: float
    max_abs_weight: float
    sets: tuple[ComplaintSet, ...]
    #: Adaptive stop (pack revision 11, "shorten the core"): the differential is settled once the
    #: can't-miss-weighted share of the leading diagnosis exceeds the next one's by ``stop_margin`` and at
    #: least ``stop_min_answers`` of the set's feature items have confirmed answers.
    stop_margin: float = 0.5
    stop_min_answers: int = 3
    #: sha256 of the weights file's bytes (recorded with every pick, P15); empty when parsed from data.
    sha256: str = ""


@dataclass(frozen=True)
class Ranking:
    """Candidates in the order the scorer proposes, and the score of each non-priority item."""

    order: tuple[str, ...]
    scores: Mapping[str, float]
    priority: tuple[str, ...]


# --------------------------------------------------------------------------- flag


def enabled(environ: Mapping[str, str]) -> bool:
    """Whether the scorer is on. Default on; only ``ONVIZIT_DDX_SCORER=off`` switches it off."""
    return environ.get(ENV_FLAG, "").strip().lower() != "off"


def default_weights_path(content_dir: Path) -> Path:
    """``<content>/ddx/weights.yaml``: the signed weights."""
    return content_dir / "ddx" / "weights.yaml"


# --------------------------------------------------------------------------- parsing


def _err(where: str, msg: str) -> DdxError:
    return DdxError(f"{where}: {msg}")


def _number(where: str, v: Any) -> float:
    if isinstance(v, bool) or not isinstance(v, int | float) or not math.isfinite(float(v)):
        raise _err(where, f"expected a finite number, got {v!r}")
    return float(v)


def _ident(where: str, v: Any) -> str:
    if not isinstance(v, str) or not _IDENT.match(v):
        raise _err(where, f"expected an identifier, got {v!r}")
    return v


def _text(where: str, v: Any) -> str:
    if not isinstance(v, str) or not v.strip():
        raise _err(where, "expected non-empty text")
    return v


def _positive_only(where: str, pred: Predicate) -> tuple[str, ...]:
    """The items a feature predicate reads; rejects every form that is true without an answer."""
    items: list[str] = []
    for p, path in _walk_predicate(pred, where):
        if p.not_ is not None:
            raise _err(path, "'not' is not allowed: an unasked item would count as negative (P9)")
        if p.item is None:
            continue
        if p.ne is not None or p.answered is not None:
            raise _err(path, "'ne' and 'answered' are not allowed: unasked must never count (P9)")
        values = [p.eq] if p.eq is not None else list(p.in_ or [])
        if any(v in _NO_VALUE for v in values):
            raise _err(path, "'unknown' is not a feature value: unknown never counts (P9)")
        if p.item not in items:
            items.append(p.item)
    return tuple(items)


def _predicate(where: str, raw: Any) -> Predicate:
    try:
        return Predicate.model_validate(raw)
    except ValidationError as exc:
        raise _err(where, f"invalid predicate: {exc.errors()[0]['msg']}") from exc


def _differential(where: str, raw: Any) -> Differential:
    if not isinstance(raw, Mapping):
        raise _err(where, "expected a mapping")
    return Differential(
        id=_ident(f"{where}.id", raw.get("id")),
        name=_text(f"{where}.name", raw.get("name")),
        cant_miss=bool(raw.get("cant_miss", False)),
        prior=_number(f"{where}.prior", raw.get("prior")),
    )


def _feature(where: str, raw: Any, dx: Sequence[Differential], max_abs: float) -> Feature:
    if not isinstance(raw, Mapping):
        raise _err(where, "expected a mapping")
    fid = _ident(f"{where}.id", raw.get("id"))
    where = f"{where}[{fid}]"
    for key in _FORBIDDEN_FEATURE_KEYS:
        if key in raw:
            raise _err(where, f"'{key}' is not allowed: nothing derived from the differential is shown")
    when = _predicate(f"{where}.when", raw.get("when"))
    items = _positive_only(f"{where}.when", when)
    weights_raw = raw.get("weights")
    if not isinstance(weights_raw, Mapping) or not weights_raw:
        raise _err(where, "weights must be a non-empty mapping")
    ids = {d.id for d in dx}
    weights: dict[str, float] = {}
    for key, value in weights_raw.items():
        if key not in ids:
            raise _err(where, f"weight for unknown differential '{key}'")
        w = _number(f"{where}.weights.{key}", value)
        if abs(w) > max_abs:
            raise _err(where, f"weight {w} for '{key}' exceeds max_abs_weight {max_abs}")
        weights[key] = w
    basis = raw.get("basis")
    if basis not in BASES:
        raise _err(where, f"basis must be one of {sorted(BASES)}")
    if basis != "exclusion" and any(abs(w) > 3.0 for w in weights.values()):
        raise _err(where, "only an 'exclusion' feature may carry a weight above 3 in magnitude")
    return Feature(
        id=fid,
        when=when,
        weights=dict(sorted(weights.items())),
        basis=str(basis),
        source=_text(f"{where}.source", raw.get("source")),
        items=items,
    )


def _complaint_set(where: str, raw: Any, max_abs: float) -> ComplaintSet:
    if not isinstance(raw, Mapping):
        raise _err(where, "expected a mapping")
    sid = _ident(f"{where}.id", raw.get("id"))
    where = f"{where}[{sid}]"
    applies = _predicate(f"{where}.applies_when", raw.get("applies_when"))
    _positive_only(f"{where}.applies_when", applies)
    dx_raw = raw.get("differentials")
    if not isinstance(dx_raw, list) or len(dx_raw) < 2:
        raise _err(where, "needs at least two differentials")
    dx = tuple(_differential(f"{where}.differentials[{n}]", d) for n, d in enumerate(dx_raw))
    if len({d.id for d in dx}) != len(dx):
        raise _err(where, "duplicate differential id")
    if not any(d.cant_miss for d in dx):
        raise _err(where, "needs at least one can't-miss differential")
    f_raw = raw.get("features")
    if not isinstance(f_raw, list) or not f_raw:
        raise _err(where, "needs features")
    features = tuple(_feature(f"{where}.features", f, dx, max_abs) for f in f_raw)
    if len({f.id for f in features}) != len(features):
        raise _err(where, "duplicate feature id")
    sources = raw.get("sources")
    if not isinstance(sources, list) or not sources or not all(isinstance(s, str) and s for s in sources):
        raise _err(where, "sources must be a non-empty list of citations")
    departments = raw.get("departments") or []
    return ComplaintSet(
        id=sid,
        departments=tuple(_ident(f"{where}.departments", d) for d in departments),
        applies_when=applies,
        differentials=dx,
        features=features,
        sources=tuple(sources),
    )


def parse_model(data: Any, *, allow_draft: bool = False) -> DdxModel:
    """Validate a weights mapping. A ``draft`` file is refused unless ``allow_draft`` (tests only);
    a ``signed`` file needs a ``signoff`` record with ``by``, ``role`` and ``at``."""
    if not isinstance(data, Mapping) or data.get("model") != MODEL:
        raise DdxError(f"not a {MODEL} weights file")
    status = data.get("status")
    if status not in _STATUSES:
        raise DdxError(f"status must be one of {sorted(_STATUSES)}")
    signoff = data.get("signoff")
    if status == "signed":
        if not isinstance(signoff, Mapping) or not all(signoff.get(k) for k in _SIGNOFF_FIELDS):
            raise DdxError("a signed weights file needs signoff {by, role, at}")
    elif not allow_draft:
        raise DdxError("draft weights are not signed off; refused (allow_draft is for tests only)")
    settings = data.get("settings") or {}
    if not isinstance(settings, Mapping):
        raise DdxError("settings must be a mapping")
    boost = _number("settings.cant_miss_boost", settings.get("cant_miss_boost", 3.0))
    min_score = _number("settings.min_score", settings.get("min_score", 0.01))
    max_abs = _number("settings.max_abs_weight", settings.get("max_abs_weight", 6.0))
    stop_margin = _number("settings.stop_margin", settings.get("stop_margin", 0.5))
    stop_min = _number("settings.stop_min_answers", settings.get("stop_min_answers", 3))
    if boost < 1.0 or min_score < 0.0 or max_abs <= 0.0:
        raise DdxError("settings out of range")
    if not 0.0 < stop_margin <= 1.0 or stop_min < 0 or not float(stop_min).is_integer():
        raise DdxError("settings.stop_margin must be in (0, 1] and stop_min_answers a whole number")
    raw_sets = data.get("complaint_sets")
    if not isinstance(raw_sets, list) or not raw_sets:
        raise DdxError("complaint_sets must be a non-empty list")
    sets = tuple(_complaint_set(f"complaint_sets[{n}]", s, max_abs) for n, s in enumerate(raw_sets))
    if len({s.id for s in sets}) != len(sets):
        raise DdxError("duplicate complaint set id")
    if status == "signed":
        for cs in sets:
            preds = [(f"{cs.id}.applies_when", cs.applies_when)]
            preds += [(f"{cs.id}.{f.id}", f.when) for f in cs.features]
            for owner, pred in preds:
                for p, path in _walk_predicate(pred, owner):
                    for op in ("gte", "gt", "lte", "lt"):
                        signed = getattr(p, op)
                        if signed is not None and not signed.signed:
                            raise DdxError(f"{path}.{op}: a signed weights file has an unsigned number")
    return DdxModel(
        version=str(data.get("version", "")),
        status=str(status),
        signoff=dict(signoff) if isinstance(signoff, Mapping) else None,
        cant_miss_boost=boost,
        min_score=min_score,
        max_abs_weight=max_abs,
        sets=sets,
        stop_margin=stop_margin,
        stop_min_answers=int(stop_min),
    )


def load_model(path: Path, *, allow_draft: bool = False) -> DdxModel:
    raw = path.read_bytes()
    model = parse_model(yaml.safe_load(raw.decode("utf-8")), allow_draft=allow_draft)
    return replace(model, sha256=hashlib.sha256(raw).hexdigest())


def validate_model(
    model: DdxModel, pack: CompiledPack, set_ids: Sequence[str] | None = None, *, strict: bool = True
) -> list[str]:
    """Problems of the named complaint sets (default: those the pack holds the complaint of) against a
    compiled pack: unknown items, option codes, or comparisons of the wrong kind. With
    ``strict=False`` a feature that reads an item this department does not ask is not a problem (it
    can never fire or be asked there); its other items must still fit. ``applies_when`` is always
    strict."""
    problems: list[str] = []
    held = {cs.id for cs in sets_for(model, pack).sets}
    for cs in model.sets:
        wanted = cs.id in set_ids if set_ids is not None else cs.id in held
        if not wanted:
            continue
        owners = [(f"{cs.id}.applies_when", cs.applies_when, True)]
        owners += [(f"{cs.id}.{f.id}", f.when, strict) for f in cs.features]
        for owner, pred, must in owners:
            if not must:
                reads = {p.item for p, _ in _walk_predicate(pred, owner) if p.item is not None}
                if reads - set(pack.items):
                    continue
            try:
                _check_predicate(pack.pack_id, owner, pred, pack.items)
            except PackCompileError as exc:
                problems.append(str(exc))
    return problems


def sets_for(model: DdxModel, department: str | CompiledPack | None) -> DdxModel:
    """The model restricted to the complaint sets that apply in a department.

    Given a compiled pack: every set whose opening complaint item the pack holds (owner decision
    2026-12-12, "follow the complaint": the chest-pain, headache and abdominal-pain sets open on the
    complaint the patient tells in any department). Given a department code: the sets written for it
    (``departments``, the department each set is validated against in full)."""
    if isinstance(department, CompiledPack):
        items = set(department.items)
        return replace(
            model,
            sets=tuple(cs for cs in model.sets if _predicate_ids(cs.applies_when, cs.id) <= items),
        )
    return replace(model, sets=tuple(cs for cs in model.sets if department in cs.departments))


def _predicate_ids(pred: Predicate, where: str) -> set[str]:
    return {p.item for p, _ in _walk_predicate(pred, where) if p.item is not None}


# --------------------------------------------------------------------------- scoring


def confirmed_values(answers: Mapping[str, Any]) -> dict[str, Any]:
    """``{item: value}`` of definite confirmed answers. Accepts engine answers (``{"value": …}``) or
    plain values; "unknown", "not understood" and empty values are dropped (they never count)."""
    out: dict[str, Any] = {}
    for item_id in sorted(answers):
        raw = answers[item_id]
        value = raw.get("value") if isinstance(raw, Mapping) else raw
        if value is None or (isinstance(value, str) and value in _NO_VALUE):
            continue
        if isinstance(value, list | tuple):
            value = [v for v in value if isinstance(v, str)]
            if not value:
                continue
        out[str(item_id)] = value
    return out


def active_sets(model: DdxModel, answers: Mapping[str, Any]) -> tuple[ComplaintSet, ...]:
    """Complaint sets whose ``applies_when`` holds on the confirmed answers."""
    values = confirmed_values(answers)
    return tuple(cs for cs in model.sets if evaluate_predicate(cs.applies_when, values))


def fired_features(model: DdxModel, answers: Mapping[str, Any]) -> tuple[tuple[str, Feature], ...]:
    """``(set id, feature)`` of every feature that holds on the confirmed answers, in file order."""
    values = confirmed_values(answers)
    return tuple(
        (cs.id, f)
        for cs in active_sets(model, values)
        for f in cs.features
        if evaluate_predicate(f.when, values)
    )


def scores(model: DdxModel, answers: Mapping[str, Any]) -> dict[str, dict[str, float]]:
    """Per active complaint set: ``{diagnosis: prior + Σ weights of fired features}`` (log scale)."""
    values = confirmed_values(answers)
    out: dict[str, dict[str, float]] = {}
    for cs in active_sets(model, values):
        log_odds = {d.id: d.prior for d in cs.differentials}
        for f in cs.features:
            if evaluate_predicate(f.when, values):
                for dx, w in f.weights.items():
                    log_odds[dx] += w
        out[cs.id] = {k: round(v, 9) for k, v in log_odds.items()}
    return out


def _attention(cs: ComplaintSet, log_odds: Mapping[str, float], boost: float) -> dict[str, float]:
    """Softmax of the scores, can't-miss diagnoses multiplied by ``boost``, renormalised: how much
    each diagnosis matters for choosing the next question (never a probability shown to anyone)."""
    top = max(log_odds.values())
    raw = {d.id: math.exp(log_odds[d.id] - top) * (boost if d.cant_miss else 1.0) for d in cs.differentials}
    total = sum(raw.values())
    return {k: v / total for k, v in raw.items()}


def discrimination(model: DdxModel, answers: Mapping[str, Any], item_id: str) -> float:
    """How well asking ``item_id`` would split the current differential: for every feature of an
    active set that reads the item, the attention-weighted mean absolute deviation of its weights
    over the diagnoses, summed. 0 when the item is answered or no active set reads it."""
    values = confirmed_values(answers)
    if item_id in values:
        return 0.0
    total = 0.0
    current = scores(model, values)
    for cs in active_sets(model, values):
        attention: dict[str, float] | None = None
        for f in cs.features:
            if item_id not in f.items:
                continue
            if attention is None:
                attention = _attention(cs, current[cs.id], model.cant_miss_boost)
            mean = sum(attention[d] * f.weights.get(d, 0.0) for d in cs.ids)
            total += sum(attention[d] * abs(f.weights.get(d, 0.0) - mean) for d in cs.ids)
    return round(total, 9)


def rank(
    model: DdxModel,
    candidates: Sequence[str],
    answers: Mapping[str, Any],
    *,
    priority: frozenset[str] = frozenset(),
) -> Ranking:
    """The candidate order the scorer proposes. Priority items (red flags, RED-rule inputs, urgent
    mentions) come first in their incoming order, whatever their score; the rest by discrimination,
    ties in incoming order. Duplicates are dropped (first wins)."""
    seen: list[str] = []
    for c in candidates:
        if c not in seen:
            seen.append(c)
    head = tuple(c for c in seen if c in priority)
    rest = [c for c in seen if c not in priority]
    item_scores = {c: discrimination(model, answers, c) for c in rest}
    position = {c: n for n, c in enumerate(rest)}
    ordered = sorted(rest, key=lambda c: (-item_scores[c], position[c]))
    return Ranking(order=head + tuple(ordered), scores=item_scores, priority=head)


def pick(
    model: DdxModel,
    candidates: Sequence[str],
    answers: Mapping[str, Any],
    *,
    priority: frozenset[str] = frozenset(),
) -> str | None:
    """P3: a member of ``candidates`` or ``None``. A priority item in the slice always wins (the first
    one); otherwise the most discriminating item if it scores at least ``min_score``, else ``None``
    so the caller falls back to the decision model, the rank planner and static order."""
    ranking = rank(model, candidates, answers, priority=priority)
    if ranking.priority:
        return ranking.priority[0]
    if not ranking.order:
        return None
    best = ranking.order[0]
    return best if ranking.scores[best] >= model.min_score and ranking.scores[best] > 0 else None


def _red_rule_items(pack: CompiledPack, answers: Mapping[str, Any] | None = None) -> frozenset[str]:
    """Items a RED rule reads. With ``answers``: only the ones that must come before a targeted
    question: a T0 input, or an input of a rule another input of which already has a definite,
    confirmed answer other than "no" (the rule is half armed; P6, P10)."""
    values = confirmed_values(answers) if answers is not None else None
    out: set[str] = set()
    for rule in pack.red_rules:
        reads = {p.item for p, _ in _walk_predicate(rule.when, rule.id) if p.item is not None}
        if values is None:
            out |= reads
            continue
        armed = any(values.get(i) not in (None, "no") for i in reads)
        out |= {i for i in reads if i in pack.items and (armed or pack.items[i].tier == "T0")}
    return frozenset(out)


def _get(state: Any, name: str) -> Any:
    return state.get(name) if isinstance(state, Mapping) else getattr(state, name, None)


def choose(model: DdxModel, pack: CompiledPack, state: Any) -> str | None:
    """The scorer's next question on an engine state, or ``None`` (the decision model, the rank planner,
    the live ranker and static order then decide as before).

    The signed items are a question bank, not a sequence (owner decision 2026-12-12): ``None`` unless
    the screen is a question, a complaint set the pack holds applies on the confirmed answers and no red
    flag, RED-rule input that must come first (T0, or its rule half armed) or story fact waiting for its
    check is eligible (P6: those keep the existing order, first). Then a follow-up an answer opened that
    no complaint set reads. Otherwise the most discriminating of all eligible items, whatever its tier
    (tiers set the budget, P8, not the order; P3: always an eligible item). Only ``state.answers``
    (confirmed) is read; pending told facts never move the differential (P2)."""
    if _get(state, "screen") != "question":
        return None
    local = sets_for(model, pack)
    answers = _get(state, "answers") or {}
    if not local.sets or not active_sets(local, answers):
        return None
    eligible = [i for i in _get(state, "eligible") or [] if i in pack.items]
    pending = {
        str(f.get("item_id")) for f in _get(state, "pending_confirmations") or [] if isinstance(f, Mapping)
    }
    red_inputs = _red_rule_items(pack, answers)
    if any(pack.items[i].red_flag or i in red_inputs or i in pending for i in eligible):
        return None
    if _core_first(pack, state):
        return None  # sim review r16 M7: the decision model asks the pattern's core descriptors first
    # Pack revision 15 (sign-off item 5): an ``order_last`` item waits behind every other question.
    last = order_last_items(pack, confirmed_values(answers))
    eligible = [i for i in eligible if i not in last] or eligible
    # A follow-up an answer opened (a module item no complaint set reads, e.g. hormonal contraception
    # after a told aura) comes before the discriminators: it is targeted, and the budget may leave room
    # for only a few optional questions.
    follow_ups = _follow_ups(local, pack, eligible)
    if follow_ups:
        return follow_ups[0]
    # The question budget (pack revision 11) is the engine's: once it is reached no optional item is
    # eligible, whoever chooses.
    return pick(local, eligible, answers)


def _follow_ups(model: DdxModel, pack: CompiledPack, eligible: Sequence[str]) -> list[str]:
    """Optional follow-ups an answer opened outside the complaint sets: T2 module items whose module
    holds no item a complaint set reads (e.g. hormonal contraception after a told aura)."""
    features = {i for cs in model.sets for f in cs.features for i in f.items if i in pack.items}
    complaint_modules = {pack.items[i].module for i in features} - {None}
    return [
        i
        for i in eligible
        if pack.items[i].tier == "T2"
        and pack.items[i].module is not None
        and pack.items[i].module not in complaint_modules
        and i not in features
    ]


def _first_must(pack: CompiledPack, state: Any, answers: Mapping[str, Any]) -> bool:
    """A red flag, RED-rule input that must come first or told fact being checked is eligible."""
    eligible = [i for i in _get(state, "eligible") or [] if i in pack.items]
    pending = {
        str(f.get("item_id")) for f in _get(state, "pending_confirmations") or [] if isinstance(f, Mapping)
    }
    red_inputs = _red_rule_items(pack, answers)
    return any(pack.items[i].red_flag or i in red_inputs or i in pending for i in eligible)


def _core_first(pack: CompiledPack, state: Any) -> tuple[str, ...]:
    from .decision_model import core_first

    return core_first(pack, state)


def settled(model: DdxModel, pack: CompiledPack, state: Any) -> bool:
    """Adaptive stop (pack revision 11, "shorten the core"; owner decision 2026-12-12): every complaint
    set that applies is well separated (the can't-miss-weighted share of the leading diagnosis exceeds
    the next one's by ``stop_margin``, with at least ``stop_min_answers`` of its feature items
    answered), so the booth stops asking optional discriminators and finishes the required questions
    (``finish_early_requested`` reason ``ddx``: T0/T1, red flags and RED-rule inputs are still asked,
    P6, P8). Only confirmed answers count (P2). Never while a red flag, RED-rule input or told fact
    under check is eligible, and only while an optional item is still eligible. Returns a bool only:
    nothing of the differential leaves this function."""
    if _get(state, "screen") != "question":
        return False
    local = sets_for(model, pack)
    answers = _get(state, "answers") or {}
    values = confirmed_values(answers)
    active = active_sets(local, values)
    if not active or _first_must(pack, state, answers):
        return False
    if _core_first(pack, state):
        return False  # sim review r16 M7: the pattern's core descriptors are asked before the stop
    eligible = [i for i in _get(state, "eligible") or [] if i in pack.items]
    if not any(pack.items[i].tier == "T2" for i in eligible):
        return False
    # A follow-up an answer opened (a module item that no complaint set reads, e.g. hormonal
    # contraception after a told aura) is targeted, not a discriminator: it is asked before the stop.
    if _follow_ups(local, pack, eligible):
        return False
    current = scores(local, values)
    for cs in active:
        feature_items = {i for f in cs.features for i in f.items if i in pack.items}
        if sum(1 for i in feature_items if i in values) < model.stop_min_answers:
            return False
        shares = sorted(_attention(cs, current[cs.id], model.cant_miss_boost).values(), reverse=True)
        if len(shares) > 1 and shares[0] - shares[1] < model.stop_margin:
            return False
    return True


def told_to_check(model: DdxModel, pack: CompiledPack, state: Any) -> str | None:
    """A told fact still waiting for the end check that the hidden differential needs now (pack
    revision 11, owner decision 2026-12-12): the most discriminating pending told item an applying
    complaint set reads, whose told value would make one of its features hold, while an optional
    question is still eligible (the check takes its place). The booth then puts it
    to the patient as a check (``told_check_requested``); its value counts only once confirmed (P2).
    ``None`` while a red flag, RED-rule input or told fact under check is eligible. An item id only."""
    if _get(state, "screen") != "question":
        return None
    local = sets_for(model, pack)
    answers = _get(state, "answers") or {}
    values = confirmed_values(answers)
    active = active_sets(local, values)
    if not active or _first_must(pack, state, answers):
        return None
    # Only a fact still waiting for the end check (``deferred``): one already requested is no longer
    # deferred, so it is requested once, whether or not it can be asked now.
    deferred = set(_get(state, "deferred") or ())
    told: dict[str, Any] = {}
    for f in _get(state, "pending_confirmations") or []:
        if isinstance(f, Mapping) and f.get("item_id") in deferred and "value" in f:
            told[str(f["item_id"])] = f["value"]
    # A check is one more screen for the patient: it takes the place of an optional question, so only
    # while one is still eligible (inside the question budget, P8; "shorten the core").
    eligible = [i for i in _get(state, "eligible") or [] if i in pack.items and i not in told]
    if not any(pack.items[i].tier == "T2" for i in eligible):
        return None
    best: tuple[float, str] | None = None
    for item_id in sorted(told):
        if item_id not in pack.items or item_id in values or pack.items[item_id].red_flag:
            continue
        would = {**values, **confirmed_values({item_id: told[item_id]})}
        if not any(
            item_id in f.items and evaluate_predicate(f.when, would) for cs in active for f in cs.features
        ):
            continue
        score = discrimination(local, values, item_id)
        if score >= model.min_score and (best is None or score > best[0]):
            best = (score, item_id)
    return best[1] if best else None


def complaint_active(model: DdxModel, pack: CompiledPack, state: Any) -> bool:
    """Whether a complaint set the pack holds applies on the confirmed answers."""
    local = sets_for(model, pack)
    return bool(local.sets and active_sets(local, _get(state, "answers") or {}))
