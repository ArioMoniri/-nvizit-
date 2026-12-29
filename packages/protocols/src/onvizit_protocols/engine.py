"""SessionEngine: the facade ``services/api`` codes against.

``replay`` folds an event list into an immutable :class:`EngineState`. It never reads the wall
clock: time budget uses event ``at`` values, so the same log always yields the same state (P7, P15).
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
from collections import OrderedDict
from collections.abc import Collection, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, SerializerFunctionWrapHandler, model_serializer

from . import events as ev
from .answer_support import guards_red_flag
from .answerer import EMPTY_WORDINGS, child_pack, select_wording
from .compiler import CompiledPack, clip_sha256, derived_sources, normalise_clip_text
from .declined import REASON as DECLINED_REASON
from .dsl import Predicate
from .frontier import (
    ANSWERED_GATE_ONLY,
    Frontier,
    FrontierInput,
    active_modules,
    apply_plan,
    apply_rank,
    complaint_words,
    compute_frontier,
    follow_up_group,
)
from .frontier import may_hold as _may_hold
from .frontier import module_shut as _module_shut_for_good
from .frontier import red_completing_items as _red_completing
from .frontier import told_yes as _told_yes_items
from .handover import ACCEPT_TR as HANDOVER_ACCEPT_TR
from .handover import DECLINE_TR as HANDOVER_DECLINE_TR
from .handover import HANDOVER_TEXT_TR, PATIENT_DIRECT, PATIENT_ONLY_ITEMS
from .handover import RETURN_TEXT_TR as HANDOVER_RETURN_TR
from .handover import private_items as handover_private
from .harm_words import RED_OF as HARM_RED_OF
from .i18n import LocalizedPack
from .onset_subject import ONSET_ITEMS, SIGNED_TR, onset_text
from .phrases import told_absent_text, told_confirm_text
from .red_core import RED_CORE_ONLY_ITEMS
from .registry import PackRegistry
from .sex_gate import SEX_ITEM, is_male, pregnancy_items, sex_pending
from .summary import (
    TOLD_PATIENT_TEXT,
    build_collected,
    build_patient_summary,
    composed_value,
    render_value,
    told_from_pending,
    told_related_from_pending,
)
from .told_derivations import same_site, triage_inputs
from .triage import TriageResult, evaluate, evaluate_predicate, matched_items

__all__ = ["EngineState", "Screen", "SessionEngine"]

#: ``question_presented.chosen_by`` of the "where" question lifted for a complaint with no site.
SITE_PENDING = "site_pending"

Screen = Literal[
    "consent",
    "department",
    "narrative",
    "confirm",
    "question",
    "red_core",
    "red",
    "story",
    "summary",
    "readback",
    "research",
    "done",
    # C-FLOW v1.0.1 (onvizit_protocols.handover): a proxy visit hands the device to the patient for the
    # patient-only questions, then back to the relative.
    "handover",
    "handover_return",
]
_MODES = {"voice", "typed"}
_SPECIAL = {"unknown", "not_understood"}
_FREE_TEXT_MAX = 2000
#: Multi-choice codes that mean "none of these": dropped when a story fact names a real option.
_NONE_CODES = frozenset({"none", "hicbiri"})
#: Fact statuses a later decision on the same fact treats as a recorded no-op (never a rejection):
#: the item was decided through another fact or answer, or the fact was folded into an earlier one.
_SETTLED = frozenset({"superseded", "merged", "retracted"})
#: Pack revision 47 (C-MED ruling (b) on finding 13): items asked directly only, never filled from the story,
#: a reply or a rule, while no signed told check of theirs states only what was said (the finding-13 rule:
#: never claim an untold part). Empty since revision 49 (decision 224): ``cp_exertion_20min`` has its signed
#: told check («Anlattığınıza göre … 20 dakikadan uzun sürdü. Doğru mu?»).
ASKED_ONLY_ITEMS: frozenset[str] = frozenset()
#: Decision 218: urgent only as RED-rule inputs whose told value can still complete the rule (``onset``: the
#: new exertional chest pain rules); every other urgent item keeps the base behaviour.
VALUE_GATED_URGENT: frozenset[str] = frozenset({"onset"})
#: Sim review r16 M4: a yes/no item that opens a told or answered list, and that list
#: (``medicines.LIST_OPENERS``). Once the parent is no longer "yes" (its told "yes" rejected, or answered
#: "no" after a "yes"), the list's answer and pending facts are dropped: the summary never shows
#: "Bilinen uzun süreli hastalık: Hayır" beside a disease list. Not the medicine list: a "no" to regular
#: use keeps the occasional medicines for staff (sim review r9 M7, ``OCCASIONAL_NOTE``).
_LIST_OF_PARENT = {"chronic_illness": "chronic_illness_list", "allergies": "allergy_list"}
#: Without signed narrative limits in the log the narrative is one turn (the behaviour before
#: multi-turn narratives; old logs replay unchanged).
_LEGACY_NARRATIVE_TURNS = 1
#: A multi-choice history answer that names a condition with its own yes/no item: option code →
#: that item (sim review round 2, R2-M7). The answer gives pending facts for those items ("yes" for
#: a named option, "no" for every target on "none"), checked at the end like story facts (P2).
_IMPLIED_BY_HISTORY = {"hypertension": "hypertension", "diabetes": "diabetes"}
_IMPLICATIONS: Mapping[str, Mapping[str, str]] = {
    "heart_history": _IMPLIED_BY_HISTORY,
    "chronic_conditions": _IMPLIED_BY_HISTORY,
}


class EngineState(BaseModel):
    """Projection of one session's event log. Immutable; equal logs give equal states."""

    model_config = ConfigDict(frozen=True, extra="forbid")

    screen: Screen
    department: str | None
    department_name_tr: str | None
    booked_department: dict[str, str] | None
    language: str
    mode: str
    pack_hash: str | None
    question: dict[str, Any] | None
    eligible: list[str]
    candidates: list[str]
    precedence: dict[str, int]
    deferred: list[str]
    narrative: dict[str, Any]
    active_items: list[str]
    progress: dict[str, Any]
    time_left_s: int | None
    triage: dict[str, Any]
    red: dict[str, str] | None
    pending_confirmations: list[dict[str, Any]]
    #: C-MED ruling 8020546853 (``TOLD_GATE_KEPT``): ``{item_id: told value}`` of story facts the patient's
    #: answer contradicted; the staff view shows the contradiction instead of the bare "no". Empty while off.
    told_denied: dict[str, Any] = Field(default_factory=dict)
    stop: bool
    coverage: dict[str, float]
    can_finish_early: bool
    finish_early: bool
    consent_scopes: list[str]
    answers: dict[str, dict[str, Any]]
    skipped: list[str]
    planner_added: list[str]
    presented: list[dict[str, str]]
    questions_answered: int
    approved_sections: list[str]
    readback_recording_id: str | None
    signed_document_id: str | None
    started_at: str | None
    last_event_at: str | None
    stopped_at: str | None
    last_seq: int
    rejected_events: list[dict[str, Any]]
    #: The single batched check at the end has begun: no new reply facts, so a rejected fact puts
    #: its item back in the questions once and the flow then ends (at most one extra pass).
    final_check: bool = False
    #: Active items only a pending fact's module opened (sim review r2 m8): asked, never shown as
    #: "not asked" in a summary.
    provisional_items: list[str] = []
    #: Items another answer covers (``item_covered``): item → the items that cover it.
    waived: dict[str, list[str]] = {}
    #: Items still to be asked (the frontier's askable set, follow-up order); empty once questioning
    #: is done or on RED. Display only (the patient's "collected information" panel).
    askable: list[str] = []
    #: The patient panel's "still to ask" items. Equal to ``askable`` except while the opening story
    #: is still open with pending facts: then a preview frontier planned from those facts (``related``,
    #: ``urgent``, ``provisional``, as if the story were closed), so a headache story brings the
    #: headache questions into the panel at once. Display only: never asked from, never read by the
    #: question order, triage (P2), the summary or the staff view; a function of the log (P15).
    #: None on a state built without it (the panel then shows ``askable``).
    panel_upcoming: list[str] | None = None
    #: The patient panel as it stood just before the latest patient input (``PANEL_TURN_EVENTS``): the
    #: items then planned (still to ask or to check, ``planned``), the items then answered or told
    #: (``told``) and the old values of the answers that input changed (``changed``, item → value).
    #: Lets the panel mark what the turn added, made unneeded or corrected for one state, from the log
    #: alone (P15). Display only: never read by triage (P2), the question order or the summary.
    panel_before: dict[str, Any] | None = None
    #: The RED core (owner instruction 2026-12-12; ``red_core_started``): ``slots`` and
    #: ``max_questions`` as recorded, ``red_at``/``red_seq`` the event that decided RED, ``started_at``
    #: the core's start, ``asked`` the core items answered since, ``closed_reason`` why it ended early
    #: (None while open or once done) and ``item_id`` the core question on screen (None: done). None
    #: without a core (no RED, or an old log: the RED screen follows the decision at once).
    red_core: dict[str, Any] | None = None
    #: Pack revision 20 (sign-off item 7): ``proxy`` once a story turn was marked as a relative typing
    #: for the patient (``narrative_submitted.informant``); the questions then use the signed
    #: third-person wording where an item has one. ``patient`` otherwise (and for every older log).
    informant: str = "patient"
    #: 1 or 2 (``session_started.flow``). In flow 2 a RED rule never ends the questions: ``red`` stays
    #: None, ``triage`` carries no level, and the rule is kept in ``red_marks`` for the row.
    flow: int = 1
    #: Flow 2: every signed RED rule the confirmed answers satisfied at some point, in the order they
    #: first held: ``rule_id``, ``at`` and ``seq`` of the event that satisfied it, and ``items``, the
    #: items whose answers satisfied it then. Latched: a later correction removes nothing. Never part
    #: of what the patient is shown.
    red_marks: list[dict[str, Any]] = []
    #: Flow 2: every signed rule with the ``{yanitlar}`` staff line (a red flag left unknown:
    #: ``y_red_flag_unknown``, ...) that held at some point, as ``red_marks``. Latched; never shown to
    #: the patient; red only where the site counts an unknown red flag as red (``triage.unknown_red_flag``).
    unknown_marks: list[dict[str, Any]] = []
    #: Every red flag the patient's story told as "yes" and the patient then answered "no" (site retest
    #: 2026-12-22, k1 "kan kustum", then "Hayır"; owner: non-red, with a staff line): ``item_id``, ``at``
    #: and ``seq`` of the answer. Latched; never shown to the patient, never triage.
    told_denied_marks: list[dict[str, Any]] = []
    #: Every red-flag gate (:func:`red_flag_gates`, not itself a red flag: kardiyoloji's chest pain) the
    #: story told as "yes" and the patient then answered "no" (site round 5): ``item_id``, ``at``, ``seq``.
    #: Owner decision 161: no staff line and no change to severity; the doctor's öykü carries a note.
    #: Latched; never shown to the patient, never triage.
    told_denied_gate_marks: list[dict[str, Any]] = []
    #: Flow 2 only (the pod): the visit's clinical severity for staff surfaces (owner, site retest
    #: 2026-12-22: two values, ``red`` or ``non_red``; green and yellow are no levels), never for the
    #: patient, the question order or a stop. ``clinical_severity`` is ``red`` once any rule of
    #: ``red_marks`` held (latched like the row's red), else ``non_red``; ``rules_fired`` those RED rules;
    #: ``unknown_rules`` the signed rules with the "Yanıtlanmadı: {yanitlar}" line that held (a red flag
    #: left unknown, ``unknown_marks``), which the runtime setting ``triage.unknown_red_flag`` may count as
    #: red. None in flow 1, whose ``triage`` carries the level itself.
    staff_triage: dict[str, Any] | None = None
    #: Owner decision 203: every fact the patient confirmed, once each (``item_id``, ``value``, ``path``,
    #: ``seq``): ``told_check`` (the question put as the check of a told value, answered with it),
    #: ``end_check`` (the told facts' screen) or ``restated`` (a told fact that a fact the patient already
    #: confirmed or answered states, never put to them again; ``by`` names that item). Audit only.
    confirmed_facts: list[dict[str, Any]] = []
    #: Flow 2: the patient's decision on the story they heard (``decision``, ``story_sha256``); None
    #: before it, and again after any answer changed since.
    story_decision: dict[str, str] | None = None
    #: RB-47: who answers now (``parent`` or ``child``), None when nobody chose (every adult visit and
    #: every older log). Wording only: triage, the question order and the rules never read it.
    answerer: str | None = None
    #: RB-47: every change of answerer, in order (``{"answerer", "reason", "seq"}``).
    answerer_log: list[dict[str, Any]] = []
    #: C-MED re-ask ruling (owner-approved for v1.0.1): every red flag or red-flag gate answered «Hayır»
    #: that a later reply's words then stated plainly (:meth:`SessionEngine._flag_retold`), once per item,
    #: in order:
    #: ``item_id``; ``gate`` (a red-flag gate, not itself a red flag); ``denied``, the original answer as
    #: recorded (its ``answer_recorded`` event stays in the log); ``said``, the reply's words (``seq`` of the
    #: ``facts_extracted`` event, ``fact_id``, ``text_ref``, ``spans``); ``status``: ``reasked`` (asked again,
    #: not answered yet), ``answered`` (``answer``: the re-ask's own answer, kept as given), ``unanswered``
    #: (the «Hayır» stands; ``reason``: ``card_rejected``, ``finished_early``, ``safety_only``, ``left``,
    #: ``red``, ``end_check``, ``not_answered``, ``answered_otherwise``) or ``not_reasked`` (``reason``:
    #: ``red``, ``end_check``, ``not_question_phase``, ``not_own_answer``, ``on_screen``, ``waiting``,
    #: ``history``); ``current``, the answer now. Staff only; never triage, never shown to the patient.
    #: Left out of the serialised state when empty (a visit with no such words is serialised as before).
    retold_flags: list[dict[str, Any]] = []
    #: C-FLOW v1.0.1 (``onvizit_protocols.handover``), proxy visits only: on the ``handover`` screen the due
    #: patient-only items and the screen's signed texts (``item_ids``, ``text_tr``, ``accept_tr``,
    #: ``decline_tr``); on ``handover_return`` its text (``text_tr``); ``state``: None (not yet), ``open``
    #: (with the patient), ``declined`` or ``returned``; ``unasked``: the items the relative declined to hand
    #: over. Left out of the serialised state when None (every patient visit).
    handover: dict[str, Any] | None = None
    #: C-FLOW v1.0.1 (``onvizit_protocols.harm_words``): each ``harm_words_told`` the visit kept, in order:
    #: ``item_id``, ``table``, ``text_ref`` (the vaulted words, for the staff «Dikkat» line), ``rule_id``,
    #: ``label_tr`` (the item's signed label, from its own pack) and ``seq``. Staff data; left out of the
    #: serialised state when empty.
    harm_words: list[dict[str, Any]] = []

    @model_serializer(mode="wrap")
    def _omit_empty_retold(self, handler: SerializerFunctionWrapHandler) -> Any:
        out = handler(self)
        if isinstance(out, dict) and not out.get("retold_flags"):
            out.pop("retold_flags", None)
        if isinstance(out, dict) and out.get("handover") is None:
            out.pop("handover", None)
        if isinstance(out, dict) and not out.get("harm_words"):
            out.pop("harm_words", None)
        return out


_GATES: dict[str, frozenset[str]] = {}


_FLAG_MODULE_GATES: dict[str, frozenset[str]] = {}


def _flag_module_gates(pack: CompiledPack) -> frozenset[str]:
    """MED-DIRECTOR (kit 3f.1, #271): the items (any kind) a trigger that opens a red-flag question reads
    ("Başınızı çarptınız mı?" opens the head-injury flags). Issue #438's deferral of a told item whose
    module a "no" shut never applies to them: the flags behind them would never be asked."""
    cached = _FLAG_MODULE_GATES.get(pack.hash)
    if cached is not None:
        return cached
    found: set[str] = set()
    for trigger in pack.triggers:
        opened = set(trigger.activate_items) | {
            i for i, item in pack.items.items() if item.module in trigger.activate_modules
        }
        # Pack revision 47: a flag asked only while its gate is answered "yes" (ANSWERED_GATE_ONLY) never
        # keeps its opener ahead of a "no" that shut the gate (a told cp_trigger after a denied chest pain).
        if any(pack.items[i].red_flag and i not in ANSWERED_GATE_ONLY for i in opened if i in pack.items):
            found |= _predicate_items(trigger.when)
    result = frozenset(i for i in found if i in pack.items)
    _FLAG_MODULE_GATES[pack.hash] = result
    return result


def red_flag_gates(pack: CompiledPack) -> frozenset[str]:
    """The yes/no items whose "yes" opens a red-flag question (kardiyoloji's chest pain opens the chest-pain
    red flags). One the story told and the patient then denied (site round 5, "Göğsümde sıkışma oluyor ama
    şimdi yok", then "Hayır") is a note in the doctor's öykü, never a staff line nor a change to severity
    (owner decision 161; decision 148's staff line is for red flags only)."""
    cached = _GATES.get(pack.hash)
    if cached is not None:
        return cached
    gates: set[str] = set()
    for trigger in pack.triggers:
        opened = set(trigger.activate_items) | {
            i for i, item in pack.items.items() if item.module in trigger.activate_modules
        }
        if any(pack.items[i].red_flag for i in opened if i in pack.items):
            read = _predicate_items(trigger.when)
            gates |= {
                i
                for i in read
                if i in pack.items and pack.items[i].kind == "yes_no" and not pack.is_derived(i)
            }
    found = frozenset(gates)
    _GATES[pack.hash] = found
    return found


#: The pack sections of the patient's current complaint (``Item.section``). History, medicines and the
#: warning-sign background questions (a pregnancy, diabetes, dialysis, sickle cell, a recent chemotherapy)
#: are the patient's background, not a symptom they denied.
COMPLAINT_SECTIONS = frozenset({"complaint", "details"})
#: C-MED gate rulings: the answer sources that are the patient's own, for re-asking (``_retold_open``) and
#: for the staff line (``answered_otherwise``) alike, one set so the two always agree. Every source the booth
#: writes is own (patient or companion; proxy = patient): their answer (a list's «hiçbiri» included), a told
#: card they confirmed or edited on the confirm screen (``narrative_edit``), and a summary edit
#: (``summary_edited``: the summary screen, a correction, the parent check, the premise check). Not own
#: (``not_own_answer``): any source not written from the booth, today only the appointment's value
#: (``IdentityVerified``, flow 2).
RETOLD_OWN_SOURCES = frozenset({"answer", "narrative", "narrative_edit", "edit"})


def retold_gates(pack: CompiledPack) -> frozenset[str]:
    """C-MED re-ask ruling (medical gate): the red-flag gates (:func:`red_flag_gates`) that are re-asked when
    the patient's words state them after a «Hayır»: complaint gates only, by the pack's own section
    classification (:data:`COMPLAINT_SECTIONS`). A history item (the pregnancy above all) keeps its own path
    and is never asked again from words."""
    return frozenset(i for i in red_flag_gates(pack) if pack.items[i].section in COMPLAINT_SECTIONS)


def retold_target(pack: CompiledPack, item_id: str) -> bool:
    """C-MED re-ask ruling: may this item's «Hayır» be retold at all: a yes/no red flag or red-flag gate
    (:func:`red_flag_gates`). Only a red flag or a complaint gate (:func:`retold_gates`) is asked again; a
    history gate's words are kept as data (reason ``history``). One rule for the booth's reader and the
    engine (:func:`retold_candidate`)."""
    item = pack.items.get(item_id)
    return item is not None and item.kind == "yes_no" and (item.red_flag or item_id in red_flag_gates(pack))


def retold_candidate(pack: CompiledPack, item_id: str, answer: Any, kept: Collection[str]) -> bool:
    """C-MED re-ask ruling: the booth reads a reply's words for this item, and the engine keeps them, only
    when it is a :func:`retold_target` answered «Hayır» whose words were not kept before (``kept``, the
    items of ``retold_flags``). The one shared check: a fact the booth writes is one the engine takes."""
    return (
        retold_target(pack, item_id)
        and item_id not in kept
        and isinstance(answer, Mapping)
        and answer.get("value") == "no"
    )


#: The slot of a signed staff line naming the answers left unknown ("Yanıtlanmadı: {yanitlar}").
UNKNOWN_SLOT = "{yanitlar}"


#: The events a patient's turn begins with (one booth request may append more after it: the next
#: question, a covered item, a plan merge); the panel's "before" is the state just before the latest.
PANEL_TURN_EVENTS = frozenset(
    {"narrative_submitted", "narrative_finished", "answer_recorded", "fact_decided", "summary_edited"}
)


@dataclass
class _Fact:
    item_id: str
    value: Any
    spans: list[dict[str, int]]
    text_ref: str
    voice: bool
    status: str = "pending"
    origin: str = "narrative"
    #: Later story facts for the same item folded into this one (their spans stay evidence).
    parts: list[_Fact] = field(default_factory=list)
    #: The folded facts disagreed with each other (shown to the patient as one fact to check).
    conflict: bool = False
    #: An implied fact (``_IMPLICATIONS``): the history item whose answer stated it. Rejecting the fact
    #: takes the condition out of that answer (sim review r4, R4-C1).
    source_item: str | None = None
    #: That answer's evidence when it stated the fact (a later, different answer is left alone).
    source_evidence: list[dict[str, str]] = field(default_factory=list)
    #: Derived values the same story clause states (pack revision 7, A4a): ``(item_id, value)``,
    #: recorded with the fact's evidence only when the patient confirms it.
    related: list[tuple[str, Any]] = field(default_factory=list)
    #: The duration the first story clause stated, kept for the told display only once a later turn
    #: disagreed (sim review r8 F9): "Birkaç hafta önce (2 hafta önce)" with the conflict flag; never
    #: recorded on confirm (A4a: ``related`` is then empty).
    shown_related: list[tuple[str, Any]] = field(default_factory=list)
    #: Sim review r12 M4: a reply fact that adds to an answered free-text list (``Fact.appends``): the
    #: whole new list, recorded over the answer only when the patient confirms it.
    appends: bool = False
    #: Told by the model's late reading of a story turn (``facts_extracted`` ``origin: "late"``, R6-M1).
    late: bool = False
    #: Finding 13: the part of a two-part red flag the story told alone (``Fact.told_part``).
    told_part: str | None = None
    #: C-MED re-ask ruling (draft, held for the owner): a red flag "yes" a later reply stated over the
    #: patient's earlier «Hayır» (``Fact.retold``, :meth:`SessionEngine._flag_retold`).
    retold: bool = False


#: Item kinds a reply fact may add to (``Fact.appends``): a free-text list (sim review r12 M4) and, sim
#: review r14 m4, a multi-choice answer (an option the reply named only in part, checked at the end).
_APPENDABLE = frozenset({"free_text", "multi_choice"})


@dataclass
class _Acc:
    language: str = "tr"
    booked: str | None = None
    consent: bool = False
    scopes: list[str] = field(default_factory=list)
    department: str | None = None
    mode: str = "typed"
    #: RB-47: who answers (None: nobody chose) and every change, in order.
    answerer: str | None = None
    answerer_log: list[dict[str, Any]] = field(default_factory=list)
    #: C-FLOW v1.0.1 (``onvizit_protocols.handover``): None, ``open``, ``declined`` or ``returned``; the
    #: items handed over (or declined).
    handover: str | None = None
    handover_items: tuple[str, ...] = ()
    #: The patient-only items the ``handover`` screen carries now (set by ``_derive``; empty: none due).
    handover_due: tuple[str, ...] = ()
    #: Patient-only items that became due after the handover was settled (declined or returned): never put
    #: on the relative's screen; the staff read the unasked line for each (``handover.unasked_lines``). In
    #: an en/ar/ru visit (no signed handover screen) the patient-only items asked as in v1.0.0.
    handover_late: list[str] = field(default_factory=list)
    #: C-FLOW v1.0.1 (``harm_words``): item → the ``harm_words_told`` that stated it (first only).
    harm_told: dict[str, dict[str, Any]] = field(default_factory=dict)
    #: The pack whose signed script the latched RED shows when the visit's pack has none (``RED_OF``).
    red_pack: str | None = None
    narrative_ref: str | None = None
    narrative_voice: bool = False
    narrative_done: bool = False
    narrative_turns: int = 0
    narrative_submitted: int = 0
    narrative_max_turns: int = _LEGACY_NARRATIVE_TURNS
    narrative_time_cap_s: int | None = None
    narrative_started_at: datetime | None = None
    narrative_close_requested: bool = False
    narrative_close_reason: str | None = None
    narrative_closed: str | None = None
    #: Sim review r13 M6: when the story closed (event time) and whether it was reopened once.
    narrative_closed_at: datetime | None = None
    narrative_reopened: bool = False
    #: RB-22: the follow prompts the story turns answered (``narrative_submitted.follow_prompt``).
    follow_asked: set[int] = field(default_factory=set)
    #: Owner decision 111: the follow prompts the story was opened again for, and the one it is open for.
    follow_reopened: set[int] = field(default_factory=set)
    follow_open: int | None = None
    extraction_done: bool = False
    open_presentation: str | None = None
    facts: dict[str, _Fact] = field(default_factory=dict)
    review: list[Any] = field(default_factory=list)
    answers: dict[str, dict[str, Any]] = field(default_factory=dict)
    skipped: list[str] = field(default_factory=list)
    not_understood: dict[str, int] = field(default_factory=dict)
    planner_added: list[str] = field(default_factory=list)
    presented: list[dict[str, str]] = field(default_factory=list)
    questions_answered: int = 0
    finish_early: bool = False
    #: Pack revision 33 (signed, owner decision 160; on-site sim item 6): the patient declined to talk; only
    #: red flags are asked.
    safety_only: bool = False
    red: tuple[str, str] | None = None
    progress_max: float = 0.0
    #: The question count's estimated total as shown once the questions began (sim review r9 m5: "37 →
    #: 27" jumps; r15 m6: never down, up by at most ``_TOTAL_STEP`` per question); None before.
    total_shown: int | None = None
    #: Sim review r15 m6: questions answered or skipped when ``total_shown`` last moved.
    total_done: int = 0
    approved: set[str] = field(default_factory=set)
    readback_id: str | None = None
    signed_id: str | None = None
    research_done: bool = False
    closed: bool = False
    first_at: datetime | None = None
    last_at: datetime | None = None
    # AI waits (GPU cold start at the opening narrative): closed intervals and an open one.
    waits: list[tuple[datetime, datetime]] = field(default_factory=list)
    wait_started_at: datetime | None = None
    #: Sim review r23 (time caps): when the first story turn queued for the model while the GPU warms
    #: (``FactsExtracted.queued``) was read; the time limits pause from then until the story closes or
    #: the model's late read arrives (the span then joins ``waits``).
    queue_started_at: datetime | None = None
    stop_at: datetime | None = None
    last_seq: int = 0
    rejected: list[dict[str, Any]] = field(default_factory=list)
    frontier_stop: bool = False
    final_check: bool = False
    waived: dict[str, list[str]] = field(default_factory=dict)
    #: Told items put to the patient now (``told_check_requested``, pack revision 11): asked as a check.
    early_checks: set[str] = field(default_factory=set)
    #: Finding 12 (C-MED ruling (c)): items answered "no" that a later reply stated, put once again as a
    #: check («Hamile olduğunuzu söylediniz…»); once per visit.
    restated: set[str] = field(default_factory=set)
    #: Owner bug 2026-12-26: the pregnancy facts set aside when the sex became "erkek" (checked again when it
    #: is corrected to a woman's).
    male_retracted: set[str] = field(default_factory=set)
    #: The department's items never put to a man (:func:`sex_gate.pregnancy_items`).
    male_items: frozenset[str] = frozenset()
    red_at: datetime | None = None
    red_seq: int | None = None
    core_slots: list[list[str]] | None = None
    core_max: int = 0
    core_started_at: datetime | None = None
    core_asked: list[str] = field(default_factory=list)
    core_closed: str | None = None
    #: Pack revision 20 (sign-off item 6, ``red_core_started.closing_item``): the open closing question.
    core_closing: str | None = None
    #: Pack revision 21 (``red_core_started.closing_beyond_max``): the closing question may follow the
    #: last slot question as one question beyond ``core_max``.
    core_closing_extra: bool = False
    #: Pack revision 20 (sign-off item 5, ``red_core_started.told_open_slots``).
    core_told_open: frozenset[str] = frozenset()
    #: Pack revision 20 (sign-off item 7, ``narrative_submitted.informant``): a relative types.
    proxy: bool = False
    #: Sim review r12 M8 (``red_core_started.skip_told``): list items passed over while told.
    core_skip_told: frozenset[str] = frozenset()
    #: Sim review r20 (``red_core_started.skip_listed``): a yes/no passed over once its list is answered.
    core_skip_listed: dict[str, str] = field(default_factory=dict)
    #: Items passed over as not applicable (``AnswerRecorded.not_applicable``) → the denied premise item
    #: (None: the pack has none). A "yes" recorded for that premise puts the item back in the questions.
    premise_skips: dict[str, str | None] = field(default_factory=dict)
    flow: int = 1
    #: Flow 2: RED rule id → when it first held (``EngineState.red_marks``).
    red_marks: dict[str, dict[str, Any]] = field(default_factory=dict)
    #: Flow 2: unknown-red-flag rule id → when it first held (``EngineState.unknown_marks``).
    unknown_marks: dict[str, dict[str, Any]] = field(default_factory=dict)
    #: Told red flag answered "no" → when (``EngineState.told_denied_marks``).
    told_denied_marks: dict[str, dict[str, Any]] = field(default_factory=dict)
    #: Told red-flag gate answered "no" → when (``EngineState.told_denied_gate_marks``).
    told_denied_gate_marks: dict[str, dict[str, Any]] = field(default_factory=dict)
    #: Owner decision 203: item → how its fact was confirmed (``EngineState.confirmed_facts``).
    confirmed: dict[str, dict[str, Any]] = field(default_factory=dict)
    #: C-MED re-ask ruling (draft, held for the owner): red flag → its taken-back «Hayır» and the reply
    #: words that told it (``EngineState.retold_flags``). Once per flag.
    retold: dict[str, dict[str, Any]] = field(default_factory=dict)
    #: C-MED re-ask ruling: items whose current answer is a list's denial (``AnswerRecorded.list_denied``),
    #: not the patient's answer to the item's own question. Never projected.
    list_denied: set[str] = field(default_factory=set)
    story_decision: tuple[str, str] | None = None


def premise_skip_allowed(
    pack: CompiledPack,
    item_id: str,
    premise_item: str | None,
    answers: Mapping[str, Any],
    told: Mapping[str, Any],
    gone: bool = False,
) -> bool:
    """May ``item_id`` be passed over as not applicable because the patient denied its premise
    (``AnswerRecorded.not_applicable``)? Never once ``premise_item`` was answered "yes" (the patient's
    confirmed answer stands; the question is asked). A red flag, or an item a RED rule reads, only when
    a trigger that reads ``premise_item`` is what opens it and the premise is answered or told "no"
    (P6: a red flag whose opening condition is that symptom); any other item always. Pure, so the API
    tells the booth the same as the engine decides (P15).

    ``gone`` (sim review r27 D1, ``AnswerRecorded.premise_gone``): the patient answered Vela's check of
    that "yes" (decision 105) "yes, not now" on a red-flag question, where the earlier yes stays for the
    red flags: an item that is no red flag and no RED-rule input is then passed over all the same."""
    item = pack.items.get(item_id)
    if item is None or item.derived_from is not None:
        return False
    if premise_item is not None and (premise_item not in pack.items or premise_item == item_id):
        return False
    strict = item.red_flag or any(item_id in _predicate_items(r.when) for r in pack.red_rules)
    if premise_item is not None and answers.get(premise_item) == "yes":
        return gone and not strict
    if not strict:
        return True
    if premise_item is None or "no" not in (answers.get(premise_item), told.get(premise_item)):
        return False
    return any(
        premise_item in _predicate_items(t.when)
        and ((item.module is not None and item.module in t.activate_modules) or item_id in t.activate_items)
        for t in pack.triggers
    )


def _paused(acc: _Acc, start: datetime | None, end: datetime | None) -> float:
    """Seconds of AI wait between ``start`` and ``end`` (event times only, P15)."""
    if start is None or end is None:
        return 0.0
    spans = [*acc.waits, *([(acc.wait_started_at, end)] if acc.wait_started_at is not None else [])]
    if acc.queue_started_at is not None:
        spans.append((acc.queue_started_at, end))  # sim review r23: story turns queued for the model
    # A queued span and an AI wait never overlap (a turn is queued only with no wait open).
    return sum(max(0.0, (min(b, end) - max(a, start)).total_seconds()) for a, b in spans)


def _active_s(acc: _Acc, start: datetime | None, end: datetime | None) -> float:
    """Seconds from ``start`` to ``end`` that count against the time limits (AI waits and the time story
    turns sat queued for the warming model excluded)."""
    if start is None or end is None:
        return 0.0
    return (end - start).total_seconds() - _paused(acc, start, end)


def _listed(acc: _Acc, item_id: str | None) -> bool:
    """Sim review r20: ``item_id`` (a list item) is answered with entries: a value that is no "unknown"
    and no "none"."""
    if item_id is None or item_id not in acc.answers:
        return False
    value = acc.answers[item_id].get("value")
    return value not in (None, "", "unknown", "none", "hicbiri", [])


def _iso(t: datetime | None) -> str | None:
    return None if t is None else t.isoformat().replace("+00:00", "Z")


def _special(v: Any) -> bool:
    """``unknown`` or ``not_understood`` (never a list or a number)."""
    return isinstance(v, str) and v in _SPECIAL


def _is_number(v: Any) -> bool:
    return isinstance(v, int | float) and not isinstance(v, bool) and math.isfinite(v)


# Owner report 2026-12 (wrong topic lead-in): sections whose items all follow up one topic, so a told
# fact in the section may name the follow-up's subject. Only ``pain``: every item in it is about the
# patient's pain. ``history`` and ``medications`` are generic (diabetes and the atopy question sit side
# by side); ``complaint``, ``details`` and ``warning_signs`` mix different symptoms in one pack
# (noroloji: vision change, seizure and dizziness; the universal bleeding screen beside a told chest
# pain); ``abrupt`` holds one item that already has its module. A real follow-up of those is reached
# by its module or by the trigger that opened it.
_TOPICAL_SECTIONS = frozenset({"pain"})
#: The common questions that describe the chief complaint itself (when it started, how severe it is):
#: they follow up a told chief complaint, whatever its words ("Ana şikâyet hakkında …").
_CHIEF_COMPLAINT = "chief_complaint"
_COMPLAINT_FOLLOW_UPS = frozenset({"onset", "severity", "severity_peak"})


#: Replays kept to resume from (issue 15, the 10-kiosk load test): one per open session, with room to spare.
RESUME_KEEP = 256


@dataclass
class _Resume:
    """Where a replay of a log ended, before its projection: resumed by a replay of the same log plus newer
    events (the next answer appends one or two), so a turn derives only its new events. ``turn`` and
    ``before`` are the last panel turn among those events and the panel's snapshot just before it;
    ``token`` what the packs were (a reloaded pack starts again from the first event)."""

    acc: _Acc
    frontier: Frontier | None
    turn: int | None
    before: dict[str, Any] | None
    token: tuple[Any, ...]


def _event_digests(raw: Sequence[Mapping[str, Any]]) -> list[bytes]:
    """The digest of each prefix of the log: event ``i``'s whole content chained onto the digest before it."""
    out: list[bytes] = []
    last = b""
    for e in raw:
        body = json.dumps(e, sort_keys=True, separators=(",", ":"), default=str).encode()
        last = hashlib.blake2b(last + body, digest_size=16).digest()
        out.append(last)
    return out


#: Owner finding 13: the onset numbers, one asked at most (:meth:`SessionEngine._waived`). Never red flags
#: and never read by a RED rule (``test_flow_owner_3f2``).
ONSET_NUMBERS = ("onset_amount", "onset_days_count", "onset_weeks_count", "onset_months_count")
#: Kit 3f.2e: the separate onset count questions, never asked (:meth:`SessionEngine._waived`).
ONSET_COUNT_QUESTIONS = ("onset_days_count", "onset_weeks_count", "onset_months_count")
#: Pack revision 43 (dahiliye, owner approval 2026-12-24, SIGNOFF.md row 43): the urine screen and the items a
#: told or answered "yes" of which skips it (:meth:`SessionEngine._waived`). The screen is no red flag and no
#: RED-rule input (checked in ``test_urine_screen``); the red flag ``low_urine`` is never one of them.
URINE_SCREEN = ("urine_change_screen", ("polyuria", "urination_change", "nocturia"))


class SessionEngine:
    """Stateless engine over a :class:`PackRegistry`; all state lives in the event log.

    A replay is a pure function of the log (P15). To keep a turn's cost flat as a visit grows (each event
    derives the frontier again), the end of a replay is remembered by the digest of the events it read,
    and a later replay of the same events plus newer ones carries on from there with a copy of it. The
    answer is the same as from the first event (``tests/test_engine_resume.py``)."""

    def __init__(self, registry: PackRegistry) -> None:
        self.registry = registry
        self._urgent_cache: dict[str, frozenset[str]] = {}
        self._resumes: OrderedDict[bytes, _Resume] = OrderedDict()

    def _token(self, acc: _Acc) -> tuple[Any, ...]:
        """What a resumed replay depends on besides the log: the session's pack, its ask-direct list and
        the ``TOLD_DENIED_RED`` switch (a RED it decided is latched in the snapshot)."""
        if acc.department is None or not self.registry.has(acc.department):
            return (acc.department,)
        pack = self.registry.pack(acc.department)
        direct = getattr(self.registry, "ask_direct", None)
        extra = direct(pack.department_code) if callable(direct) else frozenset()
        return (acc.department, pack.hash, tuple(sorted(extra)), TOLD_DENIED_RED)

    def _resume(self, digests: Sequence[bytes]) -> tuple[int, _Resume | None]:
        for k in range(len(digests), 0, -1):
            found = self._resumes.get(digests[k - 1])
            if found is None:
                continue
            if found.token != self._token(found.acc):
                del self._resumes[digests[k - 1]]
                return 0, None
            self._resumes.move_to_end(digests[k - 1])
            return k, found
        return 0, None

    def _remember(
        self,
        digest: bytes,
        acc: _Acc,
        frontier: Frontier | None,
        turn: int | None,
        before: dict[str, Any] | None,
    ) -> None:
        kept = (copy.deepcopy(acc), copy.deepcopy(frontier), copy.deepcopy(before))
        self._resumes[digest] = _Resume(kept[0], kept[1], turn, kept[2], self._token(acc))
        self._resumes.move_to_end(digest)
        while len(self._resumes) > RESUME_KEEP:
            self._resumes.popitem(last=False)

    def urgent_items(self, pack: CompiledPack) -> frozenset[str]:
        """Items a mention never defers: they are asked directly, first. Red flags (P6, P9), items a
        RED rule reads (P10: pediatri's fever and age under 3 months), items whose trigger opens
        a red-flag question (so that question is not held back until the end check) and the approved
        RB-22 ask-direct list (``content/overlays/open_prompts_tr.yaml``)."""
        direct = getattr(self.registry, "ask_direct", None)
        # RB-22: the approved ask-direct list (pregnancy, allergies, a blood thinner) joins them.
        extra = direct(pack.department_code) if callable(direct) else frozenset()
        cache_key = f"{pack.hash}:{','.join(sorted(extra))}"
        cached = self._urgent_cache.get(cache_key)
        if cached is not None:
            return cached
        urgent = {i for i, item in pack.items.items() if item.red_flag}
        for rule in pack.red_rules:
            urgent |= _predicate_items(rule.when)
        for trigger in pack.triggers:
            opened = set(trigger.activate_items) | {
                i for i, item in pack.items.items() if item.module in trigger.activate_modules
            }
            if any(pack.items[i].red_flag for i in opened):
                urgent |= _predicate_items(trigger.when)
        result = frozenset(i for i in urgent | extra if i in pack.items)
        self._urgent_cache[cache_key] = result
        return result

    # ----------------------------------------------------------------- validation helpers
    def _localized(self, department: str, language: str) -> LocalizedPack:
        """Patient texts in the session language; Turkish if that language is not (or no longer)
        complete. Only text changes: rules and triage never read it."""
        try:
            return self.registry.localized(department, language)
        except KeyError:
            return self.registry.localized(department, "tr")

    def _video_key_tr(
        self, pack: CompiledPack, item_id: str, text_key: str, answerer: str, red_core: bool
    ) -> str | None:
        """The Turkish clip key of the wording asked in another language (decision A: its line video), or None
        when the Turkish wording cannot be picked."""
        try:
            tr = self.registry.localized(pack.department_code, "tr")
            worded = select_wording(
                tr,
                item_id,
                text_key,
                answerer,
                getattr(self.registry, "answerer_wordings", EMPTY_WORDINGS),
                red_core=red_core,
            )
        except (KeyError, ValueError):
            return None
        return worded.sha256

    def _pack(self, state: EngineState) -> CompiledPack:
        if state.department is None:
            raise ValueError("session has no department yet")
        return self.registry.pack(state.department)

    @staticmethod
    def _value_ok(pack: CompiledPack, item_id: str, value: Any) -> bool:
        item = pack.items.get(item_id)
        if item is None or value == "not_understood":
            return False
        if value == "unknown":
            return item.allow_unknown
        if item.kind == "yes_no":
            return isinstance(value, str) and value in {"yes", "no"}
        codes = {o.code for o in item.options}
        if item.kind == "single_choice":
            return isinstance(value, str) and value in codes
        if item.kind == "multi_choice":
            # Sim review r9 (M4): "Hiçbiri" (none) with any other option is no answer at all.
            return (
                isinstance(value, list)
                and bool(value)
                and len(set(value)) == len(value)
                and all(isinstance(v, str) and v in codes for v in value)
                and not (len(value) > 1 and any(v in _NONE_CODES for v in value))
            )
        if item.kind == "free_text":
            return isinstance(value, str) and 0 < len(value.strip()) and len(value) <= _FREE_TEXT_MAX
        if not _is_number(value) or (item.kind == "scale" and not isinstance(value, int)):
            return False
        return (item.min is None or value >= item.min) and (item.max is None or value <= item.max)

    def validate_answer(self, state: EngineState, item_id: str, value: Any) -> bool:
        """Whether ``value`` is a valid answer for ``item_id`` (``not_understood`` is always valid)."""
        if state.department is None:
            return False
        pack = self.registry.pack(state.department)
        return item_id in pack.items and (value == "not_understood" or self._value_ok(pack, item_id, value))

    # ----------------------------------------------------------------- replay
    def replay(self, events: Sequence[Mapping[str, Any]]) -> EngineState:
        pairs = sorted(((ev.parse_event(e), e) for e in events), key=lambda p: p[0].seq)
        parsed = [p for p, _ in pairs]
        digests = _event_digests([raw for _, raw in pairs])
        turn = max((i for i, e in enumerate(parsed) if e.type in PANEL_TURN_EVENTS), default=None)
        start, resumed = self._resume(digests)
        if resumed is not None and turn is not None and turn < start and resumed.turn != turn:
            start, resumed = 0, None
        acc = copy.deepcopy(resumed.acc) if resumed else _Acc()
        frontier: Frontier | None = copy.deepcopy(resumed.frontier) if resumed else None
        before: dict[str, Any] | None = None
        if resumed is not None and turn is not None and turn < start:
            # The last panel turn was among the events resumed: its snapshot was taken then.
            before = copy.deepcopy(resumed.before)
        for i in range(start, len(parsed)):
            e = parsed[i]
            if i == turn:
                before = self._panel_snapshot(acc, frontier)
            acc.first_at = acc.first_at or e.at
            acc.last_at = e.at
            acc.last_seq = e.seq
            self._apply(acc, e)
            frontier = self._derive(acc)
        if digests and start < len(parsed):
            self._remember(digests[-1], acc, frontier, turn, before)
        if before is not None:
            old = before.pop("answers")
            before["changed"] = {
                k: v for k, v in old.items() if k in acc.answers and acc.answers[k]["value"] != v
            }
        return self._project(acc, frontier, before)

    def question_for(self, events: Sequence[Mapping[str, Any]], item_id: str) -> dict[str, Any]:
        """One item of the session's pack as the booth would ask it at the end of this log (wording,
        clip, told check), whether or not it is the question on screen. A function of the log (P15);
        nothing is recorded. Pack revision 20 (sign-off item 7): the way to see which signed wording
        (the question, a variant, the relative's) a session gives an item."""
        acc = _Acc()
        frontier: Frontier | None = None
        for e in sorted((ev.parse_event(e) for e in events), key=lambda e: e.seq):
            acc.first_at = acc.first_at or e.at
            acc.last_at = e.at
            acc.last_seq = e.seq
            self._apply(acc, e)
            frontier = self._derive(acc)
        if acc.department is None or frontier is None:
            raise ValueError("session has no department yet")
        pack = self.registry.pack(acc.department)
        if item_id not in pack.items:
            raise KeyError(item_id)
        return self._question(acc, pack, frontier, item_id)

    def _panel_snapshot(self, acc: _Acc, frontier: Frontier | None) -> dict[str, Any] | None:
        """The panel's plan just before a patient turn (``EngineState.panel_before``); None before a
        department or on RED (no panel)."""
        if acc.department is None or frontier is None or acc.red is not None:
            return None
        pack = self.registry.pack(acc.department)
        told = set(acc.answers) | set(acc.skipped) | {acc.facts[f].item_id for f in self._pending(acc)}
        planned = set(self._panel_upcoming(acc, pack, frontier)) | {
            acc.facts[f].item_id for f in self._pending(acc)
        }
        # C-FLOW v1.0.1 (onvizit_protocols.handover): never a patient-only item in a proxy visit's panel.
        private = PATIENT_ONLY_ITEMS if acc.proxy else frozenset()
        return {
            "planned": [i for i in pack.item_order if i in planned and i not in private],
            "told": [i for i in pack.item_order if i in told and i not in private],
            "answers": {k: v["value"] for k, v in acc.answers.items() if k not in private},
        }

    def _reject(self, acc: _Acc, e: Any, reason: str) -> None:
        acc.rejected.append({"seq": e.seq, "reason": reason})

    @staticmethod
    def _drop_fact(acc: _Acc, e: Any, index: int, reason: str, related: list[int] | None = None) -> None:
        """One fact of a ``facts_extracted`` event refused (site walkthrough 2026-12-22): the rest of the
        event stands. ``fact`` is the fact's position in the event's ``facts``; ``related`` (with
        ``related_dropped``) the positions of its refused derived values, the fact itself standing. The
        API leaves such facts out of the event it stores (``BoothService.append``), so one bad fact never
        costs the turn's other facts."""
        entry: dict[str, Any] = {"seq": e.seq, "reason": reason, "fact": index}
        if related is not None:
            entry["related"] = related
        acc.rejected.append(entry)

    def _sex_gate_drop(
        self, acc: _Acc, pack: CompiledPack, e: Any, index: int, f: Any, ref: str | None = None
    ) -> bool:
        """Owner bug of 2026-12-26 (:mod:`sex_gate`): a told fact refused because of the sex. The sex the
        appointment service gave is never re-read from words ("kızım", a misread "hamileyim"), and a man's
        pregnancy facts open nothing: their staff line (a derived staff-only value the API attached, the
        patient's words) is recorded and the fact dropped. True when dropped."""
        if f.item_id == SEX_ITEM and acc.answers.get(SEX_ITEM, {}).get("source") == "appointment":
            self._drop_fact(acc, e, index, "appointment_sex")
            return True
        if not is_male(acc.answers) or f.item_id not in pregnancy_items(pack):
            return False
        staff = [
            (r.item_id, r.value)
            for r in getattr(f, "related", None) or ()
            if r.item_id in pack.items and pack.items[r.item_id].staff_only
        ]
        if staff:
            ref = ref or getattr(e, "text_ref", None) or "reply"
            evidence = [{"kind": "narrative_span", "ref": f"{ref}#{s.start}-{s.end}"} for s in f.spans]
            for item_id, value in staff:
                self._record(acc, item_id, value, evidence, "narrative")
            # Not refused (C-MED, pregnancy API tests on d69d20c81): the API stores only the facts the engine
            # does not refuse, so a refusal lost his staff line at the booth. The fact opens nothing.
            return True
        self._drop_fact(acc, e, index, "male_patient")
        return True

    def _record(
        self, acc: _Acc, item_id: str, value: Any, evidence: list[dict[str, str]], source: str
    ) -> None:
        if acc.department is not None:
            # A new answer to a source item makes the values derived from the old one stale; the
            # caller records the new answer's own related values afterwards.
            for derived in self.registry.pack(acc.department).derived_items(item_id):
                acc.answers.pop(derived, None)
        acc.answers[item_id] = {"value": value, "source": source, "evidence": evidence}
        acc.list_denied.discard(item_id)
        if acc.answerer is not None:
            # RB-47: an answer keeps who gave it (absent in every session with no answerer chosen).
            acc.answers[item_id]["by"] = acc.answerer
        if acc.handover == "open" and item_id in acc.handover_items and source == "answer":
            # C-FLOW v1.0.1: the patient answered on the device the relative handed over.
            acc.answers[item_id]["by"] = PATIENT_DIRECT
        for fact in acc.facts.values():
            if fact.item_id == item_id and fact.status == "pending":
                fact.status = "superseded"
        if item_id == SEX_ITEM and acc.department is not None:
            excluded = pregnancy_items(self.registry.pack(acc.department))
            if value == "erkek":
                # Owner bug 2026-12-26: a man's pregnancy facts are never checked nor answered, and an answer
                # given before the sex was known (a corrected sex) is no longer his record.
                for fid, fact in acc.facts.items():
                    if fact.item_id in excluded and fact.status == "pending":
                        fact.status = "retracted"
                        acc.male_retracted.add(fid)
                for other in excluded:
                    acc.answers.pop(other, None)
            else:
                # The sex corrected to a woman's: what was set aside for a man is checked again.
                for fid in acc.male_retracted:
                    if acc.facts[fid].status == "retracted":
                        acc.facts[fid].status = "pending"
                acc.male_retracted.clear()
        if item_id in acc.skipped:
            acc.skipped.remove(item_id)
        acc.premise_skips.pop(item_id, None)
        if value == "yes":
            # The premise is confirmed after all: what was passed over as not applicable is asked.
            for skipped, premise in list(acc.premise_skips.items()):
                if premise == item_id:
                    del acc.premise_skips[skipped]
                    if skipped in acc.skipped:
                        acc.skipped.remove(skipped)
        acc.not_understood.pop(item_id, None)

    def _span_evidence(self, fact: _Fact) -> list[dict[str, str]]:
        if fact.origin == "implied":
            # Sim review r10 m3: shown as implied, never as the patient's own answer to the item.
            return [{"kind": "implied", "ref": fact.text_ref}]  # the answer that stated it
        out: list[dict[str, str]] = []
        for part in [fact, *fact.parts]:
            # Sim review r19 m10: words of a reply to another question are a reply span, not the story.
            kind = (
                "audio_segment"
                if part.voice
                else "reply_span"
                if part.origin == "reply"
                else "narrative_span"
            )
            out += [{"kind": kind, "ref": f"{part.text_ref}#{s['start']}-{s['end']}"} for s in part.spans]
        return out

    @staticmethod
    def _fold_fact(pack: CompiledPack, head: _Fact, new: _Fact) -> None:
        """Fold a later story fact into the pending ``head`` fact of the same item, so the patient
        checks one fact per item (sim review C1/M1). Deterministic, from the log only (P15):

        - free text: the fragments are joined in the order told (", "), up to the free-text limit;
        - yes/no: a "yes" told in any turn wins ("şimdi ağrı yok" never undoes an earlier yes);
        - multi choice: the union in the order told ("none" dropped once a real option is named);
        - single choice, number, scale: the first value told stays;
        - a definite value always replaces "unknown".

        Values that disagree mark the fact as a conflict. Nothing reaches triage until the patient
        confirms (P2)."""
        item = pack.items[head.item_id]
        old, value = head.value, new.value
        merged: Any = old
        if old == "unknown":
            merged = value
        elif value == "unknown" or value == old:
            merged = old
        elif item.kind == "free_text":
            if isinstance(old, str) and isinstance(value, str) and value.strip() not in old:
                sep = " " if old.rstrip()[-1:] in {".", ",", ";", "!", "?"} else ", "
                joined = f"{old.rstrip()}{sep}{value.strip()}"
                merged = joined if len(joined) <= _FREE_TEXT_MAX else old
        elif item.kind == "yes_no":
            merged = "yes" if "yes" in (old, value) else old
            head.conflict = True
        elif item.kind == "multi_choice" and isinstance(old, list) and isinstance(value, list):
            union = list(dict.fromkeys([*old, *value]))
            real = [c for c in union if c not in _NONE_CODES]
            merged = real or union
            head.conflict = head.conflict or (bool(real) and len(real) < len(union))
        else:
            head.conflict = True
        if old == "unknown":
            head.related = list(new.related)
        elif value not in (old, "unknown") or (new.related and new.related != head.related):
            # Another turn gave a different start (or a different duration): the stated duration is
            # no longer one the patient can confirm with this fact (pack revision 7, A4a). The told
            # display keeps the amount the first clause said (sim review r8 F9).
            head.shown_related = head.shown_related or list(head.related)
            head.related = []
        head.value = merged
        if head.told_part and new.told_part != head.told_part:
            # Finding 13: another turn told the item whole (or another part): the check no longer states one
            # part only.
            head.told_part = None
        head.parts.append(new)
        new.status = "merged"

    def _apply(self, acc: _Acc, e: Any) -> None:  # one branch per event type
        pack = self.registry.pack(acc.department) if acc.department else None
        needs_pack = isinstance(
            e,
            ev.FactsExtracted
            | ev.FactDecided
            | ev.QuestionPresented
            | ev.AnswerRecorded
            | ev.ItemCovered
            | ev.AnswersRetracted
            | ev.PlanMerged
            | ev.SummaryEdited
            | ev.RedCoreStarted
            | ev.IdentityVerified,
        )
        if needs_pack and pack is None:
            self._reject(acc, e, "no_department")
            return
        if isinstance(e, ev.AnswerRecorded | ev.FactDecided | ev.SummaryEdited | ev.AnswersRetracted):
            # The story the patient decided on was written from the answers as they stood then.
            acc.story_decision = None
        match e:
            case ev.SessionStarted():
                acc.booked, acc.language, acc.flow = e.department_booked, e.language, e.flow
            case ev.IdentityVerified():
                assert pack is not None
                if acc.flow != 2:
                    self._reject(acc, e, "not_flow_2")
                    return
                for item_id, value in (("age_years", e.age_years), ("sex", e.sex)):
                    if value is None or item_id not in pack.items or item_id in acc.answers:
                        continue
                    if self._value_ok(pack, item_id, value):
                        self._record(
                            acc, item_id, value, [{"kind": "answer", "ref": f"event:{e.seq}"}], "appointment"
                        )
                    elif item_id not in acc.skipped:
                        # Outside what this pack takes (an adult booked into a child clinic): the
                        # appointment still gave it, so its question is passed over, never asked.
                        acc.skipped.append(item_id)
            case ev.HandoverAccepted() | ev.HandoverDeclined():
                # C-FLOW v1.0.1 (onvizit_protocols.handover): only on the handover screen, for the items it
                # carries; once per visit.
                if not acc.proxy or acc.handover is not None or tuple(e.item_ids) != acc.handover_due:
                    self._reject(acc, e, "handover_not_due")
                elif isinstance(e, ev.HandoverAccepted):
                    acc.handover, acc.handover_items = "open", tuple(e.item_ids)
                else:
                    acc.handover, acc.handover_items = "declined", tuple(e.item_ids)
                    # Unanswered, never RED, never asked on the device again: the staff ask face to face.
                    acc.skipped.extend(i for i in e.item_ids if i not in acc.skipped and i not in acc.answers)
            case ev.HarmWordsTold():
                # C-FLOW v1.0.1 (onvizit_protocols.harm_words): the relative's table while a relative holds
                # the device (a proxy visit not handed over, or the parent answering in a child pack), the
                # patient's own otherwise; one event per item (the first). Verifier finding (addendum 6):
                # a matched harm statement is NEVER dropped. When the logged table disagrees with the
                # engine's reading of who holds the device it is latched all the same (the RED of the item
                # is the same whichever table matched) and marked ``informant_mismatch`` for the audit; a
                # rejection here would be a 409 at the booth and the RED would be lost with the turn.
                relative = (acc.proxy and acc.handover != "open") or acc.answerer == "parent"
                if acc.department is None:
                    self._reject(acc, e, "harm_words_informant")
                elif e.item_id in acc.harm_told:
                    self._reject(acc, e, "harm_words_repeat")
                else:
                    acc.harm_told[e.item_id] = {
                        "table": e.table,
                        "text_ref": e.text_ref,
                        "seq": e.seq,
                        "at": e.at,
                    }
                    if (e.table == "proxy_selfharm") != relative:
                        acc.harm_told[e.item_id]["informant_mismatch"] = True
            case ev.HandoverReturned():
                if acc.handover != "open" or any(
                    i not in acc.answers and i not in acc.skipped for i in acc.handover_items
                ):
                    self._reject(acc, e, "handover_not_open")
                else:
                    acc.handover = "returned"
            case ev.StoryDecided():
                if acc.flow != 2 or not (acc.extraction_done and acc.frontier_stop) or self._pending(acc):
                    self._reject(acc, e, "story_not_ready")
                else:
                    acc.story_decision = (e.decision, e.story_sha256)
            case ev.ConsentGiven():
                if "care" in e.scopes:
                    acc.consent, acc.scopes = True, list(e.scopes)
                else:
                    self._reject(acc, e, "care_scope_missing")
            case ev.DepartmentSet():
                code = self.registry.resolve(e.code)
                if acc.narrative_done:
                    self._reject(acc, e, "department_locked")
                elif code is None:
                    self._reject(acc, e, "unknown_department")
                else:
                    acc.department = code
                    acc.male_items = pregnancy_items(self.registry.pack(code))
            case ev.ModeSet():
                if e.mode in _MODES:
                    acc.mode = e.mode
                else:
                    self._reject(acc, e, "invalid_mode")
            case ev.AnswererSet():
                # Only in a child pack (pack metadata): an adult visit has one answerer, the patient.
                if pack is None or not child_pack(pack):
                    self._reject(acc, e, "answerer_not_applicable")
                elif acc.answerer != e.answerer:
                    acc.answerer = e.answerer
                    acc.answerer_log.append({"answerer": e.answerer, "reason": e.reason, "seq": e.seq})
            case ev.NarrativeSubmitted():
                if acc.narrative_closed is not None:
                    self._reject(acc, e, "narrative_closed")
                    return
                if not acc.narrative_done:
                    acc.narrative_started_at = e.at
                    acc.narrative_max_turns = e.max_turns or _LEGACY_NARRATIVE_TURNS
                    acc.narrative_time_cap_s = e.time_cap_s
                acc.narrative_done = True
                acc.narrative_submitted += 1
                acc.narrative_ref, acc.narrative_voice = e.text_ref, e.source == "voice"
                acc.proxy = acc.proxy or e.informant == "proxy"
                if e.follow_prompt is not None:
                    acc.follow_asked.add(e.follow_prompt)
            case ev.NarrativeFinished():
                if acc.narrative_closed is not None:
                    self._reject(acc, e, "narrative_closed")
                else:
                    acc.narrative_close_requested = True
                    acc.narrative_close_reason = acc.narrative_close_reason or e.reason
                    self._maybe_close_narrative(acc, e.at, e.reason)
            case ev.NarrativeReopened():
                self._reopen_narrative(acc, e)
            case ev.FactsExtracted():
                assert pack is not None
                if e.origin == "implied":
                    self._rule_facts(acc, pack, e)
                    return
                if e.origin == "reply":
                    self._reply_facts(acc, pack, e)
                    return
                if e.origin == "late":
                    self._late_facts(acc, pack, e)
                    return
                if acc.narrative_closed is not None:
                    self._reject(acc, e, "narrative_closed")
                    return
                acc.narrative_turns += 1
                if e.queued and acc.wait_started_at is None and acc.queue_started_at is None:
                    # Sim review r23: the turn waits for the warming model; the time limits pause.
                    acc.queue_started_at = e.at
                acc.review.extend(e.yellow_review)
                ref = e.text_ref or acc.narrative_ref or "narrative"
                voice = acc.narrative_voice if e.source is None else e.source == "voice"
                for n, f in enumerate(e.facts):
                    if self._sex_gate_drop(acc, pack, e, n, f, ref):
                        continue
                    if pack.is_derived(f.item_id):
                        self._drop_fact(acc, e, n, "derived_item")  # filled only from an answer's words
                    elif f.item_id in RED_CORE_ONLY_ITEMS or f.item_id in ASKED_ONLY_ITEMS:
                        # Pack revision 20 (sign-off item 6): answered in the RED core only, never told.
                        # Pack revision 47: asked directly only.
                        self._drop_fact(acc, e, n, "fact_dropped")
                    elif acc.proxy and f.item_id in PATIENT_ONLY_ITEMS:
                        # C-FLOW v1.0.1 (handover): a relative's words never tell a patient-only item (no
                        # told card, check or re-ask on the relative's screens); the patient is asked.
                        self._drop_fact(acc, e, n, "patient_only")
                    elif f.item_id in pack.items and self._value_ok(pack, f.item_id, f.value):
                        spans = [{"start": s.start, "end": s.end} for s in f.spans]
                        fact = _Fact(f.item_id, f.value, spans, ref, voice, told_part=f.told_part)
                        fact.related = self._story_related(acc, pack, e, n, f)
                        head = next(
                            (
                                h
                                for h in acc.facts.values()
                                if h.item_id == f.item_id
                                and h.status == "pending"
                                and h.origin == "narrative"
                            ),
                            None,
                        )
                        if f.replaces:
                            self._supersede(acc, f.item_id)
                            head = None
                        acc.facts[f.fact_id] = fact
                        if head is not None:
                            self._fold_fact(pack, head, fact)
                    else:
                        self._drop_fact(acc, e, n, "fact_dropped")
                self._maybe_close_narrative(acc, e.at, "patient_done")
            case ev.FactDecided():
                assert pack is not None
                fact = acc.facts.get(e.fact_id)
                if fact is not None and fact.status in _SETTLED:
                    # Decided through another fact or answer (e.g. earlier in the same batch, which
                    # the patient UI sends for every fact it listed): recorded, changes nothing.
                    return
                if fact is None or fact.status != "pending":
                    self._reject(acc, e, "unknown_fact")
                    return
                if acc.extraction_done and acc.frontier_stop:
                    acc.final_check = True  # the end check (not a decision right after the narrative)
                if fact.origin == ANSWER_CHECK and e.decision in ("reject", "confirm"):
                    # Sim review r13 M4: the end check of an answer read from words. A confirm keeps
                    # the answer as recorded; a reject takes it back, so its question is asked again
                    # (once: no new check is added after the end check began).
                    fact.status = "confirmed" if e.decision == "confirm" else "rejected"
                    if e.decision == "confirm":
                        self._mark_confirmed(acc, fact.item_id, fact.value, "end_check", e.seq)
                    if e.decision == "reject" and fact.item_id in acc.answers:
                        del acc.answers[fact.item_id]
                        self._drop_orphaned_follow_ups(acc, {fact.item_id})
                    return
                if e.decision == "reject":
                    fact.status = "rejected"
                    self._retract_source(acc, fact, f"event:{e.seq}")
                    if fact.value == "yes" and acc.answers.get(fact.item_id, {}).get("value") != "yes":
                        self._drop_child_list(acc, fact.item_id)
                elif e.decision == "confirm":
                    fact.status = "confirmed"
                    self._mark_confirmed(acc, fact.item_id, fact.value, "end_check", e.seq)
                    evidence = self._span_evidence(fact)
                    before = acc.answers.get(fact.item_id) if fact.appends else None
                    if before is not None:
                        # Sim review r12 M4: the longer list keeps the answer's own evidence and source.
                        evidence = [*before["evidence"], *evidence]
                        self._record(acc, fact.item_id, fact.value, evidence, before["source"])
                    else:
                        self._record(acc, fact.item_id, fact.value, evidence, "narrative")
                    # The duration the same story clause stated, confirmed with it (A4a).
                    for item_id, value in fact.related:
                        self._record(acc, item_id, value, list(evidence), "narrative")
                    self._implied_facts(acc, pack, fact.item_id, fact.value, f"event:{e.seq}")
                    if e.related:
                        # Pack revision 16 (sign-off item 13, sim review r18 C6): the derived markers of
                        # a told list the patient confirmed (a blood thinner in the confirmed medicines),
                        # read by the booth from the confirmed words, like an answer's.
                        self._related_values(acc, pack, fact.item_id, e, list(evidence), "narrative")
                        return
                elif self._value_ok(pack, fact.item_id, e.value):
                    fact.status = "edited"
                    self._mark_confirmed(acc, fact.item_id, e.value, "end_check", e.seq)
                    evidence = [*self._span_evidence(fact), {"kind": "answer", "ref": f"event:{e.seq}"}]
                    if e.note is not None:
                        evidence.append({"kind": "note", "ref": e.note})
                    self._record(acc, fact.item_id, e.value, evidence, "narrative_edit")
                    if fact.value == "yes" and e.value != "yes":
                        self._drop_child_list(acc, fact.item_id)  # sim review r16 M4
                    self._implied_facts(acc, pack, fact.item_id, e.value, f"event:{e.seq}")
                    if e.value != "unknown":
                        # The edit's own words, read like an answer's ("2 ay önce" → unit, amount).
                        self._related_values(acc, pack, fact.item_id, e, evidence, "narrative_edit")
                        return
                else:
                    self._reject(acc, e, "invalid_value")
                if e.related:
                    self._reject(acc, e, "related_dropped")
            case ev.QuestionPresented():
                assert pack is not None
                if e.item_id in pack.items and is_male(acc.answers) and e.item_id in pregnancy_items(pack):
                    self._reject(acc, e, "male_patient")  # owner bug 2026-12-26: never put to a man
                elif e.item_id in pack.items:
                    acc.presented.append({"item_id": e.item_id, "chosen_by": e.chosen_by})
                    acc.open_presentation = e.item_id
                else:
                    self._reject(acc, e, "unknown_item")
            case ev.AnswerRecorded():
                assert pack is not None
                if is_male(acc.answers) and e.item_id in pregnancy_items(pack):
                    self._reject(acc, e, "male_patient")  # owner bug 2026-12-26: never answered for a man
                    return
                self._answer(acc, pack, e)
            case ev.ItemCovered():
                assert pack is not None
                self._cover(acc, pack, e)
            case ev.AnswersRetracted():
                assert pack is not None
                self._retract(acc, pack, e)
            case ev.PlanMerged():
                assert pack is not None
                already = frozenset(acc.planner_added) | frozenset(acc.answers) | frozenset(acc.skipped)
                acc.planner_added += apply_plan(pack, already, e.added)
            case ev.FinishEarlyRequested():
                acc.finish_early = True
                if e.reason == DECLINED_REASON:
                    acc.safety_only = True
            case ev.ToldCheckRequested():
                if (
                    pack is not None
                    and e.item_id in pack.items
                    and any(f.item_id == e.item_id and f.status == "pending" for f in acc.facts.values())
                ):
                    acc.early_checks.add(e.item_id)
                else:
                    self._reject(acc, e, "not_pending")
            case ev.SummaryEdited():
                assert pack is not None
                if is_male(acc.answers) and e.item_id in pregnancy_items(pack):
                    self._reject(acc, e, "male_patient")  # owner bug 2026-12-26: never recorded for a man
                elif self._value_ok(pack, e.item_id, e.value):
                    self._record(
                        acc, e.item_id, e.value, [{"kind": "answer", "ref": f"event:{e.seq}"}], "edit"
                    )
                    acc.approved.discard(pack.items[e.item_id].section)
                else:
                    self._reject(acc, e, "invalid_value")
            case ev.SummaryApproved():
                acc.approved |= (
                    {s.id for s in pack.sections}
                    if pack and e.section_ids == "all"
                    else set(e.section_ids)
                    if isinstance(e.section_ids, list)
                    else set()
                )
            case ev.ReadbackRecorded():
                acc.readback_id = e.recording_id
            case ev.Signed():
                acc.signed_id = e.signed_document_id
            case ev.ResearchConsented():
                acc.research_done = True
            case ev.SessionClosed():
                acc.closed = True
            case ev.AiWaitStarted():
                if acc.wait_started_at is None:
                    acc.wait_started_at = e.at
            case ev.AiWaitEnded():
                if acc.wait_started_at is not None:
                    acc.waits.append((acc.wait_started_at, e.at))
                    acc.wait_started_at = None
                    if e.queued and acc.narrative_closed is None and acc.queue_started_at is None:
                        # Sim review r23: the turns told in the wait stay queued for the warming model.
                        acc.queue_started_at = e.at
                    self._maybe_close_narrative(acc, e.at, "patient_done")
            case ev.RedCoreStarted():
                assert pack is not None
                if acc.red is None or acc.closed:
                    self._reject(acc, e, "not_red")
                elif acc.core_slots is not None:
                    self._reject(acc, e, "red_core_started")
                else:
                    # Only the pack's own items, never a red flag (no further red-flag screening) nor
                    # a derived item (filled only from an answer's words). Sim review r23 M6: but the
                    # red flags the event names (``flag_slots``: the acute picture of the RED itself).
                    items = pack.items
                    flags = set(e.flag_slots)
                    slots = [
                        [
                            i
                            for i in dict.fromkeys(slot)
                            if i in items
                            and (not items[i].red_flag or i in flags)
                            and items[i].derived_from is None
                        ]
                        for slot in e.slots
                    ]
                    acc.core_slots = [slot for slot in slots if slot]
                    acc.core_max = e.max_questions
                    acc.core_skip_told = frozenset(e.skip_told)
                    acc.core_skip_listed = dict(e.skip_listed)
                    acc.core_started_at = e.at
                    acc.core_told_open = frozenset(
                        i for i in e.told_open_slots if i in items and not items[i].red_flag
                    )
                    closing = items.get(e.closing_item) if e.closing_item is not None else None
                    if (
                        closing is not None
                        and closing.id in RED_CORE_ONLY_ITEMS
                        and closing.kind == "free_text"
                        and not closing.red_flag
                        and closing.derived_from is None
                    ):
                        acc.core_closing = closing.id
                        acc.core_closing_extra = e.closing_beyond_max
            case ev.RedCoreEnded():
                if acc.core_slots is None:
                    self._reject(acc, e, "red_core_not_started")
                elif acc.core_closed is None and self._core_item(acc) is not None:
                    acc.core_closed = e.reason
                # Once ended or done, a later end (a staff takeover after "stop") is a recorded no-op.

    def _answer(self, acc: _Acc, pack: CompiledPack, e: ev.AnswerRecorded) -> None:
        item = pack.items.get(e.item_id)
        if item is None:
            self._reject(acc, e, "unknown_item")
            return
        retold = acc.retold.get(e.item_id)
        if (
            retold is not None
            and retold["status"] == "reasked"
            and acc.open_presentation == e.item_id
            and e.value != "not_understood"
            and not e.skipped
            and e.list_denied is None
        ):
            # C-MED re-ask ruling: the patient answered the re-ask itself, put on screen after the take-back
            # (no other answer that reappears for the item: a list's denial of its parent, a confirmed told
            # fact, counts as the re-ask's answer).
            retold["answered_seq"] = e.seq
        if acc.open_presentation == e.item_id and e.value != "not_understood":
            # Fatigue counts questions actually asked: an answer to the open presentation. Items
            # filled from the narrative or a reply never count. "not_understood" is no answer: the
            # item stays presented and is asked again with its clarify text (sim review r4, R4-M1).
            # Pack revision 12 (sim review r11b M1/C3): an item put as a check of a fact the patient
            # already told (a pending fact for it) is a check, not a new question: it does not use up
            # the question budget or the fatigue cap.
            if not any(f.item_id == e.item_id and f.status == "pending" for f in acc.facts.values()):
                acc.questions_answered += 1
            acc.open_presentation = None
        # The RED core question on screen, answered or skipped, counts against the core budget.
        core = e.value != "not_understood" and e.item_id == self._core_item(acc)
        if e.skipped and e.not_applicable:
            answers = {k: v["value"] for k, v in acc.answers.items()}
            if e.item_id in acc.answers or not premise_skip_allowed(
                pack, e.item_id, e.premise_item, answers, self._told_values(acc), e.premise_gone
            ):
                self._reject(acc, e, "skip_not_allowed")
            elif e.item_id not in acc.skipped:
                acc.skipped.append(e.item_id)
                acc.premise_skips[e.item_id] = e.premise_item
                if core:
                    acc.core_asked.append(e.item_id)
        elif e.not_applicable:
            self._reject(acc, e, "invalid_value")
        elif e.skipped:
            if item.allow_skip and not item.red_flag:
                if e.item_id not in acc.answers and e.item_id not in acc.skipped:
                    acc.skipped.append(e.item_id)
                if core:
                    acc.core_asked.append(e.item_id)
            else:
                self._reject(acc, e, "skip_not_allowed")
        elif e.value == "not_understood":
            acc.not_understood[e.item_id] = acc.not_understood.get(e.item_id, 0) + 1
        elif self._value_ok(pack, e.item_id, e.value):
            evidence = [{"kind": "answer", "ref": f"event:{e.seq}"}]
            if e.note is not None and e.value != "unknown":
                evidence.append({"kind": "note", "ref": e.note})
            was_yes = self._said_yes(acc, e.item_id)
            # Owner decision 203: the answer is the told value a pending told fact of the item holds (the
            # question put as the told check, "Evet"; or a told red flag asked again as itself).
            told = self._told_same(acc, e.item_id, e.value)
            # C-SIM verify-5 finding 13 (C-MED ruling): a check of the part the story told («… 20
            # dakikadan uzun sürdüğünü söylediniz. Dinlenirken mi başladı?») states that part and asks the
            # rest; whatever the answer, the told part stands, recorded from the story's own words (its
            # derived values). Every answer to it, a corrected one too: recording the item again clears its
            # derived values (verifier D1), so the told part is recorded again from the story's fact.
            parted = next(
                (f for f in acc.facts.values() if f.item_id == e.item_id and f.told_part and f.related),
                None,
            )
            self._record(acc, e.item_id, e.value, evidence, "answer")
            if parted is not None:
                for item_id, value in parted.related:
                    self._record(acc, item_id, value, self._span_evidence(parted), "narrative")
                if parted.told_part == "restated":
                    self._drop_orphaned_follow_ups(acc, {e.item_id})
                    if e.value != "yes":
                        # Verifier (criterion 4): what the same reply told under the pregnancy ("26 haftalık")
                        # is set aside on a «Hayır» or «Bilmiyorum»: never checked next to a pregnancy denied.
                        self._set_aside_told_under(acc, self.registry.pack(acc.department), parted)
            if e.list_denied is not None:
                acc.list_denied.add(e.item_id)  # C-MED re-ask ruling: a list's denial, not this question's
            if was_yes and e.value != "yes":
                self._drop_child_list(acc, e.item_id)
            if told:
                self._mark_confirmed(acc, e.item_id, e.value, "told_check", e.seq)
            if (
                e.check
                and not (told and not e.uncertain)
                and not (acc.proxy and e.item_id in PATIENT_ONLY_ITEMS)
            ):
                # Owner decision 203: a told value the patient has just confirmed at its check is not put
                # to them again in the end check; a hedged reply ("evet galiba") still is. C-FLOW v1.0.1:
                # never a patient-only answer in a proxy visit's end check (the relative holds the device).
                self._answer_check(acc, e)
            if core:
                acc.core_asked.append(e.item_id)
            self._implied_facts(acc, pack, e.item_id, e.value, f"event:{e.seq}", negatives=not e.unsure)
            if e.value != "unknown":
                self._related_values(acc, pack, e.item_id, e, evidence, "answer")
                return
        else:
            self._reject(acc, e, "invalid_value")
        if e.related:
            self._reject(acc, e, "related_dropped")

    @staticmethod
    def _said_yes(acc: _Acc, item_id: str) -> bool:
        """Sim review r16 M4: ``item_id`` (a list's parent) was answered "yes" or told "yes" (a fact
        pending, confirmed, edited or rejected) before this answer."""
        if item_id not in _LIST_OF_PARENT:
            return False
        if acc.answers.get(item_id, {}).get("value") == "yes":
            return True
        return any(
            f.item_id == item_id
            and f.value == "yes"
            and f.status in ("pending", "confirmed", "edited", "rejected")
            for f in acc.facts.values()
        )

    @staticmethod
    def _drop_child_list(acc: _Acc, item_id: str) -> None:
        """Sim review r16 M4: the parent ``item_id`` is no longer "yes": its list's answer is removed and
        its pending facts set aside (``retracted``), so neither reaches the summary or the end check. From
        the log only (P15)."""
        child = _LIST_OF_PARENT.get(item_id)
        if child is None:
            return
        acc.answers.pop(child, None)
        if child in acc.skipped:
            acc.skipped.remove(child)
        for f in acc.facts.values():
            if f.item_id == child and f.status == "pending":
                f.status = "retracted"

    @staticmethod
    def _told_same(acc: _Acc, item_id: str, value: Any) -> bool:
        """Owner decision 203: a pending told fact of ``item_id`` (never an answer's own end-check copy)
        holds exactly ``value``, so an answer with it confirms that told fact."""
        if _special(value):
            return False
        return any(
            f.item_id == item_id
            and f.status == "pending"
            and f.origin != ANSWER_CHECK
            and not f.conflict
            and _same_value(f.value, value)
            for f in acc.facts.values()
        )

    @staticmethod
    def _mark_confirmed(
        acc: _Acc, item_id: str, value: Any, path: str, seq: int, by: str | None = None
    ) -> None:
        """Owner decision 203: the patient confirmed ``item_id`` = ``value`` through ``path``. The first
        confirmation of a fact stays; a different value is a new fact."""
        old = acc.confirmed.get(item_id)
        if old is not None and _same_value(old["value"], value):
            return
        acc.confirmed[item_id] = {"value": value, "path": path, "seq": seq}
        if by is not None:
            acc.confirmed[item_id]["by"] = by

    def _settle_restated(self, acc: _Acc, pack: CompiledPack, seq: int) -> None:
        """Owner decision 203: a pending told fact that a fact the patient has already confirmed or
        answered states (:func:`restated_by`: the told "Baş" among the pain sites once "Başınız ağrıyor
        mu?" is "Evet"; the told "Bel" once the orthopaedic "where" is "Bel") is not put to them again:
        it is confirmed through that confirmation, its record citing the told words as at the end check.
        Never a red flag, an item a RED or YELLOW rule reads (triage never reads a restated fact, as
        decision 117's rule for derivations), a derived item, a conflict or an answer's own end-check
        copy; never once the end check began (one card, one confirmation), after RED or at the end. From
        the log only (P15)."""
        if acc.final_check or acc.red is not None or acc.closed:
            return
        stated = {
            item: answer["value"]
            for item, answer in acc.answers.items()
            if answer.get("source") in _PATIENT_SOURCES and not _special(answer["value"])
        }
        if not stated:
            return
        inputs = triage_inputs(pack)
        for fact in list(acc.facts.values()):
            item = pack.items.get(fact.item_id)
            if (
                fact.status != "pending"
                or item is None
                or item.red_flag
                or fact.item_id in inputs
                or item.derived_from is not None
                or fact.origin == ANSWER_CHECK
                or fact.conflict
                or fact.item_id in acc.answers
                or _special(fact.value)
            ):
                continue
            by = restated_by(fact.item_id, fact.value, stated)
            if by is None:
                continue
            fact.status = "confirmed"
            evidence = self._span_evidence(fact)
            self._record(acc, fact.item_id, fact.value, evidence, "narrative")
            for item_id, value in fact.related:
                self._record(acc, item_id, value, list(evidence), "narrative")
            self._mark_confirmed(acc, fact.item_id, fact.value, "restated", seq, by=by)
            self._implied_facts(acc, pack, fact.item_id, fact.value, f"restated:{seq}:{fact.item_id}")

    @staticmethod
    def _answer_check(acc: _Acc, e: ev.AnswerRecorded) -> None:
        """Sim review r13 M4: an answer read from the patient's words with a check (``check``) also waits
        in the end check, as a pending fact of the same value (origin ``answer_check``), so a wrong
        reading confirmed inline can still be corrected. Never once the end check began (at most one
        extra pass), after RED or for "unknown"; an earlier check of the same item steps aside."""
        if acc.final_check or acc.red is not None or acc.closed or _special(e.value):
            return
        for old in acc.facts.values():
            if old.item_id == e.item_id and old.status == "pending" and old.origin == ANSWER_CHECK:
                old.status = "superseded"
        acc.facts[f"check:event:{e.seq}"] = _Fact(
            e.item_id, e.value, [], f"event:{e.seq}", False, origin=ANSWER_CHECK
        )

    def _implied_facts(
        self, acc: _Acc, pack: CompiledPack, source_item: str, value: Any, ref: str, negatives: bool = True
    ) -> None:
        """A confirmed history answer → pending facts for the yes/no items it states
        (``_IMPLICATIONS``): "yes" for each named condition, "no" for every target on "none" (none at all
        when ``negatives`` is False: the "Hiçbiri" was said with not knowing, ``AnswerRecorded.unsure``,
        sim review r6 R6-M5; those items are asked). A
        pending fact for the same item is superseded (a different "yes" is flagged as a conflict);
        an answered, skipped or red-flag item is left alone, and nothing is added once the end check
        has begun (at most one extra pass). Fact ids come from the event (``ref``), so replay is
        stable (P15)."""
        table = _IMPLICATIONS.get(source_item)
        if not table or not isinstance(value, list) or acc.final_check:
            return
        codes = [c for c in value if isinstance(c, str)]
        implied: dict[str, str] = {}
        if any(c in _NONE_CODES for c in codes):
            if not negatives:
                return
            implied = dict.fromkeys(dict.fromkeys(table.values()), "no")
        else:
            implied = {table[c]: "yes" for c in codes if c in table}
        for target, answer in implied.items():
            item = pack.items.get(target)
            if (
                item is None
                or item.kind != "yes_no"
                or item.red_flag
                or item.derived_from is not None
                or target in acc.answers
                or target in acc.skipped
            ):
                continue
            fact = _Fact(target, answer, [], ref, False, origin="implied", source_item=source_item)
            fact.source_evidence = list(acc.answers.get(source_item, {}).get("evidence", []))
            for old in acc.facts.values():
                if old.item_id == target and old.status == "pending":
                    old.status = "superseded"
                    fact.conflict = fact.conflict or (old.value == "yes" and answer != "yes")
            acc.facts[f"implied:{ref}:{target}"] = fact

    def _retract_source(self, acc: _Acc, fact: _Fact, ref: str) -> None:
        """The patient rejected an implied fact: the history answer that stated it no longer may (sim
        review r4, R4-C1: "Diyabet: Hayır" beside "Önceki sağlık durumları: Şeker hastalığı"). A
        rejected "yes" takes its condition out of the answer, kept with the rejection as evidence; a
        rejected "no" takes "Hiçbiri" out. An answer left empty is removed, so its question is asked
        again (once: no implied fact is added after the end check began). From the log only (P15)."""
        source = fact.source_item
        table = _IMPLICATIONS.get(source) if source is not None else None
        answer = acc.answers.get(source) if source is not None else None
        if table is None or answer is None or not isinstance(answer["value"], list):
            return
        if answer["evidence"][: len(fact.source_evidence)] != fact.source_evidence:
            return  # the answer was replaced since; the new one did not imply this fact
        value = answer["value"]
        if fact.value == "yes":
            kept = [c for c in value if table.get(c) != fact.item_id]
        else:
            kept = [c for c in value if c not in _NONE_CODES]
        if kept == value:
            return
        if kept:
            evidence = [*answer["evidence"], {"kind": "answer", "ref": ref}]
            acc.answers[source] = {"value": kept, "source": answer["source"], "evidence": evidence}
        else:
            del acc.answers[source]
        self._drop_orphaned_follow_ups(acc, {source, fact.item_id})

    def _drop_orphaned_follow_ups(self, acc: _Acc, changed: set[str]) -> None:
        """Pack revision 11: a follow-up module opened by the condition the patient just took back (e.g.
        "Şeker hastalığı için kullanılan" after rejecting diabetes) no longer applies; its answers are
        removed so the summary never holds both (P7). Only modules whose opening trigger reads one of
        ``changed`` and that no confirmed answer opens any more. From the log only (P15)."""
        if acc.department is None:
            return
        pack = self.registry.pack(acc.department)
        opened_by_changed = {
            m for t in pack.triggers if _predicate_items(t.when) & changed for m in t.activate_modules
        }
        if not opened_by_changed:
            return
        modules, items = active_modules(pack, {k: v["value"] for k, v in acc.answers.items()})
        for item_id in [i for i in acc.answers if i in pack.items]:
            module = pack.items[item_id].module
            if module in opened_by_changed and module not in modules and item_id not in items:
                del acc.answers[item_id]

    def _retract(self, acc: _Acc, pack: CompiledPack, e: ev.AnswersRetracted) -> None:
        """Sim review r14 M3/M4: the items a pain gate alone opened, taken back once the gate is no
        longer "yes" (``answers_retracted``): each answer removed and each pending fact set aside
        (``retracted``), so neither reaches the summary or the end check (P7). Checked again here from
        the log (P15): the gate not "yes" (answered or pending), each item one the gate's module alone
        opened and nothing opens now, never a red flag (P6); an item that fails is left as it is."""
        from .told_derivations import gate_retractions

        if acc.red is not None:
            self._reject(acc, e, "after_red")
            return
        state = {
            "answers": acc.answers,
            "pending_confirmations": [
                {"item_id": f.item_id, "value": f.value} for f in acc.facts.values() if f.status == "pending"
            ],
        }
        allowed = set(gate_retractions(pack, state, e.gate))
        wanted = [i for i in e.item_ids if i in allowed]
        if not wanted:
            self._reject(acc, e, "nothing_to_retract")
            return
        for item_id in wanted:
            acc.answers.pop(item_id, None)
            for f in acc.facts.values():
                if f.item_id == item_id and f.status == "pending":
                    f.status = "retracted"
        acc.early_checks.difference_update(wanted)

    def _known(self, acc: _Acc, item_id: str) -> bool:
        """The patient answered the item with a definite value, or told it (a pending fact)."""
        answer = acc.answers.get(item_id)
        if answer is not None:
            return not _special(answer["value"])
        return any(
            f.item_id == item_id and f.status == "pending" and not _special(f.value)
            for f in acc.facts.values()
        )

    def _cover(self, acc: _Acc, pack: CompiledPack, e: ev.ItemCovered) -> None:
        """A signed decision-table ``covers`` rule: the item is not asked because the ``by`` items
        already hold the patient's answer in other words (sim review r3: M4, M5, m2). Never a red
        flag, a derived item or an item a RED/YELLOW rule reads (P6, P10: triage reads nothing a
        waiver removes); never an item that is answered, skipped, told or being asked."""
        item = pack.items.get(e.item_id)
        triage_inputs = {i for r in [*pack.red_rules, *pack.yellow_rules] for i in _predicate_items(r.when)}
        if item is None or any(b not in pack.items or b == e.item_id for b in e.by):
            self._reject(acc, e, "unknown_item")
        elif item.red_flag or item.derived_from is not None or e.item_id in triage_inputs:
            self._reject(acc, e, "not_waivable")
        elif (
            e.item_id in acc.answers
            or e.item_id in acc.skipped
            or e.item_id == acc.open_presentation
            or any(f.item_id == e.item_id and f.status == "pending" for f in acc.facts.values())
        ):
            self._reject(acc, e, "item_covered")
        elif not all(self._known(acc, b) for b in e.by):
            self._reject(acc, e, "cover_unknown")
        else:
            acc.waived[e.item_id] = list(e.by)

    def _rule_facts(self, acc: _Acc, pack: CompiledPack, e: ev.FactsExtracted) -> None:
        """Facts an answered or told item states through a signed decision-table implication (the API reads
        the table and writes them, so replay never reads a table: P15): pending, origin "implied",
        checked at the end like #51's implied facts (P2). A told multi-choice value is joined with the
        pending fact of the same item ("Göğüs" added to the sites the story named)."""
        if not acc.extraction_done:
            self._reject(acc, e, "not_in_questions")
            return
        if acc.final_check:
            self._reject(acc, e, "final_check_started")
            return
        ref = e.text_ref or "implied"
        for n, f in enumerate(e.facts):
            item = pack.items.get(f.item_id)
            if item is None or not self._value_ok(pack, f.item_id, f.value) or _special(f.value):
                self._drop_fact(acc, e, n, "fact_dropped")
                continue
            if self._sex_gate_drop(acc, pack, e, n, f):
                continue
            head = next(
                (h for h in acc.facts.values() if h.item_id == f.item_id and h.status == "pending"), None
            )
            if item.derived_from is not None or item.red_flag:
                self._drop_fact(acc, e, n, "not_implied")
            elif f.item_id == acc.open_presentation:
                self._drop_fact(acc, e, n, "item_presented")
            elif f.item_id in acc.answers or f.item_id in acc.skipped or f.item_id in acc.waived:
                self._drop_fact(acc, e, n, "item_covered")
            elif f.fact_id in acc.facts:
                self._drop_fact(acc, e, n, "duplicate_fact")
            elif head is not None and item.kind != "multi_choice":
                self._drop_fact(acc, e, n, "item_pending")
            else:
                fact = _Fact(f.item_id, f.value, [], ref, False, origin="implied")
                acc.facts[f.fact_id] = fact
                if head is not None:
                    self._fold_fact(pack, head, fact)

    def _story_related(
        self, acc: _Acc, pack: CompiledPack, e: ev.FactsExtracted, index: int, f: ev.Fact
    ) -> list[tuple[str, Any]]:
        """Derived values a story fact carries (pack revision 7, A4a, README "Derived items"): only
        items derived from the fact's own item, with a valid, definite value. Anything else is
        dropped (``related_dropped``); the fact itself stands."""
        out: list[tuple[str, Any]] = []
        dropped: list[int] = []
        for k, r in enumerate(f.related):
            item = pack.items.get(r.item_id)
            if (
                item is None
                or f.item_id not in derived_sources(item)
                or _special(r.value)
                or not self._value_ok(pack, r.item_id, r.value)
            ):
                dropped.append(k)
            else:
                out.append((r.item_id, r.value))
        if dropped:
            self._drop_fact(acc, e, index, "related_dropped", related=dropped)
        return out

    def _related_values(
        self,
        acc: _Acc,
        pack: CompiledPack,
        source_item: str,
        e: ev.AnswerRecorded | ev.FactDecided,
        evidence: list[dict[str, str]],
        source: str,
    ) -> None:
        """Values of the answered (or edited) item's derived items, stated by the same words:
        recorded with that answer's evidence. Anything else is dropped."""
        dropped = False
        for r in e.related:
            item = pack.items.get(r.item_id)
            if (
                item is None
                or source_item not in derived_sources(item)
                or not self._value_ok(pack, r.item_id, r.value)
            ):
                dropped = True
            elif r.value in _SPECIAL:
                dropped = True
            else:
                self._record(acc, r.item_id, r.value, list(evidence), source)
        if dropped:
            self._reject(acc, e, "related_dropped")

    def _maybe_close_narrative(self, acc: _Acc, at: datetime, reason: str) -> None:
        """Close the narrative once every submitted turn is extracted and the patient is done, the
        signed turn limit is reached or the signed time limit has passed (event times only, P15)."""
        if acc.narrative_closed is not None or acc.narrative_turns < acc.narrative_submitted:
            return
        if acc.wait_started_at is not None:
            return  # waiting for the AI: the patient's turns are extracted once it ends
        started = acc.narrative_started_at or at
        cap = acc.narrative_time_cap_s
        if acc.narrative_close_requested:
            acc.narrative_closed = acc.narrative_close_reason or reason
        elif acc.narrative_turns >= acc.narrative_max_turns:
            acc.narrative_closed = "max_turns"
        elif cap is not None and _active_s(acc, started, at) >= cap:
            acc.narrative_closed = "time_cap"
        if acc.narrative_closed is not None:
            acc.extraction_done = True
            acc.narrative_closed_at = at
            self._end_queue(acc, at)

    @staticmethod
    def _end_queue(acc: _Acc, at: datetime) -> None:
        """Sim review r23: the pause for story turns queued for the warming model ends (the story closed
        or the model read them): the span joins the AI waits (event times only, P15)."""
        if acc.queue_started_at is not None:
            acc.waits.append((acc.queue_started_at, max(at, acc.queue_started_at)))
            acc.queue_started_at = None

    def _reopen_narrative(self, acc: _Acc, e: ev.NarrativeReopened) -> None:
        """Sim review r13 M6: the story closed by a told red flag opens again once that flag is answered
        "no", for the turns and the time it had left (the time spent on the questions does not count).
        Once per session; never after RED, once the end check began, or with no turn left."""
        if e.follow_prompt is not None:
            self._reopen_for_follow(acc, e)
            return
        if (
            acc.narrative_closed != "red_flag"
            or acc.narrative_reopened
            or acc.red is not None
            or acc.final_check
            or acc.closed
            or acc.narrative_turns >= acc.narrative_max_turns
        ):
            self._reject(acc, e, "narrative_not_reopenable")
            return
        started = acc.narrative_started_at
        if started is not None and acc.narrative_closed_at is not None:
            used = _active_s(acc, started, acc.narrative_closed_at)
            acc.narrative_started_at = e.at - timedelta(seconds=max(0.0, used))
        acc.narrative_reopened = True
        acc.narrative_closed = None
        acc.narrative_closed_at = None
        acc.narrative_close_requested = False
        acc.narrative_close_reason = None
        acc.extraction_done = False

    def _reopen_for_follow(self, acc: _Acc, e: ev.NarrativeReopened) -> None:
        """Owner decision 111: the story opens again for a follow prompt that waited for the red flags;
        once per prompt, never after RED, once the end check began or with no turn left."""
        n = e.follow_prompt
        if (
            acc.narrative_closed is None
            or acc.red is not None
            or acc.final_check
            or acc.closed
            or acc.narrative_turns >= acc.narrative_max_turns
            or n in acc.follow_reopened
            or n in acc.follow_asked
        ):
            self._reject(acc, e, "narrative_not_reopenable")
            return
        started = acc.narrative_started_at
        if started is not None and acc.narrative_closed_at is not None:
            used = _active_s(acc, started, acc.narrative_closed_at)
            acc.narrative_started_at = e.at - timedelta(seconds=max(0.0, used))
        acc.follow_reopened.add(n)  # type: ignore[arg-type]
        acc.follow_open = n
        acc.narrative_closed = None
        acc.narrative_closed_at = None
        acc.narrative_close_requested = False
        acc.narrative_close_reason = None
        acc.extraction_done = False

    def _reply_facts(self, acc: _Acc, pack: CompiledPack, e: ev.FactsExtracted) -> None:
        """Facts from a question-phase reply that mentioned other items: pending, not asked again."""
        if not acc.extraction_done:
            self._reject(acc, e, "not_in_questions")
            return
        if acc.final_check:
            # C-MED re-ask ruling: the words of an item answered «Hayır» are kept for staff; nothing is asked.
            if e.facts and all(f.retold for f in e.facts):
                for f in e.facts:
                    self._flag_retold(acc, pack, e, f, e.text_ref or "reply")
            else:
                self._reject(acc, e, "final_check_started")  # no new check after the end check
            return
        acc.review.extend(e.yellow_review)
        ref = e.text_ref or "reply"
        for n, f in enumerate(e.facts):
            item = pack.items.get(f.item_id)
            if item is None or not self._value_ok(pack, f.item_id, f.value):
                self._drop_fact(acc, e, n, "fact_dropped")
            elif self._sex_gate_drop(acc, pack, e, n, f):
                pass
            elif item.derived_from is not None:
                self._drop_fact(acc, e, n, "derived_item")  # filled only from an answer's own words
            elif f.item_id in RED_CORE_ONLY_ITEMS or f.item_id in ASKED_ONLY_ITEMS:
                # Pack revision 20 (sign-off item 6): answered in the RED core only, never told.
                # Pack revision 47: asked directly only.
                self._drop_fact(acc, e, n, "fact_dropped")
            elif acc.proxy and f.item_id in PATIENT_ONLY_ITEMS:
                # C-FLOW v1.0.1 (handover): a relative's words never tell a patient-only item (no told
                # card, check or re-ask on the relative's screens); the patient is asked on the device.
                self._drop_fact(acc, e, n, "patient_only")
            elif f.retold:
                # C-MED re-ask ruling: asked again, or the words kept for staff; a retold fact is never
                # refused (the booth's turn never fails on it): one the engine does not take is let go.
                self._flag_retold(acc, pack, e, f, ref)
            elif item.red_flag and not (f.flag_check and f.value == "yes"):
                self._drop_fact(acc, e, n, "red_flag_needs_question")  # P6/P9: asked directly
            elif f.item_id == acc.open_presentation:
                self._drop_fact(acc, e, n, "item_presented")
            elif f.told_part == "restated":
                self._restated(acc, pack, e, n, f, ref)
            elif f.appends and (item.kind not in _APPENDABLE or f.item_id not in acc.answers):
                self._drop_fact(acc, e, n, "nothing_to_append")
            elif not f.appends and (f.item_id in acc.answers or f.item_id in acc.skipped):
                self._drop_fact(acc, e, n, "item_covered")
            elif f.fact_id in acc.facts:
                self._drop_fact(acc, e, n, "duplicate_fact")
            else:
                spans = [{"start": s.start, "end": s.end} for s in f.spans]
                voice = e.source == "voice"
                if f.replaces or f.appends:
                    self._supersede(acc, f.item_id)
                acc.facts[f.fact_id] = _Fact(
                    f.item_id, f.value, spans, ref, voice, origin="reply", appends=f.appends
                )

    @staticmethod
    def _set_aside_told_under(acc: _Acc, pack: CompiledPack, parted: _Fact) -> None:
        """Finding 12: the pending facts of the reply that stated the pregnancy (same text) whose item is not
        open now (``gestation_weeks`` after a «Hayır») are set aside (``retracted``), so neither the end check
        nor the summary shows them."""
        modules, items = active_modules(pack, {k: v["value"] for k, v in acc.answers.items()})
        for f in acc.facts.values():
            if f.status != "pending" or f.text_ref != parted.text_ref or f.item_id not in pack.items:
                continue
            module = pack.items[f.item_id].module
            if module is not None and module not in modules and f.item_id not in items:
                f.status = "retracted"

    def _restated(
        self, acc: _Acc, pack: CompiledPack, e: ev.FactsExtracted, n: int, f: Any, ref: str
    ) -> None:
        """Finding 12 (C-MED ruling (c)): a reply states what the patient answered "no" to ("Hamileyim, 26
        haftalığım" after "Hayır" to the pregnancy question). Its staff line (``Fact.related``: the derived
        item that the item was denied and then stated, with the patient's words) is recorded whatever comes
        next. The first time in the visit the answer is taken back and the item is put again at once as a
        check of what was said (``told_part`` "restated": «Hamile olduğunuzu söylediniz…»): "Evet" is the
        stated value, "Hayır" keeps "no", "Bilmiyorum" is unknown. A later statement is the staff line only.
        Never triage of its own: the item's answer decides, as before (P2).

        C-MED (gate of e712bc1ff): every statement keeps its words for staff, whose line the API joins
        («1. kez: "…"; 2. kez: "…"»): a later one, one after RED (nothing is asked again: RED is latched)
        record the staff line only. Owner rulings of 2026-12-26: a woman's statement while the item is outside
        its age gate (a woman of 15 or 70) is a plain told fact, checked at the end, whose "yes" opens the
        obstetric red flags (the API sends it so; this branch keeps it for a restated fact); a man's never
        gets here (:meth:`_sex_gate_drop`)."""
        related = [(r.item_id, r.value) for r in f.related if r.item_id in pack.items]
        answered = acc.answers.get(f.item_id, {}).get("value")
        modules, opened = active_modules(pack, {k: v["value"] for k, v in acc.answers.items()})
        module = pack.items[f.item_id].module
        outside = (
            answered is None
            and f.item_id not in acc.skipped
            and module is not None
            and module not in modules
            and f.item_id not in opened
        )
        if outside:
            # Owner ruling of 2026-12-26: a woman's own pregnancy statement opens the obstetric red flags at
            # any age (a man's never reaches here: :meth:`_sex_gate_drop`). Outside the age gate it is a told
            # fact like the story's: pending, its value opening the obstetric modules until her end check.
            if f.fact_id in acc.facts:
                self._drop_fact(acc, e, n, "duplicate_fact")
                return
            spans = [{"start": s.start, "end": s.end} for s in f.spans]
            acc.facts[f.fact_id] = _Fact(f.item_id, f.value, spans, ref, e.source == "voice", origin="reply")
            return
        if not related or not (answered == "no" or f.item_id in acc.restated):
            self._drop_fact(acc, e, n, "item_covered")
            return
        spans = [{"start": s.start, "end": s.end} for s in f.spans]
        evidence = [{"kind": "narrative_span", "ref": f"{ref}#{s['start']}-{s['end']}"} for s in spans]
        reason = (
            "restated_once" if f.item_id in acc.restated else "after_red" if acc.red is not None else None
        )
        if reason is not None:
            # The staff line only (the API's value holds every statement so far): never asked again. The fact
            # is no pending told fact, but it is not refused either (C-MED, pregnancy API tests on d69d20c81):
            # the API leaves refused facts out of the event it stores (``BoothService._admitted_facts``), so a
            # refusal here lost the staff line at the booth; kept, the stored event records it on replay.
            for item_id, value in related:
                self._record(acc, item_id, value, evidence, "narrative")
            return
        acc.restated.add(f.item_id)
        # The follow-ups of the "no" stay until the check is answered (never asked twice on a second "no");
        # the answer then drops those it no longer opens (``_answer``).
        del acc.answers[f.item_id]
        for item_id, value in related:
            self._record(acc, item_id, value, evidence, "narrative")
        acc.facts[f.fact_id] = _Fact(
            f.item_id,
            f.value,
            spans,
            ref,
            e.source == "voice",
            origin="reply",
            told_part="restated",
            related=related,
        )

    @staticmethod
    def _retold_open(acc: _Acc, item_id: str, pack: CompiledPack | None = None) -> str | None:
        """C-MED re-ask ruling: why a «Hayır» restated in a reply's words may NOT be taken back now, or None
        when it may. Only in the question phase (never at RED, a flow-2 red mark included; never once the
        end check began, on the told facts' screen, after finishing early or the safety-only path, or at
        the close), only over the patient's own answer (a source of ``RETOLD_OWN_SOURCES``: every source the
        booth writes, the patient's or a companion's), never over the question on screen or a fact already
        waiting."""
        old = acc.answers.get(item_id) or {}
        if acc.red is not None or acc.red_marks:
            return "red"
        if acc.final_check:
            return "end_check"
        if acc.closed or acc.finish_early or acc.frontier_stop or not acc.extraction_done:
            return "not_question_phase"
        if old.get("source") not in RETOLD_OWN_SOURCES:
            # Medical gate rulings: every booth source is the patient's own (a companion's or parent's
            # «Hayır», a list denial, their card edit, a summary edit; proxy = patient); a non-booth one
            # (the appointment's value) is not.
            return "not_own_answer"
        item = pack.items.get(item_id) if pack is not None else None
        if item is not None and any(
            (acc.answers.get(src) or {}).get("source", "answer") not in RETOLD_OWN_SOURCES
            for src in derived_sources(item)
        ):
            # Medical gate ruling: a «Hayır» derived from answers is the patient's own only when every input
            # answer is (a non-booth source in any input: not own).
            return "not_own_answer"
        if item_id == acc.open_presentation:
            return "on_screen"
        if any(x.item_id == item_id and x.status == "pending" for x in acc.facts.values()):
            return "waiting"
        return None

    def _flag_retold(self, acc: _Acc, pack: CompiledPack, e: ev.FactsExtracted, f: ev.Fact, ref: str) -> bool:
        """C-MED re-ask ruling (owner-approved for v1.0.1): a red flag, or a red-flag gate (an item whose
        «yes» opens a red flag; complaint gates only, :func:`retold_gates`: kardiyoloji's chest pain), the
        patient answered «Hayır» that the words of a later reply state plainly (``Fact.retold``). Once per
        item the words are kept for staff (``EngineState.retold_flags``) whatever happens next. In the
        question phase, over the patient's own «Hayır» (:meth:`_retold_open`), the «Hayır» is taken back and
        the reply's "yes" waits as a pending told fact, so the item is asked next exactly as a told one is
        (urgent, its signed wording). Its answer is then recorded as any answer: "Evet" through the normal
        answer path, a second «Hayır» stands and is never asked a third time. A re-ask left unanswered (the
        card rejected, finished early, the safety-only path, left) gives the original «Hayır» back
        (:meth:`_settle_retold`). The told "yes" is never triage by itself (P2); only raises. True when the
        fact was taken (a re-ask, or the words kept with no re-ask); False when it is no such fact (not
        answered «Hayır», or the item's words were kept before). Either way the fact is never refused (the
        caller ignores the result: the booth's turn never fails on a retold fact); a fact not taken is let
        go. The original ``answer_recorded`` stays in the log. From the log only (P15)."""
        item = pack.items.get(f.item_id)
        old = acc.answers.get(f.item_id)
        if (
            item is None
            or old is None
            or not retold_candidate(pack, f.item_id, old, acc.retold)
            or not f.flag_check
            or f.value != "yes"
            or f.fact_id in acc.facts
        ):
            return False
        spans = [{"start": s.start, "end": s.end} for s in f.spans]
        # Medical gate: a history gate (the pregnancy above all) is never asked again; its words are data.
        asked_again = item.red_flag or f.item_id in retold_gates(pack)
        why = self._retold_open(acc, f.item_id, pack) if asked_again else "history"
        acc.retold[f.item_id] = {
            "item_id": f.item_id,
            "gate": not item.red_flag,
            "denied": copy.deepcopy(old),
            "said": {"seq": e.seq, "fact_id": f.fact_id, "text_ref": ref, "spans": spans},
            "status": "reasked" if why is None else "not_reasked",
            "reason": why,
            "answer": None,
        }
        if why is not None:
            return True  # kept for staff, nothing asked; the «Hayır» stands
        del acc.answers[f.item_id]
        acc.facts[f.fact_id] = _Fact(
            f.item_id, "yes", spans, ref, e.source == "voice", origin="reply", retold=True
        )
        return True

    @staticmethod
    def _settle_retold(acc: _Acc) -> None:
        """C-MED re-ask ruling: a re-ask's own answer is kept as it was given (a later edit or retraction
        changes the current answer, never this one). A re-ask that can no longer be answered (its card
        rejected, the visit finished early or on the safety-only path, closed, or the end check began
        with it still waiting) gives the original «Hayır» back, so the item always keeps an answer and is
        never asked a third time; the entry says why (``status: unanswered``, ``reason``). The told "yes"
        steps aside; nothing is deleted from the log (P15)."""
        for item_id, entry in acc.retold.items():
            if entry["status"] != "reasked":
                continue
            fact = acc.facts.get(entry["said"]["fact_id"])
            now = acc.answers.get(item_id)
            pending = fact is not None and fact.status == "pending"
            if now is not None and entry.get("answered_seq") is not None:
                entry["status"], entry["answer"] = "answered", copy.deepcopy(now)
                continue
            if now is not None:
                # An answer the re-ask did not get (a list's denial, a confirmed told fact): it stands; the
                # re-ask was never answered. Gate ruling: the staff line gives the answer the item got when
                # it is the patient's own (``RETOLD_OWN_SOURCES``), kept as it was; otherwise none.
                if pending:
                    fact.status = "superseded"
                entry["status"], entry["reason"] = "unanswered", "answered_otherwise"
                if now.get("source") in RETOLD_OWN_SOURCES:
                    entry["answer"] = copy.deepcopy(now)
                continue
            if fact is not None and fact.status == "rejected":
                reason = "card_rejected"
            elif pending and acc.red is not None:
                reason = "red"  # RED arose while the re-ask waited (flow 1): the RED core goes first
            elif pending and acc.closed:
                reason = "left"
            elif pending and acc.safety_only:
                reason = "safety_only"
            elif pending and acc.finish_early:
                reason = "finished_early"
            elif pending and (acc.final_check or acc.frontier_stop):
                reason = "end_check"
            elif not pending:
                reason = "not_answered"
            else:
                continue  # still waiting to be asked
            if pending:
                fact.status = "superseded"
            acc.answers[item_id] = copy.deepcopy(entry["denied"])
            entry["status"], entry["reason"] = "unanswered", reason

    @staticmethod
    def _supersede(acc: _Acc, item_id: str) -> None:
        """A correction of where the complaint is (``Fact.replaces``): every pending fact of the item
        steps aside for the new one, so the patient checks the corrected site only (P2, from the log,
        P15)."""
        for old in acc.facts.values():
            if old.item_id == item_id and old.status == "pending":
                old.status = "superseded"

    def _late_facts(self, acc: _Acc, pack: CompiledPack, e: ev.FactsExtracted) -> None:
        """Model facts read again from an earlier story turn that only the rules could read at the
        time (the GPU was warming or down; sim review r6, R6-M1). Story facts like any other:
        pending until the patient's check (P2), urgent ones asked directly (P6/P9). Never over an item
        already answered, skipped, on screen or told (pending, confirmed, edited or rejected): the
        rules' fact and the patient's decision stand. Accepted in the narrative and the questions,
        never once the end check has begun; the narrative turn count is unchanged."""
        if not acc.narrative_done:
            self._reject(acc, e, "no_narrative")
            return
        if acc.final_check:
            self._reject(acc, e, "final_check_started")
            return
        self._end_queue(acc, e.at)  # sim review r23: the model read the queued turns
        acc.review.extend(e.yellow_review)
        ref = e.text_ref or acc.narrative_ref or "narrative"
        voice = acc.narrative_voice if e.source is None else e.source == "voice"
        told = {f.item_id for f in acc.facts.values()}
        for n, f in enumerate(e.facts):
            item = pack.items.get(f.item_id)
            if item is None or not self._value_ok(pack, f.item_id, f.value):
                self._drop_fact(acc, e, n, "fact_dropped")
            elif self._sex_gate_drop(acc, pack, e, n, f):
                pass
            elif item.derived_from is not None:
                self._drop_fact(acc, e, n, "derived_item")  # filled only from an answer's own words
            elif f.item_id in RED_CORE_ONLY_ITEMS or f.item_id in ASKED_ONLY_ITEMS:
                # Pack revision 20 (sign-off item 6): answered in the RED core only, never told.
                # Pack revision 47: asked directly only.
                self._drop_fact(acc, e, n, "fact_dropped")
            elif acc.proxy and f.item_id in PATIENT_ONLY_ITEMS:
                # C-FLOW v1.0.1 (handover): a relative's words never tell a patient-only item (no told
                # card, check or re-ask on the relative's screens); the patient is asked on the device.
                self._drop_fact(acc, e, n, "patient_only")
            elif f.item_id in acc.answers or f.item_id in acc.skipped:
                self._drop_fact(acc, e, n, "item_covered")
            elif f.item_id == acc.open_presentation:
                self._drop_fact(acc, e, n, "item_presented")
            elif f.item_id in told:
                self._drop_fact(acc, e, n, "item_told")
            elif f.fact_id in acc.facts:
                self._drop_fact(acc, e, n, "duplicate_fact")
            else:
                spans = [{"start": s.start, "end": s.end} for s in f.spans]
                fact = _Fact(f.item_id, f.value, spans, ref, voice, late=True)
                fact.related = self._story_related(acc, pack, e, n, f)
                acc.facts[f.fact_id] = fact
                told.add(f.item_id)

    def _deferred(self, acc: _Acc, pack: CompiledPack) -> frozenset[str]:
        """Items with a pending fact (narrative or reply) waiting for the end check: not asked."""
        return frozenset(
            f.item_id
            for f in acc.facts.values()
            if f.status == "pending" and not self._fact_urgent(acc, pack, f)
        )

    def _urgent(self, acc: _Acc, pack: CompiledPack) -> frozenset[str]:
        """Items with a pending fact that must be asked directly and first (see :meth:`urgent_items`),
        and told items the hidden DDx asked to check now (``told_check_requested``)."""
        return frozenset(
            f.item_id for f in acc.facts.values() if f.status == "pending" and self._fact_urgent(acc, pack, f)
        )

    def _fact_urgent(self, acc: _Acc, pack: CompiledPack, fact: _Fact) -> bool:
        """A pending fact asked directly and first: its item is urgent (:meth:`urgent_items`) or the DDx
        asked to check it now. A told value of an item a red-flag trigger reads ("Baş" among the pain
        sites) is still checked at once: the check is where the patient adds the site that opens the red
        flags ("bel"), so it never waits for the end check (sim review r13 follow-up)."""
        if fact.item_id in acc.early_checks:
            # Sim review r21 C2: never once the confirmed answers shut its module for good (the regular
            # medicine question answered "no": the told list waits for the end check, never asked again).
            return not self._module_shut(acc, pack, fact.item_id)
        if self._site_answered(acc, fact):
            # Sim review r15 M8: the orthopaedic "where" and the pain sites are one question ("Diz" is
            # answered; the told "Sağ diz" is the same place): the told one waits for the end check.
            return False
        if self._told_opens_nothing(acc, pack, fact):
            return False
        answers = {k: v["value"] for k, v in acc.answers.items()}
        if (
            fact.item_id in self.urgent_items(pack)
            and not pack.items[fact.item_id].red_flag
            and fact.item_id not in _flag_module_gates(pack)
            and _module_shut_for_good(pack, answers, fact.item_id)
            and not self._red_partner_known(acc, pack, fact.item_id, answers)
        ):
            # Issue #438 (POD-EVAL, kit 3c): the story said "Hamileyim, 26 haftalığım", the patient then
            # answered "no" to the pregnancy question, and the told week was still asked next ("Kaç
            # haftalık gebesiniz?"). A told item whose module the confirmed answers shut for good is not
            # asked first: it waits for the end check, with the rest of the story (ordering only, P2).
            # A told red flag, or an item that would complete a half-armed RED rule, is still asked first.
            # MED-DIRECTOR (kit 3f.1, #271): never a trigger input of a red-flag module either, and a RED
            # rule's partner counts as known when it is derived from a told or answered source: the told
            # head strike after a "no" to the recent injury is still asked first, so the head-injury flags
            # are asked and r_anticoag_head_strike fires with the told Coumadin.
            return False
        if fact.item_id in VALUE_GATED_URGENT and fact.item_id in self.urgent_items(pack):
            # Decision 218 (owner story «birkaç aydır»): a told onset is asked first only while its told
            # value, with the other told values and the answers, can still complete a RED rule reading it (a
            # few days ago with a told exertional pain); a told onset of months waits for the end check.
            told = {**self._told_values(acc), **answers, fact.item_id: fact.value}
            return any(
                fact.item_id in (reads := set(_predicate_items(rule.when)))
                and _may_hold(rule.when, told, reads - set(told)) is not False
                for rule in pack.red_rules
            )
        return fact.item_id in self.urgent_items(pack)

    def _red_partner_known(
        self, acc: _Acc, pack: CompiledPack, item_id: str, answers: Mapping[str, Any]
    ) -> bool:
        """Issue #438, MED-VERIFY: ``item_id`` is an input of a RED rule whose other input is answered or
        told (pending), or its answer alone would complete a half-armed RED rule. kadin_dogum's
        pre-eclampsia rules read the sign and the week, not ``pregnancy``: a told sign with the told week
        after a "no" to pregnancy is still asked at once (P10)."""
        told = {k: v for k, v in self._told_values(acc).items() if k != item_id}
        known = set(answers) | set(told)
        # MED-DIRECTOR (kit 3f.1): a derived partner is known once a source it is derived from is (the
        # blood thinner from the told medicine list "Coumadin").
        known |= {
            i
            for i, item in pack.items.items()
            if i != item_id and any(src in known for src in derived_sources(item))
        }
        denied = self._told_denied(acc) if TOLD_DENIED_RED else {}
        for rule in pack.red_rules:
            reads = set(_predicate_items(rule.when))
            if item_id not in reads or not (reads - {item_id}) & known:
                continue
            # Decision 218: never a rule the confirmed answers already rule out (a "no" to the chest pain
            # leaves r_cp_exertion_new nothing the told cp_trigger could complete). A TOLD_DENIED_RED rule
            # is judged over the told values too: it reads the told «evet» in place of the «hayır».
            if _may_hold(rule.when, answers, reads - set(answers)) is not False:
                return True
            if rule.id in TOLD_DENIED_RED_RULES:
                told_view = {**answers, **{k: v for k, v in denied.items() if k in reads}}
                if _may_hold(rule.when, told_view, reads - set(told_view)) is not False:
                    return True
        return bool(_red_completing(pack, {**told, **answers}, [item_id]))

    def _told_opens_nothing(self, acc: _Acc, pack: CompiledPack, fact: _Fact) -> bool:
        """Pack revision 36 (owner decision 167): ``fact`` is urgent only as an input of red-flag triggers
        marked ``told_opens_only``, and its told value makes none of them hold on the confirmed answers
        (noroloji's back-pain screen and a told "Baş"): it waits for the end check. Ordering only (P2)."""
        item = pack.items.get(fact.item_id)
        if (
            item is None
            or item.red_flag
            or any(fact.item_id in _predicate_items(r.when) for r in pack.red_rules)
        ):
            return False
        direct = getattr(self.registry, "ask_direct", None)
        if callable(direct) and fact.item_id in direct(pack.department_code):
            return False
        opening = []
        for t in pack.triggers:
            if fact.item_id not in _predicate_items(t.when):
                continue
            opened = set(t.activate_items) | {
                i for i, it in pack.items.items() if it.module in t.activate_modules
            }
            if any(pack.items[i].red_flag for i in opened if i in pack.items):
                opening.append(t)
        if not opening or not all(t.told_opens_only for t in opening):
            return False
        trial = {**{k: v["value"] for k, v in acc.answers.items()}, fact.item_id: fact.value}
        return not any(evaluate_predicate(t.when, trial) for t in opening)

    @staticmethod
    def _module_shut(acc: _Acc, pack: CompiledPack, item_id: str) -> bool:
        """Every trigger that opens ``item_id``'s module reads only confirmed answers and none holds."""
        item = pack.items.get(item_id)
        if item is None or item.module is None:
            return False
        opening = [
            t for t in pack.triggers if item.module in t.activate_modules or item_id in t.activate_items
        ]
        if not opening:
            return False
        answers = {k: v["value"] for k, v in acc.answers.items()}
        return all(
            _predicate_items(t.when) <= set(answers) and not evaluate_predicate(t.when, answers)
            for t in opening
        )

    @staticmethod
    def _site_answered(acc: _Acc, fact: _Fact) -> bool:
        """Sim review r15 M8: ``fact`` is a told ``pain_sites`` (``pain_location``) value naming the
        place the patient already answered for ``pain_location`` (``pain_sites``)."""
        other = {"pain_sites": "pain_location", "pain_location": "pain_sites"}.get(fact.item_id)
        answer = acc.answers.get(other) if other else None
        if answer is None or _special(answer["value"]):
            return False
        if fact.item_id == "pain_sites":
            return same_site(answer["value"], fact.value)
        return same_site(fact.value, answer["value"])

    @staticmethod
    def _described(acc: _Acc) -> list[_Fact]:
        """Facts the patient told us about (not rejected), in the order they were extracted. An answer's
        end-check copy (``answer_check``, sim review r13 M4) is no told fact."""
        return [f for f in acc.facts.values() if f.status != "rejected" and f.origin != ANSWER_CHECK]

    def _related(self, acc: _Acc, pack: CompiledPack) -> frozenset[str]:
        """Items in the same section or module as a described fact, or in a module a trigger on a
        described item would open. An implied fact (``origin: implied``: the booth's own derivation
        from another answer, never the patient's words) relates nothing (pack revision 11): it would
        otherwise pull a whole section of optional questions ahead of required ones (P8)."""
        ids = {f.item_id for f in self._described(acc) if f.origin != "implied"}
        if not ids:
            return frozenset()
        sections = {pack.items[i].section for i in ids}
        modules = {pack.items[i].module for i in ids} - {None}
        extra: set[str] = set()
        for trigger in pack.triggers:
            if _predicate_items(trigger.when) & ids:
                modules.update(trigger.activate_modules)
                extra.update(trigger.activate_items)
        return frozenset(
            i
            for i, item in pack.items.items()
            if i not in ids and (item.section in sections or item.module in modules or i in extra)
        )

    def _context(self, acc: _Acc, pack: CompiledPack, item_id: str) -> dict[str, str] | None:
        """Lead-in context for a follow-up: the signed label of a related described fact (same
        module first, then the fact whose answer opened the item's module, then a told chief complaint
        for the questions that describe it, then same section, the last only for a topical section:
        ``_TOPICAL_SECTIONS``). Never free text from the patient or
        a model. Owner report 2026-12 (wrong topic lead-in): told diabetes no longer leads into the
        dermatology atopy question, both of them merely in the generic ``history`` section; when in
        doubt there is no lead-in."""
        item = pack.items[item_id]
        facts = [f for f in self._described(acc) if f.item_id != item_id]
        match = next((f for f in facts if item.module and pack.items[f.item_id].module == item.module), None)
        if match is None and item.module:
            openers = {
                i
                for t in pack.triggers
                if item.module in t.activate_modules or item_id in t.activate_items
                for i in _predicate_items(t.when)
            }
            match = next((f for f in facts if f.item_id in openers), None)
        if match is None and item_id in _COMPLAINT_FOLLOW_UPS:
            match = next((f for f in facts if f.item_id == _CHIEF_COMPLAINT), None)
        if match is None and item.section in _TOPICAL_SECTIONS:
            match = next((f for f in facts if pack.items[f.item_id].section == item.section), None)
        if match is None:
            return None
        loc = self._localized(pack.department_code, acc.language)
        return {"about_item": match.item_id, "about_label": loc.labels[match.item_id]}

    @staticmethod
    def _waived(acc: _Acc) -> frozenset[str]:
        """Items another answer covers (``item_covered``), and pack revision 23's guard (H6): no daughters
        and no sons answered (0 and 0) never asks a child's health problem. Never who answers (RB-47, P16).

        Owner finding 13 (kit 3f.1, kardiyoloji): the onset number is asked once (pack revision 11: "the
        number, asked once, only when the onset answer gave a bucket and no number"). Once one onset number
        is answered or told and not rejected ("İki gündür": ``onset_days_count`` 2), the other onset numbers
        are not asked: a two-day onset is never asked "Yaklaşık kaç hafta önce başladı?" (1 to 8 weeks), a
        question it cannot answer. None of them is a red flag or a RED-rule input (checked at load,
        :data:`ONSET_NUMBERS`); a conflicting bucket stays for the end check."""
        waived = set(acc.waived)
        counts = [acc.answers.get(i, {}).get("value") for i in ("children_daughters", "children_sons")]
        if all(isinstance(c, int | float) and not isinstance(c, bool) and c == 0 for c in counts):
            waived.add("children_health")
        facts = getattr(acc, "facts", None) or {}
        told = {f.item_id for f in facts.values() if f.status == "pending" and not f.conflict}
        known = {i for i in ONSET_NUMBERS if _is_number(acc.answers.get(i, {}).get("value")) or i in told}
        if known:
            waived |= {i for i in ONSET_NUMBERS if i not in known and i not in acc.answers}
        # Kit 3f.2e (owner test, cardiology): onset is ONE question ("Göğüs ağrınız ne zaman başladı?").
        # Its count and unit come from the patient's own words in that answer ("3 gün önce", "2 aydır":
        # ``onset_amount``/``onset_unit``), else the form keeps the chosen bucket's text; the day, week
        # and month counts are never asked as questions of their own (their ids stay for the form map,
        # filled only when answered or told).
        waived |= {i for i in ONSET_COUNT_QUESTIONS if i not in acc.answers}
        # Pack revision 43 (dahiliye, SIGNOFF.md row 43): a told (pending, not rejected) or answered "yes" of
        # frequent urination, night urination or burning skips the urine screen; the told item is confirmed as
        # before. A told item the patient then denies brings the screen back.
        screen, said = URINE_SCREEN
        if screen not in acc.answers and any(
            acc.answers.get(i, {}).get("value") == "yes"
            or any(
                f.item_id == i and f.value == "yes"
                for f in facts.values()
                if f.status == "pending" and not f.conflict
            )
            for i in said
        ):
            waived.add(screen)
        return frozenset(waived)

    def _frontier(self, acc: _Acc, pack: CompiledPack, *, preview: bool = False) -> Frontier:
        """The frontier. Pending facts plan it (``related``, ``urgent``, ``provisional``) only once the
        story is closed; ``preview`` plans from them already (the patient panel only, never asked
        from: :meth:`_panel_upcoming`)."""
        planned = acc.extraction_done or preview
        elapsed = _active_s(acc, acc.first_at, acc.last_at)
        provisional = self._provisional(acc, pack) if planned else {}
        told = self._told_values(acc) if planned else {}
        inp = FrontierInput(
            answers={k: v["value"] for k, v in acc.answers.items()},
            skipped=frozenset(acc.skipped),
            planner_added=tuple(acc.planner_added),
            elapsed_s=elapsed,
            questions_answered=acc.questions_answered,
            finish_early=acc.finish_early,
            safety_only=acc.safety_only,
            deferred=self._deferred(acc, pack),
            related=self._related(acc, pack) if planned else frozenset(),
            urgent=self._urgent(acc, pack) if planned else frozenset(),
            provisional=provisional,
            # Owner bug 2026-12-26 (sex_gate): never to a man, nor while the story's told "erkek" waits for
            # its check (answered "Kadın" there, they are asked).
            waived=self._waived(acc) | (pregnancy_items(pack) if self._male_now(acc) else frozenset()),
            told=told,
            pinned=self._closing_flags(acc, pack) if planned else frozenset(),
            # Site finding 2026-12-22 (item 4): the told complaint orders the T0 red flags (ordering only).
            complaint=complaint_words(pack, acc.answers, told) if planned else (),
            told_yes=frozenset(_told_yes_items(acc.answers, told)) if planned else frozenset(),
            told_denied=self._told_denied(acc) if TOLD_GATE_KEPT else {},
        )
        frontier = compute_frontier(pack, inp)
        if sex_pending(pack, acc.answers, acc.skipped) and not self._male_now(acc):
            held = pregnancy_items(pack)
            if held & frozenset(frontier.candidates or frontier.askable):
                # Owner bug 2026-12-26 (sex_gate): a pregnancy item (a told pregnancy, its red flags) is next
                # while the sex is not known (the booth asks it): the sex is asked first, then the item.
                inp = replace(inp, pinned=(inp.pinned - held) | {SEX_ITEM})
                frontier = compute_frontier(pack, inp)
        opened = self._told_composite(acc, pack, provisional) if planned else frozenset()
        if (
            opened & frozenset(frontier.eligible)
            and not opened <= inp.urgent
            and not any(pack.items[i].red_flag or pack.items[i].tier == "T0" for i in frontier.askable)
        ):
            # Sim review r9 M9: a module a composite trigger opens on a told fact ("aura" told by a
            # woman → hormonal contraception) is asked once the red flags and T0 questions are done,
            # before the optional questions can be settled away. Planning only: never triage (P2).
            frontier = compute_frontier(pack, replace(inp, urgent=inp.urgent | opened))
        return frontier

    @staticmethod
    def _male_now(acc: _Acc) -> bool:
        """The sex answer is "erkek", or it is not answered and the story told "erkek" (pending)."""
        if SEX_ITEM in acc.answers:
            return is_male(acc.answers)
        return any(
            f.item_id == SEX_ITEM and f.status == "pending" and f.value == "erkek" for f in acc.facts.values()
        )

    @staticmethod
    def _closing_flags(acc: _Acc, pack: CompiledPack) -> frozenset[str]:
        """Sim review r21 C4: once the story closed on a told red flag (``narrative_closed`` reason
        ``red_flag``), the red flags it told as "yes", still pending and agreeing, whose module neither the
        answers nor the told facts open (dahiliye's confusion flag, opened only by a polyuria answer): the
        next question (:attr:`FrontierInput.pinned`). A flag whose opener was told too ("karnım ağrıyor"
        beside "kalkınca başım dönüyor") keeps its order: the opener first. Ordering only (P2).

        Owner decision 159: so is a red flag the model's late reading of a story turn told as "yes" (a reading
        that came after the booth had gone on, ``origin: "late"``), whatever closed the story: had it come in
        time, it would have closed the story on that flag."""
        closed_on_flag = acc.narrative_closed == "red_flag"
        if not closed_on_flag and not any(f.late for f in acc.facts.values()):
            return frozenset()
        told = SessionEngine._told_values(acc)
        modules, opened = active_modules(pack, {**told, **{k: v["value"] for k, v in acc.answers.items()}})
        return frozenset(
            f.item_id
            for f in acc.facts.values()
            if (closed_on_flag or f.late)
            and f.status == "pending"
            and not f.conflict
            and f.value == "yes"
            and f.item_id in pack.items
            and pack.items[f.item_id].red_flag
            and f.item_id not in acc.answers
            and pack.items[f.item_id].module is not None
            and pack.items[f.item_id].module not in modules
            and f.item_id not in opened
        )

    def _told_composite(
        self, acc: _Acc, pack: CompiledPack, provisional: Mapping[str, Any]
    ) -> frozenset[str]:
        """Optional (T2, never red-flag) items of a module that a trigger on two or more items opens,
        when at least one of those items was told (a pending story or reply fact, or an answer
        confirmed from one) and the trigger holds over the answers and the pending facts (sim review
        r9 M9). Planning only (P2); a function of the log (P15)."""
        told = {f.item_id for f in acc.facts.values() if f.status == "pending" and not f.conflict} | {
            i for i, a in acc.answers.items() if str(a.get("source") or "").startswith("narrative")
        }
        values = {**provisional, **{k: v["value"] for k, v in acc.answers.items()}}
        out: set[str] = set()
        for trigger in pack.triggers:
            read = _predicate_items(trigger.when)
            if len(read) < 2 or not read & told or not evaluate_predicate(trigger.when, values):
                continue
            out |= {
                i
                for i, item in pack.items.items()
                if (item.module in trigger.activate_modules or i in trigger.activate_items)
                and item.tier == "T2"
                and not item.red_flag
                and item.derived_from is None
            }
        return frozenset(out)

    @staticmethod
    def _handover_frontier(acc: _Acc, frontier: Frontier) -> Frontier:
        """C-FLOW v1.0.1 (``onvizit_protocols.handover``), proxy visits only. A patient-only item NEVER
        reaches the relative's screen: while the device is with the patient only the handed-over items are
        eligible, back to back; at every other point (before the handover, after it was declined or the
        device came back) patient-only items are taken out of the follow-up order and the ranker's slice.
        Before the handover one at the head of the order makes the handover screen due
        (``acc.handover_due``); once the handover is settled, one that becomes due later is kept in
        ``acc.handover_late`` (never asked on the device; the staff read the unasked line)."""
        acc.handover_due = ()
        if acc.language != "tr":
            # C-MED ruling (i), 2026-12-29: the handover screen and its buttons are signed in Turkish only.
            # In en/ar/ru the patient-only items go as in v1.0.0 (asked in the visit's order, the signed
            # patient wording), and the staff read the Turkish unasked line for each of them.
            for i in frontier.eligible:
                if i in PATIENT_ONLY_ITEMS and i not in acc.handover_late:
                    acc.handover_late.append(i)
            return frontier
        if acc.handover == "open":
            left = tuple(i for i in acc.handover_items if i not in acc.answers and i not in acc.skipped)
            if left:
                return replace(frontier, eligible=left, candidates=left, stop=False)
        if acc.handover is None:
            if acc.red is None and frontier.eligible and frontier.eligible[0] in PATIENT_ONLY_ITEMS:
                acc.handover_due = tuple(i for i in frontier.eligible if i in PATIENT_ONLY_ITEMS)
        elif acc.handover in ("declined", "returned"):
            for i in frontier.eligible:
                if (
                    i in PATIENT_ONLY_ITEMS
                    and i not in acc.handover_items
                    and i not in acc.answers
                    and i not in acc.handover_late
                ):
                    acc.handover_late.append(i)
        eligible = tuple(i for i in frontier.eligible if i not in PATIENT_ONLY_ITEMS)
        candidates = tuple(i for i in frontier.candidates if i not in PATIENT_ONLY_ITEMS)
        if eligible == frontier.eligible and candidates == frontier.candidates:
            return frontier
        stop = frontier.stop or (not eligible and not acc.handover_due)
        return replace(frontier, eligible=eligible, candidates=candidates, stop=stop)

    def _latch_harm(self, acc: _Acc, pack: CompiledPack) -> None:
        """C-FLOW v1.0.1 (``onvizit_protocols.harm_words``): a logged ``harm_words_told`` is RED with its
        item's signed red rule and script (``RED_OF``), in every department: flow 1 latches ``acc.red``
        (the first; the script from the item's own pack when this pack lacks it), flow 2 marks the rule.
        Latched: a later «Hayır» or a declined handover clears nothing."""
        for item_id, told in acc.harm_told.items():
            rule_id, script_id, source = HARM_RED_OF[item_id]
            if acc.flow == 2:
                if rule_id not in acc.red_marks:
                    label = self.registry.pack(source).items[item_id].label_tr
                    if item_id in pack.items:
                        label = pack.items[item_id].label_tr
                    acc.red_marks[rule_id] = {
                        "at": told["at"],
                        "seq": told["seq"],
                        "items": [item_id],
                        "label_tr": label,
                    }
            elif acc.red is None:
                acc.red = (rule_id, script_id)
                acc.red_at, acc.red_seq = told["at"], told["seq"]
                acc.red_pack = None if script_id in pack.red_scripts else source

    def _harm_view(self, acc: _Acc) -> list[dict[str, Any]]:
        out = []
        for item_id, told in sorted(acc.harm_told.items(), key=lambda kv: kv[1]["seq"]):
            rule_id, _, source = HARM_RED_OF[item_id]
            pack = self.registry.pack(acc.department) if acc.department else None
            if pack is None or item_id not in pack.items:
                pack = self.registry.pack(source)
            out.append(
                {
                    "item_id": item_id,
                    "table": told["table"],
                    "text_ref": told["text_ref"],
                    "rule_id": rule_id,
                    "label_tr": pack.items[item_id].label_tr,
                    "seq": told["seq"],
                }
                | ({"informant_mismatch": True} if told.get("informant_mismatch") else {})
            )
        return out

    @staticmethod
    def _handover_view(acc: _Acc, screen: str) -> dict[str, Any] | None:
        """``EngineState.handover`` (C-FLOW v1.0.1): None in every visit that never reached a handover."""
        if not acc.proxy or (acc.handover is None and screen != "handover" and not acc.handover_late):
            return None
        view: dict[str, Any] = {
            "state": acc.handover,
            "unasked": [*(acc.handover_items if acc.handover == "declined" else ()), *acc.handover_late],
        }
        if screen == "handover":
            view |= {
                "item_ids": list(acc.handover_due),
                "text_tr": HANDOVER_TEXT_TR,
                "accept_tr": HANDOVER_ACCEPT_TR,
                "decline_tr": HANDOVER_DECLINE_TR,
            }
        elif screen == "handover_return":
            view |= {"item_ids": list(acc.handover_items), "text_tr": HANDOVER_RETURN_TR}
        return view

    @staticmethod
    def _handover_left(acc: _Acc) -> tuple[str, ...]:
        return tuple(i for i in acc.handover_items if i not in acc.answers and i not in acc.skipped)

    def _panel_upcoming(self, acc: _Acc, pack: CompiledPack | None, frontier: Frontier | None) -> list[str]:
        """The panel's "still to ask" items (``EngineState.panel_upcoming``). While the story is open
        and has pending facts, the askable set of a preview frontier those facts plan, so the panel
        follows the story turn by turn; otherwise the frontier's own askable set. The preview frontier
        is computed beside the real one and never replaces it (nothing is asked from it)."""
        if pack is None or frontier is None or acc.red is not None:
            return []
        if acc.extraction_done or not self._pending(acc):
            upcoming = list(frontier.askable)
        else:
            upcoming = list(self._frontier(acc, pack, preview=True).askable)
        if acc.proxy:
            # C-FLOW v1.0.1 (handover): the relative's panel never names a patient-only item.
            upcoming = [i for i in upcoming if i not in PATIENT_ONLY_ITEMS]
        return upcoming

    @staticmethod
    def _told_denied(acc: _Acc) -> dict[str, Any]:
        """C-MED ruling 8020546853 (``TOLD_GATE_KEPT``): the value a story fact told ("düştüm": the recent
        injury "yes") for an item the patient's own answer then contradicted ("düşmedim"). Read only to keep
        the red-flag questions that told value opens (``frontier.told_gate_kept``); the answer stays as given
        and never triage (P2)."""
        out: dict[str, Any] = {}
        for f in acc.facts.values():
            if f.origin not in _STORY_ORIGINS or f.status != "superseded" or f.conflict or _special(f.value):
                continue
            answer = acc.answers.get(f.item_id)
            # Only a question's own answer contradicts the story; a value the patient set by correcting the
            # story fact itself (an edit, a reply fact) is their correction, not a contradiction.
            if answer is None or answer.get("source") != "answer":
                continue
            if _special(answer["value"]) or _same_value(answer["value"], f.value):
                continue
            out[f.item_id] = f.value
        return out

    @staticmethod
    def _told_values(acc: _Acc) -> dict[str, Any]:
        """Every pending, agreeing fact's value (urgent ones too): lifts ``unless_told`` precedence
        rows only (pack revision 10, round-8 F18); never triage (P2)."""
        return {f.item_id: f.value for f in acc.facts.values() if f.status == "pending" and not f.conflict}

    def _provisional(self, acc: _Acc, pack: CompiledPack) -> dict[str, Any]:
        """Pending facts that may plan (never triage) the module their answer would open: the
        questions of the pain module come before the end check when the story told of pain. Not
        for a fact whose turns disagreed, nor for an urgent item (asked directly, its own answer
        opens its module)."""
        return {
            f.item_id: f.value
            for f in acc.facts.values()
            if f.status == "pending"
            and not f.conflict
            and not self._fact_urgent(acc, pack, f)
            and f.item_id not in acc.answers
        }

    def _triage(self, acc: _Acc, pack: CompiledPack) -> TriageResult:
        result = evaluate(
            pack, {k: v["value"] for k, v in acc.answers.items()}, [*acc.review, *_conflict(acc, pack)]
        )
        if result.level == "RED":
            return result
        told = self._told_red(acc, pack)
        if not told:
            return result
        rule = next(r for r in pack.red_rules if r.id in told)
        fired = (*told, *result.rules_fired)
        return TriageResult("RED", fired, rule.id, rule.script_id, result.yellow_review)

    def _told_red_values(
        self, acc: _Acc, pack: CompiledPack, rule: Any
    ) -> tuple[dict[str, Any], list[str]] | None:
        """``TOLD_DENIED_RED``: the values one listed RED rule may read with the story's told values of its
        denied inputs (the patient's own answers, ``source == "answer"``, and nothing else), and those
        inputs; None when the rule is not listed or no yes/no input of it was told «evet» and answered
        «hayır»."""
        if not TOLD_DENIED_RED or rule.id not in TOLD_DENIED_RED_RULES:
            return None
        reads = _predicate_items(rule.when)
        told = {
            i: v
            for i, v in self._told_denied(acc).items()
            if i in reads
            and i in pack.items
            and pack.items[i].kind == "yes_no"
            and v == "yes"
            and acc.answers[i].get("value") == "no"
        }
        if not told:
            return None
        own = {k: v["value"] for k, v in acc.answers.items() if v.get("source") == "answer" and k not in told}
        return own | told, sorted(told)

    def _told_red(self, acc: _Acc, pack: CompiledPack) -> dict[str, list[str]]:
        """The listed RED rules that hold only with a told-then-denied input (rule id → those inputs), in
        rule order. Never a rule that holds on the answers alone (that one fires as before)."""
        out: dict[str, list[str]] = {}
        values = {k: v["value"] for k, v in acc.answers.items()}
        for rule in pack.red_rules:
            read = self._told_red_values(acc, pack, rule)
            if read is None or evaluate_predicate(rule.when, values):
                continue
            told_values, items = read
            if not evaluate_predicate(rule.when, told_values):
                continue
            # C-MED decision A (#271 8028086632): at least one input of the rule is the patient's own
            # answer, and the rule needs it. A rule held up by told-then-denied inputs alone (dahiliye
            # with low urine and fever both denied, nefroloji's single-input r_low_urine) is no RED: the
            # staff get the «Çelişki» lines only.
            own_reads = (_predicate_items(rule.when) - set(items)) & told_values.keys()
            if evaluate_predicate(rule.when, {k: v for k, v in told_values.items() if k not in own_reads}):
                continue
            # Only the told inputs the rule needs (verifier note C): one it holds without is dropped.
            needed = list(items)
            for item_id in items:
                without = {k: v for k, v in told_values.items() if k != item_id}
                if len(needed) > 1 and evaluate_predicate(rule.when, without):
                    needed.remove(item_id)
                    told_values = without
            out[rule.id] = needed
        return out

    def _derive(self, acc: _Acc) -> Frontier | None:
        if acc.department is None:
            return None
        pack = self.registry.pack(acc.department)
        self._settle_restated(acc, pack, acc.last_seq)
        if acc.retold:
            self._settle_retold(acc)
        result = self._triage(acc, pack)
        told_red = self._told_red(acc, pack)
        for rule_id, items in told_red.items():
            # TOLD_DENIED_RED: the told input a RED rule read gets the staff «Çelişki» line (decision 148's),
            # a red-flag gate too (instead of decision 161's öykü note: this visit's RED rests on it).
            for item_id in items:
                mark = acc.told_denied_marks.get(item_id)
                if mark is None:
                    acc.told_denied_marks[item_id] = {"at": acc.last_at, "seq": acc.last_seq, "rule": rule_id}
                elif "rule" not in mark:
                    mark["rule"] = rule_id  # a denied red flag marked before the rule held (verifier note B)
                acc.told_denied_gate_marks.pop(item_id, None)
        # Site retest 2026-12-22 (k1, k2b): a red flag the story told as "yes" and the patient then
        # answered "no", in either flow (data for the staff line, never triage).
        values_now = {k: v["value"] for k, v in acc.answers.items()}
        told_yes = {
            f.item_id
            for f in acc.facts.values()
            if f.value == "yes"
            and f.origin not in ("implied", ANSWER_CHECK)
            and f.source_item is None
            # C-MED re-ask ruling: a re-asked flag answered «Hayır» again stands and changes nothing.
            and not f.retold
        }
        for item_id in told_yes:
            item = pack.items.get(item_id)
            if item is None or values_now.get(item_id) != "no":
                continue
            # A red flag: decision 148's staff line. A red-flag gate (the chest pain): decision 161's
            # öykü note.
            marks = (
                acc.told_denied_marks
                if item.red_flag
                else acc.told_denied_gate_marks
                if item_id in red_flag_gates(pack)
                else None
            )
            if marks is acc.told_denied_gate_marks and item_id in acc.told_denied_marks:
                continue  # the staff line of a told input a RED rule read (above)
            if marks is not None and item_id not in marks:
                marks[item_id] = {"at": acc.last_at, "seq": acc.last_seq}
        if acc.flow == 2:
            # Red is only recorded (owner decision, onprem-v1 section 3.1): no RED screen, no core,
            # every remaining question is still asked. Each rule is kept from the event it first held at.
            values = {k: v["value"] for k, v in acc.answers.items()}
            for rule in pack.red_rules:
                if rule.id not in acc.red_marks and evaluate_predicate(rule.when, values):
                    acc.red_marks[rule.id] = {
                        "at": acc.last_at,
                        "seq": acc.last_seq,
                        "items": [item for item, _ in matched_items(rule.when, values)],
                    }
                elif rule.id not in acc.red_marks and rule.id in told_red:
                    read = self._told_red_values(acc, pack, rule)
                    assert read is not None
                    acc.red_marks[rule.id] = {
                        "at": acc.last_at,
                        "seq": acc.last_seq,
                        "items": [item for item, _ in matched_items(rule.when, read[0])],
                    }
            for rule in pack.yellow_rules:
                note = rule.staff_note_tr or ""
                if (
                    UNKNOWN_SLOT in note
                    and rule.id not in acc.unknown_marks
                    and evaluate_predicate(rule.when, values)
                ):
                    acc.unknown_marks[rule.id] = {
                        "at": acc.last_at,
                        "seq": acc.last_seq,
                        "items": [item for item, _ in matched_items(rule.when, values)],
                    }
        elif acc.red is None and result.red_rule is not None and result.red_script_id is not None:
            acc.red = (result.red_rule, result.red_script_id)
            acc.red_at, acc.red_seq = acc.last_at, acc.last_seq  # the event that decided RED
        if acc.harm_told:
            self._latch_harm(acc, pack)
        if acc.retold and acc.red is not None:
            self._settle_retold(acc)  # C-MED: a re-ask still waiting when RED arose (reason ``red``)
        frontier = self._frontier(acc, pack)
        if acc.proxy:
            frontier = self._handover_frontier(acc, frontier)
        acc.frontier_stop = frontier.stop
        questioning_done = self._questioning_done(acc, frontier)
        if acc.stop_at is None and (acc.red is not None or questioning_done):
            acc.stop_at = acc.last_at
        acc.progress_max = max(acc.progress_max, self._raw_fraction(acc, frontier))
        acc.total_shown = self._total(acc, frontier, questioning_done)
        acc.total_done = len(set(acc.answers) | set(acc.skipped))
        return frontier

    @staticmethod
    def _total(acc: _Acc, frontier: Frontier, done_asking: bool) -> int | None:
        """Sim review r9 m5: the question count's estimated total (questions answered or skipped plus
        those still askable), never below the next question; the count itself once nothing is left.
        Sim review r15 m6 ("22 → 39 → 28", "25 → 45 → 28 → 41"): while questions are left it never goes
        down (finishing sooner than shown is no surprise) and goes up by at most ``_TOTAL_STEP`` per
        question answered or skipped, never per event. Display only (P15: from the log alone)."""
        done = len(set(acc.answers) | set(acc.skipped))
        raw = done + _left(frontier)
        if not acc.extraction_done:
            return None
        if acc.red is not None or done_asking or not frontier.askable:
            return done
        if acc.total_shown is None:
            return raw
        answered = max(0, done - acc.total_done)
        moved = max(acc.total_shown, min(raw, acc.total_shown + _TOTAL_STEP * answered))
        return max(moved, done + 1)

    @staticmethod
    def _pending(acc: _Acc, origin: str | None = None) -> list[str]:
        # Owner bug 2026-12-26: while the story's told "erkek" waits for its check, a told pregnancy item is
        # not checked beside it (confirmed "erkek", it is set aside; corrected, it is checked after).
        held = acc.male_items if SessionEngine._male_now(acc) else frozenset()
        return [
            fid
            for fid, f in acc.facts.items()
            if f.status == "pending" and (origin is None or f.origin == origin) and f.item_id not in held
        ]

    def _questioning_done(self, acc: _Acc, frontier: Frontier) -> bool:
        return acc.extraction_done and not self._pending(acc) and frontier.stop

    def _answered_count(self, acc: _Acc, pack: CompiledPack) -> int:
        """Answered, skipped, and items waiting for the batched check (for progress only)."""
        done = set(acc.answers) | set(acc.skipped)
        waiting = self._deferred(acc, pack) if acc.extraction_done else frozenset()
        return len(done) + len(waiting - done)

    def _raw_fraction(self, acc: _Acc, frontier: Frontier) -> float:
        if self._questioning_done(acc, frontier) or acc.red is not None:
            return 1.0
        assert acc.department is not None
        answered = self._answered_count(acc, self.registry.pack(acc.department))
        return round(answered / (answered + _left(frontier)), 4)

    # ----------------------------------------------------------------- projection
    def _screen(self, acc: _Acc, frontier: Frontier | None, pack: CompiledPack | None) -> Screen:
        if acc.closed:
            return "done"
        if acc.red is not None:
            return "red_core" if self._core_item(acc) is not None else "red"
        if not acc.consent:
            return "consent"
        if pack is None or frontier is None:
            return "department"
        if not acc.extraction_done:
            return "narrative"
        if acc.handover == "open" and not self._handover_left(acc):
            return "handover_return"  # C-FLOW v1.0.1: the patient answered; the device goes back
        if acc.final_check and self._pending(acc):
            return "confirm"  # the end check, once begun, is finished before any question
        if acc.handover_due and not frontier.stop:
            return "handover"  # C-FLOW v1.0.1: the next question is the patient's own
        if not frontier.stop:
            return "question"  # narrative and reply facts wait (deferred) or are asked (urgent)
        if self._pending(acc):
            return "confirm"  # the single batched check, once the questions are done
        if acc.flow == 2:
            # No summary to approve and no signature: the patient hears their story and decides.
            if acc.story_decision is None:
                return "story"
            return "research" if "research" in acc.scopes and not acc.research_done else "done"
        summary_sections = {s["section_id"] for s in self._summary_sections(acc, pack, frontier)}
        if not summary_sections <= acc.approved:
            return "summary"
        if acc.signed_id is None:
            return "readback"
        if "research" in acc.scopes and not acc.research_done:
            return "research"
        return "done"

    def _summary_sections(self, acc: _Acc, pack: CompiledPack, frontier: Frontier) -> list[dict[str, Any]]:
        private = PATIENT_ONLY_ITEMS if acc.proxy else frozenset()
        summary = build_patient_summary(
            pack,
            [i for i in frontier.active if i not in frontier.provisional_only and i not in private],
            {k: v for k, v in acc.answers.items() if k not in private},
            [i for i in acc.skipped if i not in private],
            acc.approved,
            "GREEN",
        )
        sections: list[dict[str, Any]] = summary["sections"]
        return sections

    def _core_item(self, acc: _Acc) -> str | None:
        """The RED core question to ask now, or None: no RED, no core started, ended early, the question
        budget used, or nothing left (each slot answered, skipped, covered or not open). A list item is
        asked only once its module is open and pregnancy only when its signed trigger selects the
        patient, both over confirmed answers (P2). Pack revision 20 (sign-off item 6): once the slots
        are done, the closing question the event named, once, as the core's last question and inside
        its question budget like every other (a core that used its budget on the slots does not ask it).
        Pack revision 21 (owner decision 64): where the event says ``closing_beyond_max`` the closing
        question is always asked last, also after the slots used the whole budget (a seventh question
        after six); the slot questions never go beyond the budget."""
        if acc.red is None or acc.core_slots is None or acc.core_closed is not None or acc.closed:
            return None
        if acc.department is None:
            return None
        closing = acc.core_closing
        if closing is not None and (
            closing in acc.answers or closing in acc.skipped or closing in acc.core_asked
        ):
            return None  # the closing question was the core's last
        if len(acc.core_asked) >= acc.core_max:
            return closing if acc.core_closing_extra else None
        return self._core_slot_item(acc) or closing

    def _core_slot_item(self, acc: _Acc) -> str | None:
        """The next slot question of the RED core, or None (nothing left to ask)."""
        if acc.department is None:
            return None
        pack = self.registry.pack(acc.department)
        answers = {k: v["value"] for k, v in acc.answers.items()}
        modules, opened = active_modules(pack, answers)
        told = {f.item_id for f in acc.facts.values() if f.status == "pending"}
        # Pack revision 20 (sign-off item 5): the slots the event names open on told values too.
        told_modules, told_opened = (
            active_modules(pack, {**self._told_values(acc), **answers})
            if acc.core_told_open
            else (modules, opened)
        )
        for slot in acc.core_slots:
            if any(i in acc.answers or i in acc.skipped or i in acc.waived for i in slot):
                continue
            if any(i in acc.core_skip_told and i in told for i in slot):
                continue  # sim review r12 M8: the list is told already; staff see it unconfirmed
            if any(_listed(acc, acc.core_skip_listed.get(i)) for i in slot):
                continue  # sim review r20: "Hangi ilaçları …" answered; the yes it implies is not asked
            for i in slot:
                module = pack.items[i].module
                if module is None or module in modules or i in opened:
                    return i
                if i in acc.core_told_open and (module in told_modules or i in told_opened or i in told):
                    return i  # told itself ("hiç basamıyorum"): put as a check of the told value
        return None

    def _red_core(self, acc: _Acc) -> dict[str, Any] | None:
        if acc.core_slots is None:
            return None
        return {
            "slots": [list(s) for s in acc.core_slots],
            "max_questions": acc.core_max,
            "red_at": _iso(acc.red_at),
            "red_seq": acc.red_seq,
            "started_at": _iso(acc.core_started_at),
            "asked": list(acc.core_asked),
            "closed_reason": acc.core_closed,
            "item_id": self._core_item(acc),
            # Pack revision 20 (sign-off item 6): the closing question the event named (None: none).
            "closing_item": acc.core_closing,
            # Pack revision 21: the closing question may be one question beyond ``max_questions``.
            "closing_beyond_max": acc.core_closing_extra,
        }

    def _question(
        self, acc: _Acc, pack: CompiledPack, frontier: Frontier, item_id: str | None = None
    ) -> dict[str, Any]:
        if item_id is None:
            last = acc.presented[-1] if acc.presented else {}
            current = last.get("item_id")
            # Sim round 10 (C2): the signed "where" question the API lifts for a complaint told with no
            # site (``chosen_by: "site_pending"``) is asked while it is askable, ahead of the pack's
            # precedence (the API never lifts it over a red flag that is due, P6).
            lifted = last.get("chosen_by") == SITE_PENDING and current in frontier.askable
            item_id = (
                current if current in frontier.eligible or lifted else apply_rank(frontier.eligible, None)[0]
            )
        assert item_id is not None, "the question screen implies a non-empty frontier"
        item = pack.items[item_id]
        loc = self._localized(pack.department_code, acc.language)
        text_key, clarified = self._text_key(acc, pack, item_id, loc)
        told = self._told(acc, pack, item_id, loc)
        # RB-47: the one place a wording is picked for who answers. With no answerer chosen this is the
        # signed wording, byte for byte.
        worded = select_wording(
            loc,
            item_id,
            text_key,
            acc.answerer or "patient",
            getattr(self.registry, "answerer_wordings", EMPTY_WORDINGS),
            red_core=acc.red is not None,
            # Arabic speaks to a child in a gendered form: the recorded sex (the appointment's), the
            # masculine when it is not known.
            girl=(acc.answers.get("sex") or {}).get("value") == "kadin",
            source_tr=item.text_tr,
        )
        labels = worded.options or {}
        # Same keys in every language: ``*_tr`` fields carry the session language's text.
        question = {
            "item_id": item.id,
            "kind": item.kind,
            "language": loc.language,
            "text_tr": worded.text,
            # The item's signed short label: the booth names the question in its guide lines.
            "label_tr": loc.labels[item.id],
            "help_tr": worded.help,
            # Why a universal red flag is asked (pack revision 7, C1); null: the booth's generic line.
            # The signed reason addresses the parent, so a child wording carries none.
            "why_tr": None if worded.source == "child" else loc.why.get(item.id),
            "options": [
                {"code": o.code, "text_tr": labels.get(o.code) or loc.options[item.id][o.code]}
                for o in item.options
            ],
            "unit": None if item.unit is None else _unit(item.unit.code, loc.units[item.id], loc.language),
            "allow_skip": item.allow_skip and not item.red_flag,
            "allow_unknown": item.allow_unknown,
            "tier": item.tier,
            "group_id": item.group_id,
            "min": item.min,
            "max": item.max,
            "clarified": clarified,
            "clip_sha256": worded.sha256,
            # Owner decision A (the admin's media banners, #481): a line in another language with no lip-sync
            # video of its own plays the Turkish line's video under its own voice. The booth finds that video
            # by this key: the Turkish clip key of the same wording (same answerer, same red-core choice).
            # Null in Turkish, where ``clip_sha256`` is that key. Text only: rules and triage never read it.
            "video_key_tr": None
            if loc.language == "tr"
            else self._video_key_tr(pack, item_id, text_key, acc.answerer or "patient", acc.red is not None),
            "context": self._context(acc, pack, item_id),
            "told": told,
            # Pack revision 10 (round-8 F7): the question put as a check of what the story told, from
            # the signed template, the item's signed label and the told value's signed text. The
            # signed question (``text_tr``) stays as it is: "Hayır" rejects the told fact and the
            # question is asked as usual. Null when nothing is told.
            "confirm_tr": None
            if clarified
            else self._confirm_text(item, told, loc.language, pack, loc=loc, acc=acc),
        }
        named = self._onset_named(acc, pack, item_id, loc.language, clarified, worded.source)
        if named is not None:
            # Kit 3f.2e (owner test): the onset question names what started ("Göğüs ağrınız ne zaman
            # başladı?"); wording only, keyed as its own clip (said live until one is made).
            question["text_tr"] = named
            question["clip_sha256"] = clip_sha256(normalise_clip_text(named, "tr"), "tr")
        if acc.answerer is not None:
            question |= {"audience": worded.audience, "wording": worded.source}
        page = pack.pages.get(item_id)
        if page is not None and acc.answerer != "child":
            # Pack revision 41 (owner decision 214): the numbers this gate opens, shown on the same screen.
            # Each is still its own item: the booth answers the gate, then each number (P2: triage reads the
            # answers).
            question["page"] = {
                "id": page.id,
                "text_tr": loc.clips[
                    f"page:{page.id}:proxy"
                    if acc.proxy and f"page:{page.id}:proxy" in loc.clips
                    else f"page:{page.id}:text"
                ].text,
                "help_tr": loc.clips[f"page:{page.id}:help"].text
                if f"page:{page.id}:help" in loc.clips
                else None,
                "items": [
                    {
                        "item_id": i,
                        "label_tr": loc.clips[f"page:{page.id}:label:{i}"].text,
                        "min": pack.items[i].min,
                        "max": pack.items[i].max,
                    }
                    for i in page.items
                ],
            }
        return question

    @staticmethod
    def _onset_named(
        acc: _Acc, pack: CompiledPack, item_id: str, language: str, clarified: bool, source: str | None
    ) -> str | None:
        """The onset question naming the told or confirmed complaint (:mod:`onset_subject`), or None:
        not an onset item, not Turkish, a rephrasing after "Anlamadım", or a child answering in their own
        signed words. A paediatric pack (its onset asked of the parent) says "Çocuğunuzun …", a relative
        typing for the patient "Hastanın …"."""
        if item_id not in ONSET_ITEMS or language != "tr" or clarified or source == "child":
            return None
        onset = pack.items.get("onset")
        if onset is not None and str(onset.text_tr or "").startswith("Çocuğunuzun"):
            whose: str | None = "Çocuğunuzun"
        elif acc.proxy:
            whose = "Hastanın"
        else:
            whose = None
        answers = {**SessionEngine._told_values(acc), **{k: v["value"] for k, v in acc.answers.items()}}
        text = onset_text(item_id, answers, whose=whose)
        return text if text in SIGNED_TR else None  # only the signed table's words (C-MED gate 3f.2e)

    @staticmethod
    def _text_key(
        acc: _Acc, pack: CompiledPack, item_id: str, loc: LocalizedPack | None = None
    ) -> tuple[str, bool]:
        """The clip key of the wording to show and whether it is a rephrasing ("Anlamadım").

        Pack revision 15: the first "not understood" shows the plain-language wording
        (``text_simple_tr``, sign-off item 15) when the item has one, else the clarify template; later
        ones the clarify template, else the plain wording. Otherwise the first signed variant whose
        condition holds on confirmed answers (``text_variants``, sign-off item 16), else the question.
        Pack revision 16 (sign-off item 8, sim review r17 m6): a value the story told and the patient has
        not yet confirmed (``_told_values``) counts too, under the confirmed answers ("no fever" told
        skips the fever half). Wording only: triage still reads confirmed answers (P2)."""
        times = acc.not_understood.get(item_id, 0)
        simple = item_id in pack.simple
        clarify = item_id in pack.clarify
        if times > 0 and (simple or clarify):
            if simple and (times == 1 or not clarify):
                return f"item:{item_id}:simple", True
            return f"clarify:{item_id}", True
        clips = pack.clips if loc is None else loc.clips
        if acc.proxy and f"item:{item_id}:proxy" in clips:
            # Pack revision 20 (sign-off item 7): a relative types for the patient: the signed
            # third-person wording of the same question ("Hastanın yaşı kaç?"). Pack revision 23: before
            # a variant, which addresses the patient ("Anne ya da babanızda …"; none has a relative's form).
            # C-MED ruling (i), 2026-12-29: only where the session language has that wording signed; else
            # the signed patient wording of that language, as in v1.0.0.
            return f"item:{item_id}:proxy", False
        answers = {**SessionEngine._told_values(acc), **{k: v["value"] for k, v in acc.answers.items()}}
        for n, variant in enumerate(pack.variants.get(item_id, ())):
            if evaluate_predicate(variant.when, answers):
                return f"item:{item_id}:variant:{n}", False
        return f"item:{item_id}:text", False

    def _confirm_text(
        self,
        item: Any,
        told: dict[str, Any] | None,
        language: str,
        pack: CompiledPack | None = None,
        *,
        loc: LocalizedPack | None = None,
        acc: _Acc | None = None,
    ) -> str | None:
        """The told-confirm text, or None: nothing told, a yes/no item told other than "yes" or "no"
        ("Evet" must mean the told value), or no phrase file with the template. Pack revision 22 (sign-off
        item SC8, sim review r24 F5): a yes/no item that is no red flag, told "no" ("ateşim yok"), is put as
        "Anlattığınıza göre ateş yok, doğru mu?" (``told_confirm_absent``); a red flag told "no" is still
        asked as its own question (a check invites "evet", and a wrong "no" on a red flag must never be
        confirmed by habit). Review of revision 22: nor an item a RED rule reads whose "yes" opens a red flag
        (``guards_red_flag``: dahiliye's fever opens ``low_urine``), read as carefully as a red flag."""
        if told is None:
            return None
        own = self._told_wording(item, told, loc, acc)
        if own is not None:
            return own
        if told.get("part"):
            # Finding 13: the generic check would show the item's whole label ("Dinlenirken 20 dakikadan uzun
            # göğüs ağrısı: Evet"), the untold part too: no check, the signed question is asked.
            return None
        directory = getattr(self.registry, "phrases_dir", None)
        if directory is None:
            return None
        if item.kind == "yes_no" and told["value"] == "no":
            if item.red_flag or (pack is not None and guards_red_flag(pack, item.id)):
                return None
            return told_absent_text(directory, language, told["label_tr"])
        if item.kind == "yes_no" and told["value"] != "yes":
            return None
        return told_confirm_text(directory, language, told["label_tr"], told["value_tr"])

    @staticmethod
    def _told_wording(
        item: Any, told: Mapping[str, Any], loc: LocalizedPack | None, acc: _Acc | None
    ) -> str | None:
        """Pack revision 33 (owner decision 152, signed in decision 160): the item's own confirmation of a
        told "yes" ("Göğsünüzde ağrı, baskı ya da sıkışma olduğunu söylediniz. Doğru anladım mı?") in the
        session language, the relative's in a relative's session; None for anything else (no wording, a told
        "no" or another value, a child answering: the child's own words are signed for the question only).
        Wording only: "Evet" is the told "yes", "Hayır" asks the signed question, triage reads the answer
        (P2)."""
        if loc is None or item.kind != "yes_no" or told.get("value") != "yes":
            return None
        if acc is not None and acc.answerer == "child":
            return None
        keys = [f"item:{item.id}:told"]
        if acc is not None and acc.proxy:
            keys.insert(0, f"item:{item.id}:told_proxy")
        part = told.get("part")
        if part:
            # C-SIM verify-5 finding 13 (C-MED ruling (a)): the story told only this part ("yarım saattir",
            # no word of rest): the check states that part and asks the other ("… 20 dakikadan uzun
            # sürdüğünü söylediniz. Dinlenirken mi başladı?"). Without that wording no check claims the
            # untold part: the signed question is asked.
            keys = [f"{k}_{part}" for k in keys]
        clip = next((loc.clips[k] for k in keys if k in loc.clips), None)
        return None if clip is None else clip.text

    @staticmethod
    def _fact_value_tr(pack: CompiledPack, fact: _Fact, loc: LocalizedPack) -> str:
        """The fact as the end check shows it; with the duration its own clause stated (pack
        revision 7, A4a): "Birkaç ay önce ya da daha da önce (2 ay önce)"."""
        shown = render_value(pack.items[fact.item_id], fact.value, loc)
        related = fact.related or fact.shown_related
        answers = {i: {"value": v} for i, v in related}
        stated = [
            composed_value(i, render_value(pack.items[i], v, loc), answers, loc.language)
            for i, v in related
            if pack.items[i].kind in ("number", "scale")
        ]
        return f"{shown} ({', '.join(stated)})" if stated else shown

    @staticmethod
    def _told(acc: _Acc, pack: CompiledPack, item_id: str, loc: LocalizedPack) -> dict[str, Any] | None:
        """The pending fact the patient already told for an item asked directly (a red flag or a RED
        input told in the story is still asked, P6/P9): its signed label and rendered value, so the
        booth puts the question as a check of what was said, not a cold question (sim review r3
        M6). Never the patient's words: free-text values are left out."""
        fact_id, fact = next(
            ((k, f) for k, f in acc.facts.items() if f.item_id == item_id and f.status == "pending"),
            (None, None),
        )
        item = pack.items[item_id]
        if fact is None or item.kind == "free_text" or fact.conflict or _special(fact.value):
            return None
        return {
            "label_tr": loc.labels[item_id],
            "value_tr": render_value(item, fact.value, loc),
            "origin": fact.origin,
            # Pack revision 10 (F7): "Evet" to the check answers with this value; "Hayır" asks the question.
            "value": fact.value,
            "fact_id": fact_id,
            # Finding 13: the story told only this part of the item (null: all of it).
            "part": fact.told_part,
        }

    def _project(
        self, acc: _Acc, frontier: Frontier | None, before: dict[str, Any] | None = None
    ) -> EngineState:
        pack = self.registry.pack(acc.department) if acc.department else None
        screen = self._screen(acc, frontier, pack)
        booked = None
        if acc.booked is not None and self.registry.has(acc.booked):
            booked = {"code": acc.booked, "name_tr": self.registry.pack(acc.booked).name_tr}
        # The pod (flow 2) has no level at any point (owner decision 145).
        triage: dict[str, Any] = {
            "level": None if acc.flow == 2 else "GREEN",
            "rules_fired": [],
            "yellow_review": [],
        }
        staff_triage: dict[str, Any] | None = None
        if acc.flow == 2:
            staff_triage = {
                "clinical_severity": "non_red",
                "rules_fired": [],
                "unknown_rules": [],
                "told_then_denied": [],
            }
        red = None
        pending: list[dict[str, Any]] = []
        time_left = None
        if pack is not None and frontier is not None:
            result = self._triage(acc, pack)
            fired = list(result.rules_fired)
            level = result.level
            if acc.red is not None:
                level = "RED"
                fired = list(dict.fromkeys([acc.red[0], *fired]))
                # C-FLOW v1.0.1: a RED from words (harm_words) in a pack without the item shows the signed
                # script of the item's own pack.
                script_pack = self.registry.pack(acc.red_pack) if acc.red_pack else pack
                loc = self._localized(script_pack.department_code, acc.language)
                clip = loc.clips[f"red:{acc.red[1]}"]
                red = {
                    "script_id": acc.red[1],
                    "language": loc.language,
                    "text_tr": clip.text,  # shown and spoken to the patient, session language
                    "clip_sha256": clip.sha256,
                    "staff_text_tr": script_pack.red_scripts[acc.red[1]],  # Turkish, for staff
                }
            triage = {"level": level, "rules_fired": fired, "yellow_review": list(result.yellow_review)}
            if acc.flow == 2:
                marked = list(acc.red_marks)
                staff_triage = {
                    "clinical_severity": "red" if marked else "non_red",
                    "rules_fired": marked,
                    "unknown_rules": list(acc.unknown_marks),
                    "told_then_denied": list(acc.told_denied_marks),
                }
                # Owner decision 145: the pod has no level; its severity is staff_triage, red or non_red.
                triage = {"level": None, "rules_fired": [], "yellow_review": []}
            loc = self._localized(pack.department_code, acc.language)
            for fid in self._pending(acc):
                f = acc.facts[fid]
                pending.append(
                    {
                        "fact_id": fid,
                        "item_id": f.item_id,
                        "label_tr": loc.labels[f.item_id],
                        "value_tr": self._fact_value_tr(pack, f, loc),
                        "value": f.value,
                        "spans": f.spans,
                        "source_text_ref": "narrative",
                        "origin": f.origin,
                        "confidence": "needs_check",
                        # Story facts folded into this one disagreed ("ağrı var" … "şimdi ağrı yok").
                        "conflict": f.conflict,
                        # The derived values the same clause stated, confirmed with the fact (A4a).
                        "related": [{"item_id": i, "value": v} for i, v in f.related],
                    }
                )
                if f.shown_related and not f.related:
                    # The duration the first clause stated, for the told display only (r8 F9; r9
                    # m6: the summary reads "3 hafta önce", never only "Birkaç hafta önce").
                    pending[-1]["shown_related"] = [{"item_id": i, "value": v} for i, v in f.shown_related]
            elapsed = _active_s(acc, acc.first_at, acc.last_at)
            time_left = max(0, int(pack.budget.time_cap_s.value - elapsed))
        # Sim review r9 m5: the question count counts questions; the told facts waiting for the end
        # check are counted on their own (``told``), so one reply never moves it by two.
        answered = len(set(acc.answers) | set(acc.skipped)) if pack is not None else 0
        told = max(0, self._answered_count(acc, pack) - answered) if pack is not None else 0
        askable = len(frontier.askable) if frontier else 0
        total = acc.total_shown if acc.total_shown is not None else answered + askable
        stop = bool(frontier is not None and (acc.red is not None or self._questioning_done(acc, frontier)))
        return EngineState(
            screen=screen,
            department=acc.department,
            department_name_tr=pack.name_tr if pack else None,
            booked_department=booked,
            language=acc.language,
            mode=acc.mode,
            pack_hash=pack.hash if pack else None,
            question=self._question(acc, pack, frontier)
            if screen == "question" and pack and frontier
            else self._question(acc, pack, frontier, self._core_item(acc))
            if screen == "red_core" and pack and frontier
            else None,
            eligible=list(frontier.eligible) if frontier and acc.red is None else [],
            candidates=list(frontier.candidates) if frontier and acc.red is None else [],
            precedence=self._precedence(acc, pack, frontier),
            deferred=sorted(self._deferred(acc, pack)) if pack is not None else [],
            narrative=self._narrative(acc, pack)
            | {
                "follow_waiting": self._follow_waiting(acc, pack, frontier, screen),
                "story_reopen": self._story_reopen(acc, pack, frontier, screen),
            },
            active_items=list(frontier.active) if frontier else [],
            provisional_items=sorted(frontier.provisional_only) if frontier else [],
            progress={
                "answered": answered,
                "told": told,
                "estimated_total": total,
                "fraction": acc.progress_max,
            },
            time_left_s=time_left,
            triage=triage,
            red=red,
            pending_confirmations=pending,
            told_denied=self._told_denied(acc) if TOLD_GATE_KEPT else {},
            stop=stop,
            coverage=dict(frontier.coverage)
            if frontier
            else {"t0": 0.0, "t1": 0.0, "red_flags": 0.0, "t2": 0.0},
            can_finish_early=screen == "question",
            finish_early=acc.finish_early,
            consent_scopes=list(acc.scopes),
            answers={k: dict(v) for k, v in acc.answers.items()},
            skipped=list(acc.skipped),
            planner_added=list(acc.planner_added),
            presented=list(acc.presented),
            questions_answered=acc.questions_answered,
            approved_sections=[s.id for s in pack.sections if s.id in acc.approved] if pack else [],
            readback_recording_id=acc.readback_id,
            signed_document_id=acc.signed_id,
            started_at=_iso(acc.first_at),
            last_event_at=_iso(acc.last_at),
            stopped_at=_iso(acc.stop_at),
            last_seq=acc.last_seq,
            rejected_events=list(acc.rejected),
            final_check=acc.final_check,
            waived={k: list(v) for k, v in acc.waived.items()},
            askable=list(frontier.askable) if frontier and acc.red is None else [],
            panel_upcoming=self._panel_upcoming(acc, pack, frontier),
            panel_before=before if acc.red is None else None,
            red_core=self._red_core(acc),
            informant="proxy" if acc.proxy else "patient",
            flow=acc.flow,
            red_marks=[
                {"rule_id": rule_id, "at": _iso(mark["at"]), "seq": mark["seq"], "items": list(mark["items"])}
                # C-FLOW v1.0.1: a RED from words carries its item's signed label (harm_words).
                | ({"label_tr": mark["label_tr"]} if "label_tr" in mark else {})
                for rule_id, mark in acc.red_marks.items()
            ],
            unknown_marks=[
                {"rule_id": rule_id, "at": _iso(mark["at"]), "seq": mark["seq"], "items": list(mark["items"])}
                for rule_id, mark in acc.unknown_marks.items()
            ],
            told_denied_marks=[
                {"item_id": item_id, "at": _iso(mark["at"]), "seq": mark["seq"]}
                | ({"rule": mark["rule"]} if "rule" in mark else {})
                for item_id, mark in sorted(acc.told_denied_marks.items(), key=lambda kv: kv[1]["seq"])
            ],
            told_denied_gate_marks=[
                {"item_id": item_id, "at": _iso(mark["at"]), "seq": mark["seq"]}
                for item_id, mark in sorted(acc.told_denied_gate_marks.items(), key=lambda kv: kv[1]["seq"])
            ],
            retold_flags=[
                {**copy.deepcopy(entry), "current": copy.deepcopy(acc.answers.get(item_id))}
                for item_id, entry in sorted(acc.retold.items(), key=lambda kv: kv[1]["said"]["seq"])
            ],
            staff_triage=staff_triage,
            confirmed_facts=[
                {"item_id": item_id, **mark}
                for item_id, mark in sorted(acc.confirmed.items(), key=lambda kv: kv[1]["seq"])
            ],
            story_decision=(
                {"decision": acc.story_decision[0], "story_sha256": acc.story_decision[1]}
                if acc.story_decision is not None
                else None
            ),
            answerer=acc.answerer,
            answerer_log=[dict(row) for row in acc.answerer_log],
            handover=self._handover_view(acc, screen),
            harm_words=self._harm_view(acc),
        )

    def _precedence(self, acc: _Acc, pack: CompiledPack | None, frontier: Frontier | None) -> dict[str, int]:
        """Eligible item → follow-up group: 0 red flag or required T0, 1 related to what the patient
        described, 2 the rest (what the ranker is told about each candidate)."""
        if pack is None or frontier is None or acc.red is not None:
            return {}
        related = self._related(acc, pack) if acc.extraction_done else frozenset()
        return {i: follow_up_group(pack, related, i) for i in frontier.eligible}

    def _narrative(self, acc: _Acc, pack: CompiledPack | None) -> dict[str, Any]:
        """Narrative phase: turns, the signed limits in force, and the items the patient's words
        cover so far (signed labels only)."""
        time_left = None
        if acc.narrative_time_cap_s is not None:
            started = acc.narrative_started_at or acc.last_at
            used = _active_s(acc, started, acc.last_at)
            time_left = max(0, int(acc.narrative_time_cap_s - used))
        covered: list[dict[str, str]] = []
        if pack is not None:
            loc = self._localized(pack.department_code, acc.language)
            seen: set[str] = set()
            for f in self._described(acc):
                if f.status in _SETTLED or f.item_id in seen:
                    continue
                seen.add(f.item_id)
                status = "confirmed"
                if f.status == "pending":
                    # m4: an urgent item (red flag, RED input) told in the story is still asked
                    # directly and first (P6/P9), so it is not waiting for the end check.
                    status = "will_ask" if self._fact_urgent(acc, pack, f) else "pending"
                covered.append(
                    {
                        "item_id": f.item_id,
                        "label_tr": loc.labels[f.item_id],
                        "status": status,
                        "origin": f.origin,
                    }
                )
        return {
            "open": not acc.extraction_done,
            "follow_prompt": self._follow_prompt(acc, pack),
            "turns": acc.narrative_turns,
            "max_turns": acc.narrative_max_turns,
            "time_cap_s": acc.narrative_time_cap_s,
            "time_left_s": time_left,
            "closed_reason": acc.narrative_closed,
            "covered": covered,
        }

    def _follows(self, acc: _Acc, pack: CompiledPack) -> tuple[Any, ...]:
        follows = getattr(self.registry, "open_prompts", None)
        return follows.follow.get(pack.department_code, ()) if follows is not None else ()

    def _follow_told(self, acc: _Acc) -> set[str]:
        return set(acc.answers) | {f.item_id for f in self._described(acc) if f.status not in _SETTLED}

    def _follow_prompt(self, acc: _Acc, pack: CompiledPack | None) -> dict[str, Any] | None:
        """RB-22: the next signed follow prompt of the open story, or None. Once every turn is read, with a
        turn left; the prompts go in order (never back to one passed over) and one is asked only while the
        story so far leaves one of its ``covers`` untold (told in the story or answered; a told "no" counts
        as told). A prompt that waits for the red flags (``after_red_flags``, owner decision 111) is asked
        only in the story opened again for it. An entry that covers a red flag or an item a RED rule reads
        is never used: prompts only invite the story, red flags stay direct questions (P6)."""
        if (
            pack is None
            or acc.extraction_done
            or acc.narrative_turns < 1
            or acc.narrative_turns < acc.narrative_submitted
            or acc.narrative_turns >= acc.narrative_max_turns
        ):
            return None
        entries = self._follows(acc, pack)
        if acc.follow_open is not None:
            if acc.follow_open in acc.follow_asked:
                return None
            return self._offered(acc, acc.follow_open, entries[acc.follow_open - 1])
        told, urgent = self._follow_told(acc), self.urgent_items(pack)
        alerted = self._story_red_flag_told(acc, pack)
        for n in range(max(acc.follow_asked, default=0) + 1, len(entries) + 1):
            entry = entries[n - 1]
            if urgent & set(entry.covers):
                continue
            if n == 1 and alerted:
                continue  # pack revision 31 (decision 134, N6): the red-flag checks come next
            if entry.after_red_flags:
                return None  # waits for the red flags (``follow_waiting``)
            if not set(entry.covers) <= told:
                return self._offered(acc, n, entry)
        return None

    def _story_red_flag_told(self, acc: _Acc, pack: CompiledPack) -> bool:
        """Pack revision 31 (decision 134, sim review r26 N6): the story told a red flag that a RED rule reads
        as "yes", still waiting for its check: the case the booth alerts the staff for at once
        (``story_red_flag_alerted``). Follow prompt 1 is then not offered; prompt 2 stays."""
        inputs: set[str] = set()
        for rule in pack.red_rules:
            inputs |= _predicate_items(rule.when)
        return any(
            f.value == "yes"
            and f.status == "pending"
            and f.item_id in inputs
            and f.item_id in pack.items
            and pack.items[f.item_id].red_flag
            for f in self._described(acc)
        )

    @staticmethod
    def _offered(acc: _Acc, n: int, entry: Any) -> dict[str, Any] | None:
        text = entry.text(acc.language)
        return None if text is None else {"n": n, "text_tr": text, "covers": list(entry.covers)}

    def _follow_waiting(
        self, acc: _Acc, pack: CompiledPack | None, frontier: Frontier | None, screen: str
    ) -> int | None:
        """Owner decision 111: the follow prompt the API should open the story again for
        (``narrative_reopened`` with ``follow_prompt``), or None. Only in the question phase once no
        red-flag question is due, never after RED or once the end check began, with a turn left; the next
        prompt in order that waits for the red flags, is in the session language and still has a
        ``covers`` item untold."""
        if (
            pack is None
            or frontier is None
            or screen != "question"
            or acc.red is not None
            or acc.final_check
            or acc.narrative_closed is None
            or acc.narrative_turns >= acc.narrative_max_turns
            or self._red_flags_due(acc, pack, frontier)
        ):
            return None
        entries = self._follows(acc, pack)
        told, urgent = self._follow_told(acc), self.urgent_items(pack)
        start = max(acc.follow_asked | acc.follow_reopened, default=0) + 1
        for n in range(start, len(entries) + 1):
            entry = entries[n - 1]
            if not entry.after_red_flags or urgent & set(entry.covers) or entry.text(acc.language) is None:
                continue
            if not set(entry.covers) <= told:
                return n
        return None

    def _story_reopen(
        self, acc: _Acc, pack: CompiledPack | None, frontier: Frontier | None, screen: str
    ) -> str | None:
        """Site retest P0 (sim review r13 M6 with owner decision 111's order): the told red flag whose
        "no" lets the story that red flag closed open again (``narrative_reopened`` with ``item_id``), or
        None. Only in the question phase (or at the batched check, before it began) once no red-flag
        question is due (:meth:`_red_flags_due`): what the same story told beside the denied flag (a chest
        pain and its red flags) is asked before the story screen comes back. Never after RED, once the end
        check began, a second time, with no turn left, while another told red flag waits for its check or
        once a red flag was answered "yes"."""
        if (
            pack is None
            or frontier is None
            or screen not in ("question", "confirm")  # as the API's M6 check: the end check's turn too
            or acc.red is not None
            or acc.final_check
            or acc.closed
            or acc.narrative_closed != "red_flag"
            or acc.narrative_reopened
            or acc.narrative_turns >= acc.narrative_max_turns
        ):
            return None
        red = {i for i, item in pack.items.items() if item.red_flag}
        if any(a.get("value") == "yes" for i, a in acc.answers.items() if i in red):
            return None
        told = [f for f in self._described(acc) if f.item_id in red and f.value == "yes"]
        if any(f.item_id not in acc.answers for f in told):
            return None  # another told red flag is still to be asked
        if self._red_flags_due(acc, pack, frontier):
            return None
        denied = [f.item_id for f in told if acc.answers[f.item_id].get("value") == "no"]
        return denied[0] if denied else None

    def _red_flags_due(self, acc: _Acc, pack: CompiledPack, frontier: Frontier) -> frozenset[str]:
        """Sim review r26 N1: the questions that must come before the story opens again for a follow
        prompt (owner decision 111: the red flags first). A red flag still to ask (eligible now or held
        behind another question), a told red flag or told RED-rule input waiting for its check (the
        story's pre-alert: "bebek kıpırdamıyor", the head strike), and an unanswered T0 question (asked
        with the red flags, :func:`follow_up_group`) whose answer could still open an unanswered red flag
        (pregnancy, sex, ``headache_present``, ``recent_injury``). Ordering only (P2).

        Sim review r27 N1 gap: the gates are followed back. An unanswered T0 gate that is not askable yet
        (kadın doğum: ``pregnancy``, opened by the sex) is itself a target, so the askable gate in front of
        it (``sex``) is due too."""
        askable = frozenset(frontier.askable)
        due = {i for i in askable if i in pack.items and pack.items[i].red_flag}
        due |= askable & self._urgent(acc, pack)
        answers = {k: v["value"] for k, v in acc.answers.items()}
        done = set(acc.answers) | set(acc.skipped)
        targets = {i for i, item in pack.items.items() if item.red_flag and i not in done}
        seen: set[str] = set()
        while True:
            later: set[str] = set()
            for trigger in pack.triggers:
                opened = set(trigger.activate_items) | {
                    i for i, item in pack.items.items() if item.module in trigger.activate_modules
                }
                if not opened & targets:
                    continue
                open_gates = {
                    i
                    for i in _predicate_items(trigger.when) - done
                    if i in pack.items and pack.items[i].tier == "T0"
                }
                if not open_gates or _may_hold(trigger.when, answers, open_gates) is not None:
                    continue
                due |= open_gates & askable
                later |= open_gates - askable - targets - seen
            if not later:
                return frozenset(due)
            seen |= later
            targets |= later

    # ----------------------------------------------------------------- facade
    def static_next(self, state: EngineState) -> str | None:
        if state.screen != "question" or not state.eligible:
            return None
        return state.eligible[0]

    def choose_next(self, state: EngineState, ranked: str | None) -> str | None:
        """P3: the ranker's pick if it is in the candidate slice (always eligible), else the head of
        the follow-up order."""
        if state.screen != "question":
            return None
        return apply_rank(tuple(state.candidates or state.eligible), ranked)[0]

    def merge_plan(self, state: EngineState, add_items: list[str]) -> list[str]:
        """P5: the planner's additions that are catalogue items not yet active or covered."""
        if state.department is None or state.screen not in {"narrative", "confirm", "question"}:
            return []
        pack = self.registry.pack(state.department)
        already = frozenset(state.active_items) | frozenset(state.answers) | frozenset(state.skipped)
        return apply_plan(pack, already, add_items)

    def patient_summary(
        self,
        state: EngineState,
        language: str | None = None,
        lists: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
    ) -> dict[str, Any]:
        """Patient-view summary in ``language`` (default: the session language). Pass ``"tr"`` for
        the hospital's Turkish record of the same answers.

        A fact the patient told but has not confirmed (``pending_confirmations``; on a RED there is no
        end check, so every told fact stays so) shows ``told_unconfirmed`` with "Anlattınız, kontrol
        edilmedi: <value>", never "Sorulmadı" (sim review r8 F2). Never in the read-back, never an
        answer; the summary screen itself comes only once nothing is pending. ``lists``: the entries
        recorded with list answers, read from the vault by the API, for the story brief's medicines."""
        pack = self._pack(state)
        # C-FLOW v1.0.1 (onvizit_protocols.handover): the relative's summary never shows a patient-only item.
        private = handover_private(state.informant)
        return build_patient_summary(
            pack,
            [i for i in state.active_items if i not in state.provisional_items and i not in private],
            {k: v for k, v in state.answers.items() if k not in private},
            [i for i in state.skipped if i not in private],
            set(state.approved_sections),
            # The pod (flow 2) has no level (owner decision 145); its callers show the clinical
            # severity instead, so the text the summary picks for a level is never read there.
            state.triage["level"] or "GREEN",
            self._localized(pack.department_code, language or state.language),
            told=told_from_pending(state.pending_confirmations),
            told_label=TOLD_PATIENT_TEXT,
            told_related=told_related_from_pending(state.pending_confirmations),
            lists=lists,
        )

    def staff_summary(
        self,
        state: EngineState,
        lists: Mapping[str, Sequence[Mapping[str, Any]]] | None = None,
        said: Mapping[str, str] | None = None,
    ) -> dict[str, Any]:
        """Staff/clinician view (Turkish, never signed by the patient): the patient summary plus every
        fact the patient told but has not confirmed, marked "Hasta anlattı (doğrulanmadı)". Its
        ``readback_text_tr`` is the third-person story brief ("Hasta … tarif ediyor"), told facts last.
        ``said`` (sim review r30 T5): the patient's words kept for a "Bilmiyorum" answer, read by the story
        brief in place of "does not know" (``build_patient_summary``)."""
        pack = self._pack(state)
        return build_patient_summary(
            pack,
            [i for i in state.active_items if i not in state.provisional_items],
            state.answers,
            state.skipped,
            set(state.approved_sections),
            # The pod (flow 2) has no level (owner decision 145); its callers show the clinical
            # severity instead, so the text the summary picks for a level is never read there.
            state.triage["level"] or "GREEN",
            self._localized(pack.department_code, "tr"),
            told=told_from_pending(state.pending_confirmations),
            told_related=told_related_from_pending(state.pending_confirmations),
            voice="staff",
            contradicted=state.told_denied,
            lists=lists,
            said=said,
        )

    def collected(self, state: EngineState, language: str | None = None) -> dict[str, Any] | None:
        """The patient's live "collected information" panel in ``language`` (default: the session
        language), see :func:`~onvizit_protocols.summary.build_collected`. None before a department
        is set and on RED (the panel is hidden). Display only: never read by triage (P2) or the
        summary, and a function of the state alone (P15)."""
        if state.department is None or state.red is not None or state.triage.get("level") == "RED":
            return None
        pack = self._pack(state)
        question = state.question or {}
        asking = question.get("item_id") if state.screen == "question" else None
        upcoming = state.askable if state.panel_upcoming is None else state.panel_upcoming
        not_needed, added = self._panel_marks(state, pack, asking, upcoming)
        # C-FLOW v1.0.1 (onvizit_protocols.handover): the relative's panel never shows a patient-only item.
        private = handover_private(state.informant)
        return build_collected(
            pack,
            {k: v for k, v in state.answers.items() if k not in private},
            [i for i in state.skipped if i not in private],
            asking=asking,
            upcoming=upcoming,
            pending=state.pending_confirmations,
            localized=self._localized(pack.department_code, language or state.language),
            not_needed=not_needed,
            added=added,
            previous=(state.panel_before or {}).get("changed") or {},
        )

    @staticmethod
    def _panel_marks(
        state: EngineState, pack: CompiledPack, asking: str | None, upcoming: Sequence[str]
    ) -> tuple[dict[str, tuple[str, str | None]], dict[str, str]]:
        """What the latest patient turn changed in the panel's plan (``state.panel_before``), for one
        state. ``not_needed``: a row the previous panel planned that is now covered by another answer
        (``item_covered``, the covering item) or out of the plan's scope (no longer active); never a red
        flag, and never a row the question budget dropped (it just leaves the list). ``added``: a row
        newly planned whose opening trigger reads an item the patient answered, corrected or told in
        this turn (that item). Display only (P2), a function of the state (P15)."""
        before = state.panel_before
        if not before:
            return {}, {}
        pending = {f.get("item_id") for f in state.pending_confirmations}
        shown = set(state.answers) | set(state.skipped) | pending | set(upcoming) | {asking}
        active = set(state.active_items)
        not_needed: dict[str, tuple[str, str | None]] = {}
        for item_id in before.get("planned", []):
            if item_id in shown or item_id not in pack.items or pack.items[item_id].red_flag:
                continue
            if item_id in state.waived:
                by = next((b for b in state.waived[item_id] if b in pack.items), None)
                not_needed[item_id] = ("covered_by", by)
            elif item_id not in active:
                not_needed[item_id] = ("out_of_scope", None)
        fresh = (set(state.answers) | pending) - set(before.get("told", [])) | set(before.get("changed", {}))
        planned = set(before.get("planned", []))
        added: dict[str, str] = {}
        for item_id in upcoming:
            if item_id in planned or item_id not in pack.items:
                continue
            module = pack.items[item_id].module
            for trigger in pack.triggers:
                if item_id not in trigger.activate_items and module not in trigger.activate_modules:
                    continue
                openers = [i for i in pack.item_order if i in _predicate_items(trigger.when) & fresh]
                if openers:
                    added[item_id] = openers[0]
                    break
        return not_needed, added

    def red_trigger(self, state: EngineState) -> dict[str, Any] | None:
        """The RED rule that ended the session, its script and the items its condition reads (pack
        order); None when the session is not RED."""
        if state.red is None or state.department is None:
            return None
        pack = self._pack(state)
        fired = state.triage.get("rules_fired") or []
        rule = next((r for r in pack.red_rules if fired and r.id == fired[0]), None)
        if rule is None:
            return None
        read = _predicate_items(rule.when)
        return {
            "rule_id": rule.id,
            "script_id": rule.script_id,
            "item_ids": [i for i in pack.item_order if i in read],
        }


#: Sim review r13 M4: the origin of the pending fact an answer read with a check leaves in the end check.
ANSWER_CHECK = "answer_check"
#: C-MED ruling 8020546853 (C-SIM finding 2, P0): a fact the story told ("Dün evde düştüm") that gates red
#: flags keeps them asked after the patient's answer to the gate says "no" ("düşmedim"); the answer is stored
#: as given, the red flags' own answers decide triage, so this only raises it. It widens the signed
#: revision 29 S1 scope ("never for a told fall"); the owner signed it off as revision 30 (#271 8022577785),
#: with the staff wording «Çelişki: {label}: hikâyede “{told}” anlattı; soruda “{answer}” dedi.»
TOLD_GATE_KEPT = True

#: C-MED proposal 8026271250, approved by the owner behind this switch (on: C-MED gate #271 8028086632): RED
#: rules below may read the story's told value of an input the patient then denied (``_told_denied``: the
#: «düştüm» a «düşmedim» contradicted), only when every other input they read is the patient's own answer and
#: the rule needs at least one of those own answers (decision A: never on denied told inputs alone).
#: Escalation only: a rule that holds on the answers alone fires as before, a told value never lowers a level,
#: the stored answer stays as given and the item gets the staff «Çelişki» line (``told_denied_marks``).
TOLD_DENIED_RED = True
TOLD_DENIED_RED_RULES = frozenset(
    {
        "r_fall_hip_cannot_bear",  # ortopedi
        "r_septic_joint",  # ortopedi
        "r_uro_fever_colic",  # uroloji
        "r_infant_fever",  # çocuk packs
        "r_low_urine",  # dahiliye, nefroloji
        "r_cp_breathless",  # kardiyoloji
        "r_ectopic_signs",  # kadın doğum
        "r_reliever_failing_severe",  # göğüs hastalıkları
    }
)
#: The fact origins that are the patient's own story (``narrative`` and a later story turn).
_STORY_ORIGINS = frozenset({"narrative", "late"})
#: Owner decision 203: the answer sources that are the patient's own statement of a fact (an answer, a
#: told fact confirmed or edited); never the appointment's data or a derivation.
_PATIENT_SOURCES = frozenset({"answer", "narrative", "narrative_edit", "edit"})
#: Owner decision 203: the pain-site codes a yes to a pain gate states ("Başınız ağrıyor mu?" → "Baş").
_GATE_SITES = {"headache_present": "bas", "chest_pain_present": "gogus", "abdominal_pain": "karin"}
#: Owner decision 203: the orthopaedic ``pain_location`` codes that name one pain site with no side.
_LOCATION_SITE = {"back": "bel", "neck": "boyun"}


def _same_value(a: Any, b: Any) -> bool:
    if isinstance(a, list) and isinstance(b, list):
        return sorted(map(str, a)) == sorted(map(str, b))
    return a == b


def restated_by(item_id: str, value: Any, stated: Mapping[str, Any]) -> str | None:
    """Owner decision 203: the item of ``stated`` (the patient's confirmed or answered facts) that already
    states the told fact ``item_id`` = ``value``, or None. Only the same fact said twice, never an
    inference: the told pain sites every one of which a yes to its pain gate or the orthopaedic "where"
    names ("Baş" after "Başınız ağrıyor mu?" "Evet"; "Bel" after "Bel"), the orthopaedic "where" the
    confirmed pain sites name, and "a pain now" after a yes to a pain gate or a real pain site."""
    if item_id == "pain_sites" and isinstance(value, list) and value:
        named = {site for gate, site in _GATE_SITES.items() if stated.get(gate) == "yes"}
        # The orthopaedic "where" names a site with no side only ("Bel", "Boyun"): a told "Sağ diz" after
        # "Diz" carries a side the patient has not confirmed, so it stays on the end-check card.
        unsided = _LOCATION_SITE.get(str(stated.get("pain_location")))
        if unsided is not None:
            named.add(unsided)
        if all(s in named for s in value):
            return next(
                (g for g, site in _GATE_SITES.items() if site in value and stated.get(g) == "yes"),
                "pain_location",
            )
        return None
    if item_id == "pain_location" and isinstance(value, str):
        sites = stated.get("pain_sites")
        return "pain_sites" if same_site(value, sites) else None
    if item_id == "pain_present" and value == "yes":
        gate = next((g for g in _GATE_SITES if stated.get(g) == "yes"), None)
        if gate is not None:
            return gate
        sites = stated.get("pain_sites")
        if isinstance(sites, list) and any(s not in _NONE_CODES for s in sites):
            return "pain_sites"
    return None


def _predicate_items(p: Predicate) -> set[str]:
    """Item ids a predicate reads."""
    out = {p.item} if p.item else set()
    for sub in [*(p.all_ or []), *(p.any_ or []), *([p.not_] if p.not_ else [])]:
        out |= _predicate_items(sub)
    return out


def _left(frontier: Frontier) -> int:
    """Sim review r16 m12: the questions still to come for the progress display: the askable items the
    question budget leaves room for (``Frontier.expected_left``), else every askable item."""
    left = frontier.expected_left
    return len(frontier.askable) if left is None else min(left, len(frontier.askable))


#: How far the question count's estimated total may rise per question answered (sim review r9 m5, r15 m6).
_TOTAL_STEP = 2

#: Review code (pack revision 9, E1): a red flag the story told ("yes" extracted from the narrative) that
#: the patient then answered "no". A review code only: it never changes the level (P2).
STORY_CONFLICT_CODE = "red_flag_story_conflict"


def _conflict(acc: _Acc, pack: CompiledPack) -> list[str]:
    for f in acc.facts.values():
        item = pack.items.get(f.item_id)
        if item is None or not item.red_flag or f.origin != "narrative":
            continue
        told_yes = f.value == "yes" or any(p.value == "yes" for p in f.parts)
        if told_yes and (acc.answers.get(f.item_id) or {}).get("value") == "no":
            return [STORY_CONFLICT_CODE]
    return []


def _unit(code: str, text: str, language: str) -> dict[str, Any]:
    """A question's unit in the session language; ``forms`` (by CLDR plural category) when the word agrees
    with its number, so the booth's receipt reads "2 дня", never "2 дней"."""
    from .plurals import unit_forms

    forms = unit_forms(text, language)
    return {"code": code, "text_tr": text, **({"forms": forms} if forms else {})}
