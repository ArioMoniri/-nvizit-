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
  never shown to anyone (pack revision 11, owner decision 2026-12-12): not to the patient, staff or ops,
  not in an event, the API or a log. ``question_presented`` keeps only the model id and the table
  reference for replay (the engine ignores it, P15).
* :func:`settled` may end the optional T2 questions early (``finish_early_requested`` with reason
  ``decision_model``), only when every eligible item is T2 and none is read by a triage rule or a
  trigger. T0/T1 and red flags are never dropped (P6, P8); unasked T2 stays ``not_asked`` (P9).

Pure and deterministic: no clock, no randomness, no I/O except :func:`load_tables`; a pick takes well
under 5 ms. The tables are signed by the clinician (``status: signed`` with a ``signoff`` record,
content/packs/SIGNOFF.md revision 7); the sign-off changes no behaviour.
"""

from __future__ import annotations

import functools
import hashlib
import itertools
import json
import logging
import math
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any

import yaml

from .answer_support import fold, tr_negative_verb
from .compiler import CompiledPack
from .frontier import HISTORY_BLOCK, t0_order_of_state
from .normalise_tr import FIRST_PERSON_VERB, compound_stem, cue_forms, normalise_tr, stem_said
from .story_context import cue_context_ok, subject_said
from .told_derivations import PAIN_ITEMS

logger = logging.getLogger(__name__)

__all__ = [
    "CORE_DESCRIPTORS",
    "MODEL",
    "STORY_CLOSE_ONLY_ROWS",
    "SIGNOFF_FIELDS",
    "STATUS",
    "Alert",
    "Choice",
    "Cover",
    "DecisionError",
    "DenyCue",
    "DecisionTable",
    "Evidence",
    "Hypothesis",
    "Implication",
    "ItemModel",
    "Ranked",
    "alert_cues",
    "alert_rows",
    "capped_items",
    "choose",
    "core_first",
    "decide",
    "dedupe_actions",
    "deny_cues",
    "entropy",
    "evidence_of",
    "expected_information_gain",
    "load_tables",
    "mask_alert_deny",
    "match_alerts",
    "match_cues",
    "minor_capped",
    "parse_table",
    "posterior",
    "rule_items",
    "settled",
    "settled_capped",
    "table_terms",
    "table_warnings",
    "validate_table",
]

MODEL = "decision.v1"
STATUS = "signed"
#: Fields every table's ``signoff`` record must carry.
SIGNOFF_FIELDS = ("role", "recorded_by", "at")
DEFAULT = "default"
#: Pack revision 15 (sign-off item 20): 7, so the split "Kırmızı" / "Kabarık" options both keep the
#: likelihoods of the old "Kırmızı ve kabarık" option (2^7 outcomes per multi-choice item).
_MAX_MULTI_OPTIONS = 7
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
    #: Pack revision 18 (sign-off item 6): a ``p_yes`` row read on a single-choice item. The options listed
    #: here are its "yes" and every other option its "no" (the use of the injured limb: "Normal" and "Zor
    #: ama …" are the signed "yes, can bear weight"), so the signed likelihood carries over with no new
    #: number. Empty for a yes/no item.
    yes_codes: tuple[str, ...] = ()


@dataclass(frozen=True)
class Alert:
    """A red-flag mention in the patient's own words: its items are asked first (and a booth that
    is waiting for the model stops waiting). Folded stems, like hypothesis cues."""

    cues: tuple[tuple[str, ...], ...]
    items: tuple[str, ...]
    #: Pack revision 17 (sign-off item 6): ``reader: false`` keeps a row's cues to the story (the alert
    #: and the told fact) and out of the reply reader, whose "no" from a denial beside other content
    #: depends on a red flag's cues (``understand``, R5-C1): a new cue never weakens a signed reading.
    reader: bool = True
    #: Pack revision 21 (N2): words that are not what the row's cues mean ("burun spreyi" for a row whose
    #: cues say "sprey"): a cue said with one of its own words inside such a phrase is not said. Only the
    #: phrase's words are set aside ("burun spreyi işe yaramıyor ama ventolin yetmiyor" still says the
    #: row). Never on a row that names a red flag (``validate_table``). Folded stems, consecutive.
    deny: tuple[tuple[str, ...], ...] = ()
    #: Pack revision 21 (N4): word stems one of which the story sentence must say beside the cue ("bebe":
    #: the fetal-movement cues are verb stems with no baby word). The story only: a reply to the item's
    #: own question, which names the subject, is read with the cues as they are.
    story_subject: tuple[str, ...] = ()
    #: Pack revision 21 (N4): the cues of the row that a first-person verb never says ("kipirdami" is not
    #: said by "kıpırdamıyorum": the patient's own movement). The story only, like ``story_subject``.
    third_person: tuple[tuple[str, ...], ...] = ()
    #: Pack revision 22 (item P3 of the review of revision 21): word stems that, right before a cue, make
    #: it another thing ("safra" before "kesem patladi": the gallbladder). Only the word right before the
    #: cue; the story only (a reply to the item's own question reads the cues as they are). Folded stems.
    not_after: tuple[str, ...] = ()


@dataclass(frozen=True)
class DenyCue:
    """Words that support a "no" to a red flag with no alert cue (pack revision 9, A2 and R7-1): the
    stable pattern ("durunca geçiyor") said beside the denial. Folded stems, consecutive, like alert
    cues. A cue only supports a "no" the reader already found; a cue negated by its suffix or by a
    following negation does not count; if any clause says one of ``findings`` (negated or not) the reply
    still abstains; the answer stays checked. Signed with the table; never shown or spoken."""

    items: tuple[str, ...]
    cues: tuple[tuple[str, ...], ...]
    findings: tuple[tuple[str, ...], ...] = ()


@dataclass(frozen=True)
class Cover:
    """``item`` is not asked once every ``by`` item is answered or told (sim review r3: M4, M5, m2),
    and, when ``when_yes`` or ``cues`` is given, any ``when_yes`` item is "yes" (answered or told) or
    the story says a cue (folded stems, like hypothesis cues). Signed with the table."""

    item: str
    by: tuple[str, ...]
    when_yes: tuple[str, ...] = ()
    cues: tuple[tuple[str, ...], ...] = ()


@dataclass(frozen=True)
class Implication:
    """A confirmed answer ``source == equals`` states ``item = value``: a pending implied fact,
    checked at the end (P2), like #51's implied facts (sim review r3 M5). Signed with the table.
    ``nonempty`` (revision 9, R7-2): instead of ``equals``, any non-empty multi-choice answer.
    ``contains`` (pack revision 17, sign-off item 16): instead of ``equals``, a multi-choice answer that
    holds this option code."""

    source: str
    equals: str | None
    item: str
    value: Any
    nonempty: bool = False
    contains: str | None = None

    def holds(self, have: Any) -> bool:
        if self.nonempty:
            return isinstance(have, list) and bool(have)
        if self.contains is not None:
            return isinstance(have, list) and self.contains in have
        return have is not None and have == self.equals


@dataclass(frozen=True)
class DecisionTable:
    department: str
    version: str
    status: str
    sources: tuple[str, ...]
    hypotheses: tuple[Hypothesis, ...]
    items: Mapping[str, ItemModel]
    alerts: tuple[Alert, ...] = ()
    deny: tuple[DenyCue, ...] = ()
    #: Question de-duplication (``dedupe``; all optional, signed with the table):
    #: ``order_last`` items come after every other item of the pick pool (the universal bleeding
    #: screen after the department red flags); ``covers`` and ``implies`` as in :class:`Cover` and
    #: :class:`Implication`. The API writes their outcome into the log (``item_covered``, implied
    #: ``facts_extracted``), so replay never reads a table (P15).
    order_last: tuple[str, ...] = ()
    covers: tuple[Cover, ...] = ()
    implies: tuple[Implication, ...] = ()
    cost_weight: float = 0.05  # bits per minute of question cost
    cue_weight: float = 3.0
    plan_boost: float = 1.5
    min_pick_eig: float = 0.005
    stop_confidence: float = 0.9
    stop_min_eig: float = 0.03
    sha256: str = ""
    #: The sign-off record (``role``, ``recorded_by``, ``at``, ...): who signed the table, and when.
    signoff: Mapping[str, Any] | None = None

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
        """For the ``question_presented`` event: which model and signed table made the pick (P15). Never
        a hypothesis, a posterior or an information gain: the differential is never shown, stored,
        returned or logged (owner decision 2026-12-12, "no names")."""
        return {"model": MODEL, "table": self.table_ref}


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
        yes_codes = raw.get("yes_codes") or ()
        if not isinstance(yes_codes, list | tuple) or not all(isinstance(c, str) for c in yes_codes):
            raise _err(dept, f"{item_id}: yes_codes must be a list of option codes")
        return ItemModel(item_id, "yes_no", ("yes", "no"), table, yes_codes=tuple(yes_codes))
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
    signoff = data.get("signoff")
    if not isinstance(signoff, Mapping) or not all(
        isinstance(signoff.get(k), str) and signoff[k].strip() for k in SIGNOFF_FIELDS
    ):
        raise _err(dept, f"signoff must record {', '.join(SIGNOFF_FIELDS)}")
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
        cues = _stems(dept, f"alerts[{n}]", a.get("cues"))
        third = _stems(dept, f"alerts[{n}].third_person_cues", a.get("third_person_cues") or [])
        if any(c not in cues for c in third):
            raise _err(dept, f"alerts[{n}].third_person_cues must be cues of the row")
        subject = _stems(dept, f"alerts[{n}].story_subject", a.get("story_subject") or [])
        if any(len(w) != 1 for w in subject):
            raise _err(dept, f"alerts[{n}].story_subject takes single word stems")
        not_after = _stems(dept, f"alerts[{n}].not_after", a.get("not_after") or [])
        if any(len(w) != 1 for w in not_after):
            raise _err(dept, f"alerts[{n}].not_after takes single word stems")
        alerts.append(
            Alert(
                cues,
                tuple(str(i) for i in a["items"]),
                reader=a.get("reader", True) is not False,
                deny=_stems(dept, f"alerts[{n}].deny", a.get("deny") or []),
                story_subject=tuple(w[0] for w in subject),
                third_person=third,
                not_after=tuple(w[0] for w in not_after),
            )
        )
    deny = []
    for n, d in enumerate(data.get("deny_cues") or []):
        if not isinstance(d, Mapping) or not d.get("items") or not d.get("cues"):
            raise _err(dept, f"deny_cues[{n}] needs items and cues")
        deny.append(
            DenyCue(
                _ids(dept, f"deny_cues[{n}].items", d["items"]),
                _stems(dept, f"deny_cues[{n}].cues", d["cues"]),
                _stems(dept, f"deny_cues[{n}].findings", d.get("findings") or []),
            )
        )
    order_last, covers, implies = _dedupe(dept, data.get("dedupe") or {})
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
        deny=tuple(deny),
        order_last=order_last,
        covers=covers,
        implies=implies,
        cost_weight=_num(dept, cfg, "cost_weight", 0.05),
        cue_weight=_num(dept, cfg, "cue_weight", 3.0) or 1.0,
        plan_boost=_num(dept, cfg, "plan_boost", 1.5) or 1.0,
        min_pick_eig=_num(dept, cfg, "min_pick_eig", 0.005),
        stop_confidence=_num(dept, stop, "confidence", 0.9),
        stop_min_eig=_num(dept, stop, "min_eig", 0.03),
        sha256=hashlib.sha256(canonical.encode()).hexdigest(),
        signoff=dict(signoff),
    )


def _ids(dept: str, where: str, raw: Any) -> tuple[str, ...]:
    if not isinstance(raw, list) or not all(isinstance(i, str) and i for i in raw):
        raise _err(dept, f"{where} must be a list of item ids")
    return tuple(raw)


def _dedupe(dept: str, raw: Any) -> tuple[tuple[str, ...], tuple[Cover, ...], tuple[Implication, ...]]:
    if not isinstance(raw, Mapping):
        raise _err(dept, "dedupe must be a mapping")
    order_last = _ids(dept, "dedupe.order_last", raw.get("order_last") or [])
    covers = []
    for n, c in enumerate(raw.get("covers") or []):
        where = f"dedupe.covers[{n}]"
        if not isinstance(c, Mapping) or not isinstance(c.get("item"), str) or not c.get("by"):
            raise _err(dept, f"{where} needs item and by")
        covers.append(
            Cover(
                item=c["item"],
                by=_ids(dept, f"{where}.by", c["by"]),
                when_yes=_ids(dept, f"{where}.when_yes", c.get("when_yes") or []),
                cues=_stems(dept, f"{where}.cues", c.get("cues") or []),
            )
        )
    implies = []
    for n, i in enumerate(raw.get("implies") or []):
        where = f"dedupe.implies[{n}]"
        when = i.get("when") if isinstance(i, Mapping) else None
        if (
            not isinstance(when, Mapping)
            or not isinstance(when.get("item"), str)
            or not (
                isinstance(when.get("eq"), str)
                or when.get("nonempty") is True
                or isinstance(when.get("contains"), str)
            )
            or not isinstance(i.get("item"), str)
            or i.get("value") is None
        ):
            raise _err(dept, f"{where} needs when {{item, eq}}, item and value")
        nonempty = when.get("nonempty") is True
        contains = when.get("contains") if isinstance(when.get("contains"), str) else None
        equals = None if nonempty or contains is not None else when["eq"]
        implies.append(Implication(when["item"], equals, i["item"], i["value"], nonempty, contains))
    return order_last, tuple(covers), tuple(implies)


def load_tables(directory: Path, registry: Any = None) -> dict[str, DecisionTable]:
    """Every ``<dept>.yaml`` in ``directory`` (none when it does not exist). With ``registry`` (the
    compiled packs, ``registry.pack(code)``), each table's :func:`table_warnings` are logged (sim review
    r23 C1): a warning never rejects a table."""
    out: dict[str, DecisionTable] = {}
    if not directory.is_dir():
        return out
    for path in sorted(directory.glob("*.yaml")):
        table = parse_table(yaml.safe_load(path.read_text(encoding="utf-8")) or {})
        if table.department != path.stem:
            raise _err(table.department, f"file name {path.name} must be <department>.yaml")
        out[table.department] = table
        if registry is not None:
            try:
                pack = registry.pack(table.department)
            except (KeyError, AttributeError, ValueError):
                continue  # no pack for the table: the caller's validation decides
            if not hasattr(pack, "red_rules") or not hasattr(pack, "items"):
                continue  # a registry without compiled packs
            for line in table_warnings(table, pack):
                logger.warning("decision_table_warning department=%s %s", table.department, line)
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
        if model.yes_codes:
            # Pack revision 18 (sign-off item 6): a yes/no likelihood read on a single-choice item.
            codes = {o.code for o in item.options}
            if item.kind != "single_choice":
                errors.append(f"{item_id}: yes_codes need a single-choice item, not {item.kind}")
            for code in model.yes_codes:
                if code not in codes:
                    errors.append(f"{item_id}: {code} is not an option of the item")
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
        # Pack revision 21 (N2): a deny list cancels a cue, so no row that names a red flag takes one.
        if alert.deny and any(i in pack.items and pack.items[i].red_flag for i in alert.items):
            errors.append(f"alert row ({', '.join(alert.items)}): a row that names a red flag takes no deny")
    # Pack revision 20 (sim review r23 C1): a row that alerts nobody is rejected.
    errors += _alert_row_errors(table, pack)
    for d in table.deny:
        for item_id in d.items:
            item = pack.items.get(item_id)
            if item is None or item.kind != "yes_no" or not item.red_flag:
                errors.append(f"deny_cues item {item_id}: must be a yes/no red flag of {pack.pack_id}")
            elif alert_cues(table, item_id, reader=True):
                # Pack revision 18 (sign-off item 2): a story-only alert row (``reader: false``) never
                # reaches the reply reader, so the flag keeps its deny cues there.
                errors.append(f"deny_cues item {item_id}: a red flag with alert cues takes no deny cues")
    errors += _dedupe_errors(table, pack)
    return errors


#: Pack revision 20 (sim review r23 C1): the signed alert rows that name a gate item only (its "yes"
#: opens the department's red-flag questions; neither a red flag nor a RED-rule input), as
#: ``(department, the row's items)``. They close the story and alert no staff, as they always have;
#: rejecting them would drop four signed tables, and with them the alert cues that end an AI wait. Each
#: stays exempt until its table's next sign-off names the red flag; the list only ever shrinks (a test
#: pins it), and a new row of this kind is rejected.
STORY_CLOSE_ONLY_ROWS: frozenset[tuple[str, tuple[str, ...]]] = frozenset(
    {
        ("dahiliye", ("abdominal_pain",)),
        ("enfeksiyon_hastaliklari", ("fever_present",)),
        ("noroloji", ("headache_present",)),
        ("tibbi_onkoloji", ("recent_chemotherapy",)),
    }
)


def _alert_row_errors(table: DecisionTable, pack: CompiledPack) -> list[str]:
    """Pack revision 20 (sim review r23 C1, P8: "bebek kipirda" mapped to ``pregnancy`` alone closed the
    story and alerted nobody): an alert row must name a red-flag item or an input of a RED rule (item
    2's ``reliever_failing``). One error per row: its index and items (table content only)."""
    from .frontier import red_rule_inputs

    reads = red_rule_inputs(pack)
    out: list[str] = []
    for n, alert in enumerate(table.alerts):
        if any(i in pack.items and (pack.items[i].red_flag or i in reads) for i in alert.items):
            continue
        if (table.department, tuple(alert.items)) in STORY_CLOSE_ONLY_ROWS:
            continue
        out.append(f"alerts[{n}] ({', '.join(alert.items)}): names no red-flag item and no RED-rule input")
    return out


def table_warnings(table: DecisionTable, pack: CompiledPack) -> list[str]:
    """Sim review r23 C1: findings of ``table`` against the pack that do not reject it (a signed table
    may hold them until its next sign-off), for the loader's log. An alert row none of whose items is a
    red flag that a RED rule reads closes the story but alerts no staff (the booth's story pre-alert
    names red-flag RED-rule inputs only): "bebek kipirda" mapped to ``pregnancy`` alone. One line per
    row: its index, its items and its first cue (table content, never patient words)."""
    from .frontier import red_rule_inputs

    reads = red_rule_inputs(pack)
    out: list[str] = []
    for n, alert in enumerate(table.alerts):
        if any(i in pack.items and pack.items[i].red_flag and i in reads for i in alert.items):
            continue
        cue = " ".join(alert.cues[0]) if alert.cues else ""
        out.append(
            f"alerts[{n}] ({', '.join(alert.items)}; first cue: {cue}): names no red-flag RED-rule input, "
            "so it closes the story without a staff alert"
        )
    return out


def _dedupe_errors(table: DecisionTable, pack: CompiledPack) -> list[str]:
    """``dedupe`` against the pack: known items; a covered or implied item is never a red flag, a
    derived item or (covered) an item a triage rule reads; implied values are valid answers."""
    errors: list[str] = []
    triage = _triage_items(pack)
    for item_id in table.order_last:
        if item_id not in pack.items:
            errors.append(f"order_last {item_id}: not an item of {pack.pack_id}")
    for c in table.covers:
        item = pack.items.get(c.item)
        named = [c.item, *c.by, *c.when_yes]
        missing = [i for i in named if i not in pack.items]
        if missing:
            errors.append(f"covers {c.item}: {missing[0]} is not an item of {pack.pack_id}")
            continue
        assert item is not None
        if item.red_flag or item.derived_from is not None or c.item in triage or c.item in c.by:
            errors.append(f"covers {c.item}: a red flag, derived or triage item is never covered")
        if any(pack.items[i].kind != "yes_no" for i in c.when_yes):
            errors.append(f"covers {c.item}: when_yes items must be yes/no items")
    for imp in table.implies:
        source, target = pack.items.get(imp.source), pack.items.get(imp.item)
        if source is None or target is None:
            errors.append(f"implies {imp.item}: unknown item in {pack.pack_id}")
            continue
        if target.red_flag or target.derived_from is not None:
            errors.append(f"implies {imp.item}: a red flag or derived item is never implied")
        if not _valid_value(target, imp.value):
            errors.append(f"implies {imp.item}: {imp.value!r} is not a valid answer")
        if imp.nonempty or imp.contains is not None:
            if source.kind != "multi_choice":
                errors.append(f"implies {imp.item}: when {imp.source} nonempty needs a multi-choice item")
            elif imp.contains is not None and imp.contains not in {o.code for o in source.options}:
                errors.append(f"implies {imp.item}: {imp.contains!r} is not an option of {imp.source}")
        elif not _valid_value(source, imp.equals):
            errors.append(f"implies {imp.item}: when {imp.source} eq {imp.equals!r} is not a valid answer")
    return errors


def _triage_items(pack: CompiledPack) -> frozenset[str]:
    from .engine import _predicate_items

    return frozenset(i for r in [*pack.red_rules, *pack.yellow_rules] for i in _predicate_items(r.when))


def _valid_value(item: Any, value: Any) -> bool:
    codes = {o.code for o in item.options}
    if item.kind == "yes_no":
        return value in {"yes", "no"}
    if item.kind == "single_choice":
        return isinstance(value, str) and value in codes
    if item.kind == "multi_choice":
        return isinstance(value, list) and bool(value) and all(v in codes for v in value)
    return False


# --------------------------------------------------------------------------- evidence


def _tokens(text: str) -> list[str]:
    return _TOKEN.findall(fold(text or ""))


@functools.lru_cache(maxsize=4096)
def _token_forms(text: str) -> tuple[tuple[str, ...], ...]:
    """Sim review r22 C1: the folded words of ``text`` as typed and, when they differ, of its written
    form (``normalise_tr``: "sacmaliyo" → "sacmaliyor", "nefes alamiyom" → "nefes alamiyorum"), so a
    signed cue written in full ("sacmaliyor") matches the spoken or ASCII form. The normaliser never adds
    or removes a negation, so a cue negated in one form is negated in the other."""
    raw = tuple(_tokens(text))
    written = tuple(_tokens(normalise_tr(text or "")))
    return (raw, written) if written and written != raw else (raw,)


def _said_any(text: str, phrases: Iterable[tuple[str, ...]], *, deny_verbs: bool = False) -> bool:
    """``_said`` on any form of ``text`` (``_token_forms``)."""
    phrases = tuple(phrases)
    return any(toks and _said(toks, phrases, deny_verbs=deny_verbs) for toks in _token_forms(text or ""))


def _with_forms(phrases: Iterable[tuple[str, ...]]) -> tuple[tuple[str, ...], ...]:
    """Sim review r22 C1: alert, hypothesis or cover cue phrases with the forms a story says them in
    (``normalise_tr.cue_forms``: "sacmaliyor" → "sacmaliyo", "kasiga vuran" → "kasiga vuruyo"). Never
    the deny cues, which only the reply reader reads."""
    return tuple(dict.fromkeys(f for phrase in phrases for f in cue_forms(tuple(phrase))))


#: A negative verb ending right after a hypothesis cue stem ("vur" + "muyo", "in" + "medi", "gel" + "mez"):
#: the cue's verb is denied. Never the verbal noun ("terle" + "me", "terle" + "mesi"), which says the
#: finding. Hypothesis cues only (``_said(deny_verbs=True)``).
_NEG_VERB_TAIL = re.compile(r"^m(?:[iu]y|[ae](?:d[ie]|z|m$))")


#: Sim review r23 m1: a verb of occurrence, negated right after a hypothesis cue that has no verb of its
#: own ("dalga dalga gelmiyo", "sanci olmadi"): the cue is denied. Never a verb whose negative is the
#: finding ("sanci gecmiyo", "tas dusmedi").
_OCCURRENCE_VERBS = ("gel", "ol", "yap", "hisset", "duy", "cek")


def _denied_after(tok: str) -> bool:
    return tok.startswith(_OCCURRENCE_VERBS) and tr_negative_verb(tok)


def _stem_hit(tok: str, stem: str) -> bool:
    """``tok`` starts with the cue ``stem`` and does not go on with a negative verb ending."""
    return stem_said(tok, stem) and not _NEG_VERB_TAIL.match(tok[len(stem) :])


def _said(
    toks: Sequence[str],
    phrases: Iterable[tuple[str, ...]],
    *,
    deny_verbs: bool = False,
    third_person: bool = False,
    not_after: tuple[str, ...] = (),
    story: Sequence[str] | None = None,
) -> bool:
    """A phrase said and not negated: consecutive tokens starting with each stem. ``deny_verbs``
    (hypothesis cues only): a stem that goes on with a negative verb ending is not said ("kasiga vur" in
    "kasiga vurmuyo"), nor a phrase followed by a negated verb of occurrence ("dalga dalga gelmiyo", sim
    review r23 m1). Never for alerts, whose finding can be the denied verb ("bebek kipirdamiyor").
    ``third_person`` (pack revision 21, N4): a phrase whose last word is a first-person verb is not said
    ("kipirdami" in "kıpırdamıyorum"). ``story`` (alert rows; the review of revision 22): the story's folded
    words, for ``story_context.cue_context_ok``."""
    for phrase in phrases:
        n = len(phrase)
        for i in range(len(toks) - n + 1):
            if all(
                _stem_hit(toks[i + k], phrase[k]) if deny_verbs else stem_said(toks[i + k], phrase[k])
                for k in range(n)
            ):
                if third_person and FIRST_PERSON_VERB.search(toks[i + n - 1]):
                    continue
                after = toks[i + n] if i + n < len(toks) else ""
                before = toks[i - 1] if i > 0 else ""
                if after in _NEGATIONS or before in _NEGATION_BEFORE:
                    continue
                if not_after and before.startswith(not_after):
                    continue  # pack revision 22 (P3): "safra kesem patladı"
                if story is not None and not cue_context_ok(phrase, toks, i, story):
                    continue  # review of revision 22 (P2, SC4): "evin suyu geldi", "yetmiyordu, şimdi iyiyim"
                if deny_verbs and _denied_after(after):
                    continue  # sim review r23 m1
                return True
    return False


def match_cues(table: DecisionTable, text: str) -> frozenset[str]:
    """Hypotheses whose narrative cues the patient's words contain."""
    if not _tokens(text):
        return frozenset()
    return frozenset(
        h.id for h in table.hypotheses if h.cues and _said_any(text, _with_forms(h.cues), deny_verbs=True)
    )


def alert_cues(table: DecisionTable, item_id: str, *, reader: bool = False) -> tuple[tuple[str, ...], ...]:
    """The alert cue phrases (folded word stems, in order) that name the red-flag item ``item_id``: what
    the reply reader (``understand``) takes as the patient affirming that flag (sim review r5, R5-C1).
    ``reader``: only the rows the reply reader reads (pack revision 17: not ``reader: false``)."""
    out: list[tuple[str, ...]] = []
    for alert in table.alerts:
        if item_id in alert.items and (alert.reader or not reader):
            out += [c for c in alert.cues if c not in out]
    return tuple(out)


def deny_cues(
    table: DecisionTable, item_id: str
) -> tuple[tuple[tuple[str, ...], ...], tuple[tuple[str, ...], ...]]:
    """(cues, findings) of the table's ``deny_cues`` for the red flag ``item_id`` (revision 9, A2)."""
    cues: list[tuple[str, ...]] = []
    findings: list[tuple[str, ...]] = []
    for d in table.deny:
        if item_id in d.items:
            cues += [c for c in d.cues if c not in cues]
            findings += [f for f in d.findings if f not in findings]
    return tuple(cues), tuple(findings)


#: C-FLOW v1.0.1 (C-MED ruling (b)): the only item whose rows' ``not_after`` guard the reply reader reads
#: too («kendimi öldüreceğim» answers no harm-to-others question); every other row's guard stays story only.
REPLY_GUARDED_ITEMS = frozenset({"harm_to_others"})


def table_terms(table: DecisionTable, terms: Any) -> Any:
    """``terms`` (an ``answer_support.ItemTerms``) with the table's alert and deny cues of its item, for
    the reply reader. Items that are not red flags are returned unchanged."""
    if not getattr(terms, "red_flag", False):
        return terms
    cues, findings = deny_cues(table, terms.item_id)
    guarded = terms.item_id in REPLY_GUARDED_ITEMS
    not_after = (
        [w for a in alert_rows(table, terms.item_id, reader=True) for w in a.not_after] if guarded else []
    )
    return replace(
        terms,
        cues=alert_cues(table, terms.item_id, reader=True),
        deny_cues=cues,
        deny_findings=findings,
        **({"cue_not_after": tuple(dict.fromkeys(not_after))} if not_after else {}),
    )


def alert_rows(table: DecisionTable, item_id: str, *, reader: bool = False) -> tuple[Alert, ...]:
    """Pack revision 21: the alert rows that name ``item_id``, with what each row signs beside its cues
    (``deny``, ``story_subject``, ``third_person``), for the story reader
    (``narrative_fill.alert_fact_from_narrative``). ``reader`` as in :func:`alert_cues`."""
    return tuple(a for a in table.alerts if item_id in a.items and (a.reader or not reader))


#: A word left where a deny phrase stood (``_without_denied``): it starts with no cue stem.
_DENIED_WORD = "\x00"
#: Pack revision 21 (N4): the sentences of a story (a full stop, never in "37.8"; "!", "?", ";", a line).
_SENTENCE_END = re.compile(r"(?:[;!?\n]|(?<!\d)\.|\.(?!\d))+")
_WORD = re.compile(r"[^\W\d_]+", re.UNICODE)


def _without_denied(toks: Sequence[str], deny: Iterable[tuple[str, ...]]) -> tuple[str, ...]:
    """Pack revision 21 (N2): ``toks`` with the words of every ``deny`` phrase set aside (the place is
    kept, so the words around it do not become neighbours)."""
    out = list(toks)
    for signed in deny:
        # Review of the build: the phrase's last word without its compound ending ("burun spreyi" also
        # as "burun sprey", "burun spreyleri").
        phrase = (*signed[:-1], compound_stem(signed[-1]))
        n = len(phrase)
        for i in range(len(toks) - n + 1):
            if all(toks[i + k].startswith(phrase[k]) for k in range(n)):
                out[i : i + n] = [_DENIED_WORD] * n
    return tuple(out)


def mask_alert_deny(table: DecisionTable, text: str, item_id: str | None = None) -> str:
    """Pack revision 21 (N2): ``text`` with the words of the table's alert ``deny`` phrases (of the rows
    that name ``item_id``, or of every row) written over letter for letter, so every position in the text
    stays where it was. For the readers that tell a row's item from the story in their own words: what
    they read in ``text`` but not in this is said only of the denied thing ("burun spreyi işe yaramıyor"
    tells no failing reliever). ``text`` itself when no deny phrase is said."""
    deny = [p for a in table.alerts if item_id is None or item_id in a.items for p in a.deny]
    if not deny:
        return text
    words = [(m.start(), m.end(), fold(m.group())) for m in _WORD.finditer(text or "")]
    folded = [w for _, _, w in words]
    out = list(text or "")
    for i, word in enumerate(_without_denied(folded, deny)):
        if word == _DENIED_WORD:
            start, end, _ = words[i]
            out[start:end] = "x" * (end - start)
    return "".join(out)


def _row_said(alert: Alert, text: str) -> bool:
    """Does ``text`` say a cue of the alert row? Pack revision 21: with what the row signs beside its cues.
    N2 ``deny``: a cue said with one of its words inside a deny phrase is not said. N4 ``story_subject``:
    the cue and one of the subject's word stems in one sentence; ``third_person``: those cues never in a
    first-person verb. A row with none of these reads as it always did."""
    story = _tokens(text)
    if not (alert.deny or alert.story_subject or alert.third_person or alert.not_after):
        phrases = _with_forms(alert.cues)
        return any(toks and _said(toks, phrases, story=story) for toks in _token_forms(text or ""))
    guarded = _with_forms(alert.third_person)
    plain = tuple(f for f in _with_forms(alert.cues) if f not in guarded)
    pieces = _SENTENCE_END.split(text or "") if alert.story_subject else [text or ""]
    for piece in pieces:
        for raw in _token_forms(piece):
            toks = _without_denied(raw, alert.deny)
            if alert.story_subject and not subject_said(toks, story, alert.story_subject):
                continue  # review of revision 22 (P1): the subject words need the pregnancy stated
            if _said(toks, plain, not_after=alert.not_after, story=story) or _said(
                toks, guarded, third_person=True, not_after=alert.not_after, story=story
            ):
                return True
    return False


def match_alerts(table: DecisionTable, text: str) -> tuple[str, ...]:
    """Items of the alerts (red-flag mentions) the patient's words contain, in table order."""
    out: list[str] = []
    if _tokens(text):
        for alert in table.alerts:
            if _row_said(alert, text):
                out.extend(i for i in alert.items if i not in out)
    return tuple(out)


#: Pack revision 17 (sign-off item 10): the onset codes "Dün" and "Birkaç gün önce".
_YESTERDAY = "yesterday"
_FEW_DAYS = "few_days"


def _outcome(model: ItemModel, value: Any) -> int | tuple[bool, ...] | None:
    """Index of the observed outcome, the inclusion pattern of a multi choice, or None (no update)."""
    if value is None or (isinstance(value, str) and value in _NO_UPDATE):
        return None
    if model.kind == "yes_no" and model.yes_codes and isinstance(value, str) and value not in ("yes", "no"):
        # Pack revision 18 (sign-off item 6): an option of the three-option limb question.
        value = "yes" if value in model.yes_codes else "no"
    if model.kind in {"yes_no", "choice"}:
        if value == _YESTERDAY and value not in model.outcomes and _FEW_DAYS in model.outcomes:
            # Pack revision 17 (sign-off item 10): the onset option "Dün" carries the signed likelihood of
            # "Birkaç gün önce", the bucket it was read as before (no new number).
            value = _FEW_DAYS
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
    last: frozenset[str] = frozenset(),
) -> Choice:
    """The candidate of ``slice_ids`` with the largest EIG − cost penalty (ties in slice order).

    With any ``priority`` item (red flags, urgent mentions) in the slice only those are considered,
    and one is always returned. Otherwise ``None`` when no candidate is informative, so the caller
    falls back to the next lane. ``last`` items (the table's ``order_last``) come after every other
    item of the pool, whatever their score."""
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

    def key(r: Ranked) -> tuple[bool, float, int]:
        return (r.item_id in last, -r.score, order[r.item_id])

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
    # Sim review r15 M7: a mild pain told after the main complaint asks at most
    # ``MINOR_DISCRIMINATOR_CAP`` of its optional discriminators; the rest never come next.
    # Sim review r16 M7: with a settled cardiac picture, the non-cardiac discriminators are capped too.
    capped = capped_items(table, pack, state, text, plan_hypotheses)
    slice_ids = [c for c in state.candidates or [] if c in eligible and c not in capped]
    slice_ids = slice_ids or [i for i in eligible if i not in capped]
    slice_ids = [i for i in slice_ids if i in pack.items]
    pending = {str(f.get("item_id")) for f in state.pending_confirmations or [] if isinstance(f, Mapping)}
    alerted = frozenset(match_alerts(table, text)) & frozenset(slice_ids)
    urgent = frozenset(i for i in slice_ids if pack.items[i].red_flag or i in pending)
    if not alerted:
        urgent = complaint_named_first(pack, state, urgent)
    # Sim review r16 M7: the core descriptors of the complaint pattern come next, whatever their gain.
    core = frozenset(core_first(pack, state)) & frozenset(slice_ids)
    evidence = evidence_of(state, text, plan_hypotheses)
    costs = {i: pack.cost_s(i) + _age_cost(pack, state, i) for i in slice_ids}
    choice = choose(
        table,
        slice_ids,
        evidence,
        priority=alerted or urgent or core,
        costs=costs,
        fatigue=_fatigue(pack, state),
        last=frozenset(table.order_last) - alerted,
    )
    if (
        choice.item_id is None
        and choice.ranked
        and (capped or any(_age_cost(pack, state, i) for i in slice_ids))
    ):
        # Sim review r15 M7/m1: nothing informative, but the fallback lanes (static order) must not ask a
        # capped item, nor the menopause question first: the best of the rest, inside the engine's
        # slice (P3); a penalised item ranks last.
        return replace(choice, item_id=choice.ranked[0].item_id)
    return choice


def complaint_named_first(pack: CompiledPack, state: Any, pool: frozenset[str]) -> frozenset[str]:
    """Site finding 2026-12-22 (item 4): of the T0 red flags in ``pool``, only those the told complaint
    names best (:func:`~onvizit_protocols.frontier.t0_red_order`, the engine's own order) stay in the
    priority pool, so the expected-information-gain pick never asks the thunderclap headache before the
    told stroke flags. Nothing named: ``pool`` as it was. The other priority items stay; the dropped
    flags stay eligible and are asked next (ordering only, P6)."""
    reds = [i for i in pool if pack.items[i].tier == "T0" and pack.items[i].red_flag]
    if len(reds) < 2:
        return pool
    reasons = t0_order_of_state(pack, state, sorted(reds, key=pack.order_index))
    best = reasons[0].score
    if best == 0:
        return pool
    return pool - {r.item_id for r in reasons if r.score < best}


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
    # Pack revision 23: the family block is asked last whatever is settled (``HISTORY_BLOCK``); it never keeps
    # the optional questions going.
    eligible = [i for i in state.eligible or [] if i in pack.items and i not in HISTORY_BLOCK]
    if state.screen != "question" or not eligible or state.red is not None:
        return False
    # Sim review r15 M7: capped discriminators (optional T2, read by no rule) count as asked out
    # (r16 M7: also the non-cardiac ones of a settled cardiac picture).
    capped = capped_items(table, pack, state, text, plan_hypotheses)
    eligible = [i for i in eligible if i not in capped]
    if not eligible:
        return True
    if core_first(pack, state):
        return False  # sim review r16 M7: the core descriptors are asked before any early stop
    if any(pack.items[i].tier != "T2" or pack.items[i].red_flag for i in eligible):
        return False
    if set(eligible) & rule_items(pack):
        return False
    post = posterior(table, evidence_of(state, text, plan_hypotheses))
    if max(post.values()) >= table.stop_confidence:
        return True
    threshold = table.stop_min_eig * (1.0 + _fatigue(pack, state))
    return max(expected_information_gain(table, post, i) for i in eligible) < threshold


# --------------------------------------------------------------------------- flow policy (code)

#: Sim review r15 M7: a complaint gate and the module of its optional discriminators that a mild pain
#: told after another complaint ("agri var biraz" after the thirst) may only touch on. Flow policy,
#: not a table: its red flags, rule inputs and protected items are always asked (P6, P8, P10).
MINOR_COMPLAINT_MODULES: Mapping[str, str] = {"abdominal_pain": "abd_ddx"}
#: At most this many of those discriminators are asked.
MINOR_DISCRIMINATOR_CAP = 2
#: Folded stems of a pain or of the belly in the patient's words.
_PAIN_STEMS = ("agri", "agriy", "sanci", "sanc", "sizl", "karn", "karin", "mide", "kasik")
_MILD = frozenset({"biraz", "birazcik", "az", "azcik", "azicik", "hafif", "hafiften", "ufak"})
_STRONG = frozenset({"cok", "siddetli", "dayanilmaz", "fena", "berbat", "korkunc", "asiri", "feci"})
#: A severity this high is never a mild pain.
_MILD_SEVERITY_BELOW = 7
_CLAUSE = re.compile(r"[.,;!?\n]+")


def _pain_words(toks: Sequence[str]) -> bool:
    return any(t.startswith(_PAIN_STEMS) for t in toks)


def _mild_secondary(state: Any, text: str) -> bool:
    """The story's first turn names no pain and no belly, and every clause that does is mild ("biraz",
    "az", "hafif") with no strong word; an answered severity of 7 or more is never mild."""
    turns = [t for t in (text or "").split("\n") if t.strip()]
    if not turns or _pain_words(_tokens(turns[0])):
        return False
    severity = _value((state.answers or {}).get("severity"))
    if (
        isinstance(severity, int | float)
        and not isinstance(severity, bool)
        and severity >= _MILD_SEVERITY_BELOW
    ):
        return False
    clauses = [toks for c in _CLAUSE.split(text) if (toks := _tokens(c)) and _pain_words(toks)]
    if not clauses or any(set(toks) & _STRONG for toks in clauses):
        return False
    return any(set(toks) & _MILD for toks in clauses)


#: Pack revision 15 (sign-off item 25): both confirmed yes cap the abdominal discriminators.
HYPERGLYCAEMIA_CAP_ITEMS = ("polyuria", "polydipsia")


def minor_capped(pack: CompiledPack, state: Any, text: str = "") -> frozenset[str]:
    """Sim review r15 M7: the optional discriminators of a mild pain told after another complaint that
    are not to be asked: once ``MINOR_DISCRIMINATOR_CAP`` of them are answered or skipped, the rest of
    the module's T2 items no red flag, rule, trigger or protected row reads. Empty otherwise. Ordering
    only: what is never asked stays ``not_asked`` (P9); the story order is the patient's own."""
    answers = {k: _value(v) for k, v in (state.answers or {}).items()}
    told = _told(state)
    modules = {m for gate, m in MINOR_COMPLAINT_MODULES.items() if answers.get(gate, told.get(gate)) == "yes"}
    # Pack revision 15 (sign-off item 25): with polyuria and polydipsia both confirmed yes (the
    # hyperglycaemia picture) the abdominal discriminators are capped too, whatever the story's words.
    hyperglycaemia = all(answers.get(i) == "yes" for i in HYPERGLYCAEMIA_CAP_ITEMS)
    if not modules or not (hyperglycaemia or _mild_secondary(state, text)):
        return frozenset()
    keep = rule_items(pack) | {i for p in pack.protections for i in p.items}
    optional = [
        i
        for i, item in pack.items.items()
        if item.module in modules and item.tier == "T2" and not item.red_flag and i not in keep
    ]
    done = set(answers) | set(state.skipped or [])
    if sum(i in done for i in optional) < MINOR_DISCRIMINATOR_CAP:
        return frozenset()
    return frozenset(i for i in optional if i not in done)


#: Sim review r16 M7: the core descriptors of a complaint pattern, asked as soon as the engine's slice
#: reaches them (after red flags, urgent mentions and told checks), whatever their gain: for exertional
#: chest pain relieved by rest (stable angina picture) where the pain goes and how long an episode lasts
#: are record-essential, not discriminators (ESC 2024 chronic coronary syndromes). Each rule: the
#: answered or told values that must all hold, and the items. Ordering only (code policy, no signed
#: table changed); never a red flag dropped (P6), never outside the slice (P3).
CORE_DESCRIPTORS: tuple[tuple[Mapping[str, frozenset[str]], tuple[str, ...]], ...] = (
    (
        {"cp_trigger": frozenset({"exertion"}), "cp_relief_rest": frozenset({"yes"})},
        ("cp_radiation", "cp_duration"),
    ),
)
#: Sim review r16 M7: once the table's posterior mass of these hypotheses reaches its stop confidence,
#: the optional discriminators of ``SETTLED_MODULES`` that only separate non-cardiac causes are no
#: longer asked (``CARDIAC_DISCRIMINATORS`` stay: nausea moves the ACS weight).
SETTLED_HYPOTHESES: frozenset[str] = frozenset({"stable_angina", "acs"})
SETTLED_MODULES: frozenset[str] = frozenset({"cp_ddx"})
CARDIAC_DISCRIMINATORS: frozenset[str] = frozenset({"cp_nausea"})


def core_first(pack: CompiledPack, state: Any) -> tuple[str, ...]:
    """Sim review r16 M7: the eligible core descriptors of a complaint pattern that holds on the answered
    or told values (``CORE_DESCRIPTORS``), in rule order; empty otherwise."""

    def get(name: str) -> Any:
        return state.get(name) if isinstance(state, Mapping) else getattr(state, name, None)

    eligible = set(get("eligible") or [])
    answers = {k: _value(v) for k, v in (get("answers") or {}).items()}
    told = {
        str(f.get("item_id")): f.get("value")
        for f in get("pending_confirmations") or []
        if isinstance(f, Mapping)
    }
    out: list[str] = []
    for when, items in CORE_DESCRIPTORS:
        if all(answers.get(i, told.get(i)) in values for i, values in when.items()):
            out += [i for i in items if i in eligible and i in pack.items and i not in out]
    return tuple(out)


def settled_capped(
    table: DecisionTable, pack: CompiledPack, state: Any, text: str = "", plan_hypotheses: Sequence[Any] = ()
) -> frozenset[str]:
    """Sim review r16 M7: the non-cardiac optional discriminators not to be asked once the posterior mass
    of ``SETTLED_HYPOTHESES`` is at the table's stop confidence (answered and told values, as the
    posterior always reads them). Never a red flag, a rule or trigger input or a protected item; empty
    in a table without those hypotheses."""
    ids = {h.id for h in table.hypotheses}
    if not SETTLED_HYPOTHESES <= ids:
        return frozenset()
    post = posterior(table, evidence_of(state, text, plan_hypotheses))
    if sum(post[h] for h in SETTLED_HYPOTHESES) < table.stop_confidence:
        return frozenset()
    keep = rule_items(pack) | {i for p in pack.protections for i in p.items} | CARDIAC_DISCRIMINATORS
    done = set(state.answers or {}) | set(state.skipped or [])
    return frozenset(
        i
        for i, item in pack.items.items()
        if item.module in SETTLED_MODULES
        and item.tier == "T2"
        and not item.red_flag
        and i not in keep
        and i not in done
    )


def capped_items(
    table: DecisionTable | None,
    pack: CompiledPack,
    state: Any,
    text: str = "",
    plan_hypotheses: Sequence[Any] = (),
) -> frozenset[str]:
    """Every optional item no lane asks next: a mild secondary pain's spent discriminators (r15 M7) and
    the non-cardiac discriminators of a settled cardiac picture (r16 M7)."""
    capped = minor_capped(pack, state, text)
    if table is not None:
        capped |= settled_capped(table, pack, state, text, plan_hypotheses)
    return capped


#: Sim review r15 m1: the menopause question for a woman under 40 outside a gynaecological or
#: abdominal complaint waits behind the department's own questions (extra seconds of cost; ordering
#: only, the signed tables and the ``protected`` rows are unchanged).
_AGE_COSTS: Mapping[str, tuple[float, float]] = {"periods_stopped": (40.0, 600.0)}


def _age_cost(pack: CompiledPack, state: Any, item_id: str) -> float:
    rule = _AGE_COSTS.get(item_id)
    if rule is None:
        return 0.0
    answers = {k: _value(v) for k, v in (state.answers or {}).items()}
    age = answers.get("age_years")
    if not isinstance(age, int | float) or isinstance(age, bool) or age >= rule[0]:
        return 0.0
    if pack.items[item_id].tier != "T2" or answers.get("abdominal_pain") == "yes":
        return 0.0  # required in this department (kadin_dogum, dahiliye …) or with a belly pain
    return rule[1]


# --------------------------------------------------------------------------- de-duplication


def _told(state: Any) -> dict[str, Any]:
    return {
        str(f.get("item_id")): f.get("value")
        for f in state.pending_confirmations or []
        if isinstance(f, Mapping)
    }


def _definite(value: Any) -> bool:
    return value is not None and not (isinstance(value, str) and value in _NO_UPDATE)


def _known(answers: Mapping[str, Any], told: Mapping[str, Any], item_id: str) -> bool:
    """Answered with a definite value, or told (a pending fact) with one."""
    if item_id in answers:
        return _definite(answers[item_id])
    return item_id in told and _definite(told[item_id])


def dedupe_actions(
    table: DecisionTable, pack: CompiledPack, state: Any, *, text: str = ""
) -> tuple[list[tuple[str, tuple[str, ...]]], list[tuple[str, Any, str]]]:
    """What the table's ``dedupe`` rules decide on an engine state, for the API to write into the
    log: ``covers`` → [(item, by)] for ``item_covered``; ``implies`` → [(item, value, source item)]
    for implied pending facts (the source answered or told: the implied fact is pending either way
    and checked at the end, P2). Only active items not yet answered, skipped, told, covered or ever
    asked; never during the end check or after RED. Pure and deterministic."""
    if state.red is not None or state.final_check or state.screen not in {"question", "confirm"}:
        return [], []
    answers = {k: _value(v) for k, v in (state.answers or {}).items()}
    told = _told(state)
    active = set(state.active_items or [])
    asked = {str(p.get("item_id")) for p in state.presented or [] if isinstance(p, Mapping)}
    waived = set(state.waived or {})
    taken = set(answers) | set(state.skipped or []) | waived | asked
    triage = _triage_items(pack)
    covers: list[tuple[str, tuple[str, ...]]] = []
    for c in table.covers:
        item = pack.items.get(c.item)
        if (
            item is None
            or item.red_flag
            or c.item in triage
            or c.item not in active
            or c.item in taken
            or c.item in told
            or c.item in {i for i, _ in covers}
        ):
            continue
        if not all(b in pack.items and _known(answers, told, b) for b in c.by):
            continue
        if c.when_yes or c.cues:
            said_yes = any(answers.get(i, told.get(i)) == "yes" for i in c.when_yes)
            if not said_yes and not (c.cues and _said_any(text, _with_forms(c.cues))):
                continue
        covers.append((c.item, c.by))
    implied: list[tuple[str, Any, str]] = []
    # Sim review r14 M3: a pain item told only as an implied fact never implies another.
    derived = {
        str(f.get("item_id"))
        for f in state.pending_confirmations or []
        if isinstance(f, Mapping) and f.get("origin") == "implied"
    }
    for imp in table.implies:
        target = pack.items.get(imp.item)
        if imp.source in PAIN_ITEMS and imp.source not in answers and imp.source in derived:
            continue
        if (
            target is None
            or target.red_flag
            or not imp.holds(answers.get(imp.source, told.get(imp.source)))
            or imp.item not in active
            or imp.item in taken
            or any(i == imp.item for i, _, _ in implied)
        ):
            continue
        value = imp.value
        if imp.item in told:
            have = told[imp.item]
            if target.kind != "multi_choice" or not isinstance(have, list):
                continue
            value = [v for v in value if v not in have]
            if not value:
                continue
        implied.append((imp.item, value, imp.source))
    return covers, implied
