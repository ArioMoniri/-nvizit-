"""CAF runtime core: active set, eligible frontier, static order, rank/plan guards and the stop rule.

Everything here is a pure function of the compiled pack and a :class:`FrontierInput`, so the stop
decision is deterministic and replayable (P6, P7, P8, P15).
"""

from __future__ import annotations

import asyncio
import threading
from collections.abc import Awaitable, Callable, Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any

from .answer_support import _NEGATION_WORDS, _UNCERTAIN, _content, _tokens
from .compiler import CompiledPack
from .item_mentions import clauses
from .item_vocab import term_score
from .red_core import RED_CORE_ONLY_ITEMS, predicate_items
from .triage import evaluate_predicate

__all__ = [
    "OPTIONAL_COVERAGE",
    "DEFAULT_MAX_QUESTIONS_COMPLAINT",
    "DEFAULT_MAX_QUESTIONS_PLAIN",
    "DEFAULT_RANK_DEADLINE_MS",
    "Frontier",
    "HISTORY_BLOCK",
    "FrontierInput",
    "T0Reason",
    "active_modules",
    "apply_plan",
    "complaint_words",
    "t0_order_of_state",
    "t0_red_order",
    "told_yes",
    "apply_rank",
    "arank_with_deadline",
    "compute_frontier",
    "follow_up_group",
    "follow_up_order",
    "order_last_items",
    "protected_items",
    "question_budget",
    "red_completing_items",
    "red_completing_sources",
    "red_rule_inputs",
    "rank_with_deadline",
    "static_order",
]

DEFAULT_RANK_DEADLINE_MS = 800
_TIER_RANK = {"T0": 0, "T1": 1, "T2": 2}
#: Pack revision 11, "shorten the core" (owner decision 2026-12-12): question budgets when the pack's
#: budget does not set its own (``max_questions_plain`` / ``max_questions_complaint``).
DEFAULT_MAX_QUESTIONS_PLAIN = 20
DEFAULT_MAX_QUESTIONS_COMPLAINT = 25
_RED_INPUTS: dict[str, frozenset[str]] = {}


def red_rule_inputs(pack: CompiledPack) -> frozenset[str]:
    """Items a RED rule reads (cached per pack hash): never cut by a budget (P6, P10)."""
    cached = _RED_INPUTS.get(pack.hash)
    if cached is None:
        found: set[str] = set()

        def walk(p: Any) -> None:
            if p is None:
                return
            if getattr(p, "item", None) is not None:
                found.add(p.item)
            for sub in (getattr(p, "all_", None) or []) + (getattr(p, "any_", None) or []):
                walk(sub)
            walk(getattr(p, "not_", None))

        for rule in pack.red_rules:
            walk(rule.when)
        cached = frozenset(i for i in found if i in pack.items)
        _RED_INPUTS[pack.hash] = cached
    return cached


def may_hold(p: Any, answers: Mapping[str, Any], open_items: frozenset[str] | set[str]) -> bool | None:
    """``p`` over ``answers`` with the items of ``open_items`` still to be answered: True or False once
    decided whatever they are answered, None while their answers could still decide it (sim review r26
    N1: a gate in front of a red flag)."""
    if p.all_ is not None or p.any_ is not None:
        parts = [may_hold(c, answers, open_items) for c in (p.all_ or p.any_ or [])]
        decisive, other = (False, True) if p.all_ is not None else (True, False)
        if decisive in parts:
            return decisive
        return other if all(v is other for v in parts) else None
    if p.not_ is not None:
        inner = may_hold(p.not_, answers, open_items)
        return None if inner is None else not inner
    if p.item in open_items:
        return None
    return evaluate_predicate(p, answers)


def live_yellow_inputs(pack: CompiledPack, known: Mapping[str, Any]) -> frozenset[str]:
    """Sim review r27 N11: the unanswered inputs of a department's YELLOW rule that ``known`` (the confirmed
    answers, with the told values under them) half arms: the input's answer would make the rule fire with
    what is known, never on its own (the worst severity of an uncontrolled colic once the nausea is said).
    The question budget never cuts them. A one-input rule ("Nöbet: Evet") arms nothing. Asking only:
    triage reads confirmed answers (P2)."""
    out: set[str] = set()
    for rule in pack.yellow_rules:
        if evaluate_predicate(rule.when, known):
            continue
        for i in predicate_items(rule.when):
            item = pack.items.get(i)
            if item is None or i in known or i in out:
                continue
            if any(
                evaluate_predicate(rule.when, {**known, i: v}) and not evaluate_predicate(rule.when, {i: v})
                for v in _trial_values(item)
            ):
                out.add(i)
    return frozenset(out)


def protected_items(pack: CompiledPack, answers: Mapping[str, Any]) -> frozenset[str]:
    """Items a ``protected`` row (pack revision 12) makes required on these confirmed answers: never cut
    by the budget, the caps or an adaptive stop while the row's condition holds (P8). Only confirmed
    answers are read (P2)."""
    if not pack.protections:
        return frozenset()
    return frozenset(
        i for row in pack.protections if evaluate_predicate(row.when, answers) for i in row.items
    )


def _trial_values(item: Any) -> list[Any]:
    """The answers an item can take, to try against a RED rule (numbers: their signed bounds)."""
    if item.kind == "yes_no":
        return ["yes", "no", "unknown"]
    if item.kind == "single_choice":
        return [o.code for o in item.options] + ["unknown"]
    if item.kind == "multi_choice":
        return [[o.code] for o in item.options]
    if item.kind in ("number", "scale"):
        return [v for v in (item.min, item.max) if v is not None]
    return []


def red_completing_items(
    pack: CompiledPack, answers: Mapping[str, Any], ids: Iterable[str]
) -> frozenset[str]:
    """Pack revision 15 (sign-off item 2, ``red_completion``): the unanswered items of ``ids`` of a listed
    tier whose answer alone would make a RED rule fire that does not fire on the confirmed answers (the
    rule is half armed). Ordering only (they join the urgent pool); triage reads confirmed answers (P2)."""
    tiers = pack.red_completion_tiers
    if not tiers:
        return frozenset()
    out: set[str] = set()
    reads = red_rule_inputs(pack)
    sources = red_completing_sources(pack, answers)
    for i in ids:
        item = pack.items.get(i)
        if item is None or i in answers or item.tier not in tiers:
            continue
        if i in sources:
            out.add(i)  # sim review r22 C3: the source of a derived input the rule needs
            continue
        if i not in reads:
            continue
        for rule in pack.red_rules:
            if evaluate_predicate(rule.when, answers):
                continue
            if any(evaluate_predicate(rule.when, {**answers, i: v}) for v in _trial_values(item)):
                out.add(i)
                break
    return frozenset(out)


#: C-MED ruling P2 on decision 218 (2026-12-26): a gate asked first, before the history block, while the told
#: and confirmed values of the listed inputs could complete a RED rule with the gate answered "yes" (a told
#: exertional trigger and a told recent, weeks or unknown onset: the chest pain is asked at once, so the RED
#: is reached early). Ordering only (P2): triage reads the confirmed answers.
TOLD_ARMED_GATES: dict[str, tuple[str, ...]] = {"chest_pain_present": ("cp_trigger", "onset")}


def _open_holds(p: Any, values: Mapping[str, Any]) -> bool | None:
    """``p`` over ``values`` with every other item open: True or False when no further value changes it."""
    if p.all_ is not None or p.any_ is not None:
        parts = [_open_holds(c, values) for c in (p.all_ if p.all_ is not None else p.any_)]
        decided = p.all_ is None
        if decided in parts:
            return decided
        return None if None in parts else not decided
    if p.not_ is not None:
        inner = _open_holds(p.not_, values)
        return None if inner is None else not inner
    return evaluate_predicate(p, values) if p.item in values else None


def told_armed_gates(pack: CompiledPack, inp: FrontierInput) -> frozenset[str]:
    """:data:`TOLD_ARMED_GATES` whose listed inputs are all told or confirmed and leave a RED rule reading the
    gate not ruled out with the gate "yes" (a months onset rules both 218 rules out): the gate while it is
    unanswered; once it is answered "yes", its listed inputs still only told (checked next, so the rule can
    fire at once)."""
    out: set[str] = set()
    for gate, inputs in TOLD_ARMED_GATES.items():
        if gate not in pack.items or inp.answers.get(gate, "yes") != "yes":
            continue
        values = {**inp.told, **inp.answers}
        if any(i not in values for i in inputs):
            continue
        trial = {**values, gate: "yes"}
        if any(
            gate in predicate_items(rule.when) and _open_holds(rule.when, trial) is not False
            for rule in pack.red_rules
        ):
            out |= {gate} if gate not in inp.answers else {i for i in inputs if i not in inp.answers}
    return frozenset(out)


def _gates_first(seq: tuple[str, ...], inp: FrontierInput) -> tuple[str, ...]:
    """Each unanswered :data:`TOLD_ARMED_GATES` gate in ``seq`` moved just before the first of its own listed
    inputs that ``seq`` puts ahead of it; everything else keeps its place. Ordering only."""
    for gate, inputs in TOLD_ARMED_GATES.items():
        if gate in seq and gate not in inp.answers:
            before = [seq.index(i) for i in inputs if i in seq and seq.index(i) < seq.index(gate)]
            if before:
                rest = tuple(i for i in seq if i != gate)
                seq = rest[: min(before)] + (gate,) + rest[min(before) :]
    return seq


def _told_opens_flag(pack: CompiledPack, inp: FrontierInput, item_id: str) -> bool:
    """Sim review r24 S8: does ``item_id``'s told value (none told: True, as before) make a trigger hold
    that opens a red flag ("Göğüs ağrısı: Evet" opens the chest-pain flags; the hip opens none)?"""
    value = inp.told.get(item_id)
    if value is None:
        return True
    trial = {**inp.answers, item_id: value}
    for t in pack.triggers:
        if item_id not in predicate_items(t.when):
            continue
        opened = set(t.activate_items) | {
            i for i, item in pack.items.items() if item.module in t.activate_modules
        }
        if any(pack.items[i].red_flag for i in opened if i in pack.items) and evaluate_predicate(
            t.when, trial
        ):
            return True
    return False


def red_completing_sources(pack: CompiledPack, answers: Mapping[str, Any]) -> frozenset[str]:
    """Sim review r22 C3: the answer items a derived RED-rule input is filled from (``medicine_list`` →
    ``on_blood_thinner``) whose derived value alone would make a half-armed RED rule fire (the head
    strike confirmed, the blood thinner not yet). Ordering only (P2): the derived value is recorded only
    from the source's confirmed answer."""
    out: set[str] = set()
    for d in red_rule_inputs(pack):
        item = pack.items[d]
        source = item.derived_from
        if source is None or d in answers or source in answers or source not in pack.items:
            continue
        for rule in pack.red_rules:
            if evaluate_predicate(rule.when, answers):
                continue
            if any(evaluate_predicate(rule.when, {**answers, d: v}) for v in _trial_values(item)):
                out.add(source)
                break
    return frozenset(out)


def order_last_items(pack: CompiledPack, answers: Mapping[str, Any]) -> frozenset[str]:
    """Pack revision 15 (sign-off item 5, ``order_last``): items asked after every other question while
    their row holds on confirmed answers (P2). Ordering only: never cut, never a red flag."""
    return frozenset(i for row in pack.order_last if evaluate_predicate(row.when, answers) for i in row.items)


def question_budget(pack: CompiledPack, complaint: bool) -> int:
    """The signed question budget: with a complaint module open, or without (P8: T0/T1 never cut)."""
    b = pack.budget
    signed = b.max_questions_complaint if complaint else b.max_questions_plain
    if signed is not None:
        return int(signed.value)
    return DEFAULT_MAX_QUESTIONS_COMPLAINT if complaint else DEFAULT_MAX_QUESTIONS_PLAIN


@dataclass(frozen=True)
class FrontierInput:
    answers: Mapping[str, Any]
    skipped: frozenset[str]
    planner_added: tuple[str, ...]
    elapsed_s: float
    questions_answered: int
    finish_early: bool
    #: Items a reply or narrative turn mentioned, waiting for the patient's batched check: not asked
    #: again, not covered either (P2). Red flags are never deferred (P6, P9).
    deferred: frozenset[str] = frozenset()
    #: Items in the same section or module as what the patient described: asked right after the
    #: red flags and required T0 items.
    related: frozenset[str] = frozenset()
    #: Items the patient's words mentioned that must be asked directly and first, before anything
    #: else: red flags and the items that can decide RED or open red-flag questions (P6, P9, P10).
    urgent: frozenset[str] = frozenset()
    #: Values of story or reply facts still waiting for the patient's check. They only switch on the
    #: modules their triggers open, so those questions are asked before the end check (sim review r2
    #: m8); they never cover an item and never reach triage (P2).
    provisional: Mapping[str, Any] = field(default_factory=dict)
    #: Items another answer already covers (``item_covered``, a signed decision-table rule): never
    #: active, so neither asked nor "not asked". Red flags and triage inputs are never waived.
    waived: frozenset[str] = frozenset()
    #: Values of every story or reply fact still waiting for the patient's check (urgent ones too).
    #: Read only to lift ``unless_told`` precedence rows (pack revision 10); never triage (P2).
    told: Mapping[str, Any] = field(default_factory=dict)
    #: Sim review r21 C4: the told red flags that closed the story (``narrative_finished`` reason
    #: ``red_flag``), still waiting for the patient's check: asked next, before every other question,
    #: even where their own module is not open yet ("dünden beri kafası karışık" in dahiliye, whose
    #: module only a polyuria answer opens). Ordering only (P2): triage reads the answer.
    pinned: frozenset[str] = frozenset()
    #: Site finding 2026-12-22 (item 4): the folded words of the told complaint (:func:`complaint_words`).
    #: The T0 red flags they name are asked first among the T0 red flags (:func:`t0_red_order`); empty:
    #: the signed pack order. Ordering only (P2, P6): every T0 red flag is still asked.
    complaint: tuple[str, ...] = ()
    #: The items told "yes" (pending facts and answers confirmed from them): the ``told`` reason only.
    told_yes: frozenset[str] = frozenset()
    #: Pack revision 33 (signed, owner decision 160; on-site sim item 6, ``declined.py``): the patient
    #: declined to talk (``finish_early_requested`` reason ``declined_to_talk``): only the open red flags are
    #: still asked.
    safety_only: bool = False
    #: C-MED ruling 8020546853 (C-SIM finding 2, ``TOLD_GATE_KEPT``, off until the owner's revision-30
    #: sign-off): the story's told value of an item the patient's answer then contradicted ("düştüm" told,
    #: "düşmedim" answered). The red-flag questions that told value opens stay asked (:func:`told_gate_kept`);
    #: the answer stays as given and triage reads only answers (P2), so this can only raise triage.
    told_denied: Mapping[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class Frontier:
    active: tuple[str, ...]
    covered: frozenset[str]
    askable: tuple[str, ...]
    eligible: tuple[str, ...]
    required_pending: tuple[str, ...]
    t2_allowed: bool
    stop: bool
    coverage: dict[str, float]
    #: The ordered slice of ``eligible`` the ranker may choose from: red flags and required T0 items
    #: first, then the narrative-related gaps, then the rest (the first non-empty group). Without a
    #: narrative relation it is all of ``eligible``.
    candidates: tuple[str, ...] = ()
    #: Active items whose module only a pending fact opened (``FrontierInput.provisional``): asked,
    #: but not "not asked" in a summary until the fact is confirmed.
    provisional_only: frozenset[str] = frozenset()
    #: Sim review r16 m12: how many of ``askable`` can still be asked: every required one, and only as
    #: many optional ones as the question budget has room for (progress display only). None: all.
    expected_left: int | None = None
    #: Site finding 2026-12-22 (item 4): the eligible T0 red flags in the order the told complaint gave
    #: them, with the reason for each (:func:`t0_red_order`), for the ordering log.
    t0_order: tuple[T0Reason, ...] = ()


def active_modules(pack: CompiledPack, answers: Mapping[str, Any]) -> tuple[set[str], set[str]]:
    """Modules and items switched on by triggers over confirmed answers."""
    modules: set[str] = set()
    items: set[str] = set()
    for trigger in pack.triggers:
        if evaluate_predicate(trigger.when, answers):
            modules.update(trigger.activate_modules)
            items.update(trigger.activate_items)
    return modules, items


#: Owner finding 16 (kit 3f.1, kardiyoloji): the pack's own "Önemli belirtiler" section.
WARNING_SECTION = "warning_signs"


def static_order(pack: CompiledPack, ids: Iterable[str]) -> list[str]:
    """Tier first, red flags first within a tier, then catalogue order. Owner finding 16: a question of the
    pack's "Önemli belirtiler" section (``warning_signs``: kardiyoloji's ``cp_breathless``, a RED-rule input
    that is no red flag) is asked with the red flags of its tier, so the section is not opened again after
    the medicines and the allergies. Ordering only, and only ever earlier (P2, P6)."""

    def key(i: str) -> tuple[int, int, int]:
        item = pack.items[i]
        first = item.red_flag or getattr(item, "section", None) == WARNING_SECTION
        return (_TIER_RANK[item.tier], 0 if first else 1, pack.order_index(i))

    return sorted(ids, key=key)


def follow_up_group(pack: CompiledPack, related: frozenset[str], item_id: str) -> int:
    """0: red flag or required T0; 1: related to what the patient described; 2: the rest."""
    item = pack.items[item_id]
    if item.red_flag or item.tier == "T0":
        return 0
    return 1 if item_id in related else 2


def follow_up_order(pack: CompiledPack, ids: Iterable[str], related: frozenset[str]) -> list[str]:
    """Static order, or, once the patient described something, grouped by :func:`follow_up_group`
    first (static order inside each group)."""
    ordered = static_order(pack, ids)
    if not related:
        return ordered
    return sorted(ordered, key=lambda i: follow_up_group(pack, related, i))


#: Site finding 2026-12-22 (item 4): the item whose told text is the patient's complaint.
COMPLAINT_ITEM = "chief_complaint"
#: The least ``item_vocab.term_score`` that names a flag: a synonym stem, a label word pair or the whole
#: label. One label word or its stem alone (weight 1) is too weak ("gelmesi" → "gel" of "dün geldim").
MIN_NAMED_SCORE = 2


@dataclass(frozen=True)
class T0Reason:
    """Why a T0 red flag sits where it does (:func:`t0_red_order`): ``score`` is how well the told
    complaint names it (``item_vocab.term_score``, 0: not at all), ``reason`` one of ``told`` (the
    patient told the flag itself), ``named`` (the complaint's words name it) or ``pack_order``. Item ids,
    numbers and codes only: never the patient's words (PHI)."""

    item_id: str
    score: int
    reason: str
    pack_index: int

    def as_log(self) -> str:
        return f"{self.item_id}:{self.reason}:{self.score}"


def told_yes(answers: Mapping[str, Mapping[str, Any]], told: Mapping[str, Any]) -> set[str]:
    """Items the patient told "yes" to: a pending story or reply fact, or an answer confirmed from one."""
    out = {i for i, v in told.items() if v == "yes"}
    out |= {
        i
        for i, a in answers.items()
        if isinstance(a, Mapping)
        and a.get("value") == "yes"
        and str(a.get("source") or "").startswith("narrative")
    }
    return out


def complaint_words(
    pack: CompiledPack, answers: Mapping[str, Mapping[str, Any]], told: Mapping[str, Any]
) -> tuple[str, ...]:
    """Site finding 2026-12-22 (item 4): the folded content words of what the patient told: the chief
    complaint (a pending told value, else its answer) and the signed Turkish labels of the items told
    "yes" (``answers``: item → ``{"value", "source"}``; ``told``: item → pending value). A clause with a
    negation or a hedge word ("baş ağrım yok") tells nothing. Ordering only (P2): never triage, never an
    answer; a function of the log, so replay gives the same words (P15)."""
    texts: list[str] = []
    said = told.get(COMPLAINT_ITEM)
    if not isinstance(said, str):
        answered = answers.get(COMPLAINT_ITEM)
        said = answered.get("value") if isinstance(answered, Mapping) else None
    if isinstance(said, str):
        texts.append(said)
    texts += [pack.items[i].label_tr for i in sorted(told_yes(answers, told)) if i in pack.items]
    words: list[str] = []
    for text in texts:
        for clause in clauses(text):
            if any(_NEGATION_WORDS.match(w) or _UNCERTAIN.match(w) for w in _tokens(clause)):
                continue
            words += [w for w in _content(clause) if w not in words]
    return tuple(words)


def t0_order_of_state(
    pack: CompiledPack, state: Any, ids: Iterable[str] | None = None
) -> tuple[T0Reason, ...]:
    """The ordering reasons of the T0 red flags of ``ids`` (default: the state's eligible items), from an
    :class:`~onvizit_protocols.engine.EngineState`: its answers and its pending told facts give the
    complaint (:func:`complaint_words`). The engine's eligible order is already this order, so this only
    explains it (for the ordering log and the decision model); applying it again changes nothing."""
    answers = {k: v for k, v in (getattr(state, "answers", None) or {}).items() if isinstance(v, Mapping)}
    told = {
        str(f.get("item_id")): f.get("value")
        for f in getattr(state, "pending_confirmations", None) or []
        if isinstance(f, Mapping) and not f.get("conflict")
    }
    order = [i for i in (getattr(state, "eligible", None) or [] if ids is None else ids) if i in pack.items]
    return t0_red_order(pack, order, complaint_words(pack, answers, told), told_yes(answers, told))[1]


def t0_red_order(
    pack: CompiledPack,
    ordered: Iterable[str],
    words: Iterable[str],
    told_yes: Iterable[str] = (),
) -> tuple[tuple[str, ...], tuple[T0Reason, ...]]:
    """Site finding 2026-12-22 (item 4: a stroke story asked the thunderclap headache first): the T0 red
    flags of ``ordered`` sorted by how well the told complaint (``words``, :func:`complaint_words`) names
    them, highest first; ties (and every flag when nothing is named) keep their place in ``ordered``,
    which is the signed pack order. Only the places the T0 red flags already hold are refilled: no other
    item moves, none is added or dropped, no rule changes (P6, P8). Deterministic: the same pack, order
    and words give the same order and reasons."""
    ids = list(ordered)
    words = tuple(words)
    yes = set(told_yes)
    slots = [n for n, i in enumerate(ids) if pack.items[i].tier == "T0" and pack.items[i].red_flag]
    reasons: list[T0Reason] = []
    for n in slots:
        i = ids[n]
        score = term_score(i, (pack.items[i].label_tr,), words) if words else 0
        score = score if score >= MIN_NAMED_SCORE else 0
        reason = "told" if i in yes else "named" if score else "pack_order"
        reasons.append(T0Reason(i, score, reason, n))
    ranked = sorted(reasons, key=lambda r: (-r.score, r.pack_index))
    for n, r in zip(slots, ranked, strict=True):
        ids[n] = r.item_id
    return tuple(ids), tuple(ranked)


#: Pack revision 23 (sign-off items H1 to H8, P1 to P3): the family and history block every adult and
#: paediatric pack asks last (``ol_family_block``, ``ol_child_history_block``). Outside the question budget.
#: Pack revision 32 (owner decisions 140 and 141): smoking, alcohol and the fall-risk question, asked of
#: every adult (never of a child), last too (``ol_habits_fall_risk``) and outside the budget, so no
#: complaint question is pushed out.
HISTORY_BLOCK = frozenset(
    {
        "smoking",
        "alcohol_use",
        "fall_risk",
        "siblings_sisters",
        "siblings_brothers",
        "children_any",
        "children_daughters",
        "children_sons",
        "children_health",
        "children_health_list",
        "family_history",
        "family_history_detail",
    }
)

#: Pack revision 32 (owner decisions 140, 141): ``alcohol_use`` went from T2 to T1 only so that every adult
#: is asked it, last and outside the question limit. It still counts among the optional questions of the T2
#: coverage target, as it did as a T2 item, so the department's optional questions keep their room (without
#: it, the target is met one optional question earlier and, e.g., noroloji's ``memory_change`` is dropped).
OPTIONAL_COVERAGE = frozenset({"alcohol_use"})


def _ratio(done: int, total: int) -> float:
    return 1.0 if total == 0 else done / total


def module_shut(
    pack: CompiledPack, answers: Mapping[str, Any], item_id: str, _seen: frozenset[str] = frozenset()
) -> bool:
    """``item_id`` belongs to a module (or is opened by a trigger) that the confirmed ``answers`` keep
    shut for good: no opening trigger can hold any more, its items answered, or unanswered and shut
    themselves ("Dinlenince geçen göğüs ağrısı" opens on the chest pain's timing, which a "no" to chest
    pain shuts). False for an item no trigger opens."""
    item = pack.items.get(item_id)
    if item is None or item_id in _seen:
        return False
    opening = [
        t
        for t in pack.triggers
        if item_id in t.activate_items or (item.module is not None and item.module in t.activate_modules)
    ]
    if not opening:
        return False
    seen = _seen | {item_id}

    def still_open(i: str) -> bool:
        return i not in answers and not module_shut(pack, answers, i, seen)

    return all(
        may_hold(t.when, answers, {i for i in predicate_items(t.when) if still_open(i)}) is False
        for t in opening
    )


#: The items that say where a pain is (C-MED R14).
SITE_ITEMS: frozenset[str] = frozenset({"pain_location", "pain_sites"})
_SITE_GATED: dict[str, frozenset[str]] = {}


#: The one department whose site-only modules are held from the planner (C-MED R14 ruling, 2026-12-26).
SITE_GATE_DEPARTMENT = "ortopedi"


def site_gated_modules(pack: CompiledPack) -> frozenset[str]:
    """C-MED R14: the modules every opening trigger of which reads only where the pain is
    (:data:`SITE_ITEMS`): ortopedi's back pain. The planner does not open them while the site is due or
    known (:func:`compute_frontier`). Cached per pack.

    C-MED ruling 2026-12-26: ortopedi only. In noroloji, beyin_cerrahisi and fiziksel_tip_rehabilitasyon a
    limb site with new leg weakness, bladder or saddle symptoms is a cord or cauda question, not a limb one:
    whatever the planner adds there is asked as before the gate."""
    if pack.department_code != SITE_GATE_DEPARTMENT:
        return frozenset()
    cached = _SITE_GATED.get(pack.hash)
    if cached is None:
        opened: dict[str, list[set[str]]] = {}
        for t in pack.triggers:
            for m in t.activate_modules:
                opened.setdefault(m, []).append(set(predicate_items(t.when)))
        cached = frozenset(m for m, reads in opened.items() if all(r and r <= SITE_ITEMS for r in reads))
        _SITE_GATED[pack.hash] = cached
    return cached


_RED_RELEVANT: dict[tuple[str, bool], frozenset[str]] = {}

#: Pack revision 47 (C-MED ruling (b) on finding 13): red flags asked only while their gate is answered "yes"
#: (``chest_pain_present``), never kept over a told gate the patient denied (:func:`told_gate_kept`), so their
#: own openers (``cp_trigger``) are not kept either.
ANSWERED_GATE_ONLY: frozenset[str] = frozenset({"cp_exertion_20min"})


def red_relevant(pack: CompiledPack, *, kept_only: bool = False) -> frozenset[str]:
    """The red flags, the RED-rule inputs and, until nothing changes, the items of every trigger that opens
    one of them or their module (the head strike in front of the head-injury red flags). Cached per pack.
    ``kept_only``: without :data:`ANSWERED_GATE_ONLY` (what a denied told gate keeps)."""
    cached = _RED_RELEVANT.get((pack.hash, kept_only))
    if cached is None:
        found = {i for i, item in pack.items.items() if item.red_flag} | set(red_rule_inputs(pack))
        if kept_only:
            found -= ANSWERED_GATE_ONLY
        while True:
            modules = {pack.items[i].module for i in found if pack.items[i].module is not None}
            grown = set(found)
            for t in pack.triggers:
                if grown.intersection(t.activate_items) or modules.intersection(t.activate_modules):
                    grown.update(i for i in predicate_items(t.when) if i in pack.items)
            if grown == found:
                break
            found = grown
        cached = frozenset(found)
        _RED_RELEVANT[(pack.hash, kept_only)] = cached
    return cached


def told_gate_kept(
    pack: CompiledPack, answers: Mapping[str, Any], told_denied: Mapping[str, Any]
) -> frozenset[str]:
    """C-MED ruling 8020546853: the red-relevant items (:func:`red_relevant`) a trigger opens over the told
    values the patient's answers contradicted (``told_denied``) and no longer opens over the answers alone.
    They stay asked; a "no" to one of them is an ordinary answer. Never triage (P2)."""
    if not told_denied:
        return frozenset()
    told = {**answers, **told_denied}
    relevant = red_relevant(pack, kept_only=True)
    kept: set[str] = set()
    for t in pack.triggers:
        if not evaluate_predicate(t.when, told) or evaluate_predicate(t.when, answers):
            continue
        modules = set(t.activate_modules)
        opened = set(t.activate_items) | {i for i, item in pack.items.items() if item.module in modules}
        kept.update(opened & relevant)
    # Decision 218 (cp_trigger now a RED-rule input itself): a kept item that is no red flag stays only
    # while asking it can still lead to RED: a RED rule reading it, or a trigger it feeds that opens a
    # red-relevant item, can still hold over the answers (a denied chest pain: nothing cp_trigger can make
    # hold).
    return frozenset(
        i for i in kept if pack.items[i].red_flag or _may_lead_red(pack, i, answers, relevant, told_denied)
    )


def _may_lead_red(
    pack: CompiledPack,
    item_id: str,
    answers: Mapping[str, Any],
    relevant: frozenset[str],
    told_denied: Mapping[str, Any],
) -> bool:
    from onvizit_protocols.engine import TOLD_DENIED_RED_RULES

    def open_now(p: Any, given: Mapping[str, Any]) -> set[str]:
        return {i for i in predicate_items(p) if i not in given}

    told = {**answers, **told_denied}
    for r in pack.red_rules:
        if item_id not in predicate_items(r.when):
            continue
        if may_hold(r.when, answers, open_now(r.when, answers)) is not False:
            return True
        # TOLD_DENIED_RED (verifier of eaa3b8e78): a listed rule reads the story's told «evet» in place of
        # the patient's «hayır», so it is judged over the told values too (a told fall denied once keeps
        # cannot_bear_weight; the fever kept for chills, the reliever for the night waking).
        if r.id in TOLD_DENIED_RED_RULES and may_hold(r.when, told, open_now(r.when, told)) is not False:
            return True
    for t in pack.triggers:
        if item_id not in predicate_items(t.when):
            continue
        modules = set(t.activate_modules)
        opened = set(t.activate_items) | {i for i, it in pack.items.items() if it.module in modules}
        if opened & relevant and may_hold(t.when, answers, open_now(t.when, answers)) is not False:
            return True
    return False


def compute_frontier(pack: CompiledPack, inp: FrontierInput) -> Frontier:
    modules, trigger_items = active_modules(pack, {**inp.provisional, **inp.answers})
    kept = told_gate_kept(pack, inp.answers, inp.told_denied)
    sure_modules, sure_items = (
        active_modules(pack, inp.answers) if inp.provisional else (modules, trigger_items)
    )
    # Site retest 2026-12-22 (v4): a planner-added item whose module the confirmed answers have shut for
    # good (every trigger that opens it reads only answered items and none holds: "no" to chest pain) is
    # never asked: the chest pain's timing after a "no" to chest pain. The planner still only adds (P5).
    planned = {i for i in inp.planner_added if not module_shut(pack, inp.answers, i)}
    # C-MED R14 (gate of d6f8c0a1b): a module only the pain site opens (back pain) is held from the planner
    # while the site is still to be asked, and left to the site's answer once it is given. A site skipped,
    # or never put in this visit (noroloji with no pain: a leg weakness story), keeps the planner's
    # additions as before, so no red flag is lost because the site stayed unknown.
    site_items = [s for s in SITE_ITEMS if s in pack.items]
    site_known = any(s in inp.answers for s in site_items)
    site_due = any(
        s not in inp.skipped
        and (pack.items[s].module is None or pack.items[s].module in modules or s in trigger_items)
        for s in site_items
    )
    gated = site_gated_modules(pack) if site_known or site_due else frozenset()
    # Derived items are never asked: never active, so never askable, eligible or "not asked".
    active = tuple(
        i
        for i in pack.item_order
        if pack.items[i].derived_from is None
        and (not pack.items[i].doctor_completes or i in inp.answers)
        # Pack revision 20 (sign-off item 6): an item of the RED core alone is never asked outside it.
        and (i not in RED_CORE_ONLY_ITEMS or i in inp.answers)
        and (i not in inp.waived or i in inp.answers)
        and (
            pack.items[i].module is None
            or pack.items[i].module in modules
            or i in trigger_items
            # C-MED R14 (demo 12-24, session 841: a shoulder asked the cauda equina flags first): the
            # planner does not open a module that only a body site opens (back pain: «bel» or the back
            # as the pain site) while the site is due or known; the site answer or the told site does.
            # Other planner additions stay (the stroke flags of a stroke story).
            or (i in planned and pack.items[i].module not in gated)
            # C-MED ruling 8020546853: a red-flag question a told, then denied, fact opens stays asked.
            or i in kept
            # Pack revision 11 ("follow the complaint"): a told item that opens red-flag questions is
            # asked directly even where its own module is closed, so the story's complaint is checked
            # first and its answer opens the set (P2, P6). A told red flag still waits for its opener.
            or (i in inp.urgent and not pack.items[i].red_flag)
            # Pack revision 15 (sign-off item 4): a told item whose own "yes" opens its module (the
            # bleeding screen) is asked at once, as every told red flag (P6, P9).
            or (i in inp.urgent and i in pack.self_opening)
            # Sim review r21 C4: a told red flag that closed the story is asked next (P6, P9).
            or (i in inp.pinned and i not in inp.answers)
        )
    )
    covered = frozenset(i for i in active if i in inp.answers or i in inp.skipped)
    items = pack.items
    budget = pack.budget

    def of_kind(pred: Callable[[str], bool]) -> list[str]:
        return [i for i in active if pred(i)]

    t2 = of_kind(lambda i: items[i].tier == "T2" or i in OPTIONAL_COVERAGE)
    t2_cov = _ratio(sum(i in covered for i in t2), len(t2))
    deferred = frozenset(i for i in inp.deferred if i in items and not items[i].red_flag)
    # Sim review r23 M8: a told source of a derived RED input that alone would complete a half-armed
    # rule (the told medicine list once the head strike and the regular-medicine gate are confirmed) is
    # asked now and with the other completing sources, never left to the end check, whether or not the
    # API asked for an early check of it. Ordering only (P2): triage reads the answer.
    ready: frozenset[str] = frozenset()
    if deferred and inp.told:
        ready = frozenset(
            src
            for src in red_completing_sources(pack, inp.answers)
            if src in inp.told
            and not any(
                i not in inp.answers
                for t in pack.triggers
                if pack.items[src].module in t.activate_modules
                for i in predicate_items(t.when)
            )
        )
        deferred -= ready
    # C-MED 8023113519: what a told-then-denied gate keeps open is asked now, never left to the end check
    # (the told week after «hayır» to pregnancy: the input that makes a pre-eclampsia sign RED).
    deferred -= kept
    # C-MED ruling P2 on decision 218: a told input the confirmed gate armed is checked now, not at the end.
    deferred -= told_armed_gates(pack, inp)
    exempt = red_rule_inputs(pack)
    # Pack revision 12: optional items a ``protected`` row makes required on the confirmed answers.
    protected = protected_items(pack, inp.answers)

    def never_cut(i: str) -> bool:
        return items[i].tier != "T2" or items[i].red_flag or i in exempt or i in protected

    # Pack revision 11, "shorten the core": the hard question budget covers every chooser. An optional
    # question is offered only while the questions asked plus the required ones still open stay under
    # it (a complaint module open: the complaint budget). Red flags, RED-rule inputs and T0/T1 are never
    # cut (P6, P8, P10); the told-fact check is not a question.
    # Pack revision 23: the family and history block is asked last and on top of the budget (the owner
    # approved its length): it never takes the room of the department's optional questions.
    # Sim review r27 N11: an input of a YELLOW rule that is half armed is never cut by the question budget
    # or the coverage target (the time cap and an early stop still hold); it takes the room of the other
    # optional questions, as a required one does.
    yellow_live = live_yellow_inputs(pack, {**inp.told, **inp.answers})
    open_required = sum(
        1
        for i in active
        if (never_cut(i) or i in yellow_live)
        and i not in covered
        and i not in deferred
        and i not in HISTORY_BLOCK
    )
    limit = question_budget(pack, complaint=bool(modules))
    t2_allowed = (
        not inp.finish_early
        and inp.questions_answered < budget.fatigue_max_questions.value
        and inp.questions_answered + open_required < limit
        and inp.elapsed_s < budget.time_cap_s.value
        and t2_cov < budget.t2_coverage_target.value
    )

    # The room an armed YELLOW input keeps: within the budget, the fatigue cap and the time cap.
    room_kept = (
        not inp.finish_early
        and inp.questions_answered < budget.fatigue_max_questions.value
        and inp.questions_answered + open_required <= limit
        and inp.elapsed_s < budget.time_cap_s.value
    )

    def askable_item(i: str) -> bool:
        if i in covered or i in deferred:
            return False
        if never_cut(i):
            return True
        on_time = inp.elapsed_s + pack.cost_s(i) <= budget.time_cap_s.value
        if i in yellow_live and room_kept and on_time:
            return True  # its room is kept (counted with the required ones)
        return t2_allowed and on_time

    askable = {i for i in active if askable_item(i)}
    if inp.safety_only:
        # Pack revision 33 (signed, owner decision 160; on-site sim item 6): the gentle path asks the red
        # flags only.
        askable = {i for i in askable if items[i].red_flag}
    # Sim review r16 m12 (P1: progress 0.448 for many questions, then 0.976 at once): the optional items
    # askable now are many more than the budget leaves room for; the progress counts only that room.
    optional = sum(1 for i in askable if not never_cut(i))
    room = min(limit, budget.fatigue_max_questions.value) - inp.questions_answered - open_required
    expected_left = len(askable) - optional + min(optional, max(0, int(room)) if t2_allowed else 0)
    # Pack revision 10 (round-8 F18): a precedence row with ``unless_told`` does not hold once one of
    # its items has a "yes", answered or told (the bleeding screen waits for the department's red
    # flags only while the story spoke of no bleeding or injury).
    said_yes = {i for i, v in {**inp.told, **inp.answers}.items() if v == "yes"}
    waivers = pack.precedence_waivers

    def held(i: str, p: str) -> bool:
        # C-MED 8023113519 (revision 30 vs decision 161): a red flag kept open by a told-then-denied gate
        # never holds back what the patient told that must be asked first (the told pre-eclampsia sign and
        # the told week come before the kept pregnancy flags). Ordering only (P2).
        if p in kept and i in inp.urgent:
            return False
        return p in askable and not said_yes.intersection(waivers.get((p, i), ()))

    eligible = [
        i for i in askable if i in inp.pinned or not any(held(i, p) for p in pack.predecessors.get(i, ()))
    ]
    required = [i for i in active if items[i].tier != "T2" or items[i].red_flag or i in protected]
    coverage = {
        "t0": _ratio(*_count(of_kind(lambda i: items[i].tier == "T0"), covered)),
        "t1": _ratio(*_count(of_kind(lambda i: items[i].tier == "T1"), covered)),
        "red_flags": _ratio(*_count(of_kind(lambda i: items[i].red_flag), covered)),
        "t2": t2_cov,
    }
    ordered = tuple(follow_up_order(pack, eligible, inp.related))
    # Pack revision 15 (sign-off item 5): rows of ``order_last`` move their items behind every other
    # eligible question (never out of the frontier: a required one is still asked, P8).
    last = order_last_items(pack, inp.answers)
    if last and any(i not in last for i in ordered):
        ordered = tuple(i for i in ordered if i not in last) + tuple(i for i in ordered if i in last)
    # Site finding 2026-12-22 (item 4): the T0 red flags the told complaint names come first among the
    # T0 red flags (the stroke story's speech and weakness flags before the thunderclap headache); ties keep
    # the signed pack order. Only their own places are refilled: the same set, the same rules (P6, P8).
    ordered, t0_order = t0_red_order(pack, ordered, inp.complaint, inp.told_yes)
    candidates = ordered
    if inp.related and ordered:
        head = follow_up_group(pack, inp.related, ordered[0])
        candidates = tuple(i for i in ordered if follow_up_group(pack, inp.related, i) == head)
    if last and any(i not in last for i in candidates):
        candidates = tuple(i for i in candidates if i not in last)
    # Pack revision 15 (sign-off item 2): an item whose answer would complete a half-armed RED rule is
    # urgent: asked first, with what the patient mentioned.
    armed = told_armed_gates(pack, inp)
    urgent = inp.urgent | red_completing_items(pack, inp.answers, ordered) | armed
    first = tuple(i for i in ordered if i in urgent)
    # Sim review r24 S8: a red flag, a RED-rule input or a told value that opens a red flag comes before a
    # told value that opens none (the told hip among the pain sites waits behind the told head strike).
    # Ordering only (P2).
    reads = red_rule_inputs(pack)
    reds = tuple(i for i in first if items[i].red_flag or i in reads or _told_opens_flag(pack, inp, i))
    first = reds + tuple(i for i in first if i not in reds)
    # C-MED ruling P2 on decision 218, applied to every told input: an unanswered TOLD_ARMED_GATES gate (the
    # told chest pain) comes before its own told inputs (the told onset of a few days), never after them in
    # pack order (P6/P9: the chest pain's story fact is asked directly, first). Ordering only.
    first, reds = _gates_first(first, inp), _gates_first(reds, inp)
    if kept:
        # C-MED 8023113519: with a told-then-denied gate, a red-flag sign the story told "yes" (a red flag or
        # a RED-rule input: the pre-eclampsia sign) is asked first of all (decision 161), then the other
        # urgent items (the week), then the kept flags. Ordering only.
        told_flags = tuple(i for i in first if (items[i].red_flag or i in reads) and inp.told.get(i) == "yes")
        first = told_flags + tuple(i for i in first if i not in told_flags)
    # Sim review r22 C3: a told source of a derived RED input that alone would complete a half-armed
    # rule (the told blood-thinner list once the head strike is confirmed) comes before the other urgent
    # items (the further head-injury flags), so the rule can fire at once.
    sources = red_completing_sources(pack, inp.answers) if first else frozenset()
    if sources:
        # The gate that opens a source's module ("Düzenli kullanılan ilaç" before "Kullanılan ilaçlar").
        sources |= {
            i
            for t in pack.triggers
            if any(pack.items[src].module in t.activate_modules for src in sources)
            for i in predicate_items(t.when)
            if i not in inp.answers
        }
    lead = tuple(i for i in first if i in sources and (i in inp.urgent or i in ready))
    if lead:
        # A red flag the patient told "yes" still comes first (one answer decides it).
        flags = tuple(i for i in first if items[i].red_flag and inp.told.get(i) == "yes")
        lead = flags + lead
        first = lead + tuple(i for i in first if i not in lead)
    armed_first = tuple(i for i in first if i in armed)
    if armed_first and not lead:
        # C-MED ruling P2 on decision 218: the told-armed gate, then its told inputs, before the other
        # urgent items (the module's red flags are still asked right after). Ordering only. A red flag the
        # patient told "yes" still comes first (one answer decides it; never later than before P2).
        flags = tuple(i for i in first if items[i].red_flag and inp.told.get(i) == "yes" and i not in armed)
        lead = flags + armed_first
        first = lead + tuple(i for i in first if i not in lead)
    if first:  # what the patient mentioned that needs a direct answer comes before everything else
        ordered = first + tuple(i for i in ordered if i not in urgent)
        candidates = lead or reds or first
    pinned = tuple(i for i in ordered if i in inp.pinned)
    if pinned:  # sim review r21 C4: the told red flag that closed the story comes first of all
        ordered = pinned + tuple(i for i in ordered if i not in inp.pinned)
        candidates = pinned
    return Frontier(
        active=active,
        covered=covered,
        askable=tuple(follow_up_order(pack, askable, inp.related)),
        eligible=ordered,
        candidates=candidates,
        required_pending=tuple(static_order(pack, (i for i in required if i not in covered))),
        t2_allowed=t2_allowed,
        stop=not eligible,
        coverage=coverage,
        expected_left=expected_left,
        t0_order=t0_order,
        provisional_only=frozenset(
            i
            for i in active
            if pack.items[i].module is not None
            and pack.items[i].module not in sure_modules
            and i not in sure_items
            and i not in planned
        ),
    )


def _count(ids: list[str], covered: frozenset[str]) -> tuple[int, int]:
    return sum(i in covered for i in ids), len(ids)


def apply_rank(eligible: tuple[str, ...], ranked: Any) -> tuple[str | None, str]:
    """P3: accept the ranker's choice only if it is a member of the eligible set."""
    if isinstance(ranked, str) and ranked in eligible:
        return ranked, "ranker"
    return (eligible[0] if eligible else None), "static"


def apply_plan(pack: CompiledPack, already: frozenset[str], add_items: Any) -> list[str]:
    """P5: keep only catalogue items that are not already active or covered; never remove anything.
    Derived items are never asked, so never planned either."""
    if not isinstance(add_items, list | tuple):
        return []
    accepted: list[str] = []
    for i in add_items:
        if (
            isinstance(i, str)
            and i in pack.items
            and not pack.is_derived(i)
            and i not in already
            and i not in accepted
        ):
            accepted.append(i)
    return accepted


def rank_with_deadline(
    fn: Callable[[], str | None], deadline_ms: int = DEFAULT_RANK_DEADLINE_MS
) -> str | None:
    """P4: run a ranker call with a hard deadline. Timeouts, errors and non-strings yield None."""
    result: list[Any] = []

    def run() -> None:
        try:
            result.append(fn())
        except Exception:  # any ranker failure falls back to static order
            result.append(None)

    worker = threading.Thread(target=run, name="onvizit-ranker", daemon=True)
    worker.start()
    worker.join(deadline_ms / 1000)
    if worker.is_alive() or not result or not isinstance(result[0], str):
        return None
    return result[0]


async def arank_with_deadline(
    fn: Callable[[], Awaitable[str | None]], deadline_ms: int = DEFAULT_RANK_DEADLINE_MS
) -> str | None:
    """Async twin of :func:`rank_with_deadline` for the FastAPI service."""
    try:
        value = await asyncio.wait_for(fn(), timeout=deadline_ms / 1000)
    except Exception:  # includes TimeoutError
        return None
    return value if isinstance(value, str) else None
