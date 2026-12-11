"""Bayesian expected-information-gain question selector over a hidden differential (decision.v1).

BLUF: for one department, a small set of working hypotheses (the differential) with priors and
likelihoods ``P(answer | hypothesis)`` for the pack items that matter (``content/decision/<dept>.yaml``).
The answers and pending facts so far give a posterior; the next question is the candidate with the
largest expected information gain (entropy reduction, in bits) minus a cost/fatigue penalty.

Safety (docs/contracts/safety-properties.md):

* It only ORDERS questions. The pick is always a member of the engine's candidate slice (P3); with
  nothing informative it returns ``None`` and the caller falls back to the rank planner, the live
  ranker and static order.
* Red flags and urgent mentions come first: when the slice holds any, only those are considered.
* It never reaches triage, the summary, the patient, logs or metrics (P1, P2). The hypotheses are
  never shown to the patient; the trace is kept in the ``question_presented`` event for staff/ops
  review only (the engine ignores it, P15).
* :func:`settled` may end the optional T2 questions early (``finish_early_requested`` with reason
  ``decision_model``), only when every eligible item is T2 and none is read by a triage rule or a
  trigger. T0/T1 and red flags are never dropped (P6, P8); unasked T2 stays ``not_asked`` (P9).

Pure and deterministic: no clock, no randomness, no I/O except :func:`load_tables`; a pick takes well
under 5 ms. The tables are drafts pending clinical review.
"""

from __future__ import annotations

import hashlib
import itertools
import json
import math
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from .answer_support import fold
from .compiler import CompiledPack

__all__ = [
    "MODEL",
    "STATUS",
    "Alert",
    "Choice",
    "DecisionError",
    "DecisionTable",
    "Evidence",
    "Hypothesis",
    "ItemModel",
    "Ranked",
    "choose",
    "decide",
    "entropy",
    "evidence_of",
    "expected_information_gain",
    "load_tables",
    "match_alerts",
    "match_cues",
    "parse_table",
    "posterior",
    "rule_items",
    "settled",
    "validate_table",
]

MODEL = "decision.v1"
STATUS = "draft — pending clinical review"
DEFAULT = "default"
_MAX_MULTI_OPTIONS = 6
_SUM_TOLERANCE = 0.05
_NEGATIONS = frozenset({"yok", "yoktu", "degil", "olmadi", "olmuyor", "olmaz", "no", "not", "нет"})
_NEGATION_BEFORE = frozenset({"hic", "never", "no"})
_TOKEN = re.compile(r"[^\W_]+", re.UNICODE)
_NO_UPDATE = frozenset({"unknown", "not_understood"})


class DecisionError(ValueError):
    """A decision table is malformed. The message names the table and the offending element."""


@dataclass(frozen=True)
class Hypothesis:
    id: str
    prior: float
    #: Labels the LLM rank plan may use for this hypothesis (any language; matched folded).
    aliases: tuple[str, ...] = ()
    #: Folded word stems in the patient's narrative that make this hypothesis more likely.
    cues: tuple[tuple[str, ...], ...] = ()


@dataclass(frozen=True)
class ItemModel:
    """``P(outcome | hypothesis)`` for one pack item.

    ``kind``: ``yes_no`` (outcomes yes/no), ``choice`` (single choice over ``outcomes``),
    ``multi`` (independent inclusion probability per listed option) or ``numeric`` (``bins``).
    ``table[h]`` is the row for hypothesis ``h`` (every hypothesis has one).
    """

    item_id: str
    kind: str
    outcomes: tuple[str, ...]
    table: Mapping[str, tuple[float, ...]]
    bins: tuple[tuple[str, float | None, float | None], ...] = ()


@dataclass(frozen=True)
class Alert:
    """A red-flag mention in the patient's own words: its items are asked first (and a booth that
    is waiting for the model stops waiting). Folded stems, like hypothesis cues."""

    cues: tuple[tuple[str, ...], ...]
    items: tuple[str, ...]


@dataclass(frozen=True)
class DecisionTable:
    department: str
    version: str
    status: str
    sources: tuple[str, ...]
    hypotheses: tuple[Hypothesis, ...]
    items: Mapping[str, ItemModel]
    alerts: tuple[Alert, ...] = ()
    cost_weight: float = 0.05  # bits per minute of question cost
    cue_weight: float = 3.0
    plan_boost: float = 1.5
    min_pick_eig: float = 0.005
    stop_confidence: float = 0.9
    stop_min_eig: float = 0.03
    sha256: str = ""

    @property
    def ref(self) -> str:
        return f"{self.department}@{self.version}:{self.sha256[:12]}"

    @property
    def ids(self) -> tuple[str, ...]:
        return tuple(h.id for h in self.hypotheses)


@dataclass(frozen=True)
class Evidence:
    """What the patient told us so far. ``answers``/``facts`` map item id → value (pending facts
    count for ordering only, never for triage); ``text`` is the narrative (cues, alerts);
    ``plan_hypotheses`` are the LLM rank plan's labels (a prior boost when they name a known id)."""

    answers: Mapping[str, Any] = field(default_factory=dict)
    facts: Mapping[str, Any] = field(default_factory=dict)
    text: str = ""
    plan_hypotheses: Sequence[Any] = ()


@dataclass(frozen=True)
class Ranked:
    item_id: str
    eig: float
    score: float


@dataclass(frozen=True)
class Choice:
    item_id: str | None
    ranked: tuple[Ranked, ...]
    posterior: tuple[tuple[str, float], ...]
    table_ref: str = ""

    def trace(self) -> dict[str, Any]:
        """For the ``question_presented`` event (staff/ops review only; never shown or logged)."""
        return {
            "model": MODEL,
            "table": self.table_ref,
            "top": [[h, round(p, 4)] for h, p in self.posterior[:3]],
            "eig": {r.item_id: round(r.eig, 4) for r in self.ranked},
            "pick": self.item_id,
        }


# --------------------------------------------------------------------------- loading


def _err(dept: Any, msg: str) -> DecisionError:
    return DecisionError(f"decision table {dept!s}: {msg}")


def _prob(dept: str, where: str, v: Any) -> float:
    if isinstance(v, bool) or not isinstance(v, int | float) or not 0.0 < float(v) < 1.0:
        raise _err(dept, f"{where} must be a probability strictly between 0 and 1")
    return float(v)


def _stems(dept: str, where: str, raw: Any) -> tuple[tuple[str, ...], ...]:
    if not isinstance(raw, list):
        raise _err(dept, f"{where} must be a list of phrases")
    out = []
    for phrase in raw:
        words = tuple(_TOKEN.findall(fold(str(phrase))))
        if not words:
            raise _err(dept, f"{where} has an empty phrase")
        out.append(words)
    return tuple(out)


def _rows(
    dept: str, item_id: str, raw: Any, ids: Sequence[str], width: int, normalise: bool
) -> dict[str, tuple[float, ...]]:
    if not isinstance(raw, Mapping):
        raise _err(dept, f"{item_id}: rows must be a mapping of hypothesis → probabilities")
    unknown = sorted(set(raw) - set(ids) - {DEFAULT})
    if unknown:
        raise _err(dept, f"{item_id}: unknown hypothesis {unknown[0]}")
    if DEFAULT not in raw and set(ids) - set(raw):
        raise _err(dept, f"{item_id}: needs a default row or a row for every hypothesis")
    rows: dict[str, tuple[float, ...]] = {}
    for h in ids:
        row = raw.get(h, raw.get(DEFAULT))
        if not isinstance(row, list) or len(row) != width:
            raise _err(dept, f"{item_id}.{h}: row length must be {width}")
        values = tuple(_prob(dept, f"{item_id}.{h}", v) for v in row)
        if normalise:
            total = sum(values)
            if abs(total - 1.0) > _SUM_TOLERANCE:
                raise _err(dept, f"{item_id}.{h}: probabilities sum to {total:.3f}, not 1")
            values = tuple(v / total for v in values)
        rows[h] = values
    return rows


def _item(dept: str, item_id: str, raw: Any, ids: Sequence[str]) -> ItemModel:
    if not isinstance(raw, Mapping):
        raise _err(dept, f"{item_id}: likelihood must be a mapping")
    if "p_yes" in raw:
        p = raw["p_yes"]
        if not isinstance(p, Mapping):
            raise _err(dept, f"{item_id}: p_yes must be a mapping")
        if DEFAULT not in p and set(ids) - set(p):
            raise _err(dept, f"{item_id}: needs a default row or a row for every hypothesis")
        unknown = sorted(set(p) - set(ids) - {DEFAULT})
        if unknown:
            raise _err(dept, f"{item_id}: unknown hypothesis {unknown[0]}")
        table = {}
        for h in ids:
            y = _prob(dept, f"{item_id}.p_yes.{h}", p.get(h, p.get(DEFAULT)))
            table[h] = (y, 1.0 - y)
        return ItemModel(item_id, "yes_no", ("yes", "no"), table)
    if "outcomes" in raw and "p" in raw:
        outcomes = tuple(str(o) for o in raw["outcomes"])
        if len(set(outcomes)) != len(outcomes) or len(outcomes) < 2:
            raise _err(dept, f"{item_id}: outcomes must be at least two distinct codes")
        return ItemModel(
            item_id, "choice", outcomes, _rows(dept, item_id, raw["p"], ids, len(outcomes), True)
        )
    if "options" in raw and "p_each" in raw:
        options = tuple(str(o) for o in raw["options"])
        if not 1 <= len(options) <= _MAX_MULTI_OPTIONS or len(set(options)) != len(options):
            raise _err(dept, f"{item_id}: 1..{_MAX_MULTI_OPTIONS} distinct options")
        return ItemModel(
            item_id, "multi", options, _rows(dept, item_id, raw["p_each"], ids, len(options), False)
        )
    if "bins" in raw and "p" in raw:
        bins = []
        for b in raw["bins"]:
            if not isinstance(b, list) or len(b) != 3:
                raise _err(dept, f"{item_id}: a bin is [label, low, high]")
            label, lo, hi = b
            bins.append((str(label), None if lo is None else float(lo), None if hi is None else float(hi)))
        labels = tuple(b[0] for b in bins)
        return ItemModel(
            item_id, "numeric", labels, _rows(dept, item_id, raw["p"], ids, len(labels), True), tuple(bins)
        )
    raise _err(dept, f"{item_id}: unknown likelihood kind (p_yes, outcomes+p, options+p_each, bins+p)")


def _num(dept: str, raw: Mapping[str, Any], key: str, default: float) -> float:
    v = raw.get(key, default)
    if isinstance(v, bool) or not isinstance(v, int | float) or v < 0:
        raise _err(dept, f"settings.{key} must be a non-negative number")
    return float(v)


def parse_table(data: Mapping[str, Any]) -> DecisionTable:
    """Validate the structure of one table (``content/decision/<dept>.yaml``)."""
    dept = data.get("department")
    if not isinstance(dept, str) or not dept:
        raise _err(dept, "department is required")
    if data.get("status") != STATUS:
        raise _err(dept, f"status must be {STATUS!r}")
    sources = data.get("sources")
    if not isinstance(sources, list) or not sources or not all(isinstance(s, str) and s for s in sources):
        raise _err(dept, "sources must list the guidelines the table was drafted from")
    hyps: list[Hypothesis] = []
    for h in data.get("hypotheses") or []:
        hid = h.get("id") if isinstance(h, Mapping) else None
        if not isinstance(hid, str) or not hid.isidentifier():
            raise _err(dept, "every hypothesis needs an identifier id")
        if hid in {x.id for x in hyps} or hid == DEFAULT:
            raise _err(dept, f"duplicate hypothesis {hid}")
        hyps.append(
            Hypothesis(
                id=hid,
                prior=_prob(dept, f"{hid}.prior", h.get("prior")),
                aliases=tuple(fold(str(a)) for a in h.get("aliases") or []),
                cues=_stems(dept, f"{hid}.cues", h.get("cues") or []),
            )
        )
    if len(hyps) < 2:
        raise _err(dept, "at least two hypotheses")
    total = sum(h.prior for h in hyps)
    if abs(total - 1.0) > _SUM_TOLERANCE:
        raise _err(dept, f"priors sum to {total:.3f}, not 1")
    hyps = [Hypothesis(h.id, h.prior / total, h.aliases, h.cues) for h in hyps]
    ids = [h.id for h in hyps]
    likelihoods = data.get("likelihoods") or {}
    if not isinstance(likelihoods, Mapping):
        raise _err(dept, "likelihoods must be a mapping")
    items = {str(k): _item(dept, str(k), v, ids) for k, v in likelihoods.items()}
    alerts = []
    for n, a in enumerate(data.get("alerts") or []):
        if not isinstance(a, Mapping) or not a.get("items"):
            raise _err(dept, f"alerts[{n}] needs cues and items")
        alerts.append(Alert(_stems(dept, f"alerts[{n}]", a.get("cues")), tuple(str(i) for i in a["items"])))
    cfg = data.get("settings") or {}
    stop = cfg.get("stop") or {}
    canonical = json.dumps(data, sort_keys=True, ensure_ascii=False, default=str)
    return DecisionTable(
        department=dept,
        version=str(data.get("version") or "0"),
        status=STATUS,
        sources=tuple(sources),
        hypotheses=tuple(hyps),
        items=items,
        alerts=tuple(alerts),
        cost_weight=_num(dept, cfg, "cost_weight", 0.05),
        cue_weight=_num(dept, cfg, "cue_weight", 3.0) or 1.0,
        plan_boost=_num(dept, cfg, "plan_boost", 1.5) or 1.0,
        min_pick_eig=_num(dept, cfg, "min_pick_eig", 0.005),
        stop_confidence=_num(dept, stop, "confidence", 0.9),
        stop_min_eig=_num(dept, stop, "min_eig", 0.03),
        sha256=hashlib.sha256(canonical.encode()).hexdigest(),
    )


def load_tables(directory: Path) -> dict[str, DecisionTable]:
    """Every ``<dept>.yaml`` in ``directory`` (none when it does not exist)."""
    out: dict[str, DecisionTable] = {}
    if not directory.is_dir():
        return out
    for path in sorted(directory.glob("*.yaml")):
        table = parse_table(yaml.safe_load(path.read_text(encoding="utf-8")) or {})
        if table.department != path.stem:
            raise _err(table.department, f"file name {path.name} must be <department>.yaml")
        out[table.department] = table
    return out


def validate_table(table: DecisionTable, pack: CompiledPack) -> list[str]:
    """Problems of ``table`` against the compiled department pack (empty when it fits)."""
    errors: list[str] = []
    if table.department != pack.department_code:
        errors.append(f"department {table.department} is not the pack's {pack.department_code}")
    kinds = {"yes_no": {"yes_no"}, "choice": {"single_choice"}, "multi": {"multi_choice"}}
    kinds["numeric"] = {"number", "scale"}
    for item_id, model in table.items.items():
        item = pack.items.get(item_id)
        if item is None:
            errors.append(f"{item_id}: not an item of {pack.pack_id}")
            continue
        if item.kind not in kinds[model.kind]:
            errors.append(f"{item_id}: a {item.kind} item cannot take a {model.kind} likelihood")
            continue
        if model.kind in {"choice", "multi"}:
            codes = {o.code for o in item.options}
            for code in model.outcomes:
                if code not in codes:
                    errors.append(f"{item_id}: {code} is not an option of the item")
    for alert in table.alerts:
        for item_id in alert.items:
            item = pack.items.get(item_id)
            if item is None or item.kind != "yes_no":
                errors.append(f"alert item {item_id}: must be a yes/no item of {pack.pack_id}")
    return errors


# --------------------------------------------------------------------------- evidence


def _tokens(text: str) -> list[str]:
    return _TOKEN.findall(fold(text or ""))


def _said(toks: Sequence[str], phrases: Iterable[tuple[str, ...]]) -> bool:
    """A phrase said and not negated: consecutive tokens starting with each stem."""
    for phrase in phrases:
        n = len(phrase)
        for i in range(len(toks) - n + 1):
            if all(toks[i + k].startswith(phrase[k]) for k in range(n)):
                after = toks[i + n] if i + n < len(toks) else ""
                before = toks[i - 1] if i > 0 else ""
                if after not in _NEGATIONS and before not in _NEGATION_BEFORE:
                    return True
    return False


def match_cues(table: DecisionTable, text: str) -> frozenset[str]:
    """Hypotheses whose narrative cues the patient's words contain."""
    toks = _tokens(text)
    if not toks:
        return frozenset()
    return frozenset(h.id for h in table.hypotheses if h.cues and _said(toks, h.cues))


def match_alerts(table: DecisionTable, text: str) -> tuple[str, ...]:
    """Items of the alerts (red-flag mentions) the patient's words contain, in table order."""
    toks = _tokens(text)
    out: list[str] = []
    if toks:
        for alert in table.alerts:
            if _said(toks, alert.cues):
                out.extend(i for i in alert.items if i not in out)
    return tuple(out)


def _outcome(model: ItemModel, value: Any) -> int | tuple[bool, ...] | None:
    """Index of the observed outcome, the inclusion pattern of a multi choice, or None (no update)."""
    if value is None or (isinstance(value, str) and value in _NO_UPDATE):
        return None
    if model.kind in {"yes_no", "choice"}:
        return model.outcomes.index(value) if isinstance(value, str) and value in model.outcomes else None
    if model.kind == "multi":
        if not isinstance(value, list | tuple):
            return None
        chosen = {str(v) for v in value}
        return tuple(o in chosen for o in model.outcomes)
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    for n, (_, lo, hi) in enumerate(model.bins):
        if (lo is None or value >= lo) and (hi is None or value < hi):
            return n
    return None


def _likelihood(model: ItemModel, h: str, outcome: int | tuple[bool, ...]) -> float:
    row = model.table[h]
    if isinstance(outcome, tuple):
        return math.prod(p if inc else 1.0 - p for p, inc in zip(row, outcome, strict=True))
    return row[outcome]


def _boosted(table: DecisionTable, labels: Sequence[Any]) -> frozenset[str]:
    folded = [fold(x) for x in labels if isinstance(x, str) and x.strip()]
    return frozenset(
        h.id for h in table.hypotheses if any(a and a in label for a in h.aliases for label in folded)
    )


def posterior(table: DecisionTable, evidence: Evidence) -> dict[str, float]:
    """P(hypothesis | evidence): prior × narrative cues × plan boost × likelihood of each answer and
    pending fact (answers win over facts for the same item)."""
    log_p = {h.id: math.log(h.prior) for h in table.hypotheses}
    for hid in match_cues(table, evidence.text):
        log_p[hid] += math.log(table.cue_weight)
    for hid in _boosted(table, evidence.plan_hypotheses):
        log_p[hid] += math.log(table.plan_boost)
    observed = {**dict(evidence.facts), **dict(evidence.answers)}
    for item_id, value in observed.items():
        model = table.items.get(item_id)
        if model is None:
            continue
        outcome = _outcome(model, value)
        if outcome is None:
            continue
        for hid in log_p:
            log_p[hid] += math.log(_likelihood(model, hid, outcome))
    top = max(log_p.values())
    weights = {h: math.exp(v - top) for h, v in log_p.items()}
    total = sum(weights.values())
    return {h: w / total for h, w in weights.items()}


def entropy(dist: Mapping[str, float]) -> float:
    """Shannon entropy in bits."""
    return -sum(p * math.log2(p) for p in dist.values() if p > 0.0)


def _outcomes(model: ItemModel) -> Iterable[int | tuple[bool, ...]]:
    if model.kind == "multi":
        return itertools.product((False, True), repeat=len(model.outcomes))
    return range(len(model.outcomes))


def expected_information_gain(table: DecisionTable, post: Mapping[str, float], item_id: str) -> float:
    """H(posterior) − E_outcome[H(posterior | outcome)] for asking ``item_id`` (0 when unmodelled)."""
    model = table.items.get(item_id)
    if model is None:
        return 0.0
    before = entropy(post)
    if before <= 0.0:
        return 0.0
    after = 0.0
    for outcome in _outcomes(model):
        joint = {h: p * _likelihood(model, h, outcome) for h, p in post.items()}
        p_out = sum(joint.values())
        if p_out > 0.0:
            after += p_out * entropy({h: j / p_out for h, j in joint.items()})
    return max(0.0, before - after)


# --------------------------------------------------------------------------- choice


def choose(
    table: DecisionTable,
    slice_ids: Sequence[str],
    evidence: Evidence,
    *,
    priority: frozenset[str] = frozenset(),
    costs: Mapping[str, float] | None = None,
    fatigue: float = 0.0,
) -> Choice:
    """The candidate of ``slice_ids`` with the largest EIG − cost penalty (ties in slice order).

    With any ``priority`` item (red flags, urgent mentions) in the slice only those are considered,
    and one is always returned. Otherwise ``None`` when no candidate is informative, so the caller
    falls back to the next lane."""
    post = posterior(table, evidence)
    order = {item_id: n for n, item_id in enumerate(slice_ids)}
    weight = table.cost_weight * (1.0 + max(0.0, fatigue))
    ranked = []
    for item_id in slice_ids:
        eig = expected_information_gain(table, post, item_id)
        cost = (costs or {}).get(item_id, 0.0)
        ranked.append(Ranked(item_id, eig, round(eig - weight * cost / 60.0, 9)))
    first = [r for r in ranked if r.item_id in priority]
    pool = first or ranked

    def key(r: Ranked) -> tuple[float, int]:
        return (-r.score, order[r.item_id])

    pool_sorted = sorted(pool, key=key)
    rest = sorted((r for r in ranked if r not in pool), key=key)
    pick: str | None = None
    if pool_sorted and (first or pool_sorted[0].eig >= table.min_pick_eig):
        pick = pool_sorted[0].item_id
    dist = tuple(sorted(post.items(), key=lambda kv: (-kv[1], kv[0])))
    return Choice(pick, tuple(pool_sorted + rest), dist, table.ref)


_RULE_ITEMS: dict[str, frozenset[str]] = {}


def rule_items(pack: CompiledPack) -> frozenset[str]:
    """Items a RED or YELLOW rule or a trigger reads (never dropped by :func:`settled`)."""
    cached = _RULE_ITEMS.get(pack.hash)
    if cached is None:
        from .engine import _predicate_items

        preds = [r.when for r in pack.red_rules] + [r.when for r in pack.yellow_rules]
        preds += [t.when for t in pack.triggers]
        cached = frozenset(i for p in preds for i in _predicate_items(p))
        _RULE_ITEMS[pack.hash] = cached
    return cached


def _value(answer: Any) -> Any:
    return answer.get("value") if isinstance(answer, Mapping) else answer


def evidence_of(state: Any, text: str = "", plan_hypotheses: Sequence[Any] = ()) -> Evidence:
    """Evidence from an :class:`~onvizit_protocols.engine.EngineState` (answers and pending facts)."""
    answers = {k: _value(v) for k, v in (state.answers or {}).items()}
    facts = {
        str(f.get("item_id")): f.get("value")
        for f in state.pending_confirmations or []
        if isinstance(f, Mapping)
    }
    return Evidence(answers=answers, facts=facts, text=text, plan_hypotheses=tuple(plan_hypotheses))


def _fatigue(pack: CompiledPack, state: Any) -> float:
    cap = pack.budget.fatigue_max_questions.value
    return float(state.questions_answered) / cap if cap else 0.0


def decide(
    table: DecisionTable,
    pack: CompiledPack,
    state: Any,
    *,
    text: str = "",
    plan_hypotheses: Sequence[Any] = (),
) -> Choice:
    """The decision model's choice on an engine state: inside the candidate slice; red-flag
    mentions in the patient's words first, then urgent mentions and red flags, then EIG."""
    eligible = list(state.eligible or [])
    slice_ids = [c for c in state.candidates or [] if c in eligible] or eligible
    slice_ids = [i for i in slice_ids if i in pack.items]
    pending = {str(f.get("item_id")) for f in state.pending_confirmations or [] if isinstance(f, Mapping)}
    alerted = frozenset(match_alerts(table, text)) & frozenset(slice_ids)
    urgent = frozenset(i for i in slice_ids if pack.items[i].red_flag or i in pending)
    evidence = evidence_of(state, text, plan_hypotheses)
    costs = {i: pack.cost_s(i) for i in slice_ids}
    return choose(
        table, slice_ids, evidence, priority=alerted or urgent, costs=costs, fatigue=_fatigue(pack, state)
    )


def settled(
    table: DecisionTable,
    pack: CompiledPack,
    state: Any,
    *,
    text: str = "",
    plan_hypotheses: Sequence[Any] = (),
) -> bool:
    """Whether the remaining optional questions can stop: every eligible item is T2, none is read
    by a rule or a trigger, and the differential is settled (top hypothesis ≥ the table's
    confidence) or no remaining item is informative (EIG below the table's minimum, raised with
    fatigue). T0/T1 and red flags are never dropped (P6, P8)."""
    eligible = [i for i in state.eligible or [] if i in pack.items]
    if state.screen != "question" or not eligible or state.red is not None:
        return False
    if any(pack.items[i].tier != "T2" or pack.items[i].red_flag for i in eligible):
        return False
    if set(eligible) & rule_items(pack):
        return False
    post = posterior(table, evidence_of(state, text, plan_hypotheses))
    if max(post.values()) >= table.stop_confidence:
        return True
    threshold = table.stop_min_eig * (1.0 + _fatigue(pack, state))
    return max(expected_information_gain(table, post, i) for i in eligible) < threshold
