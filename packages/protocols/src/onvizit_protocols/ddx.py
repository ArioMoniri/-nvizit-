"""Deterministic DDx scorer prototype (``ddx.v0``): a hidden weighted differential per chief complaint.

PROTOTYPE, OFF BY DEFAULT. Nothing in the booth imports this module; :func:`enabled` reads
``ONVIZIT_DDX_SCORER`` and is ``False`` unless it is exactly ``on``. The weights it reads are a draft
(``content/proposals/ddx-depth/ddx_weights.yaml``, ``status: draft``) that :func:`load_model` refuses
unless the caller passes ``allow_draft=True`` (tests only). See docs/proposals/ddx-depth.md.

What it does. For each complaint set whose ``applies_when`` holds (for example chest pain = yes), a
small differential has a prior (natural-log prevalence) and features. A feature is a positive-form
predicate over confirmed answers with a signed weight (natural-log likelihood ratio) per diagnosis.
The score of a diagnosis is its prior plus the weights of every feature that holds. The next question
is the unasked candidate item whose features best split the currently likely diagnoses
(:func:`discrimination`), with can't-miss diagnoses weighted up.

Safety (docs/contracts/safety-properties.md):

* **P2 / P9.** Only confirmed answers count, and an unasked or "unknown" item can never count as a
  negative: a feature predicate may use only ``eq``/``in``/``contains`` and the numeric comparisons,
  never ``not``, ``ne``, ``answered`` or the value "unknown" (:func:`parse_model` rejects them); an
  absent item makes every such predicate false. A pertinent negative needs an explicit confirmed "no".
* **P6 / red flags first.** :func:`rank` and :func:`pick` never move a priority item (red flag, RED-rule
  input, urgent mention) behind another item: priority items keep their incoming order at the head.
* **P3.** :func:`pick` returns a member of the candidate slice or ``None`` (caller falls back).
* **P1.** The differential never reaches triage, the patient or logs. :func:`relevant_features` gives
  staff only neutral feature labels (what the patient confirmed), never a diagnosis name or score.
* **P15.** Pure and deterministic: no clock, no randomness, no I/O except :func:`load_model`; results
  do not depend on dict insertion order. A pick, once wired, must be recorded in the event log like the
  decision model's (``question_presented``) so replay never recomputes it.
"""

from __future__ import annotations

import math
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml
from pydantic import ValidationError

from .compiler import CompiledPack, PackCompileError, _check_predicate, _walk_predicate
from .dsl import Predicate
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
    "confirmed_values",
    "discrimination",
    "enabled",
    "fired_features",
    "load_model",
    "parse_model",
    "pick",
    "rank",
    "relevant_features",
    "scores",
    "validate_model",
]

MODEL = "ddx.v0"
#: Environment flag of the prototype. Default off; only the exact value ``on`` enables it.
ENV_FLAG = "ONVIZIT_DDX_SCORER"
#: Where a weight comes from (see the weights file header).
BASES = frozenset({"lr", "points", "expert", "exclusion"})
_STATUSES = frozenset({"draft", "signed"})
_SIGNOFF_FIELDS = ("by", "role", "at")
#: Values that never count as an answer (P9): the item stays "not known", never negative.
_NO_VALUE = frozenset({"unknown", "not_understood"})
_IDENT = re.compile(r"^[a-z][a-z0-9_]{0,63}$")
#: Staff labels describe what the patient said; they must not read as a diagnosis or a suspicion.
_DIAGNOSTIC_WORDS = re.compile(r"\b(tanı\w*|teşhis\w*|şüphe\w*|olası|muhtemel|ön tanı|ayırıcı)\b", re.I)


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
    staff_label_tr: str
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


@dataclass(frozen=True)
class Ranking:
    """Candidates in the order the scorer proposes, and the score of each non-priority item."""

    order: tuple[str, ...]
    scores: Mapping[str, float]
    priority: tuple[str, ...]

    def trace(self) -> dict[str, Any]:
        """Item ids and numbers only (no diagnosis ids): safe for an ops trace."""
        return {
            "model": MODEL,
            "order": list(self.order),
            "priority": list(self.priority),
            "scores": {k: self.scores[k] for k in sorted(self.scores)},
        }


# --------------------------------------------------------------------------- flag


def enabled(environ: Mapping[str, str]) -> bool:
    """Whether the prototype is switched on (``ONVIZIT_DDX_SCORER=on``). Default off."""
    return environ.get(ENV_FLAG, "").strip().lower() == "on"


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
    label = _text(f"{where}.staff_label_tr", raw.get("staff_label_tr"))
    if _DIAGNOSTIC_WORDS.search(label):
        raise _err(where, "staff_label_tr must describe what the patient said, not a diagnosis")
    folded = label.casefold()
    for d in dx:
        for term in (d.name.casefold(), d.id.replace("_", " ")):
            if re.search(rf"\b{re.escape(term)}\b", folded):
                raise _err(where, f"staff_label_tr names the differential '{d.id}' (never shown)")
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
        staff_label_tr=label,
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
    if boost < 1.0 or min_score < 0.0 or max_abs <= 0.0:
        raise DdxError("settings out of range")
    raw_sets = data.get("complaint_sets")
    if not isinstance(raw_sets, list) or not raw_sets:
        raise DdxError("complaint_sets must be a non-empty list")
    sets = tuple(_complaint_set(f"complaint_sets[{n}]", s, max_abs) for n, s in enumerate(raw_sets))
    if len({s.id for s in sets}) != len(sets):
        raise DdxError("duplicate complaint set id")
    return DdxModel(
        version=str(data.get("version", "")),
        status=str(status),
        signoff=dict(signoff) if isinstance(signoff, Mapping) else None,
        cant_miss_boost=boost,
        min_score=min_score,
        max_abs_weight=max_abs,
        sets=sets,
    )


def load_model(path: Path, *, allow_draft: bool = False) -> DdxModel:
    return parse_model(yaml.safe_load(path.read_text(encoding="utf-8")), allow_draft=allow_draft)


def validate_model(model: DdxModel, pack: CompiledPack, set_ids: Sequence[str] | None = None) -> list[str]:
    """Problems of the named complaint sets (default: those listing the pack's department) against a
    compiled pack: unknown items, option codes, or comparisons of the wrong kind."""
    problems: list[str] = []
    for cs in model.sets:
        wanted = cs.id in set_ids if set_ids is not None else pack.department_code in cs.departments
        if not wanted:
            continue
        owners = [(f"{cs.id}.applies_when", cs.applies_when)]
        owners += [(f"{cs.id}.{f.id}", f.when) for f in cs.features]
        for owner, pred in owners:
            try:
                _check_predicate(pack.pack_id, owner, pred, pack.items)
            except PackCompileError as exc:
                problems.append(str(exc))
    return problems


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


def relevant_features(model: DdxModel, answers: Mapping[str, Any]) -> list[dict[str, Any]]:
    """Staff view proposal: "features relevant to the differential". Each fired feature as its neutral
    staff label, the items it read and whether it came from a confirmed "no" (a pertinent negative).
    Never a diagnosis id, name, score or rank (recommended safe option, proposal section 3.5)."""
    values = confirmed_values(answers)
    out: list[dict[str, Any]] = []
    for set_id, f in fired_features(model, values):
        negative = any(values.get(i) == "no" for i in f.items)
        out.append(
            {
                "complaint_set": set_id,
                "feature_id": f.id,
                "label_tr": f.staff_label_tr,
                "item_ids": list(f.items),
                "pertinent_negative": negative,
            }
        )
    return out
