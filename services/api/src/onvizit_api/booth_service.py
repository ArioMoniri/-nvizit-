"""Booth session orchestration: event store + protocol engine + inference lanes + MEDLOG + projections."""

from __future__ import annotations

import asyncio
import base64
import binascii
import json
import logging
import re
import time
import uuid
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from functools import cache
from pathlib import Path
from typing import Any

from onvizit_obs import SafeError
from onvizit_protocols import ddx, declined, dialogue, voices
from onvizit_protocols import flow as flow_order
from onvizit_protocols import medicine_clarify as mc
from onvizit_protocols.allergy_recall import recall_for
from onvizit_protocols.answer_support import (
    ItemTerms,
    asks_past_event,
    fold,
    interpret_answer,
    keyword_fallback,
)
from onvizit_protocols.compiler import clip_sha256, normalise_clip_text, speaker_clip_sha256
from onvizit_protocols.decision_model import (
    Choice,
    alert_cues,
    alert_rows,
    capped_items,
    decide,
    dedupe_actions,
    match_alerts,
    settled,
    table_terms,
)
from onvizit_protocols.edit_reading import (
    EDIT_PROTECTED_RED_INPUTS,
    edit_residue,
    read_choice_edit,
    read_yes_no_edit,
)
from onvizit_protocols.engine import premise_skip_allowed, retold_candidate
from onvizit_protocols.frontier import active_modules, red_rule_inputs, t0_order_of_state
from onvizit_protocols.item_mentions import reply_fact_drop, term_score, told_own, told_positive
from onvizit_protocols.item_mentions import tokens as mention_tokens
from onvizit_protocols.item_vocab import yes_cue_missing
from onvizit_protocols.medicines import (
    LIST_OPENERS,
    ability_only,
    allergy_more_none,
    lexicon_named_text,
    list_denied,
    list_display_tr,
    list_kind,
    medicine_classes,
    new_allergies,
    parse_allergies,
    parse_conditions,
    parse_list,
    parse_medicines,
    strip_list_filler,
)
from onvizit_protocols.narrative_fill import (
    AGE_ITEM,
    ALLERGY_ITEM,
    ALLERGY_LIST_ITEM,
    AT_REST_NOW_ITEMS,
    COMPLAINT_ITEM,
    DIABETES_ITEM,
    MEDICINES_ITEM,
    OCCASIONAL_NOTE,
    ONSET_ITEM,
    SEVERITY_ITEM,
    SEVERITY_PEAK_ITEM,
    TOLD_PART_RELATED,
    WEIGHT_ITEM,
    age_from_narrative,
    alert_fact_from_narrative,
    alert_without_symptom,
    allergy_facts_from_narrative,
    answered_number,
    asthma_story,
    awake_clauses,
    complaint_from_narrative,
    covered_by_items,
    cue_facts_for_table,
    exposure_facts_from_narrative,
    follow_answer_facts,
    injury_verb_told,
    is_medicine_item,
    itch_only_story,
    medicine_facts_from_narrative,
    medicine_names_from_reply,
    medicine_note_after_no,
    merge_medicine_text,
    onset_facts_from_narrative,
    peak_from_reply,
    proxy_story,
    reply_facts_from_text,
    reply_residue,
    story_symptom_fact,
    tightness_named,
    told_part,
    weight_plausible,
)
from onvizit_protocols.normalise_tr import normalise_tr
from onvizit_protocols.onset_subject import ONSET_ITEMS
from onvizit_protocols.phrases import PhraseFileError, cached_phrases, is_told_confirm, told_confirm_text
from onvizit_protocols.rank_plan import plan_pick
from onvizit_protocols.red_core import (
    RED_CORE_CLOSING_BEYOND_MAX,
    RED_CORE_LISTED,
    RED_CORE_MAX_QUESTIONS,
    RED_CORE_ONLY_ITEMS,
    predicate_items,
    reads_blood_thinner,
    red_core_closing,
    red_core_flag_slots,
    red_core_plan,
    red_core_skip_told,
    red_core_told_open,
    thinner_rule_open,
)
from onvizit_protocols.sex_gate import is_male
from onvizit_protocols.story import (
    CHILD_TEMPLATES,
    TEMPLATES,
    onset_range_said,
    tidy_story_text,
    with_onset_range,
)
from onvizit_protocols.summary import (
    brief_with_list_rows,
    composed_value,
    condition_list_shown,
    readback_text,
)
from onvizit_protocols.told_derivations import (
    PAIN_GATES,
    gate_of,
    gate_retractions,
    itch_covers,
    same_concept_covers,
    site_covers,
    told_derivations,
    triage_inputs,
)
from onvizit_protocols.told_list_reply import told_list_restated
from onvizit_protocols.triage import evaluate_predicate, matched_items
from onvizit_protocols.understand import (
    ANSWER_WITH_INTENT,
    INTENTS,
    PAIN,
    PREMISE_DENIED,
    Premise,
    answer_beside_said,
    asks_now,
    bare_flank_said,
    bounded_number,
    fall_only_denied,
    injury_denied,
    low_urine_named,
    low_urine_said,
    negated_symptom_said,
    number_words_kept,
    off_topic_narrative,
    pregnancy_stated_now,
    premise_label,
    proxied_relative,
    says_not_known,
    strip_said_words,
    threshold_words_kept,
    tokens,
    understand,
    yes_no_reply,
)
from pydantic import TypeAdapter, ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api import answerer as answerer_view
from onvizit_api import (
    audit,
    closing_question,
    codehash,
    consent,
    eventstore,
    followups,
    harm_view,
    languages,
    list_capture,
    localise_booth,
    medlog,
    premise_check,
    previsit_flow,
    research,
    settings_store,
    severity_readback,
    side_replies,
    site_localise,
    staff_view,
    static_speech,
    step_timing,
    step_wiring,
    traces,
    voice_identity,
)
from onvizit_api.ai_readiness import READY, UNAVAILABLE, WARMING
from onvizit_api.anonymise import anonymise, mask_contacts
from onvizit_api.canonical import canonical_json, hash_obj, iso, sha256_hex, utcnow
from onvizit_api.catalogue import shipped_clips
from onvizit_api.chain import lock_chain
from onvizit_api.container import Services
from onvizit_api.engine_adapter import (
    catalogue,
    department_code,
    departments_list,
    eligible_ids,
    get,
    item_id_of,
    to_plain,
    triage_of,
)
from onvizit_api.eventstore import StoredEvent
from onvizit_api.ids import uuid7
from onvizit_api.inference import INTERACTIVE_MARGIN_MS, LaneResult
from onvizit_api.medlog import MedlogConflict, MedlogEntry
from onvizit_api.metrics import (
    AI_LANES_SKIPPED,
    AI_LATE_READS,
    AI_WAIT,
    AI_WAIT_SECONDS,
    ANSWER_CORRECTIONS,
    ANSWERS,
    CONSENT_DENIED,
    DECISION_MODEL,
    FINISH_EARLY,
    INTAKE_RECORDINGS,
    NARRATIVE_EXTRACTION,
    OPTIONAL_STEP_FAILED,
    PREFETCH,
    RANK_PLAN,
    RANKER_FALLBACK,
    READBACK_DROPPED,
    RED_CORE,
    RED_TRIGGERS,
    REPLY_EXTRACTION,
    REPLY_FACTS_DROPPED,
    SESSION_DURATION,
    SESSIONS_ACTIVE,
    SESSIONS_COMPLETED_TOTAL,
    SESSIONS_STARTED,
    SESSIONS_STARTED_TOTAL,
    SIGNATURES,
)
from onvizit_api.models import IntakeRecording, Recording, SessionProjection, SignedDocument
from onvizit_api.projections import DDX_STOP, DECISION_STOP, get_projection, progress_of, project
from onvizit_api.rank_planner import Plan, plan_applies
from onvizit_api.reply_extractions import ReplyJob
from onvizit_api.schemas import ConfirmedEntry
from onvizit_api.vault import parse_text_ref, text_ref

logger = logging.getLogger("onvizit.booth")
#: Sim review r10 C3: the entries an end-check edit may carry, checked like ``AnswerBody.entries``.
_ENTRIES = TypeAdapter(list[ConfirmedEntry])
_BACKGROUND: set[asyncio.Task[Any]] = set()
#: Pack revision 13 (owner-approved staff wording, content/packs/SIGNOFF.md): the staff-only pre-alert
#: for a red flag the story told that the patient has not confirmed yet, followed by the item's signed label.
STORY_RED_FLAG_TR = "Doğrulanmamış kırmızı bayrak (hikâyeden)"
#: Pack revision 22 (P6, option (i)): the department where a bare "böğrüm" is the flank, the site item and
#: its chest option.
_FLANK_DEPT, _SITE_ITEM, _CHEST_CODE = "uroloji", "pain_sites", "gogus"
#: Pack revision 22 (sign-off item SC7): the signed RED script of a relative's session (content/phrases).
RED_SCRIPT_PROXY = "red_script_proxy"
#: Sim review r21 C11: (question answered, red flag its reply may tell) → the reader of those words.
#: Pack revision 22 (sign-off item SC2, sim review r24 S4): "*" is a reply to any other question; internal
#: medicine's ``low_urine`` is told only when the reply names the urine ("çişi de az yapıyo").
_ANY_QUESTION = "*"
#: Sim review r31 F1: a reply that is only a yes, a no, a "don't know" or a number (folded): the rules read
#: it in full, so the model is not asked.
_BARE_REPLY = re.compile(
    r"(?:evet|hayir|yok|var|bilmiyorum|bilmiyom|bilemiyorum|emin degilim|-?\d+(?:[.,]\d+)?)\s*[.!?]*"
)
_REPLY_RED_FLAGS = {
    ("urinary_retention", "uro_low_urine"): low_urine_said,
    (_ANY_QUESTION, "low_urine"): low_urine_named,
}
#: Site P0 2026-12-22 (a long complaint ended in ``no_body`` after ~30 s): the story words the model was
#: already asked to read, per session (a hash only; this process only). The same words told again (the booth
#: resends a turn whose answer it never got) are read by the rules at once, never sent to the model twice.
_STORY_SENT: dict[uuid.UUID, set[str]] = {}
#: Site P0 2026-12-22 (two booths, short complaints, ``no_body``): the visits with an extraction call in
#: flight (one at a time per visit: a second is read by the rules), and the process-wide slots that share
#: the model server between the kiosks (``extract_max_concurrent``; first come, first served), per loop.
_EXTRACT_BUSY: set[uuid.UUID] = set()
#: Site round 6 (2026-12-23): story readings cut at the request's budget go on in the background (inside
#: the concurrency cap) and their facts are merged as the turn's late read when they arrive. ``(session,
#: text ref)`` of the turns waiting for such a reading (the late read leaves them alone meanwhile), and the
#: background tasks (kept referenced; :func:`drain_late` awaits them).
_LATE_PENDING: set[tuple[uuid.UUID, str]] = set()
_LATE_TASKS: set[asyncio.Task[Any]] = set()
_EXTRACT_SLOTS: dict[tuple[int, int], asyncio.Semaphore] = {}
#: R6-M1: when a late story read last failed, per session (monotonic seconds; this process only), so
#: a lane that reports ready but fails does not hold every request for its timeout.
_LATE_FAILED: dict[uuid.UUID, float] = {}
#: When the extraction lane last failed for a session, or the request's model budget cut its reading while the
#: call still runs (Site P0: never asked again in the same request): the wait cut's background re-read waits
#: the late read's pause then. A reading that ended at the lane's own deadline (slow, its call over) is read
#: again in the background at once (decision 159).
_LANE_FAILED: dict[uuid.UUID, float] = {}


def _mark_lane_failed(session_id: uuid.UUID) -> None:
    if len(_LANE_FAILED) > 10_000:
        _LANE_FAILED.clear()
    _LANE_FAILED[session_id] = time.monotonic()


#: Site retest 2026-12-22 (finding 5): the model's failed late reads per story turn (session, text ref).
#: A turn is read by the model at most twice in all (its own reading and one retry); once they are spent,
#: the turn is logged as read with nothing (``skipped: "lane_unavailable"``), so no request waits on it.
_LATE_TRIES: dict[tuple[uuid.UUID, str], int] = {}
#: The words of the question-phase replies the model read in this process, per session (a hash only), so
#: the same words are never sent twice.
_REPLY_READ: dict[uuid.UUID, set[str]] = {}
_LATE_RETRY_S = 60.0


@dataclass(frozen=True)
class PremisePlan:
    """What a correction of the booth (``understand.PREMISE_DENIED``) does, computed the same way for the
    interpret dry run and for the answer that records it (deterministic over the log and the words).

    ``skip``: the asked item is passed over as not applicable (``engine.premise_skip_allowed``, P6/P9);
    else it is asked again. ``premise_item``: the pack's yes/no item for the denied symptom ("Bel
    ağrısı"), if any. ``facts``: pending told facts (P2): the denied premise as "no" and what the
    restated words tell (``reply_facts_from_text``; else the complaint note). ``noted``: the items told
    from the restated words (their signed labels fill ``correction_noted``)."""

    skip: bool
    premise_item: str | None
    facts: tuple[tuple[str, Any, tuple[tuple[int, int], ...]], ...]
    noted: tuple[tuple[str, Any], ...]
    said: str
    #: Items whose told fact corrects a told site ("dizim dedim" after the back was taken): the new
    #: fact supersedes the old one (``Fact.replaces``; live bug 2026-12-12).
    replaces: frozenset[str] = frozenset()
    #: The neutral site label of a "Diğer" site fact (ONVIZIT_SITE_ASK; never the patient's word).
    site_label: str | None = None
    #: Sim review r14 M3: the pain gate the denial answers "no" ("Şu anda ağrı", "Göğüs ağrısı"); what
    #: its module alone opened is retracted once the correction is recorded (``answers_retracted``).
    gate: str | None = None
    #: Sim review r27 D1: the skip passes an ordinary item over although ``premise_item`` is still "yes":
    #: the patient told Vela's check that it is gone now (``premise_check.gone``; ``premise_gone``).
    gone: bool = False


#: Sim review r14 M3/M5: the chest-pain set's gate (``ddx_chest_pain``).
CHEST_PAIN_ITEM = "chest_pain_present"
ENGINE_CARE_ALIAS = "care"
#: Engine-only scope: route to the research screen after signing (no ledger entry).
ENGINE_RESEARCH_ASK = "research"
REQUIRED_ATTESTATIONS = frozenset({"read_aloud", "content_correct", "kvkk_ack"})
YES_NO = frozenset({"yes", "no", "unknown", "not_understood"})
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
_HEX64 = re.compile(r"^[0-9a-f]{64}$")


def not_found() -> SafeError:
    return SafeError("session_not_found", "Oturum bulunamadı.", status_code=404)


def conflict(code: str, message: str = "İşlem mevcut durumla çakışıyor.") -> SafeError:
    return SafeError(code, message, status_code=409)


def consent_required(scope: str) -> SafeError:
    CONSENT_DENIED.labels(scope=scope).inc()
    return SafeError(
        "consent_required", "Bu işlem için onayınız gerekiyor.", status_code=403, ids={"scope": scope}
    )


def invalid(code: str, message: str = "Gönderilen bilgiler geçersiz.") -> SafeError:
    return SafeError(code, message, status_code=422)


def out_of_range(spec: Mapping[str, Any], value: Any) -> bool:
    """Owner report 2026-12 (age 567): a number outside the item's own signed ``min`` / ``max``."""
    if spec.get("kind") not in ("number", "scale") or isinstance(value, bool):
        return False
    if not isinstance(value, int | float):
        return False
    low, high = spec.get("min"), spec.get("max")
    return (low is not None and value < low) or (high is not None and value > high)


def range_error(spec: Mapping[str, Any]) -> SafeError:
    """422 ``value_out_of_range`` with the item's bounds: the booth asks again with its signed
    "between {min} and {max}" message (owner report 2026-12), never records the number."""
    bounds = {k: str(spec[k]) for k in ("min", "max") if spec.get(k) is not None}
    return SafeError("value_out_of_range", "Gönderilen bilgiler geçersiz.", status_code=422, ids=bounds)


@dataclass(frozen=True)
class EditReading:
    """An end-check edit's words read: the value (None: unreadable), the words no option explains,
    and whether to keep the words as a note."""

    value: Any
    unmatched: tuple[str, ...] = ()
    noted: bool = False


@dataclass(frozen=True)
class FactEdit:
    value: Any  # the engine's typed value; None: this fact needs clarification
    related: list[dict[str, Any]]
    note: str | None  # the patient's words to vault as the decision's note
    result: dict[str, Any]  # the per-fact ``edit_results`` entry


@dataclass
class Loaded:
    session_id: uuid.UUID
    events: list[StoredEvent]
    state: Any
    # The planner already ran in this request (it runs once, when the narrative closes).
    planned: bool = False
    # Site P0 2026-12-22: when this request began (monotonic seconds): its model calls share one budget,
    # ``extract_request_deadline_s``, so the booth always gets its answer before its own 30 s.
    started: float = field(default_factory=time.monotonic)
    # This request is a story turn (POST /narrative): its story readings keep the extraction deadline (owner
    # decision 159). In every other request a story reading (an owed turn's late read, a turn queued while
    # the GPU warmed) is waited for no longer than ``model.interactive_budget_ms`` and merged when it comes.
    story: bool = False

    @property
    def closed(self) -> bool:
        return any(e.type == "session_closed" for e in self.events)

    @property
    def signed(self) -> bool:
        return any(e.type == "signed" for e in self.events)

    @property
    def renewal_pending(self) -> bool:
        """A session resumed after a booth reset whose consent texts changed since: the consent screen
        until the patient consents again (:meth:`BoothService.give_consent`)."""
        last = {"consent_renewal_required": 0, "consent_renewed": 0}
        for e in self.events:
            if e.type in last:
                last[e.type] = e.seq
        return last["consent_renewal_required"] > last["consent_renewed"]

    def outstanding_question(self) -> str | None:
        """The last presented item while it is unanswered *and still eligible*. Finish-early, the
        time cap or a red-flag rule can shrink the eligible set under a presented item; it is then no
        longer outstanding and the next item must be presented. A ``not_understood`` is no answer: the
        item stays presented and is asked again, with its signed clarify text (sim review r4, R4-M1)."""
        presented: str | None = None
        for e in self.events:
            if e.type == "question_presented":
                presented = e.payload.get("item_id")
            elif (
                e.type == "answer_recorded"
                and e.payload.get("item_id") == presented
                and e.payload.get("value") != "not_understood"
            ):
                presented = None
        shown = (to_plain(get(self.state, "question")) or {}).get("item_id")
        if presented is not None and presented not in eligible_ids(self.state) and presented != shown:
            return None  # a lifted "where" question (site_pending) is shown while askable: still open
        return presented

    def current_question(self) -> str | None:
        """The item the engine shows (state.question), which is what the patient answers."""
        question = to_plain(get(self.state, "question")) or {}
        return question.get("item_id") or self.outstanding_question()


#: Sim review r16 M4: a denied list reply of at most this many words is a bare "no" (no note kept).
_BARE_DENIAL_WORDS = 3


_LIST_PART = re.compile(r"[;,.\n]+")
_DENIAL_WORDS = frozenset({"yok", "yoktur", "degil", "degilim", "olmaz", "yoxdu", "yox"})


def _with_denials(shown: str, said: str) -> str:
    """Sim review r18 m12: an allergy list as the patient checks it keeps the parts of their words that
    deny an allergy ("Kedi; ilaca alerjim yok" → "Kedi tüyü; ilaca alerjim yok"), as the staff view
    does: the display never drops what the patient said there is none of. Display only."""
    have = fold(shown)
    extra = [
        part.strip()
        for part in _LIST_PART.split(said)
        if part.strip() and any(w in _DENIAL_WORDS for w in tokens(part)) and fold(part.strip()) not in have
    ]
    return "; ".join([shown, *dict.fromkeys(extra)]) if extra else shown


#: Sim review r18 m5: the signed adult staff complaint sentence, and the signed staff sentence of a complaint
#: told by someone else (``CHILD_TEMPLATES["staff"]["tr"]["complaint"]``), for a proxy story.
_OWN_WORDS_STAFF_TR = TEMPLATES["staff"]["tr"]["complaint"].split("{value}")[0]
_TOLD_STAFF_TR = CHILD_TEMPLATES["staff"]["tr"]["complaint"].split("{value}")[0]

#: Sim review r18 M3: list answers read from the patient's words that always wait in the end check.
_END_CHECK_LISTS = frozenset({"medicine_list", "allergy_list"})


#: Site retest P0 (C-FLOW, for C-MED's gate): the story a told red flag closed opens again after that
#: flag's "no" only once no red-flag question is due (``narrative.story_reopen``). Off: the old M6 order
#: (the story at once, the told chest pain and its red flags only after it).
REOPEN_AFTER_RED_FLAGS = True


#: Finding 12 (C-MED ruling (c)): the pregnancy question, its week and the staff line of a pregnancy stated
#: after a "no".
_PREGNANCY_ITEM = "pregnancy"
_GESTATION_ITEM = "gestation_weeks"
_STATED_LATER_ITEM = "pregnancy_stated_later"
_STATED_OUTSIDE_ITEM = "pregnancy_stated_outside"
#: Owner ruling of 2026-12-26: a woman's pregnancy stated outside the question's age gate is a plain told
#: fact.
_TOLD_PREGNANCY = "told"


def _mark_told_parts(text: str, facts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """C-SIM verify-5 finding 13 (verifier defect 3): the told part of every story fact of the turn,
    whoever read it (the model's ``cp_rest_20min`` "yes" from "yarım saattir" too, not only the rules
    fill's), before the turn's event (P15). Its span, else the whole story. Wording only."""
    for fact in facts:
        if fact.get("told_part") is None:
            _set_told_part(text, fact)
        related = TOLD_PART_RELATED.get((str(fact.get("item_id")), fact.get("told_part")))
        if related is not None and not fact.get("related"):
            # C-MED ruling: the told duration, recorded when its check is answered
            # (r_cp_told_20min_onset_unknown).
            fact["related"] = [{"item_id": related[0], "value": related[1]}]
    return facts


def _set_told_part(text: str, fact: dict[str, Any]) -> None:
    """The told part of one story fact, from its span (else the whole story)."""
    spans = fact.get("spans") or [{"start": 0, "end": len(text)}]
    first = spans[0] if isinstance(spans[0], Mapping) else {"start": 0, "end": len(text)}
    start = int(first.get("start") or 0)
    end = int(first.get("end") or len(text))
    part = told_part(str(fact.get("item_id")), fact.get("value"), text, start, end)
    if part is not None:
        fact["told_part"] = part


class BoothService:
    @staticmethod
    def language_of(loaded: Loaded) -> str:
        """Session language (set at start, never changes)."""
        lang = get(loaded.state, "language") or (
            loaded.events[0].payload.get("language") if loaded.events else None
        )
        return str(lang or "tr")

    def clip_url_for(self, sha256: Any, language: str) -> str | None:
        """Clip URL when the clip is pre-rendered; None tells the booth to use on-demand TTS."""
        url = clip_url(sha256)
        if url is None:
            return None
        rendered = rendered_clips(self.s.settings.clips_manifest)
        shipped = language == "tr" if rendered is None else sha256 in rendered
        # Wording approved in the admin panel has no shipped clip: a clip regenerated on this pod is
        # offered, anything else is spoken live.
        overlays = self.s.catalogue
        offered = shipped if overlays is None else overlays.clip_offered(sha256, shipped)
        return url if offered else None

    def __init__(self, services: Services) -> None:
        self.s = services
        settings = services.settings
        # Signed medicine/condition lexicons (content/lexicon); None: list answers carry no entries.
        self.lexicons = list_capture.lexicons_for(
            getattr(settings, "lexicon_dir", ""), getattr(settings, "packs_dir", "content/packs")
        )
        # Medicine clarification (ONVIZIT_MED_CLARIFY): the signed checks beside the lexicons; None when
        # off or missing (medicine entries are then confirmed, corrected or typed as before).
        self.med_checks = (
            list_capture.checks_for(
                getattr(settings, "lexicon_dir", ""), getattr(settings, "packs_dir", "content/packs")
            )
            if getattr(settings, "med_clarify", False)
            else None
        )

    # ------------------------------------------------------------------ core helpers

    def replay(self, events: list[StoredEvent]) -> Any:
        """Fold the log through the protocol engine; API-only events (staff acknowledgements) are skipped."""
        return self.s.engine.replay(
            [e.as_engine_dict() for e in events if e.type not in eventstore.API_ONLY_EVENTS]
        )

    async def load(self, db: AsyncSession, session_id: uuid.UUID) -> Loaded:
        events = await eventstore.load(db, session_id)
        if not events:
            raise not_found()
        return Loaded(session_id, events, self.replay(events))

    async def load_open(self, db: AsyncSession, session_id: uuid.UUID) -> Loaded:
        loaded = await self.load(db, session_id)
        if loaded.closed:
            raise SafeError("session_closed", "Oturum kapandı.", status_code=410)
        return loaded

    async def append(self, db: AsyncSession, loaded: Loaded, type_: str, payload: dict[str, Any]) -> None:
        if loaded.renewal_pending and type_ not in eventstore.API_ONLY_EVENTS and type_ not in _RENEWAL_OPEN:
            # Nothing of the interview goes on before the patient has consented to the texts shown now.
            raise conflict("consent_renewal_required")
        if type_ == "facts_extracted" and payload.get("facts"):
            payload = self._admitted_facts(loaded, payload)
        with step_wiring.write_step(type_):
            event = await eventstore.append(db, loaded.session_id, type_, payload)
            if loaded.events and event.seq != loaded.events[-1].seq + 1:
                # Sim review r31 F1: a reply's late facts were added since this request read the log (under
                # the lock :func:`eventstore.append` now holds): read it again, so the state is the log's.
                loaded.events[:] = await eventstore.load(db, loaded.session_id)
            else:
                loaded.events.append(event)
            rejected_before = len(get(loaded.state, "rejected_events") or [])
            try:
                loaded.state = self.replay(loaded.events)
            except (ValueError, KeyError, TypeError) as exc:
                logger.info("engine_rejected_event session_id=%s type=%s", loaded.session_id, type_)
                step_wiring.check_append(type_, payload, [{"reason": "replay_error"}])
                raise conflict("invalid_transition") from exc
            rejected = (get(loaded.state, "rejected_events") or [])[rejected_before:]
            step_wiring.check_append(type_, payload, rejected)
            if rejected:
                logger.info("engine_rejected_event session_id=%s type=%s", loaded.session_id, type_)
                raise conflict("invalid_transition")

    def _admitted_facts(self, loaded: Loaded, payload: dict[str, Any]) -> dict[str, Any]:
        """The ``facts_extracted`` payload without the facts the engine refuses one by one (site
        walkthrough 2026-12-22: one fact the engine refused, an item no story may tell, made it refuse
        the event and cost the turn's other facts, at the time and again at the late read). The event
        is tried on the log as it stands; each fact the engine drops is left out (a derived value it
        drops: that value only), and only the reasons are logged. A refusal of the whole event (the
        story closed, the end check begun) is left to :meth:`append` as before; so is a log the engine
        cannot read. The facts kept are pending as any told fact (P2), and red flags among them are
        asked directly (P6/P9), so nothing closes a red-flag check without the patient's answer."""
        seq = (loaded.events[-1].seq if loaded.events else 0) + 1
        trial = {**payload, "type": "facts_extracted", "seq": seq, "at": iso(utcnow())}
        events = [e.as_engine_dict() for e in loaded.events if e.type not in eventstore.API_ONLY_EVENTS]
        try:
            state = self.s.engine.replay([*events, trial])
        except (ValueError, KeyError, TypeError):
            return payload
        refused = [
            r
            for r in get(state, "rejected_events") or []
            if isinstance(r, dict) and r.get("seq") == seq and isinstance(r.get("fact"), int)
        ]
        if not refused:
            return payload
        facts = [dict(f) if isinstance(f, dict) else f for f in payload["facts"]]
        gone: set[int] = set()
        for r in refused:
            n = r["fact"]
            if not 0 <= n < len(facts):
                continue
            if isinstance(facts[n], dict) and facts[n].get("retold"):
                continue  # C-MED re-ask ruling: words not asked again are still kept, for staff (the engine)
            related = r.get("related")
            if isinstance(related, list) and isinstance(facts[n], dict):
                drop = {k for k in related if isinstance(k, int)}
                facts[n]["related"] = [
                    v for k, v in enumerate(facts[n].get("related") or []) if k not in drop
                ]
            else:
                gone.add(n)
        logger.info(
            "engine_dropped_facts session_id=%s origin=%s reasons=%s kept=%d",
            loaded.session_id,
            payload.get("origin", "narrative"),
            ",".join(sorted(str(r.get("reason")) for r in refused)),
            len(facts) - len(gone),
        )
        return {**payload, "facts": [f for n, f in enumerate(facts) if n not in gone]}

    async def optional(
        self, db: AsyncSession | None, loaded: Loaded, step: str, default: Any, fn: Any, *args: Any, **kw: Any
    ) -> Any:
        """Run one optional step (story enrichment, question ranking) so that its failure never costs
        the patient's turn or a red flag (sim review r11, C1/C2). With ``db``, the step runs in a
        savepoint: whatever it wrote and appended is rolled back and ``loaded`` is restored. The failure
        is logged and counted by the step's name and the exception's type only (no patient words, no
        message); ``default`` is returned and the booth goes on with the rules."""
        n = len(loaded.events)
        try:
            with step_wiring.optional_step(step):  # the step's error is recorded on its span
                if db is None:
                    result = fn(*args, **kw)
                    return await result if asyncio.iscoroutine(result) else result
                async with db.begin_nested():
                    result = fn(*args, **kw)
                    return await result if asyncio.iscoroutine(result) else result
        except Exception as exc:  # noqa: BLE001 - the optional step's failure is the point
            self._step_failed(loaded, step, exc)
            if db is not None:
                consent.forget_scopes(db)  # a ledger row the step wrote is rolled back with it
            if len(loaded.events) != n:
                del loaded.events[n:]
                loaded.state = self.replay(loaded.events)
            return default

    def _step_failed(self, loaded: Loaded, step: str, exc: BaseException) -> None:
        """Log and count an optional step's failure: the step's name and the exception's type only."""
        logger.warning(
            "optional_step_failed session_id=%s step=%s error=%s", loaded.session_id, step, type(exc).__name__
        )
        OPTIONAL_STEP_FAILED.labels(step=step).inc()

    async def _append_true(
        self, db: AsyncSession, loaded: Loaded, type_: str, payload: dict[str, Any]
    ) -> bool:
        await self.append(db, loaded, type_, payload)
        return True

    def require_terms_language(self, loaded: Loaded, terms_version: str | None) -> None:
        """Non-Turkish sessions consent to ``<base>:<lang>`` (the text shown in their language)."""
        lang = self.language_of(loaded)
        suffix = (terms_version or "").rpartition(":")[2] if ":" in (terms_version or "") else "tr"
        if suffix in languages.ORDER and suffix != lang or suffix not in languages.ORDER and lang != "tr":
            raise invalid("consent_language_mismatch", "Onay metninin dili oturum diliyle uyuşmuyor.")

    def require_screen(self, loaded: Loaded, *screens: str) -> None:
        if get(loaded.state, "screen") not in screens:
            raise conflict("invalid_screen", "Bu adım şu an yapılamaz.")

    async def scopes(self, db: AsyncSession, session_id: uuid.UUID) -> set[str]:
        return await consent.current_scopes(db, session_id)

    async def require_scope(self, db: AsyncSession, session_id: uuid.UUID, scope: str) -> None:
        if scope not in await self.scopes(db, session_id):
            raise consent_required(scope)

    async def ai_allowed(self, db: AsyncSession, session_id: uuid.UUID, lane: str) -> bool:
        if consent.AI_CROSS_BORDER in await self.scopes(db, session_id):
            return True
        AI_LANES_SKIPPED.labels(lane=lane).inc()
        return False

    async def known_identifiers(self, db: AsyncSession, loaded: Loaded) -> list[str]:
        if previsit_flow.flow_of(loaded) == previsit_flow.FLOW and self.s.previsit is not None:
            # Flow 2: the names and numbers live on the pre-visit row only, never in the vault.
            return await self.s.previsit.identifiers(db, loaded)
        ref = loaded.events[0].payload.get("identity_ref")
        if not ref:
            return []
        ident = await self.s.vault.get(db, uuid.UUID(ref))
        return [ident.get("first_name", ""), ident.get("last_name", ""), ident.get("protocol_no", "")]

    def model_version(self, loaded: Loaded) -> str:
        dept = department_code(loaded.state)
        if not dept:
            return "none"
        try:
            return str(self.s.registry.pack_hash(dept))
        except (KeyError, ValueError):
            return "unknown"

    # ------------------------------------------------------------------ MEDLOG

    async def medlog_lane(
        self, db: AsyncSession, loaded: Loaded, res: LaneResult, valid: bool, output_ref: str | None
    ) -> None:
        await traces.model_call(self, db, loaded, res, "valid" if valid else "invalid")
        if res.remote_run:
            return
        base = dict(
            run_id=res.run_id,
            lane=res.lane,
            model_id=res.model_id,
            model_version=res.model_version,
            input_ref=res.input_ref,
            session_id=loaded.session_id,
        )
        try:
            await medlog.write(db, MedlogEntry(stage="requested", **base))
            if res.ok:
                await medlog.write(
                    db,
                    MedlogEntry(stage="responded", output_ref=output_ref, latency_ms=res.latency_ms, **base),
                )
                await medlog.write(
                    db,
                    MedlogEntry(
                        stage="validated",
                        output_ref=output_ref,
                        schema_valid=valid,
                        latency_ms=res.latency_ms,
                        **base,
                    ),
                )
        except MedlogConflict:
            logger.warning("medlog_conflict run_id=%s lane=%s", res.run_id, res.lane)

    async def medlog_judge(
        self, db: AsyncSession, loaded: Loaded, run_id: uuid.UUID, lane: str, stage: str, output_ref: str
    ) -> None:
        await medlog.judge(db, run_id, lane, stage, output_ref, loaded.session_id)

    async def medlog_triage(self, db: AsyncSession, loaded: Loaded, before: dict[str, Any]) -> None:
        if get(loaded.state, "staff_triage") is not None:
            return  # the pod (flow 2): no level and no staff alert (owner decisions; 145)
        after = triage_of(loaded.state)
        if after == before:
            return
        run_id = uuid7()
        answered = [e.seq for e in loaded.events if e.type in ("answer_recorded", "fact_decided")]
        base = dict(
            run_id=run_id,
            lane="triage",
            model_id="rules-engine",
            model_version=self.model_version(loaded),
            input_ref=f"sha256:{hash_obj({'session_id': str(loaded.session_id), 'seqs': answered})}",
            session_id=loaded.session_id,
        )
        fired = [str(r) for r in after["rules_fired"]]
        # The engine lists the rule that raised RED first; record it explicitly: LEVEL|red_rule|all fired.
        red_rule = fired[0] if after["level"] == "RED" and fired and get(loaded.state, "red") else ""
        out = f"{after['level']}|{red_rule}|{','.join(sorted(fired))}"
        await medlog.write(db, MedlogEntry(stage="requested", **base))
        await medlog.write(db, MedlogEntry(stage="responded", output_ref=out, latency_ms=0, **base))
        await medlog.write(
            db, MedlogEntry(stage="validated", output_ref=out, schema_valid=True, latency_ms=0, **base)
        )

    async def story_red_flag_alert(self, db: AsyncSession, loaded: Loaded) -> None:
        """Pack revision 13 (sim review r12 M9; owner decision 2026-12-13): a red flag the story told as
        "yes" (a RED-rule input), still waiting for the patient's check, alerts the staff at once, before
        the check is asked. Staff only: an API-only ``story_red_flag_alerted`` event (never replayed by the
        engine, so triage is unchanged until the patient confirms, P2), an entry in the ops safety view
        (``story_red_flags_today``) and an ``admin_audit.v1`` record. Once per item and session; never
        after RED (the RED alert has gone). The wording is the signed staff line with the item's signed
        label; nothing of the patient's words."""
        state = loaded.state
        dept = department_code(state)
        if loaded.closed or get(state, "red") is not None or not dept:
            return
        told = [f for f in to_plain(get(state, "pending_confirmations")) or [] if isinstance(f, Mapping)]
        # C-MED re-ask ruling: words that described a red flag answered «Hayır» alert the staff when they are
        # read, whether or not the flag can be asked again (a re-ask waits as a pending fact above).
        pending = told + [
            {"item_id": r.get("item_id"), "value": "yes", "fact_id": (r.get("said") or {}).get("fact_id")}
            for r in to_plain(get(state, "retold_flags")) or []
            if isinstance(r, Mapping) and r.get("status") != "reasked"
        ]
        if not pending:
            return
        try:
            pack = self.s.registry.pack(dept)
            items, rule_inputs = pack.items, red_rule_inputs(pack)
        except (AttributeError, KeyError, TypeError, ValueError):  # test doubles without a compiled pack
            return
        done = {e.payload.get("item_id") for e in loaded.events if e.type == "story_red_flag_alerted"}
        for fact in pending:
            item_id = fact.get("item_id")
            item = items.get(item_id) if isinstance(item_id, str) else None
            if item is None or not item.red_flag or item_id not in rule_inputs or item_id in done:
                continue
            if fact.get("value") != "yes":
                continue
            done.add(item_id)
            payload = {
                "item_id": item_id,
                "fact_id": fact.get("fact_id"),
                "text_tr": f"{STORY_RED_FLAG_TR}: {item.label_tr}",
            }
            event = await eventstore.append(db, loaded.session_id, "story_red_flag_alerted", payload)
            loaded.events.append(event)
            await audit.write(
                db,
                audit.ADMIN,
                actor_sub="booth",
                actor_realm="booth",
                action="staff.story_red_flag",
                target_type="session",
                target_id=str(loaded.session_id),
                details={"item_id": item_id, "seq": event.seq, "severity": "story_red_flag"},
            )
        await self._story_red_rule_alert(db, loaded, pack, told, done)

    async def _story_red_rule_alert(
        self, db: AsyncSession, loaded: Loaded, pack: Any, pending: list[Mapping[str, Any]], done: set[Any]
    ) -> None:
        """Sim review r21 C2: a pack RED rule that would fire over the confirmed answers together with
        the told, unchecked "yes" facts, the numbers told for the rule's inputs (sim review r23 M3) and the
        blood-thinner marker a told medicine list sets (read with the signed lexicon) alerts the staff at
        once, like a single told red flag. A rule one of whose
        inputs was already alerted as a told red flag is not alerted again. Staff only: the same
        ``story_red_flag_alerted`` event (``rule_id`` and the rule's matched ``item_ids``), never
        replayed by the engine, so triage is unchanged until the patient confirms (P2). The wording is
        the signed staff line (:data:`STORY_RED_FLAG_TR`) with the matched items' signed labels, joined as
        the RED staff line joins them ("; "). Once per rule and session."""
        answers = {
            k: (v.get("value") if isinstance(v, Mapping) else v)
            for k, v in (to_plain(get(loaded.state, "answers")) or {}).items()
        }
        told: dict[str, Any] = {}
        reads = red_rule_inputs(pack)
        for f in pending:
            item_id = f.get("item_id")
            if not isinstance(item_id, str) or f.get("conflict"):
                continue
            value = f.get("value")
            if value == "yes":
                told.setdefault(item_id, "yes")
            elif item_id in reads and isinstance(value, int | float) and not isinstance(value, bool):
                # Sim review r23 M3 (P3: "2 saatte bir ventolin … sprey işe yaramıyor", no pre-alert): a
                # number the story told for a RED-rule input (the weekly reliever count, the nights
                # woken) counts beside the told "yes" facts.
                told.setdefault(item_id, value)
        if "on_blood_thinner" in reads and answers.get("on_blood_thinner") is None:
            for f in pending:
                if f.get("conflict") or list_capture.list_kind(str(f.get("item_id"))) != "medicines":
                    continue
                text = await self.s.vault.resolve_refs(db, f.get("value"))
                if (
                    self.lexicons is not None
                    and isinstance(text, str)
                    and any(
                        e.ingredient and e.drug_class in mc.BLOOD_THINNER_CLASSES
                        for e in parse_medicines(text, self.lexicons)
                    )
                ):
                    told["on_blood_thinner"] = "yes"
        told = {k: v for k, v in told.items() if k not in answers}
        if not told:
            return
        values = {**answers, **told}
        done_rules = {e.payload.get("rule_id") for e in loaded.events if e.type == "story_red_flag_alerted"}
        for rule in pack.red_rules:
            if rule.id in done_rules or not evaluate_predicate(rule.when, values):
                continue
            matched = [i for i, _ in matched_items(rule.when, values)]
            if not any(i in told for i in matched) or any(i in done for i in matched):
                continue  # confirmed alone (RED already) or a single told red flag alerted above
            labels = [pack.items[i].label_tr for i in matched if i in pack.items]
            payload = {
                "item_id": next(i for i in matched if i in told),
                "rule_id": rule.id,
                "item_ids": matched,
                "text_tr": f"{STORY_RED_FLAG_TR}: {'; '.join(labels)}",
            }
            done_rules.add(rule.id)
            event = await eventstore.append(db, loaded.session_id, "story_red_flag_alerted", payload)
            loaded.events.append(event)
            await audit.write(
                db,
                audit.ADMIN,
                actor_sub="booth",
                actor_realm="booth",
                action="staff.story_red_flag",
                target_type="session",
                target_id=str(loaded.session_id),
                details={"rule_id": rule.id, "seq": event.seq, "severity": "story_red_flag"},
            )

    # ------------------------------------------------------------------ question selection

    async def red_core(self, db: AsyncSession, loaded: Loaded) -> None:
        """The RED core (owner instruction 2026-12-12). Right after the event that decided RED (and after
        the staff alert), ``red_core_started`` records the pack's core plan, so replay never reads the
        list (P15); once the signed time limit has passed since that start, ``red_core_ended``
        (``time_limit``) sends the booth to the RED screen. Only the API's clock decides the limit; the
        engine reads the event. An engine without a core (test doubles) is left alone."""
        state = loaded.state
        if loaded.closed or get(state, "red") is None or not hasattr(state, "red_core"):
            return
        core = to_plain(get(state, "red_core"))
        if core is None:
            if any(e.type == "red_acknowledged" for e in loaded.events):
                return  # staff already took over (an old session resumed): straight to the RED screen
            pack = self.s.registry.pack(department_code(state))
            # Sim review r22 C2: a told medicine list naming a blood thinner a RED rule or staff line reads
            # is asked right after age, never passed over, so its answer confirms ``on_blood_thinner``.
            thinner = reads_blood_thinner(pack) and await self._told_blood_thinner(db, loaded)
            # Sim review r23 M6: with the follow-up slots of the RED itself (ortopedi's head-injury red
            # flags after a confirmed head strike); the plan's red flags are named for the engine.
            # Second review: a head strike confirmed and the blood thinner not yet known: the medicine
            # slots lead too (after age), so the follow-ups never push them past the question limit
            # (``r_anticoag_head_strike`` reads the list's marker). ``skip_told`` is unchanged.
            answered = to_plain(get(state, "answers")) or {}
            said_yes = {
                str(k)
                for k, v in answered.items()
                if (v.get("value") if isinstance(v, Mapping) else v) == "yes"
            }
            # Pack revision 22 (sign-off item SC2): the slots of the rule that decided the RED (dahiliye's
            # fever question after a confusion RED); the engine lists that rule first.
            fired = (to_plain(get(state, "triage")) or {}).get("rules_fired") or []
            plan = red_core_plan(
                pack,
                thinner or thinner_rule_open(pack, said_yes),
                follow_ups=True,
                red_rule=str(fired[0]) if fired else None,
            )
            await self.append(
                db,
                loaded,
                "red_core_started",
                {
                    "slots": plan,
                    "max_questions": RED_CORE_MAX_QUESTIONS,
                    "skip_told": red_core_skip_told(thinner),
                    "skip_listed": dict(RED_CORE_LISTED),
                    "flag_slots": red_core_flag_slots(pack, plan),
                    # Pack revision 20 (sign-off item 6): the open closing question, asked last.
                    "closing_item": red_core_closing(pack),
                    # Pack revision 21 (owner decision 64): always asked last, also as a seventh question.
                    "closing_beyond_max": RED_CORE_CLOSING_BEYOND_MAX,
                    # Pack revision 20 (sign-off item 5): ortopedi's weight-bearing slot opens on a
                    # told injury too.
                    "told_open_slots": red_core_told_open(pack, plan),
                },
            )
            if get(loaded.state, "screen") == "red_core":
                RED_CORE.labels(outcome="started").inc()
            return
        await self.end_red_core_if_due(db, loaded)

    async def end_red_core_if_due(self, db: AsyncSession, loaded: Loaded) -> bool:
        """``red_core_ended`` (``time_limit``) once ``red_core_time_cap_s`` passed since the core began."""
        core = to_plain(get(loaded.state, "red_core")) or {}
        if get(loaded.state, "screen") != "red_core" or not core.get("started_at"):
            return False
        started = datetime.fromisoformat(str(core["started_at"]).replace("Z", "+00:00"))
        if (utcnow() - started).total_seconds() < self.s.settings.red_core_time_cap_s:
            return False
        await self.append(db, loaded, "red_core_ended", {"reason": "time_limit"})
        RED_CORE.labels(outcome="time_limit").inc()
        return True

    async def stop_red_core(self, db: AsyncSession, session_id: uuid.UUID) -> dict[str, Any]:
        """The patient taps "stop and wait for staff" on the RED core: the booth goes to the RED screen.
        Idempotent: on the RED screen already, the state is returned unchanged."""
        loaded = await self.load_open(db, session_id)
        before = triage_of(loaded.state), get(loaded.state, "screen")
        if get(loaded.state, "screen") == "red_core":
            await self.append(db, loaded, "red_core_ended", {"reason": "patient_stop"})
            RED_CORE.labels(outcome="patient_stop").inc()
        elif get(loaded.state, "screen") != "red":
            raise conflict("invalid_screen", "Bu adım şu an yapılamaz.")
        return await self.finish(db, loaded, *before)

    async def advance(self, db: AsyncSession, loaded: Loaded) -> None:
        if get(loaded.state, "screen") == "red_core":
            # The core question on screen is recorded as presented (audit); never ranked (fixed order).
            item = (to_plain(get(loaded.state, "question")) or {}).get("item_id")
            last = next((e for e in reversed(loaded.events) if e.type == "question_presented"), None)
            fresh = last is None or last.payload.get("item_id") != item or _answered_since(loaded, last)
            if item and fresh:
                payload = {"item_id": item, "chosen_by": "red_core"}
                await self.append(db, loaded, "question_presented", payload)
            return
        if get(loaded.state, "screen") == "confirm" and not get(loaded.state, "final_check"):
            # Sim review r22 minor: a red-flag screen a told blood thinner opens comes before the end check.
            await self.optional(
                db, loaded, "thinner_screen_check", None, self._thinner_screen_check, db, loaded
            )
        if get(loaded.state, "screen") != "question" or loaded.outstanding_question():
            return
        # Sim review r11 (C1): the pick (hidden differential, decision model, site question, ranker) is
        # optional; when it raises, the patient still gets the next question in the engine's static order.
        failed = object()
        if (
            await self.optional(db, loaded, "question_pick", failed, self._pick_next, db, loaded)
            is not failed
        ):
            return
        if get(loaded.state, "screen") != "question" or loaded.outstanding_question():
            return
        choice = item_id_of(self.s.engine.static_next(loaded.state))
        if choice is None:
            return
        RANKER_FALLBACK.labels(reason="error").inc()
        self.log_t0_order(loaded, choice, "static")
        await self.append(
            db, loaded, "question_presented", {"item_id": choice, "chosen_by": "static", "run_id": None}
        )

    async def _pick_next(self, db: AsyncSession, loaded: Loaded) -> None:
        """Choose and present the next question on the question screen (:meth:`advance`)."""
        await self.optional(db, loaded, "medicine_told_check", None, self.medicine_told_check, db, loaded)
        await self.ddx_steps(db, loaded)
        if get(loaded.state, "screen") != "question":
            return
        eligible = eligible_ids(loaded.state)
        if not eligible:
            return
        if await self.optional(db, loaded, "localise_hold", False, localise_booth.hold, self, db, loaded):
            # RB-58/RB-60: the booth's place question (or a new question the place opens) comes first,
            # after the red flags; the next pack question waits for its answer.
            return
        # The pick must come from the engine's ordered slice: red flags and required T0 first, then the
        # gaps related to what the patient described, then the rest. The ranker sees every eligible
        # item with its precedence and orders within the first group.
        candidates = [c for c in to_plain(get(loaded.state, "candidates")) or [] if c in eligible] or eligible
        ranked: str | None = None
        run_id: str | None = None
        reasoning: Any = None
        reason = "no_consent"
        via = "ranker"
        site_first = self.site_first(loaded, candidates)
        if site_first is not None:
            # A symptom told with no site ("ağrım var") is localised first, by the signed location
            # question (live bug 2026-12-12, sim round 10 C2).
            await self.append(
                db, loaded, "question_presented", {"item_id": site_first, "chosen_by": "site_pending"}
            )
            return
        placed = await self.optional(
            db, loaded, "localise_ddx", None, localise_booth.ddx_item, self, db, loaded
        )
        if placed is not None and item_id_of(self.s.engine.choose_next(loaded.state, placed)) == placed:
            # RB-60: the signed question the told place opens next, inside the engine's slice (P3, P6).
            await self.append(
                db,
                loaded,
                "question_presented",
                {"item_id": placed, "chosen_by": "localisation", "run_id": None},
            )
            return
        decision = await self.decision_choice(db, loaded)
        if decision is not None and decision.item_id is None:
            return  # the decision model settled the optional questions (finish_early_requested)
        targeted = self.ddx_choice(loaded)
        if targeted is not None and targeted in await self.minor_capped(db, loaded):
            targeted = None  # sim review r15 M7: a capped discriminator never comes next, whatever lane
        allowed = (
            decision is None
            and targeted is None
            and await self.ai_allowed(db, loaded.session_id, "ranker")
            # Off on the pod by design: never called, the deterministic order is used (no 5xx per step).
            and await self.s.inference.lane_enabled("ranker")
        )
        # Issue #424 (the pod, model wired: "no flow, random questions"): a model lane only reorders the
        # block the rules' order is in, and only while the block's questions so far were the model's; a
        # block that fell back to the rules' order once (a cut at the interactive budget) keeps it.
        model_ids = self.model_slice(loaded, candidates) if allowed else []
        if allowed and not model_ids:
            allowed, reason = False, "block_rules"
        planned = self.planned_pick(loaded, eligible, model_ids) if allowed else None
        if targeted is not None:
            # The hidden differential's targeted question, after red flags, inside the slice (P3, P6).
            via, ranked = "ddx", targeted
        elif decision is not None:
            # Deterministic EIG pick over the hidden differential, inside the engine's slice (P3, P4).
            via, ranked = "decision_model", decision.item_id
        elif planned is not None:
            # A background plan for this step: deterministic pick, no model call (P4).
            via, (ranked, run_id, reasoning) = "ranker_plan", planned
        elif allowed and (left_ms := await self._rank_left_ms(loaded)) == 0:
            reason = "budget_spent"  # an extraction cut took the request's budget: the rules decide now
        elif allowed:
            specs, context = self.rank_inputs(loaded, eligible, model_ids)
            res = await self.s.inference.rank(loaded.session_id, eligible, context, specs, left_ms=left_ms)
            candidate = (res.body or {}).get("item_id")
            valid = isinstance(candidate, str) and candidate in model_ids
            await self.medlog_lane(db, loaded, res, valid, candidate if valid else "out_of_set")
            run_id = str(res.run_id)
            if valid:
                ranked = candidate  # its reasoning (hypotheses) is never kept (owner decision 2026-12-12)
            else:
                reason = res.outcome if not res.ok else "out_of_set"
        choice = item_id_of(self.s.engine.choose_next(loaded.state, ranked))
        if choice is None or choice not in eligible:
            choice = item_id_of(self.s.engine.static_next(loaded.state))
        if choice is None:
            return
        if choice != ranked and choice in (capped := await self.minor_capped(db, loaded)):
            # Sim review r15 M7, pack revision 16 (item 12 keeps the appendicitis inputs open): the static
            # fallback never asks a capped discriminator either; the next uncapped item of the slice (P3).
            choice = next((c for c in candidates if c not in capped), choice)
        chosen_by = via if ranked is not None and choice == ranked else "static"
        if chosen_by == "static":
            RANKER_FALLBACK.labels(reason=reason if ranked is None else "engine_override").inc()
            if ranked is not None and run_id:
                await self.medlog_judge(
                    db, loaded, uuid.UUID(run_id), "ranker", "contradicted", "engine_override"
                )
        payload: dict[str, Any] = {"item_id": choice, "chosen_by": chosen_by, "run_id": run_id}
        if chosen_by == "ddx" and self.s.ddx.model is not None:
            # Replay (P15) needs only the pick; the model and the signed weights' hash say which scorer
            # made it. Never the differential, a score or a feature (owner decision 2026-12-12).
            payload["ddx"] = {"model": ddx.MODEL, "weights_sha256": self.s.ddx.model.sha256}
        if chosen_by == "decision_model" and decision is not None:
            # Which model and signed table made the pick (P15); never a hypothesis, posterior or gain
            # (owner decision 2026-12-12: the differential is never shown, stored or logged).
            payload["decision_trace"] = decision.trace()
        if chosen_by == "ranker_plan" and reasoning is not None:
            # The plan's source and version only (P15); its hypotheses never leave the process.
            payload["ranker_reasoning"] = reasoning
        self.log_t0_order(loaded, choice, chosen_by)
        await self.append(db, loaded, "question_presented", payload)

    def log_t0_order(self, loaded: Loaded, choice: str, chosen_by: str) -> None:
        """Site finding 2026-12-22 (item 4): when a T0 red flag is asked, the order the told complaint gave
        the eligible T0 red flags, with the reason for each (``told``, ``named``, ``pack_order``) and its
        score: item ids, codes and numbers only, never the patient's words. The order is a function of
        the log (P15); this line only explains it."""
        try:
            pack = self.s.registry.pack(department_code(loaded.state))  # type: ignore[attr-defined]
            if not (pack.items[choice].tier == "T0" and pack.items[choice].red_flag):
                return
            reasons = t0_order_of_state(pack, loaded.state)
        except (AttributeError, KeyError, TypeError, ValueError):  # test doubles without a compiled pack
            return
        if reasons:
            logger.info(
                "t0_order session_id=%s item=%s chosen_by=%s order=%s",
                loaded.session_id,
                choice,
                chosen_by,
                ",".join(r.as_log() for r in reasons),
            )

    def site_open(self, loaded: Loaded) -> tuple[site_localise.SiteNote, list[str]]:
        """The site note and the signed location items still open: those of the symptoms waiting for a
        site, and, once a pain is told or answered ("ağrım var" → ``pain_present`` yes) with no site
        item told or answered, the pain's (sim round 10, C2)."""
        note = site_localise.note_of(loaded.events)
        table = site_localise.load_body_sites()
        state = loaded.state
        answers = {
            k: (v.get("value") if isinstance(v, dict) else v)
            for k, v in (to_plain(get(state, "answers")) or {}).items()
        }
        told = site_localise.told_values(to_plain(get(state, "pending_confirmations")) or [])
        symptoms = set(note.pending)
        known = {**told, **answers}
        pain_items = table.location_items_for(["pain"])
        if known.get("pain_present") == "yes" and not any(
            known.get(i) not in (None, [], "") for i in pain_items
        ):
            symptoms.add("pain")
        if not symptoms:
            return note, []
        wanted = table.location_items_for(symptoms)
        # Active, not only eligible: the pack's precedence puts "Ağrının yeri" after the pain score and
        # frequency; sim round 10 (C2) asks where first. Never an item answered, told, skipped or waived.
        closed = (
            set(known)
            | set(to_plain(get(state, "skipped")) or [])
            | set(to_plain(get(state, "waived")) or {})
        )
        active = to_plain(get(state, "active_items")) or eligible_ids(state)
        return note, [i for i in active if i in wanted and i not in closed]

    def site_first(self, loaded: Loaded, candidates: list[str]) -> str | None:
        """The signed location item to ask now for a symptom told with no site (sim round 10, C2: the
        "where" question early; signed text, so on whatever ONVIZIT_SITE_ASK says): the first
        non-red-flag question once the complaint is told. Never before a red flag the engine's slice
        puts first (P6), never twice, never in the RED core or the end check."""
        if get(loaded.state, "red") is not None or get(loaded.state, "final_check"):
            return None
        note, open_items = self.site_open(loaded)
        if not open_items:
            return None
        red = {
            c["item_id"]
            for c in catalogue(self.s.registry, department_code(loaded.state) or "", [])
            if c.get("red_flag")
        }
        if candidates and candidates[0] in red:
            return None
        asked = {e.payload.get("item_id") for e in loaded.events if e.type == "question_presented"}
        return next((i for i in open_items if i not in asked), None)

    def site_ask_view(self, loaded: Loaded) -> dict[str, Any] | None:
        """ONVIZIT_SITE_ASK (default off): the booth's own site question (keys only; its texts are
        the booth's i18n), when a symptom has no site and no signed location item can take it, or an
        ambiguous form ("kalçam", "arkam") waits. Only on the question screen, never on RED."""
        if not self.s.settings.site_ask or get(loaded.state, "screen") != "question":
            return None
        if get(loaded.state, "red") is not None or get(loaded.state, "final_check"):
            return None
        note, open_items = self.site_open(loaded)
        return site_localise.ask_view(note, open_items)

    async def site_answer(
        self, db: AsyncSession, session_id: uuid.UUID, ask: str, keys: list[str]
    ) -> dict[str, Any]:
        """The answer to the booth's site question (ONVIZIT_SITE_ASK): pending told facts for the site
        items (checked at the end, P2) and the new note, in one ``facts_extracted`` event (origin
        ``reply``, ``reply_to: "site_ask"``, P15). 404 with the flag off; 409 when that question is not
        the one open; 422 for an unknown option."""
        if not self.s.settings.site_ask:
            raise SafeError("not_found", "Bulunamadı.", status_code=404)
        loaded = await self.load_open(db, session_id)
        self.require_screen(loaded, "question")
        await self.require_scope(db, session_id, consent.HEALTH_DATA)
        view = self.site_ask_view(loaded)
        if view is None or view["ask"] != ask:
            raise conflict("site_ask_not_open", "Bu adım şu an yapılamaz.")
        if (
            not keys
            or any(k not in view["options"] for k in keys)
            or (len(keys) > 1 and not view["multiple"])
        ):
            raise SafeError("site_option_unknown", "Bu seçenek bulunamadı.", status_code=422)
        dept = department_code(loaded.state) or ""
        answers = to_plain(get(loaded.state, "answers")) or {}
        skipped = set(to_plain(get(loaded.state, "skipped")) or [])
        waiting = {str(f.get("item_id")) for f in to_plain(get(loaded.state, "pending_confirmations")) or []}
        active = set(to_plain(get(loaded.state, "active_items")) or eligible_ids(loaded.state))
        specs = [
            c
            for c in catalogue(self.s.registry, dept, [])
            if c["item_id"] in active and c["item_id"] not in set(answers) | skipped | waiting
        ]
        note = site_localise.note_of(loaded.events)
        got = site_localise.answer_ask(note, ask, keys, specs)
        validate = getattr(self.s.engine, "validate_answer", None)
        facts = []
        for item_id, value in got.values.items():
            if callable(validate) and not validate(loaded.state, item_id, value):
                continue
            fact: dict[str, Any] = {
                "fact_id": str(uuid7()),
                "item_id": item_id,
                "value": value,
                "spans": [],
                "source_text_ref": None,
                "run_id": None,
                "filled_by": "site_ask",
            }
            fallback = value in {"diger", "other"} if isinstance(value, str) else "diger" in (value or [])
            if fallback and got.label:
                fact["site_label"] = got.label
            facts.append(fact)
        await self.append(
            db,
            loaded,
            "facts_extracted",
            {
                "run_id": None,
                "facts": facts,
                "yellow_review": [],
                "skipped": None,
                "origin": "reply",
                "reply_to": site_localise.SITE_ASK_REPLY,
                "text_ref": None,
                "source": "typed",
                site_localise.NOTE_KEY: got.note.payload(),
            },
        )
        await self.advance(db, loaded)
        return await self.render_state(db, loaded)

    async def localise_answer(self, db: AsyncSession, session_id: uuid.UUID, body: Any) -> dict[str, Any]:
        """RB-58/59/60: the answer to the booth's place question (``state.localise``): a tap on the body
        map, the patient's words, "not sure", or yes/no to a question the place opened. 404 while the
        setting is off or the drafts are unsigned; 409 when another question is open; 422 for an unknown
        region or words that name no place."""
        if await localise_booth.active(self, db) is None:
            raise SafeError("not_found", "Bulunamadı.", status_code=404)
        loaded = await self.load_open(db, session_id)
        self.require_screen(loaded, "question")
        await self.require_scope(db, session_id, consent.HEALTH_DATA)
        await localise_booth.answer(
            self,
            db,
            loaded,
            area=body.area,
            question_id=body.question_id,
            codes=list(body.codes),
            text=body.text,
            not_sure=body.not_sure,
            value=body.value,
        )
        await self.advance(db, loaded)
        return await self.render_state(db, loaded)

    async def dedupe(self, db: AsyncSession, loaded: Loaded) -> None:
        """The department table's draft ``dedupe`` rules (sim review r3: M4, M5, m2), whatever
        ``ONVIZIT_DECISION_MODEL`` says: an item another answer already covers is waived
        (``item_covered``), and a confirmed answer that states another item gives a pending implied
        fact (``facts_extracted`` origin ``implied``, checked at the end, P2). Both are written into
        the log, so replay never reads a table (P15). Never a red flag or a triage input."""
        screen = get(loaded.state, "screen")
        if screen == "narrative" and get(loaded.state, "presented"):
            # The story reopened for its follow prompt right after the last told red flag was answered
            # (RB-22): the code covers that read the answers still apply ("no" to coughing blood covers
            # its T2 variant), so an answered red flag is never asked again. No table rule runs here.
            await self._told_derivations(db, loaded)
            return
        if screen not in ("question", "confirm"):
            return
        entry = self.s.decision.get(department_code(loaded.state))
        text = ""
        if entry is not None and any(c.cues for c in entry[0].covers):
            text = await self.narrative_text(db, loaded)
        # Sim review r13 m4: an item the table waives now (``pain_score`` covered by the severity) is
        # never also given a told fact by the code derivations.
        waived = (
            frozenset(i for i, _ in dedupe_actions(entry[0], entry[1], loaded.state, text=text)[0])
            if entry is not None and entry[0].covers
            else frozenset()
        )
        await self._told_derivations(db, loaded, waived)
        if entry is None:
            return
        table, pack = entry
        if not table.covers and not table.implies:
            return
        for _ in range(len(table.covers) + len(table.implies)):
            covers, implied = dedupe_actions(table, pack, loaded.state, text=text)
            if not covers and not implied:
                return
            for item_id, by in covers:
                payload = {"item_id": item_id, "by": list(by), "rule": f"{table.ref}#covers"}
                await self._cover_item(db, loaded, payload)
            for item_id, value, source in implied:
                await self.append(
                    db,
                    loaded,
                    "facts_extracted",
                    {
                        "origin": "implied",
                        "text_ref": self._answer_ref(loaded, source),
                        "facts": [{"fact_id": str(uuid7()), "item_id": item_id, "value": value, "spans": []}],
                    },
                )

    async def _cover_item(self, db: AsyncSession, loaded: Loaded, payload: dict[str, Any]) -> None:
        """An ``item_covered`` of the dedupe step, written only when the engine takes it (POD-EVAL on kit
        3f, #271: ``engine_rejected_event type=item_covered``, then ``optional_step_failed step=dedupe``).
        Since decision 203 a told fact can be settled as an answer in the same replay (``restated``), so a
        cover computed beside it may name an item that is already answered, told or otherwise refused by
        the engine. The event is tried on the log as it stands (as :meth:`_admitted_facts` does); a cover
        the engine would refuse is moot and a no-op (its reason logged), never an error that stops the
        step's other covers and implied facts."""
        seq = (loaded.events[-1].seq if loaded.events else 0) + 1
        trial = {**payload, "type": "item_covered", "seq": seq, "at": iso(utcnow())}
        events = [e.as_engine_dict() for e in loaded.events if e.type not in eventstore.API_ONLY_EVENTS]
        try:
            state = self.s.engine.replay([*events, trial])
        except (ValueError, KeyError, TypeError):
            state = None
        if state is not None:
            refused = [
                r for r in get(state, "rejected_events") or [] if isinstance(r, dict) and r.get("seq") == seq
            ]
            if refused:
                logger.info(
                    "dedupe_cover_moot session_id=%s rule=%s reason=%s",
                    loaded.session_id,
                    payload.get("rule"),
                    refused[0].get("reason"),
                )
                return
        await self.append(db, loaded, "item_covered", payload)

    async def _told_derivations(
        self, db: AsyncSession, loaded: Loaded, waived: frozenset[str] = frozenset()
    ) -> None:
        """Sim review r8 F7/F13: items a told or answered item already states ("Bel" in the pain
        sites → the back; a headache → pain now; a child's highest fever → fever; no long-term
        illness → no diabetes, no high blood pressure; a told high blood pressure → a long-term
        illness and its name in the list), as pending implied facts the patient checks at the end
        (P2), written into the log so replay never reads code tables (P15). Never a red flag or a
        derived item; a free-text value (the signed label) is vaulted like any free text."""
        dept = department_code(loaded.state)
        try:
            pack = self.s.registry.pack(dept)  # type: ignore[attr-defined]
        except (AttributeError, KeyError):
            return
        if not isinstance(getattr(pack, "items", None), Mapping):
            return  # a registry without compiled packs
        # Sim round 10 (M5): "Ağrının yeri" and the orthopaedic "Ağrınız tam olarak nerede?" are one
        # question; the one told or answered covers the other (``item_covered``, P15).
        for item_id, by in site_covers(pack, loaded.state):
            payload = {"item_id": item_id, "by": list(by), "rule": "code:site_concept"}
            await self._cover_item(db, loaded, payload)
        # Site retest 2026-12-22 (finding 4): the red flag answered "no" covers its optional variant.
        for item_id, by in same_concept_covers(pack, loaded.state):
            payload = {"item_id": item_id, "by": list(by), "rule": "code:same_concept"}
            await self._cover_item(db, loaded, payload)
        # Sim review r17 m6: an itch-only story (dermatology) is not asked the generic "a pain now".
        if itch_covers(pack, loaded.state, True):
            itch_only = itch_only_story(await self.narrative_text(db, loaded))
            for item_id, by in itch_covers(pack, loaded.state, itch_only):
                payload = {"item_id": item_id, "by": list(by), "rule": "code:itch_only"}
                await self._cover_item(db, loaded, payload)
        classes = await self._medicine_classes(db, loaded)
        side = await self._told_location_side(db, loaded)
        # Sim review r28 R1: only a signed decision-table ``implies`` row may fill a triage input.
        entry = self.s.decision.get(dept)
        signed = frozenset((i.source, i.item) for i in entry[0].implies) if entry is not None else frozenset()
        for _ in range(4):  # a derived fact may open the next one (hypertension → illness → list)
            implied = [
                d
                for d in told_derivations(pack, loaded.state, classes, side, signed)
                if not (d[0] in waived and d[0] in _R13_DERIVED)
            ]
            implied += [
                d
                for d in await self._r11_derivations(db, loaded, pack)
                if all(d[0] != i for i, _, _ in implied)
            ]
            if not implied:
                return
            for item_id, value, source in implied:
                if isinstance(value, str) and pack.items[item_id].kind == "free_text":
                    value = await self.s.vault.put_text(db, loaded.session_id, "answer_text", value)
                await self.append(
                    db,
                    loaded,
                    "facts_extracted",
                    {
                        "origin": "implied",
                        "text_ref": self._answer_ref(loaded, source),
                        "facts": [{"fact_id": str(uuid7()), "item_id": item_id, "value": value, "spans": []}],
                    },
                )

    async def _injury_verb_told(self, db: AsyncSession, loaded: Loaded) -> bool:
        """Sim review r28 (N9 remainder): the story told an injury that is no fall (a W4 sprain or blow verb,
        ``narrative_fill.injury_verb_told``); a parent's or relative's story reads the third person."""
        story = await self.narrative_text(db, loaded)
        pediatric = bool(_PEDIATRIC.search(fold(department_code(loaded.state) or ""))) or proxy_story(story)
        return injury_verb_told(story, pediatric)

    def _verbal_severity(self, loaded: Loaded, text: str) -> str | None:
        """Sim review r29 (N12): the one verbal severity option (``az`` / ``orta`` / ``cok``) ``text`` names
        by the signed words of ``severity_verbal`` (its options and reader aliases), and no number; else
        None (also in a pack without the verbal item)."""
        if any(ch.isdigit() for ch in text) or bounded_number(text) or number_words_kept(text):
            return None
        try:
            spec = self.item_spec(loaded, SEVERITY_VERBAL_ITEM)
        except SafeError:
            return None
        read = understand(item_terms_of(spec, {"text_tr": spec.get("text_tr")}), text, lexicon=self.lexicons)
        codes = {str(o.get("code")) for o in spec.get("options") or []}
        values = {c.value for c in read.candidates}
        if read.intent or len(values) != 1:
            return None
        value = next(iter(values))
        return value if isinstance(value, str) and value in codes else None

    def verbal_label(self, loaded: Loaded, code: str, language: str) -> str | None:
        """Sim review r29 (N12): the signed option label of the verbal severity ``code`` ("Orta") in
        ``language`` (Turkish when that language has none); None in a pack without the verbal item."""
        dept = department_code(loaded.state) or ""
        localized = getattr(self.s.registry, "localized", None)
        for lang in dict.fromkeys((language, "tr")):
            try:
                loc = localized(dept, lang) if callable(localized) else None
            except (KeyError, ValueError):
                continue
            label = loc.options.get(SEVERITY_VERBAL_ITEM, {}).get(code) if loc is not None else None
            if label:
                return str(label)
        try:
            spec = self.item_spec(loaded, SEVERITY_VERBAL_ITEM)
        except SafeError:
            return None
        return next(
            (
                str(o["text_tr"])
                for o in spec.get("options") or []
                if o.get("code") == code and o.get("text_tr")
            ),
            None,
        )

    def verbal_shown(self, loaded: Loaded) -> dict[str, str]:
        """Sim review r29 (N12): the 0-10 items whose answer is the "Bilmiyorum" a verbal severity word
        was recorded as (``answer_recorded`` ``verbal``), with that word's code; only while the answer
        is still that unknown (an end-check edit to a number shows the number)."""
        answers = to_plain(get(loaded.state, "answers")) or {}
        last: dict[str, Any] = {}
        for e in loaded.events:
            if e.type == "answer_recorded" and e.payload.get("item_id") in _ZERO_TO_TEN:
                p = e.payload
                last[str(p["item_id"])] = p.get("verbal") if p.get("value") == "unknown" else None
        out: dict[str, str] = {}
        for item_id, code in last.items():
            a = answers.get(item_id)
            value = a.get("value") if isinstance(a, Mapping) else a
            if isinstance(code, str) and value == "unknown":
                out[item_id] = code
        return out

    async def _verbal_severity_fact(
        self, db: AsyncSession, loaded: Loaded, answered: str, code: str, text: str, mode: str
    ) -> None:
        """Sim review r29 (N12): the verbal severity a 0-10 reply said ("orta") is the told answer of
        ``severity_verbal`` (which that "Bilmiyorum" opens): a pending fact checked at the end (P2), so the
        verbal question is not asked cold. Never over an answer or a skip.

        Sim review r30 (T4): a told verbal severity ("hafif" in the story or a follow prompt: "Az") waiting
        for the end check is replaced by the word confirmed at the 0-10 read-back ("Yani: Orta, doğru mu?"),
        last confirmed wins (``Fact.replaces``); the same word again adds nothing, and the word said to
        another 0-10 item ("orta" to the severity, then "hafif" to the worst severity) stays."""
        validate = getattr(self.s.engine, "validate_answer", None)
        answers = to_plain(get(loaded.state, "answers")) or {}
        skipped = set(to_plain(get(loaded.state, "skipped")) or [])
        item = SEVERITY_VERBAL_ITEM
        waiting = [
            f.get("value")
            for f in to_plain(get(loaded.state, "pending_confirmations")) or []
            if f.get("item_id") == item
        ]
        if item in answers or item in skipped or get(loaded.state, "final_check") or code in waiting:
            return
        if waiting and self._verbal_from_other_item(loaded, answered):
            return
        if not callable(validate) or not validate(loaded.state, item, code):
            return
        ref = await self.s.vault.put_text(db, loaded.session_id, "reply", text)
        fact = {
            "fact_id": str(uuid7()),
            "item_id": item,
            "value": code,
            "spans": [{"start": 0, "end": len(text)}],
            "source_text_ref": ref,
            "run_id": None,
            "filled_by": "reply_text",
            **({"replaces": True} if waiting else {}),
        }
        payload = {
            "run_id": None,
            "facts": [fact],
            "yellow_review": [],
            "skipped": None,
            "origin": "reply",
            "reply_to": answered,
            "text_ref": ref,
            "source": "voice" if mode == "voice" else "typed",
        }
        await self.append(db, loaded, "facts_extracted", payload)

    @staticmethod
    def _verbal_from_other_item(loaded: Loaded, answered: str) -> bool:
        """Sim review r30 (T4): the last told verbal severity came from a reply to another 0-10 item."""
        for e in reversed(loaded.events):
            if e.type != "facts_extracted":
                continue
            if any(f.get("item_id") == SEVERITY_VERBAL_ITEM for f in e.payload.get("facts") or []):
                to = e.payload.get("reply_to")
                return e.payload.get("origin") == "reply" and to in _ZERO_TO_TEN and to != answered
        return False

    async def _told_injury_kept(
        self, db: AsyncSession, loaded: Loaded, item_id: str, text: str | None, earlier_text: str | None
    ) -> bool:
        """Sim review r29 S1 (``R29_TOLD_INJURY_KEPT``, signed in revision 29, decision 130): an "I don't
        know" to the recent-injury told-check, after a bare "düşmedim" there was not read and the check was
        asked again (``earlier_text``), keeps the sprain or blow the story told (``_injury_verb_told``) as
        the answer, unless a reply denies the injury itself with a signed verb ("burkmadım",
        ``injury_denied``)."""
        if not R29_TOLD_INJURY_KEPT or item_id != _INJURY_ITEM:
            return False
        told = to_plain(get(loaded.state, "pending_confirmations")) or []
        if not any(f.get("item_id") == item_id and f.get("value") == "yes" for f in told):
            return False
        replies = [t for t in (earlier_text or "").splitlines() if t.strip()]
        if not any(fall_only_denied(item_id, t) for t in replies):
            return False
        if any(injury_denied(t) for t in [*replies, text or ""]):
            return False
        return await self._injury_verb_told(db, loaded)

    async def _told_location_side(self, db: AsyncSession, loaded: Loaded) -> str | None:
        """Sim review r13 m4: the one side (``sag``/``sol``) the patient gave the told or answered
        ``pain_location`` (the answer's own words, kept as ``side`` with it, else the story's), or None.
        Only while ``pain_sites`` is still open: nothing is read otherwise."""
        state = loaded.state
        answers = to_plain(get(state, "answers")) or {}
        told = {
            str(f.get("item_id")): f.get("value") for f in to_plain(get(state, "pending_confirmations")) or []
        }
        if "pain_sites" in answers or "pain_sites" in told:
            return None
        location = (answers.get("pain_location") or {}).get("value") if "pain_location" in answers else None
        location = location if location is not None else told.get("pain_location")
        if not isinstance(location, str):
            return None
        for e in reversed(loaded.events):
            if e.type == "answer_recorded" and e.payload.get("item_id") == "pain_location":
                side = e.payload.get("side")
                if side in ("sag", "sol") and e.payload.get("value") == location:
                    return str(side)
                break
        return location_side(await self.narrative_text(db, loaded), location)

    async def _r11_derivations(
        self, db: AsyncSession, loaded: Loaded, pack: Any
    ) -> list[tuple[str, Any, str]]:
        """Sim review r11b, ``[(item, value, source item)]`` as pending implied facts (P2), with the
        guards of ``told_derivations`` (never a red flag, a derived item, an inactive item or one
        answered, skipped, told, covered or ever asked; never during the end check or after RED):

        - M1 (iv): a site picked or told in ``pain_sites`` states the complaint at that site (even while
          its complaint set is closed: a told complaint opens it, as a story's does), through
          the body-site table's own fills (``body_sites_tr.yaml``: pain at the head → ``headache_present``,
          the belly → ``abdominal_pain``, the chest → ``chest_pain_present``): "Karın" picked, "Karnınızda
          ağrı var mı?" is then a check of what was told, not a new question.
        - M2: a long-term illness list (answered or told) that names high cholesterol (the signed
          conditions lexicon, exact) states ``high_cholesterol``."""
        state = loaded.state
        if (
            get(state, "red") is not None
            or get(state, "final_check")
            or get(state, "screen")
            not in (
                "question",
                "confirm",
            )
        ):
            return []
        answers = {
            k: (v.get("value") if isinstance(v, Mapping) else v)
            for k, v in (to_plain(get(state, "answers")) or {}).items()
        }
        told = {
            str(f.get("item_id")): f.get("value")
            for f in to_plain(get(state, "pending_confirmations")) or []
            if isinstance(f, Mapping)
        }
        active = set(to_plain(get(state, "active_items")) or [])
        asked = {
            str(p.get("item_id")) for p in to_plain(get(state, "presented")) or [] if isinstance(p, Mapping)
        }
        taken = set(answers) | set(told) | set(to_plain(get(state, "skipped")) or []) | asked
        taken |= set(to_plain(get(state, "waived")) or {})
        out: list[tuple[str, Any, str]] = []
        triage = triage_inputs(pack)

        def imply(item_id: str, value: Any, source: str, opens: bool = False) -> None:
            item = pack.items.get(item_id)
            if (
                item is None
                or item.red_flag
                or item.derived_from is not None
                or item_id in triage  # sim review r28 R1: a triage input is asked (decision 117)
                or item.kind != "yes_no"
                or (item_id not in active and not opens)
                or item_id in taken
                or any(i == item_id for i, _, _ in out)
            ):
                return
            out.append((item_id, value, source))

        sites = answers.get("pain_sites", told.get("pain_sites"))
        if isinstance(sites, list) and sites:
            for item_id, value in site_complaints(pack, [str(c) for c in sites]).items():
                # A complaint item opens its own set when told ("follow the complaint", pack revision
                # 11): its module may still be closed, as for a complaint told in the story.
                imply(item_id, value, "pain_sites", opens=True)
        listed = answers.get(CONDITIONS_LIST_ITEM, told.get(CONDITIONS_LIST_ITEM))
        if listed is not None and self.lexicons is not None:
            text = await self.s.vault.resolve_refs(db, listed)
            if isinstance(text, str):
                codes = {e.code for e in parse_conditions(text, self.lexicons) if e.match == "exact"}
                for code, item_id in CONDITION_ITEMS.items():
                    if code in codes:
                        imply(item_id, "yes", CONDITIONS_LIST_ITEM)
        return out

    async def _medicine_classes(self, db: AsyncSession, loaded: Loaded) -> dict[str, frozenset[str]]:
        """Sim review r9 M10: ``{medicine item: drug classes}`` of the medicines the patient answered
        (the list entries recorded with the answer, never re-matched) or told and not yet confirmed
        (the told list read with the signed lexicon), for the told derivation antidiabetic or insulin
        ⇒ diabetes. Empty once diabetes is answered, told or asked (nothing left to derive)."""
        state = loaded.state
        told = {str(f.get("item_id")): f for f in to_plain(get(state, "pending_confirmations")) or []}
        asked = {e.payload.get("item_id") for e in loaded.events if e.type == "question_presented"}
        if DIABETES_ITEM in (to_plain(get(state, "answers")) or {}) or DIABETES_ITEM in set(told) | asked:
            return {}
        out: dict[str, frozenset[str]] = {}
        for item_id, (_, entries) in (await staff_view.stored_list_entries(self, db, loaded)).items():
            if is_medicine_item(item_id):
                found = frozenset(str(x["drug_class"]) for x in entries if x.get("drug_class"))
                if found:
                    out[item_id] = found
        for item_id, fact in told.items():
            if item_id in out or not is_medicine_item(item_id):
                continue
            text = await self.s.vault.resolve_refs(db, fact.get("value"))
            if isinstance(text, str) and self.lexicons is not None:
                found = medicine_classes(text, self.lexicons)
                if found:
                    out[item_id] = found
        return out

    @staticmethod
    def _answer_ref(loaded: Loaded, item_id: str) -> str:
        """The evidence of an implied fact: ``event:<seq>`` of the answer that recorded ``item_id``,
        or ``fact:<id>`` of the pending fact that told it."""
        answer = (to_plain(get(loaded.state, "answers")) or {}).get(item_id) or {}
        for ev in answer.get("evidence") or []:
            if isinstance(ev, dict) and ev.get("kind") in ("answer", "implied") and ev.get("ref"):
                return str(ev["ref"])
        for fact in to_plain(get(loaded.state, "pending_confirmations")) or []:
            if isinstance(fact, dict) and fact.get("item_id") == item_id and fact.get("fact_id"):
                return f"fact:{fact['fact_id']}"  # told, not yet confirmed
        return f"item:{item_id}"

    def _ddx_pack(self, loaded: Loaded) -> Any:
        if self.s.ddx.model is None:
            return None
        try:
            pack = self.s.registry.pack(department_code(loaded.state))  # type: ignore[attr-defined]
        except (AttributeError, KeyError):
            return None
        return pack if isinstance(getattr(pack, "items", None), Mapping) else None

    def ddx_choice(self, loaded: Loaded) -> str | None:
        """The DDx scorer's targeted question (``ONVIZIT_DDX_SCORER``, signed weights), recomputed from
        the confirmed answers at every step: any eligible item, whatever its tier (the signed items are a
        question bank, not a sequence), never while a red flag, RED-rule input or unchecked story fact is
        eligible (P2, P3, P6). Only the item comes back."""
        pack = self._ddx_pack(loaded)
        if pack is None or self.s.ddx.model is None:
            return None
        return ddx.choose(self.s.ddx.model, pack, loaded.state)

    async def ddx_steps(self, db: AsyncSession, loaded: Loaded) -> None:
        """The hidden DDx's two log steps (pack revision 11, owner decision 2026-12-12), at most one per
        question: a told fact it needs now is put to the patient as a check (``told_check_requested``,
        only with ``ONVIZIT_DDX_TOLD_CHECKS=on``; its value counts only once confirmed, P2), or, once the
        differential is settled, the optional questions end (``finish_early_requested`` reason ``ddx``;
        T0/T1, red flags and RED-rule inputs are still asked, P6, P8). Each records only the scorer
        model and the weights' hash (P15)."""
        pack = self._ddx_pack(loaded)
        model = self.s.ddx.model
        if pack is None or model is None:
            return
        stamp = {"model": ddx.MODEL, "weights_sha256": model.sha256}
        told = ddx.told_to_check(model, pack, loaded.state) if self.s.settings.ddx_told_checks else None
        if told is not None:
            await self.append(db, loaded, "told_check_requested", {"item_id": told, "ddx": stamp})
            return
        if not get(loaded.state, "finish_early") and ddx.settled(model, pack, loaded.state):
            await self.append(db, loaded, "finish_early_requested", {"reason": DDX_STOP, "ddx": stamp})

    async def _named_covered(
        self, db: AsyncSession, state: Any, covered: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """Sim review r13 M5: the story's "covered" list never shows the medicine list as told when the
        told words name no medicine ("tansiyon hapı kullanıyorum, adını bilmiyorum"): its question
        still asks the names (``medicine_told_check``). Display only; the told fact stays for staff."""
        if self.lexicons is None:
            return covered
        told = {
            str(f.get("item_id")): f.get("value")
            for f in to_plain(get(state, "pending_confirmations")) or []
            if isinstance(f, Mapping)
        }
        out = []
        for c in covered:
            item_id = c["item_id"]
            if list_capture.list_kind(item_id) == "medicines" and item_id in told:
                text = await self.s.vault.resolve_refs(db, told[item_id])
                if isinstance(text, str) and not any(e.name for e in parse_medicines(text, self.lexicons)):
                    continue
            out.append(c)
        return out

    async def medicine_told_check(self, db: AsyncSession, loaded: Loaded) -> None:
        """Sim review r11b M7: a medicine list told in the story (or a reply) that names a medicine the
        signed lexicon does not know exactly, describes one without a name ("beyaz küçük hap",
        "tansiyon hapı, adını bilmiyorum") or matches one only loosely ("belok", "ventalin") is put to the
        patient now (``told_check_requested``), so the signed medicine clarification (``dig``,
        ONVIZIT_MED_CLARIFY) runs on the list answer during the questions, not a free-text fact left to
        the end check. Planning only (P2): nothing is recorded until the patient answers. Once per item."""
        if self.med_checks is None or self.lexicons is None or get(loaded.state, "screen") != "question":
            return
        requested = {e.payload.get("item_id") for e in loaded.events if e.type == "told_check_requested"}
        answers = set(to_plain(get(loaded.state, "answers")) or {})
        if await self._blood_thinner_told_check(db, loaded, requested, answers):
            return
        for f in to_plain(get(loaded.state, "pending_confirmations")) or []:
            item_id = str(f.get("item_id"))
            if (
                list_capture.list_kind(item_id) != "medicines"
                or item_id in requested
                or item_id in answers
                or f.get("conflict")
            ):
                continue
            text = await self.s.vault.resolve_refs(db, f.get("value"))
            if not isinstance(text, str) or not text.strip():
                continue
            found = list_capture.interpret_entries(self.lexicons, item_id, "tr", text, ())
            marked = list_capture.mark_clarify(item_id, text, found) or []
            if any(e.get("clarify") == "dig" for e in marked):
                await self.append(
                    db, loaded, "told_check_requested", {"item_id": item_id, "reason": "medicine_clarify"}
                )
                return

    async def _blood_thinner_told_check(
        self, db: AsyncSession, loaded: Loaded, requested: set[Any], answers: set[str]
    ) -> bool:
        """Sim review r21 C2: a medicine list told in the story (or a reply) that names a blood thinner
        (an anticoagulant or antiplatelet the signed lexicon reads, ``mc.BLOOD_THINNER_CLASSES``), in a
        department whose RED rules read ``on_blood_thinner``, is put to the patient now: the regular
        medicine gate and the list are early checks (``told_check_requested``, reason
        ``blood_thinner``), asked in the urgent pool, so the list answer sets the marker and a RED rule
        over it (``r_anticoag_head_strike``) can fire mid-flow, not after the end check. Planning only
        (P2): nothing is recorded until the patient answers. Once per item."""
        try:
            pack = self.s.registry.pack(department_code(loaded.state))
            reads = "on_blood_thinner" in red_rule_inputs(pack)
        except (AttributeError, KeyError, TypeError, ValueError):  # test doubles without a compiled pack
            return False
        if not reads or not await self._told_blood_thinner(db, loaded):
            return False
        pending = [
            f
            for f in to_plain(get(loaded.state, "pending_confirmations")) or []
            if isinstance(f, Mapping) and not f.get("conflict")
        ]
        asked = False
        for item_id in ("current_medicines", "medicine_list"):
            told = any(str(f.get("item_id")) == item_id for f in pending)
            if told and item_id not in requested and item_id not in answers and item_id in pack.items:
                await self.append(
                    db, loaded, "told_check_requested", {"item_id": item_id, "reason": "blood_thinner"}
                )
                asked = True
        return asked

    async def _thinner_screen_check(self, db: AsyncSession, loaded: Loaded) -> None:
        """Sim review r22 minor (P6: the bleeding question after the end check): before the end check
        begins, a told medicine list naming a blood thinner, where a pack trigger over the derived
        ``on_blood_thinner`` opens a module that holds a red flag not yet answered (the signed bleeding
        screen, common ``t_bleeding_screen``), is put to the patient now (``told_check_requested``, reason
        ``blood_thinner``): its answer sets the marker and the red flag is asked before the end check.
        Planning only (P2). Once per item."""
        try:
            pack = self.s.registry.pack(department_code(loaded.state))
        except (AttributeError, KeyError, TypeError, ValueError):  # test doubles without a compiled pack
            return
        answers = to_plain(get(loaded.state, "answers")) or {}
        if "on_blood_thinner" in answers or not hasattr(pack, "triggers"):
            return
        modules = {
            m
            for t in pack.triggers
            if "on_blood_thinner" in predicate_items(t.when)
            for m in t.activate_modules
        }
        if not any(i.module in modules and i.red_flag and i.id not in answers for i in pack.items.values()):
            return
        if not await self._told_blood_thinner(db, loaded):
            return
        requested = {e.payload.get("item_id") for e in loaded.events if e.type == "told_check_requested"}
        told = {
            str(f.get("item_id"))
            for f in to_plain(get(loaded.state, "pending_confirmations")) or []
            if isinstance(f, Mapping) and not f.get("conflict")
        }
        for item_id in ("current_medicines", "medicine_list"):
            if (
                item_id in told
                and item_id not in requested
                and item_id not in answers
                and item_id in pack.items
            ):
                await self.append(
                    db, loaded, "told_check_requested", {"item_id": item_id, "reason": "blood_thinner"}
                )

    async def _told_blood_thinner(self, db: AsyncSession, loaded: Loaded) -> bool:
        """Does a told (pending, not conflicting) medicine list name a blood thinner the signed lexicon reads
        (``mc.BLOOD_THINNER_CLASSES``)? Never once the list is answered (the answer sets the marker)."""
        if self.lexicons is None:
            return False
        answers = to_plain(get(loaded.state, "answers")) or {}
        for f in to_plain(get(loaded.state, "pending_confirmations")) or []:
            item_id = str(f.get("item_id")) if isinstance(f, Mapping) else ""
            if f.get("conflict") or list_capture.list_kind(item_id) != "medicines" or item_id in answers:
                continue
            text = await self.s.vault.resolve_refs(db, f.get("value"))
            if isinstance(text, str) and any(
                e.ingredient and e.drug_class in mc.BLOOD_THINNER_CLASSES
                for e in parse_medicines(text, self.lexicons)
            ):
                return True
        return False

    async def _told_exact_list(
        self, db: AsyncSession, loaded: Loaded, item_id: str
    ) -> tuple[Mapping[str, Any], str, list[str]] | None:
        """Sim review r23 M8: the told (pending, agreeing) medicine list of ``item_id`` when every medicine
        it names is a name the signed lexicon reads exactly: ``(fact, its words, the lexicon's names)``.
        None for a list with a word the lexicon does not read exactly (its question asks the names and
        the signed clarification runs), a hedged name, or no told list."""
        if self.lexicons is None or list_capture.list_kind(item_id) != "medicines":
            return None
        for f in to_plain(get(loaded.state, "pending_confirmations")) or []:
            if not isinstance(f, Mapping) or f.get("item_id") != item_id or f.get("conflict"):
                continue
            if f.get("origin") == "answer_check":
                continue
            text = await self.s.vault.resolve_refs(db, f.get("value"))
            if not isinstance(text, str) or not text.strip():
                continue
            entries = parse_medicines(text, self.lexicons)
            if not entries or any(
                not e.name or e.match != "exact" or e.reason is not None or e.uncertain for e in entries
            ):
                return None
            return f, text, list(dict.fromkeys(str(e.name) for e in entries))
        return None

    async def with_list_told(
        self, db: AsyncSession, loaded: Loaded, question: dict[str, Any] | None
    ) -> dict[str, Any] | None:
        """Sim review r23 M8 (P2: "Hangi ilaçları kullanıyorsunuz?" after the story named Coumadin, RED
        only on the third answer; P3 the same for Ventolin): a medicine list the patient already told,
        every told medicine a name the signed lexicon reads exactly (:meth:`_told_exact_list`), is put as
        one check of the told list: "Anlattığınıza göre: Kullanılan ilaçlar: Coumadin. Doğru mu?" (the
        signed template, the list item's signed label and the lexicon's own names; never the patient's
        words). Turkish sessions; nothing is recorded here (P2).

        - The list question itself (``told_list``): "Evet" answers with the told list (``told.value``:
          its words, so the answer reads them as typed); "Hayır" asks the question as usual.
        - The regular-medicine gate told "yes" (``told_list_gate``), where the told list names a blood
          thinner and a RED rule of the department reads the marker (ortopedi: the anticoagulant with
          a head strike): the gate is put as the same check of the list, so one "Evet" answers the gate
          and confirms the told list (:meth:`_confirm_told_list`), and the rule can fire at once."""
        if not question or self.lexicons is None or question.get("clarified"):
            return question
        if self.language_of(loaded) != "tr":
            return question
        directory = getattr(self.s.registry, "phrases_dir", None)
        item_id = str(question.get("item_id") or "")
        gate_of = LIST_OPENERS.get(item_id)
        if directory is None:
            return question
        if question.get("kind") == "free_text" and not question.get("told"):
            found = await self._told_exact_list(db, loaded, item_id)
            label = str(question.get("label_tr") or "")
            confirm = (
                told_confirm_text(directory, "tr", label, ", ".join(found[2])) if found and label else None
            )
            if found is None or confirm is None:
                return question
            fact, text, names = found
            return {
                **question,
                "told": {
                    "label_tr": label,
                    "value_tr": ", ".join(names),
                    "origin": str(fact.get("origin") or "narrative"),
                    "value": self.list_text(item_id, self.display_text(loaded, text)),
                    "fact_id": fact.get("fact_id"),
                },
                "confirm_tr": confirm,
                "told_list": True,
            }
        told = question.get("told")
        if (
            question.get("kind") == "yes_no"
            and gate_of is not None
            and isinstance(told, Mapping)
            and told.get("value") == "yes"
            and question.get("confirm_tr")
        ):
            try:
                pack = self.s.registry.pack(department_code(loaded.state))
                reads = "on_blood_thinner" in red_rule_inputs(pack)
                label = str(pack.items[gate_of].label_tr)
            except (AttributeError, KeyError, TypeError, ValueError):  # no compiled pack, no list item
                return question
            found = await self._told_exact_list(db, loaded, gate_of) if reads else None
            if found is None or not any(
                e.ingredient and e.drug_class in mc.BLOOD_THINNER_CLASSES
                for e in parse_medicines(found[1], self.lexicons)
            ):
                return question
            confirm = told_confirm_text(directory, "tr", label, ", ".join(found[2]))
            if confirm is None:
                return question
            return {
                **question,
                "told": {**told, "label_tr": label, "value_tr": ", ".join(found[2])},
                "confirm_tr": confirm,
                "told_list_gate": gate_of,
            }
        return question

    def _plain_absent_confirm(self, loaded: Loaded, item_id: str, text: str) -> bool:
        """Review of pack revision 22 (SC8): the reply to the check of a told "no" is a plain confirmation
        ("evet", "doğru", "evet ateşim yok"; never a dialect "he" or a name of the item alone) and the item is
        read by no RED rule. Anything else is the "no" with its read-back."""
        words = fold(text).replace(",", " ").replace(".", " ").split()
        if not words or words[0] not in _PLAIN_ABSENT_CONFIRM:
            return False
        try:
            return item_id not in red_rule_inputs(self.s.registry.pack(department_code(loaded.state) or ""))
        except (AttributeError, KeyError, TypeError, ValueError):  # no compiled pack: checked
            return False

    @staticmethod
    def _list_check_confirmed(text: str | None) -> bool:
        """Sim review r23 M8: does a "yes" to the gate put as the told-list check confirm that list too? A
        tap or a bare yes ("evet", "he", "evet doğru"); sim review r24 F2: a yes that only names the told
        medicines is read by ``told_list_restated`` in :meth:`_confirm_told_list`. A reply with any other
        words ("evet ama bazen unutuyorum") answers the gate alone and the list is asked next as its own
        check, as before."""
        return not isinstance(text, str) or not text.strip() or yes_no_reply(text) == "yes"

    async def _confirm_told_list(
        self, db: AsyncSession, loaded: Loaded, item_id: str, text: str | None = None
    ) -> None:
        """Sim review r23 M8: the told medicine list the patient just confirmed through the gate's check
        ("Anlattığınıza göre: Kullanılan ilaçlar: Coumadin. Doğru mu?" → "Evet") is decided like a told
        fact confirmed at the end check (``fact_decided`` ``confirm``, with its lexicon entries and the
        staff-only markers its confirmed words set: ``on_blood_thinner``), so a RED rule over the marker
        fires in this request. From the patient's explicit confirmation only (P2)."""
        found = await self._told_exact_list(db, loaded, item_id)
        if found is None:
            return
        added: list[str] | None = []
        if not self._list_check_confirmed(text):
            added = told_list_restated(text, found[2], self.lexicons)
            if added is None:
                return  # the gate alone: the list is asked next as its own check
        fact = dict(found[0])
        decision: dict[str, Any] = {"fact_id": fact.get("fact_id"), "decision": "confirm"}
        payload: dict[str, Any] = {"fact_id": fact.get("fact_id"), "decision": "confirm"}
        if added:
            # Sim review r24 F2: the told list with the new names the same reply named, recorded as an
            # edit of the told list (the lexicon's own names, read like an end-check edit's words).
            decision = {**decision, "decision": "edit", "value": {"text": ", ".join([*found[2], *added])}}
            edit = await self.fact_edit(db, loaded, fact, decision["value"])
            if edit.value is None:
                return
            payload = {"fact_id": fact.get("fact_id"), "decision": "edit", "value": edit.value}
            if edit.related:
                payload["related"] = list(edit.related)
        payload |= await self._decided_list(db, loaded, fact, decision)
        markers = await self._decided_markers(db, loaded, fact, decision)
        if markers:
            payload["related"] = [*(payload.get("related") or []), *markers]
        await self.append(db, loaded, "fact_decided", payload)

    async def decision_choice(self, db: AsyncSession, loaded: Loaded) -> Choice | None:
        """The decision model's pick for this step (``ONVIZIT_DECISION_MODEL``), after red flags and
        urgent mentions (which it puts first itself) and before the rank planner, the live ranker and
        static order. None when it is off, the department has no table or nothing is informative.
        When the differential is settled and only optional T2 questions remain it requests the early
        finish (reason ``decision_model``) and returns a choice without an item."""
        if not self.s.settings.decision_model:
            return None
        entry = self.s.decision.get(department_code(loaded.state))
        if entry is None:
            DECISION_MODEL.labels(outcome="no_table").inc()
            return None
        table, pack = entry
        text = await self.narrative_text(db, loaded)
        hypotheses = self.plan_hypotheses(loaded)
        if not get(loaded.state, "finish_early") and settled(
            table, pack, loaded.state, text=text, plan_hypotheses=hypotheses
        ):
            await self.append(db, loaded, "finish_early_requested", {"reason": DECISION_STOP})
            DECISION_MODEL.labels(outcome="settled").inc()
            if get(loaded.state, "screen") != "question" or not eligible_ids(loaded.state):
                return Choice(None, (), ())
        choice = decide(table, pack, loaded.state, text=text, plan_hypotheses=hypotheses)
        DECISION_MODEL.labels(outcome="used" if choice.item_id else "no_pick").inc()
        return choice if choice.item_id else None

    async def minor_capped(self, db: AsyncSession, loaded: Loaded) -> frozenset[str]:
        """Sim review r15 M7: the optional discriminators of a mild pain told after the main complaint
        that are no longer asked (``decision_model.minor_capped``); empty with the decision model off or
        no compiled pack."""
        if not self.s.settings.decision_model:
            return frozenset()
        try:
            pack = self.s.registry.pack(department_code(loaded.state))  # type: ignore[attr-defined]
        except (AttributeError, KeyError):
            return frozenset()
        if not isinstance(getattr(pack, "items", None), Mapping):
            return frozenset()
        # Sim review r16 M7: also the non-cardiac discriminators once the cardiac picture is settled.
        entry = self.s.decision.get(department_code(loaded.state))
        table = entry[0] if entry is not None else None
        text = await self.narrative_text(db, loaded)
        return capped_items(table, pack, loaded.state, text, self.plan_hypotheses(loaded))

    def plan_hypotheses(self, loaded: Loaded) -> list[str]:
        """The background planner's working hypotheses (an LLM aid): a prior boost for the decision
        model's matching hypotheses; unknown ones are ignored."""
        if not self.s.settings.rank_planner:
            return []
        plan = self.s.rank_plans.get(loaded.session_id)
        return list(plan.hypotheses) if plan is not None else []

    async def told_before(self, db: AsyncSession, loaded: Loaded, terms: Any) -> str | None:
        """Sim review r10 M7: the first clause of the story, else of an earlier question-phase reply,
        that names the item, by a word no other yes/no item of the department shares, with neither a
        negation nor a hedge (``item_mentions.told_own``), as the patient wrote it; None when nothing
        told names it. Deterministic, never logged."""
        dept = department_code(loaded.state)
        others = [
            item_terms_of(spec)
            for spec in (catalogue(self.s.registry, dept, []) if dept else [])
            if spec.get("kind") == "yes_no" and spec["item_id"] != terms.item_id
        ]
        texts = [await self.narrative_text(db, loaded)]
        for e in loaded.events:
            if e.type == "facts_extracted" and e.payload.get("origin") == "reply":
                ref = parse_text_ref(e.payload.get("text_ref"))
                value = await self.s.vault.get(db, ref) if ref is not None else None
                if isinstance(value, str):
                    texts.append(value)
        for text in texts:
            for clause in re.split(r"[.!?;,\n]+", text):
                if clause.strip() and told_own(terms, clause, others):
                    return clause.strip()
        return None

    async def narrative_text(self, db: AsyncSession, loaded: Loaded) -> str:
        """The patient's opening narrative, all turns (decrypted for the deterministic matchers only;
        never logged)."""
        parts = []
        for e in loaded.events:
            ref = parse_text_ref(e.payload.get("text_ref")) if e.type == "narrative_submitted" else None
            if ref is not None:
                value = await self.s.vault.get(db, ref)
                if isinstance(value, str):
                    parts.append(value)
        return "\n".join(parts)

    async def _rank_left_ms(self, loaded: Loaded) -> int | None:
        """The pod smoke on kit 3f (ranker on, 20 s model): /answers took 4.2-4.4 s when an extraction cut
        at the budget (about 3.2 s) was followed by the live ranker's own 800 ms. What the request's
        interactive budget still leaves for the ranker, less the speech service's margin (None: no budget
        applies, as in POST /narrative); 0 when under 100 ms are left (the ranker is not called)."""
        budget_ms = await self._story_budget_ms(loaded)
        if budget_ms is None:
            return None
        spent_ms = (time.monotonic() - loaded.started) * 1000
        left = int(budget_ms - INTERACTIVE_MARGIN_MS - spent_ms)
        return left if left >= 100 else 0

    def compiled_pack(self, loaded: Loaded) -> Any:
        """The session department's compiled pack, or None (no department, or an engine double)."""
        try:
            pack = self.s.registry.pack(department_code(loaded.state))  # type: ignore[attr-defined]
        except (AttributeError, KeyError, TypeError, ValueError):
            return None
        return pack if isinstance(getattr(pack, "items", None), Mapping) else None

    def model_slice(self, loaded: Loaded, candidates: list[str]) -> list[str]:
        """Issue #424: what a model lane (live ranker, rank plan) may pick now: the engine's slice inside
        the current block, while that block's questions so far were all the model's
        (``flow.model_slice``); empty: the rules' order decides. Without a compiled pack, the slice."""
        pack = self.compiled_pack(loaded)
        if pack is None:
            return candidates
        return [i for i in flow_order.model_slice(pack, loaded.state) if i in candidates]

    def planned_pick(
        self, loaded: Loaded, eligible: list[str], slice_ids: list[str]
    ) -> tuple[str, str, Any] | None:
        """(item, plan run id, reasoning) from the cached rank plan, when one applies to this step
        and scores an item of the frontier slice; else None (the live ranker decides).

        Issue #424: a block's order comes from one plan. The first plan used in a block is pinned to it;
        inside the block the pinned plan is used while it scores what is left (a newer plan never
        re-plans the block mid-way, and a plan that missed a step never swaps the order back and forth);
        only when it scores nothing left does a newer plan take the rest of the block."""
        if not self.s.settings.rank_planner:
            return None
        planner = self.s.rank_plans
        pack = self.compiled_pack(loaded)
        block = flow_order.current_block(pack, loaded.state) if pack is not None else None
        pinned = planner.pinned(loaded.session_id, block) if block is not None else None
        if pinned is not None and flow_order.block_run(pack, loaded.state):
            pick = plan_pick(pinned.scores, slice_ids)
            if pick is not None:
                RANK_PLAN.labels(outcome="pinned").inc()
                return pick, pinned.run_id, bounded_reasoning(pinned.reasoning())
            # The block's plan scores none of what is left (an answer opened new items): a newer plan
            # that applies orders the rest of the block, still inside it.
            RANK_PLAN.labels(outcome="mid_block").inc()
        plan = planner.get(loaded.session_id)
        if plan is None:
            RANK_PLAN.labels(outcome="missing").inc()
            return None
        if not plan_applies(plan, loaded.events, eligible):
            RANK_PLAN.labels(outcome="stale").inc()
            return None
        pick = plan_pick(plan.scores, slice_ids)
        if pick is None:
            RANK_PLAN.labels(outcome="no_pick").inc()
            return None
        RANK_PLAN.labels(outcome="used").inc()
        if block is not None:
            planner.pin(loaded.session_id, block, plan)
        return pick, plan.run_id, bounded_reasoning(plan.reasoning())

    async def start_rank_plan(self, db: AsyncSession, loaded: Loaded) -> None:
        """Fire the background rank plan for the session's current version (planner on, AI consent,
        on a question or the batched check). Its inputs are computed now; the run itself touches no
        session state and is never awaited by the request."""
        settings = self.s.settings
        if not settings.rank_planner or not loaded.events:
            return
        if get(loaded.state, "screen") not in ("question", "confirm"):
            self.s.rank_plans.forget(loaded.session_id)
            return
        if consent.AI_CROSS_BORDER not in await self.scopes(db, loaded.session_id):
            return
        if not await self.s.inference.lane_enabled("ranker"):
            return  # the rank plan is the ranker lane's: off with it
        eligible = eligible_ids(loaded.state)
        if not eligible:
            return
        candidates = [c for c in to_plain(get(loaded.state, "candidates")) or [] if c in eligible] or eligible
        specs, context = self.rank_inputs(loaded, eligible, candidates)
        last = loaded.events[-1]
        session_id, seq, hash_ = loaded.session_id, last.seq, last.hash
        inference, sessionmaker = self.s.inference, self.s.sessionmaker

        async def run() -> Plan | None:
            res = await inference.rank_plan(session_id, eligible, context, specs)
            body = res.body or {}
            scores = body.get("scores")
            hypotheses = body.get("hypotheses")
            if not res.remote_run:
                # The request never reached the lane (which MEDLOGs its own runs): record the attempt.
                async with sessionmaker() as db2:
                    await self.medlog_lane(db2, Loaded(session_id, [], None), res, False, None)
                    await db2.commit()
            if not res.ok or not isinstance(scores, list) or not isinstance(hypotheses, list):
                return None
            return Plan(
                seq=seq,
                hash=hash_,
                run_id=str(res.run_id),
                hypotheses=[str(h) for h in hypotheses],
                scores=[s for s in scores if isinstance(s, dict)],
            )

        self.s.rank_plans.start(session_id, run, timeout_s=settings.rank_plan_deadline_ms / 1000 + 2)

    def rank_inputs(
        self, loaded: Loaded, eligible: list[str], slice_ids: list[str]
    ) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        """What the ranker (ranker.v2 request) sees: every eligible item in follow-up order with its
        signed label and precedence (0 red flag or required T0, 1 related to the narrative, 2 the
        rest; the engine's slice shares one precedence, its lowest), and a context of signed labels and
        coded values only. Free text never goes to the ranker."""
        dept = department_code(loaded.state) or ""
        specs = {c["item_id"]: c for c in catalogue(self.s.registry, dept, eligible)} if dept else {}
        groups = {str(k): int(v) for k, v in (to_plain(get(loaded.state, "precedence")) or {}).items()}
        head = min((groups.get(i, 0) for i in slice_ids), default=0)

        def precedence(item_id: str) -> int:
            return head if item_id in slice_ids else max(groups.get(item_id, 2), head + 1)

        def label(item_id: str) -> str:
            return str((specs.get(item_id) or {}).get("label_tr") or item_id)

        def coded(item_id: str, value: Any) -> Any:
            kind = (specs.get(item_id) or {}).get("kind")
            return None if kind in (None, "free_text") else value

        def value_of(answer: Any) -> Any:
            return answer.get("value") if isinstance(answer, dict) else answer

        answers = to_plain(get(loaded.state, "answers")) or {}
        pending = {
            str(f.get("item_id")): f.get("value")
            for f in to_plain(get(loaded.state, "pending_confirmations")) or []
        }
        facts = []
        for c in (to_plain(get(loaded.state, "narrative")) or {}).get("covered") or []:
            if not isinstance(c, dict):
                continue
            item_id = str(c.get("item_id"))
            raw = pending.get(item_id) if c.get("status") == "pending" else value_of(answers.get(item_id))
            facts.append(
                {
                    "item_id": item_id,
                    "label_tr": label(item_id),
                    "value": coded(item_id, raw),
                    "status": c.get("status"),
                }
            )
        candidate_specs = [
            {"item_id": i, "label_tr": label(i), "precedence": precedence(i)} for i in eligible
        ]
        context = {
            "department": dept or None,
            "answered": [
                e.payload.get("item_id")
                for e in loaded.events
                if e.type == "answer_recorded" and e.payload.get("value") != "not_understood"
            ],
            "mode": get(loaded.state, "mode"),
            "triage_level": triage_of(loaded.state)["level"],
            "answers": [
                {"item_id": i, "label_tr": label(i), "value": coded(i, value_of(a))}
                for i, a in answers.items()
            ],
            "facts": facts,
            "asked": [e.payload.get("item_id") for e in loaded.events if e.type == "question_presented"],
        }
        return candidate_specs, context

    async def finish(
        self, db: AsyncSession, loaded: Loaded, triage_before: dict[str, Any], screen_before: Any
    ) -> dict[str, Any]:
        if get(loaded.state, "screen") != "question":
            # Sim review r31 F1: the questions are over; a reply's reading still running is in the end check.
            await self.settle_reply_extractions(db, loaded)
        if get(loaded.state, "screen") not in ("question", "narrative"):
            # Booth latency: so is a story turn's reading still running (``streamed``).
            await self.settle_streamed_turns(db, loaded)
        if await self.sync_ai_wait(db, loaded):
            await self._after_narrative(db, loaded)
        # The model's late reading of the story and the told-answer dedupe only spare questions:
        # optional (sim review r11, C1); the staff alert and the RED core below are not.
        await self.optional(db, loaded, "late_read", None, self.reextract_story, db, loaded)
        await self.optional(db, loaded, "dedupe", None, self.dedupe, db, loaded)
        # The staff alert (rules-triage MEDLOG record read by the ops safety view, the RED metric, the
        # projection's ``red``) is written in the request that decided RED, before anything else is
        # asked: the RED core below never delays it (owner instruction 2026-12-12).
        await self.medlog_triage(db, loaded, triage_before)
        flow2 = self.s.previsit if previsit_flow.flow_of(loaded) == previsit_flow.FLOW else None
        if flow2 is not None:
            # The pod (owner decision): a RED rule only latches the row's red value, in this very
            # transaction. No staff alert, no RED screen, no core: the interview goes on to its end.
            await flow2.latch_red(db, loaded)
        else:
            await self.story_red_flag_alert(db, loaded)
        if get(loaded.state, "screen") in RED_SCREENS and screen_before not in RED_SCREENS:
            RED_TRIGGERS.labels(department=department_code(loaded.state) or "none").inc()
        await self.red_core(db, loaded)
        reopen = (to_plain(get(loaded.state, "narrative")) or {}).get("story_reopen")
        if REOPEN_AFTER_RED_FLAGS and reopen is not None and loaded.outstanding_question() is None:
            # Site retest P0 (sim review r13 M6, in owner decision 111's order): the told red flag was
            # answered "no" and no red-flag question is due any more; the story it closed opens again.
            await self._reopen_story(db, loaded, str(reopen))
        waiting = (to_plain(get(loaded.state, "narrative")) or {}).get("follow_waiting")
        if waiting is not None and loaded.outstanding_question() is None:
            # RB-22 (owner decision 111): no red-flag question is due any more and none is open; the story
            # opens again for the background follow prompt (the engine decides which and refuses a second
            # time). A reply's reading still running is applied first (sim review r31 F1).
            await self.settle_reply_extractions(db, loaded)
            await self.append(db, loaded, "narrative_reopened", {"follow_prompt": int(waiting)})
        await self.advance(db, loaded)
        await self.optional(db, loaded, "rank_plan", None, self.start_rank_plan, db, loaded)
        if flow2 is not None:
            # Once the questions are done the pre-visit row is written, and again whenever what it
            # holds changed. A failed write is recorded and retried; the session goes on.
            await flow2.checkpoint(self, db, loaded)
        projection = await project(
            db, loaded.session_id, loaded.events, loaded.state, self.s.settings.resume_days
        )
        await self.report_activity(db)
        # Booth latency: what was made ahead for another answer is cancelled; the likely answers of the
        # screen the patient reads now are played ahead (prefetch.py), outside this request.
        seq = loaded.events[-1].seq if loaded.events else 0
        self.s.prefetch.settle(loaded.session_id, seq)
        if self.s.inference.prefetch is not None and not loaded.closed:
            self.s.prefetch.spawn(self.lookahead(loaded.session_id, seq))
        else:
            self.s.prefetch.prune(loaded.session_id, seq)
        return await self.render_state(db, loaded, projection.progress_fraction)

    def warm_ai(self) -> None:
        """Warm the on-demand GPU as early as possible (staff opened a session, the booth app is on
        its identity screen): a throttled, best-effort background request without patient data."""
        task = asyncio.create_task(self.s.ai.warm())
        _BACKGROUND.add(task)
        task.add_done_callback(_BACKGROUND.discard)

    async def report_activity(self, db: AsyncSession) -> None:
        """Tell the inference GPU controller that booth sessions are live (throttled, best effort)."""
        client = self.s.inference
        if not client.activity_due():
            return
        window = utcnow() - timedelta(minutes=self.s.settings.idle_minutes)
        active = (
            await db.execute(
                select(func.count())
                .select_from(SessionProjection)
                .where(SessionProjection.status == "active", SessionProjection.last_event_at >= window)
            )
        ).scalar_one()
        SESSIONS_ACTIVE.set(int(active))
        task = asyncio.create_task(client.report_activity(int(active)))
        _BACKGROUND.add(task)
        task.add_done_callback(_BACKGROUND.discard)

    # ------------------------------------------------------------------ rendering

    async def render_state(
        self, db: AsyncSession, loaded: Loaded, floor: float | None = None
    ) -> dict[str, Any]:
        state = loaded.state
        if floor is None:
            projection = await get_projection(db, loaded.session_id)
            floor = projection.progress_fraction if projection else 0.0
        answered, total, fraction = progress_of(state)
        if get(state, "screen") == "confirm" and total <= answered:
            # Sim review r23 m9 ("18 of 18" at the end check, then "24 of 24" on the summary): once no
            # question is left, the count at the end check already holds the told facts shown there,
            # as the summary will once they are confirmed. Display only.
            # With what a told fact states along with it ("3 gündür": the onset, its amount and unit),
            # which the confirm stores too. A fact the patient then rejects only lowers the count.
            answered += int((to_plain(get(state, "progress")) or {}).get("told") or 0)
            answered += len(told_related(state))
            total = answered
        dept = department_code(state)
        names = {d["code"]: d for d in departments_list(self.s.registry)}
        if get(state, "department_name_tr") and dept:
            names[dept] = {**names.get(dept, {}), "code": dept, "name_tr": get(state, "department_name_tr")}
        language = self.language_of(loaded)
        booked = loaded.events[0].payload.get("department_booked")
        screen = get(state, "screen") or "consent"
        if loaded.renewal_pending:
            screen = "consent"  # the consent texts changed since: asked again, then the interview goes on
        question = to_plain(get(state, "question"))
        # Sim review r23 M8: a told medicine list the lexicon reads exactly is put as one check.
        question = await self.optional(
            db, loaded, "list_told_check", question, self.with_list_told, db, loaded, question
        )
        pending = [
            await self.render_fact(db, f, self.language_of(loaded))
            for f in to_plain(get(state, "pending_confirmations")) or []
        ]
        if self.s.settings.site_ask:
            # A told site the pack has no option for ("Diğer"): the check shows its neutral label
            # ("Diğer (Makat bölgesi)"), never the patient's word (doctor panel 2.3; draft, Turkish).
            labels = site_localise.SiteLabels.of(loaded.events).labels
            for f in pending:
                label = labels.get(str(f.get("fact_id")))
                if label and isinstance(f.get("value_tr"), str):
                    f["value_tr"] = f"{f['value_tr']} ({label})"
        scopes = await consent.current_scopes(db, loaded.session_id)
        started = any(e.type == "narrative_submitted" for e in loaded.events)
        limits = None if started else narrative_limits(self.s.settings)
        narrative = render_narrative(to_plain(get(state, "narrative")), screen, limits)
        narrative["covered"] = await self._named_covered(db, state, narrative["covered"])
        narrative["queued"] = queued_turns(loaded)
        red = self.render_red(to_plain(get(state, "red")), language, proxy=get(state, "informant") == "proxy")
        if red is not None:
            # Staff-only (Turkish) block for the RED takeover: what the patient told, unverified.
            # Sim review r11: should it fail, the RED screen still shows (the handoff is null, the client
            # hides it) and the staff text is the script's.
            red["staff_handoff"] = await self.optional(
                db, loaded, "staff_handoff", None, staff_view.handoff, self, db, loaded
            )
            # Sim review r10 m9: staff read the rule's items, the patient's own clause and the staff
            # note, never a copy of the patient's script.
            if red["staff_handoff"] is not None:
                # Sim review r23 m9: a relative's clause is labelled as theirs.
                proxy = await self.optional(None, loaded, "proxy", False, self.proxy_informant, db, loaded)
                red["staff_text_tr"] = (
                    staff_view.staff_red_text(red["staff_handoff"], proxy=bool(proxy)) or red["staff_text_tr"]
                )
        core = to_plain(get(state, "red_core"))
        red_core = None
        if core is not None:
            started = datetime.fromisoformat(str(core["started_at"]).replace("Z", "+00:00"))
            cap = self.s.settings.red_core_time_cap_s
            red_core = {
                "started_at": core["started_at"],
                "time_cap_s": cap,
                "time_left_s": max(0, int(cap - (utcnow() - started).total_seconds()))
                if screen == "red_core"
                else 0,
                "max_questions": core.get("max_questions"),
                "asked": len(core.get("asked") or []),
                # Sim review r16 m12: a core that ran out of questions before its time limit is "done"
                # (as the staff handoff's ``core_status``), so ``time_left_s`` 0 never reads as a clock
                # that ran out early. ``asked`` counts core questions only, not the answer that decided RED.
                "closed_reason": core.get("closed_reason")
                or (None if screen == "red_core" or core.get("item_id") else "done"),
            }
        # RB-47: who answers in a paediatric visit and the child-mode presentation. Null (and no setting
        # read) outside a child pack; should it fail, the session goes on with the signed wording.
        child = await self.optional(None, loaded, "answerer", None, answerer_view.view, self, db, loaded)
        child = child or {"answerer": None, "presentation": None, "parent_check": None, "question": {}}
        out = {
            "session_id": str(loaded.session_id),
            "language": language,
            "screen": screen,
            "department": names.get(dept, {"code": dept, "name_tr": dept}) if dept else None,
            "booked_department": names.get(booked, {"code": booked, "name_tr": booked}) if booked else None,
            "progress": {
                "answered": answered,
                "estimated_total": total,
                "fraction": round(max(fraction, floor), 4),
            },
            "time_left_s": get(state, "time_left_s"),
            "mode": get(state, "mode") or "typed",
            "question": self.render_question(
                question,
                language,
                dept,
                voice_identity.pin_of(self, loaded),
                asker=self.asker(dept, question.get("item_id"), await self.colleague_on(db, loaded))
                if question
                else "viva",
            )
            | child["question"]
            if question
            else None,
            "red": red,
            # Pack revision 22 (sign-off item SC7): a relative types for the patient (revision 20 item 7):
            # the booth says the relative's bridge sentence before the RED-core questions.
            "informant": "proxy" if get(state, "informant") == "proxy" else "patient",
            # C-FLOW v1.0.1 (onvizit_protocols.handover): the handover screens of a proxy visit.
            "handover": to_plain(get(state, "handover")),
            "pending_confirmations": pending,
            "can_finish_early": bool(get(state, "can_finish_early", screen == "question"))
            and screen == "question"
            and not get(state, "stop", False),
            # Lets the booth restore consent-dependent UI (voice mode, consent list) after a resume.
            "consents": sorted(scopes),
            # Whether the booth shows its research tick for this session (off for a test patient's session
            # unless research.allow_test_patients is on), so the tick never does nothing.
            "research_offered": await self.research_offered(loaded),
            "narrative": narrative,
            # GPU readiness: while "warming" at the opening narrative the booth waits (eta_s seconds).
            "ai": await self.ai_view(db, loaded, scopes),
            # Sim review r23 C5: the staff notice of an AI that will not read this story in time.
            "ai_notice": await self.optional(None, loaded, "ai_notice", None, self.ai_notice, loaded, scopes),
            # Items a reply mentioned, waiting for the batched check: not asked again.
            "deferred": [str(i) for i in to_plain(get(state, "deferred")) or []],
            # The patient's live "collected information" panel (display only); None on RED.
            "collected": await self.optional(
                db, loaded, "collected", None, self.render_collected, db, loaded, pending
            ),
            # The RED core (screen ``red_core``): started, seconds left, question budget, early end.
            "red_core": red_core,
            # ONVIZIT_SITE_ASK (default off): the booth's "Nerede?" question, keys only.
            "site_ask": await self.optional(None, loaded, "site_ask", None, self.site_ask_view, loaded),
            "answerer": child["answerer"],
            "presentation": child["presentation"],
            "parent_check": child["parent_check"],
            # RB-41: the spoken line of a model-phrased follow-up on screen (pod only).
            "utterance": None,
        }
        await followups.overlay(self, db, loaded, out)
        await premise_check.overlay(self, db, loaded, out)
        premise_check.offer(loaded, out)
        severity_readback.overlay(self, loaded, out)
        closing_question.overlay(self, loaded, out)
        # RB-58/59/60 (settings localisation.*, on; signed texts only, decision 123): the place question.
        await localise_booth.overlay(self, db, loaded, out)
        # RB-50: the anonymised conversation trace (pod only; never changes the state shown).
        await traces.observe(self, db, loaded, out)
        return out

    async def render_collected(
        self, db: AsyncSession, loaded: Loaded, pending: list[dict[str, Any]]
    ) -> dict[str, Any] | None:
        """The patient-safe panel of what is written down so far: the engine's sections, labels and
        statuses in the session language (signed pack text only), answered values resolved exactly as
        ``/summary`` resolves them, and each fact still to check shown as the end check shows it.
        Display only: computed beside the summary, never inside it; never triage. None on RED (the
        panel is hidden) and with an engine that has no panel."""
        build = getattr(self.s.engine, "collected", None)
        if build is None or get(loaded.state, "red") is not None or triage_of(loaded.state)["level"] == "RED":
            return None
        raw = to_plain(build(loaded.state, self.language_of(loaded)))
        if not raw:
            return None
        collected: dict[str, Any] = await self.s.vault.resolve_refs(db, raw)
        shown = {str(f.get("item_id")): f.get("value_tr") for f in pending}  # the last fact per item wins
        for section in collected.get("sections") or []:
            for item in section.get("items") or []:
                value = shown.get(str(item.get("item_id")))
                if item.get("status") in {"to_check", "asking"} and isinstance(value, str):
                    item["value_tr"] = value
        if self.language_of(loaded) == "tr":
            # The medicine, allergy and condition rows as ``/summary`` shows them (``list_rows_shown``):
            # a condition list implied by another answer ("Yüksek tansiyon") reads as the lexicon writes it.
            done = [
                item
                for section in collected.get("sections") or []
                for item in section.get("items") or []
                if item.get("status") == "done" and isinstance(item.get("value_tr"), str)
            ]
            rows = [{**item, "status": "answered"} for item in done]
            self.list_rows_shown(rows)
            for item, row in zip(done, rows, strict=True):
                item["value_tr"] = row["value_tr"]
        # Medicines, allergies, conditions: the entries the patient confirmed, corrected or typed,
        # read from the vault (never logged), shown as chips beside the answer's own text.
        lists = await staff_view.panel_entries(self, db, loaded)
        for section in collected.get("sections") or []:
            for item in section.get("items") or []:
                rows = lists.get(str(item.get("item_id")))
                if rows and item.get("status") == "done":
                    item["entries"] = rows
        return collected

    async def colleague_on(self, db: AsyncSession, loaded: Loaded) -> bool:
        """The colleague is part of this booth: on the pod, with ``colleague.mode`` not ``off`` (owner
        decision 177). The cloud product has no colleague: every signed question stays Viva's there."""
        if self.s.settings.deployment != "onprem":
            return False

        async def mode() -> bool:
            return (await settings_store.snapshot(db)).values.get("colleague.mode") != "off"

        return bool(await self.optional(None, loaded, "colleague_mode", False, mode))

    def asker(self, department: str | None, item_id: Any, colleague: bool = True) -> str:
        """Who asks this signed question (owner decision 177, ``voices.asker``): Vida the department's
        prepared follow-up questions, Viva every other; Viva too where there is no colleague."""
        if not colleague:
            return "viva"
        try:
            pack = self.s.registry.pack(department)  # type: ignore[attr-defined]
            item = pack.items[item_id]
        except (AttributeError, KeyError, TypeError, ValueError):
            return "viva"  # a booth question or a test double
        return voices.asker(item, item_id in getattr(pack, "own_items", frozenset()))

    def vela_clip(self, loaded: Loaded, text: str, language: str) -> str | None:
        """Vela's own shipped clip of a text (owner decision 181: her cloud voice, her own clip key) on the
        cloud profile, when the manifest has it and it was made with the voice pinned for her this session;
        else None (live). On the pod she is the on-prem live voice only (decision 103): never a clip."""
        if self.s.settings.deployment == "onprem" or not self.s.settings.clips_manifest:
            return None
        try:
            sha = speaker_clip_sha256(normalise_clip_text(text, language), language, "vela")
        except Exception:  # noqa: BLE001 - a text the normaliser refuses: spoken live
            return None
        if sha not in shipped_clips(self.s.settings.clips_manifest):
            return None
        decided, url = voice_identity.line(
            self, voice_identity.pin_of(self, loaded), sha, language, intended="vela"
        )
        return url if decided.speaker == "vela" and decided.clip else None

    def clip_of(self, q: Mapping[str, Any], language: str, asker: str) -> tuple[Any, str]:
        """The clip key (and its language) of the asker's own clip of the question as worded: Viva's is the
        engine's key; Vida's has a key of its own (``speaker_clip_sha256``, owner decision 177), so Viva's
        clip of the same text stays hers. None when the text cannot be keyed: the line is then said live."""
        if asker != "vida":
            return q.get("clip_sha256"), language
        lang = str(q.get("language") or language)
        text = q.get("text_tr")
        if not isinstance(text, str) or not text.strip():
            return None, lang
        try:
            return speaker_clip_sha256(normalise_clip_text(text, lang), lang, "vida"), lang
        except Exception:  # noqa: BLE001 - a text the normaliser refuses: spoken live
            return None, lang

    def render_question(
        self,
        q: dict[str, Any],
        language: str = "tr",
        department: str | None = None,
        pin: Any = None,
        asker: str = "viva",
    ) -> dict[str, Any]:
        """Patient texts (``text_tr``, ``help_tr``, ``why_tr``, options, unit) are in the session language.
        ``speaker`` (owner decisions 103, 177): who asks it (``asker``: Viva, or Vida for the department's
        prepared follow-up questions) with their own cloud clip of exactly this text, else Vela (``clip_url``
        is then Vela's clip made with her pinned voice, or null and the line is spoken live)."""
        spoken, clip = voice_identity.line(
            self,
            pin or voice_identity.build_pin(self),
            *self.clip_of(q, language, asker),
            intended=asker,
            clip_url=None if asker == "vida" else q.get("clip_url"),
        )
        # The allergy list in dermatology, chest diseases and ENT: exposures people often forget, as
        # tap-to-add chips (signed text, ``allergy_recall``); a chip only adds words to the answer.
        recall = recall_for(q.get("item_id"), department, language)
        return {
            "item_id": q.get("item_id"),
            "language": q.get("language") or language,
            "kind": q.get("kind"),
            "text_tr": q.get("text_tr"),
            "label_tr": q.get("label_tr"),
            "help_tr": q.get("help_tr"),
            # Why the item is asked (signed pack text, pack revision 7, C1); null: the booth's line.
            "why_tr": q.get("why_tr"),
            # Owner decision 98: the section of the booth's signed reason for an item with no ``why_tr``
            # of its own (``dialogue.why_section``); null: the booth's general line.
            "why_section": None if q.get("why_tr") else self.why_section(department, q.get("item_id")),
            "options": q.get("options") or [],
            "unit": q.get("unit"),
            "allow_skip": bool(q.get("allow_skip", False)),
            "allow_unknown": bool(q.get("allow_unknown", True)),
            "tier": q.get("tier"),
            "clip_url": clip,
            "clip_sha256": q.get("clip_sha256"),
            # Decision A: the Turkish clip key of the same wording, for the line video an en/ar/ru line
            # borrows when it has none of its own (null in Turkish).
            "video_key_tr": q.get("video_key_tr"),
            "speaker": spoken.speaker,
            "group_id": q.get("group_id"),
            "min": q.get("min"),
            "max": q.get("max"),
            "context": render_context(q.get("context")),
            "told": render_told(q.get("told")),
            # Pack revision 10 (round-8 F7): the question as a check of what the story told, from the
            # signed template (null: ask ``text_tr``). "Evet" answers with ``told.value``; "Hayır"
            # asks ``text_tr`` as usual (the answer supersedes the told fact).
            "confirm_tr": q.get("confirm_tr") if render_told(q.get("told")) is not None else None,
            "recall_tr": recall["words"] if recall else None,
            "recall_hint_tr": recall["hint"] if recall else None,
            # Pack revision 41 (owner decision 214): the counts a yes/no gate opens, asked on the same screen
            # (``engine`` ``question["page"]``); absent: none.
            "page": q.get("page"),
        }

    def why_section(self, department: str | None, item_id: Any) -> str | None:
        try:
            item = self.s.registry.pack(department).items[item_id]  # type: ignore[attr-defined]
        except (AttributeError, KeyError, TypeError, ValueError):
            return None  # a follow-up, a booth question or a test double: the general line
        return dialogue.why_section(getattr(item, "section", None), bool(getattr(item, "red_flag", False)))

    def render_red(
        self, red: dict[str, Any] | None, language: str = "tr", proxy: bool = False
    ) -> dict[str, Any] | None:
        """``text``/``text_tr``: the RED script in the session language (spoken to the patient);
        ``staff_text_tr``: the same script in Turkish for staff. Pack revision 22 (sign-off item SC7, sim
        review r24 m10): in a relative's session (``informant`` "proxy", revision 20 item 7) the signed
        phrase ``red_script_proxy`` ("… hastanın oturmasına yardım edin ve yanında bekleyin.") is shown and
        spoken in place of the pack's script, which tells whoever types to rest; staff keep the pack's
        Turkish script. Where the phrase cannot be read, the pack's script shows, as before."""
        if not red:
            return None
        patient = red.get("text_tr")
        clip_sha = red.get("clip_sha256")
        lang = red.get("language") or language
        swapped = self._proxy_red_script(str(lang)) if proxy else None
        if swapped is not None:
            patient, clip_sha = swapped
        return {
            "script_id": red.get("script_id"),
            "language": lang,
            "text": patient,
            "text_tr": patient,
            "staff_text_tr": red.get("staff_text_tr") or red.get("text_tr"),
            "clip_url": (None if swapped else red.get("clip_url")) or self.clip_url_for(clip_sha, language),
        }

    def _proxy_red_script(self, language: str) -> tuple[str, str] | None:
        """Pack revision 22 (sign-off item SC7): (text, clip sha256) of the signed ``red_script_proxy`` in
        ``language`` (Turkish when that language's phrases cannot be used), or None."""
        directory = getattr(self.s.registry, "phrases_dir", None)
        if directory is None:
            return None
        for lang in dict.fromkeys((language, "tr")):
            try:
                found = cached_phrases(Path(directory), lang)
            except PhraseFileError:
                continue
            text = next((p.text for p in found.phrases if p.id == RED_SCRIPT_PROXY), None)
            if text:
                return text, clip_sha256(normalise_clip_text(text, lang), lang)
        return None

    async def render_fact(
        self, db: AsyncSession, fact: dict[str, Any], language: str = "tr"
    ) -> dict[str, Any]:
        display: dict[str, Any] = {}
        ref = parse_text_ref(fact.get("display_ref"))
        if ref is not None:
            display = await self.s.vault.get(db, ref)
        if language != "tr":
            # The engine renders the fact in the session language; free text shows the patient's words.
            display = {
                "confirm_explicitly": display.get("confirm_explicitly", False),
                "label_tr": fact.get("label_tr") or display.get("label_tr"),
                "value_tr": display.get("value_original") or fact.get("value_tr") or display.get("value_tr"),
            }
        value_tr = display.get("value_tr", fact.get("value_tr"))
        # Vaulted free text (the complaint filled from the narrative), also inside story fragments
        # the engine joined into one fact.
        value_tr = await self.s.vault.resolve_refs(db, value_tr)
        kind = list_capture.list_kind(str(fact.get("item_id")))
        if language == "tr" and isinstance(value_tr, str) and kind is not None and self.lexicons is not None:
            # Sim review r14 m7, r15 M3: a told medicine, allergy or condition list shows the entries the
            # reader takes, as the lexicon writes them ("Beloc (tansiyon hapı), Ator"), the rest as the
            # patient's note, filler left out; display only, the told words stay the evidence.
            value_tr = list_display_tr(kind, value_tr, self.lexicons)
        if fact.get("item_id") == COMPLAINT_ITEM and isinstance(value_tr, str):
            # Sim review r15 M4: the joined story fragments without doubled punctuation (".," never).
            value_tr = tidy_joins(value_tr)
        return {
            "fact_id": fact.get("fact_id"),
            "item_id": fact.get("item_id"),
            "confirm_explicitly": bool(
                display.get("confirm_explicitly", fact.get("confirm_explicitly", False))
            ),
            "label_tr": display.get("label_tr", fact.get("label_tr")),
            "value_tr": value_tr,
            # Never a vault reference: story fragments joined by the engine carry one inside.
            "value": await self.s.vault.resolve_refs(db, fact.get("value", {})),
            "spans": fact.get("spans", []),
            "source_text_ref": "narrative",
            "confidence": fact.get("confidence", "needs_check"),
            # Story turns told this item differently ("ağrı var" … "şimdi ağrı yok"); one fact shown.
            "conflict": bool(fact.get("conflict", False)),
            # "narrative", "reply" (a question-phase reply) or "implied" (stated by a history answer).
            "origin": fact.get("origin") or "narrative",
            # Derived values the same story clause stated ("2 aydır" → onset unit and amount), recorded
            # with the fact only when the patient confirms it (pack revision 7, A4a).
            "related": [
                {"item_id": r.get("item_id"), "value": r.get("value")}
                for r in fact.get("related") or []
                if isinstance(r, dict)
            ],
        }

    # ------------------------------------------------------------------ endpoints

    async def _research(self) -> tuple[bool, int | None]:
        """(research capture on, days a record is kept). On the pod both are the admin panel's settings
        (``research.enabled``, ``research.retention_days``); elsewhere the start settings decide."""
        if self.s.live is None:
            return self.s.settings.research_available, self.s.settings.research_retention_days
        values = await self.s.live.get()
        return bool(values["research.enabled"]), values["research.retention_days"]

    async def research_for_tests(self) -> bool:
        """Whether an acceptance test patient's session may be offered research
        (``research.allow_test_patients``,
        default on: the owner superseded the research part of decision 99 on 2026-12-24)."""
        if self.s.live is None:
            return True
        return bool((await self.s.live.get()).get("research.allow_test_patients", True))

    @staticmethod
    def is_test_session(loaded: Loaded) -> bool:
        """An acceptance test patient's session (owner decision 99): its start event says ``test``."""
        return bool(loaded.events and (loaded.events[0].payload or {}).get("test"))

    async def research_offered(self, loaded: Loaded) -> bool:
        """Whether this session is offered research at all: capture on, and not a test patient's session
        unless ``research.allow_test_patients`` is on. The booth shows its research tick only then."""
        if not (await self._research())[0]:
            return False
        return not self.is_test_session(loaded) or await self.research_for_tests()

    async def start(
        self,
        db: AsyncSession,
        staff_sub: str,
        first_name: str,
        last_name: str,
        protocol_no: str,
        language: str,
        booked_department: str | None,
        mode: str = "typed",
    ) -> tuple[uuid.UUID, datetime, dict[str, Any]]:
        if language not in languages.enabled(self.s.registry, self.s.settings):
            raise SafeError(
                "language_unavailable",
                "Bu dil şu anda kullanılamıyor.",
                status_code=422,
                ids={"language": language},
            )
        await research.purge_intake(db, self.s.storage)
        await research.purge_expired_records(db, self.s.storage, (await self._research())[1])
        session_id = uuid7()
        identity_ref = await self.s.vault.put(
            db,
            session_id,
            "identity",
            {"first_name": first_name, "last_name": last_name, "protocol_no": protocol_no},
        )
        event = await eventstore.append(
            db,
            session_id,
            "session_started",
            {
                "language": language,
                "identity_ref": str(identity_ref),
                "staff_sub": staff_sub,
                "department_booked": booked_department,
                # Owner decision 103: each character's voice, fixed for the whole session.
                voice_identity.PINNED: voice_identity.build_pin(self).payload(),
            },
        )
        loaded = Loaded(session_id, [event], self.replay([event]))
        await audit.write(
            db,
            audit.DATA_ACCESS,
            actor_sub=staff_sub,
            actor_realm="staff",
            action="session.created",
            target_type="session",
            target_id=str(session_id),
        )
        SESSIONS_STARTED.inc()
        self.warm_ai()
        SESSIONS_STARTED_TOTAL.labels(department=department_code(loaded.state) or "none", mode=mode).inc()
        projection = await project(db, session_id, loaded.events, loaded.state, self.s.settings.resume_days)
        return (
            session_id,
            projection.resume_until,
            await self.render_state(db, loaded, projection.progress_fraction),
        )

    async def state(self, db: AsyncSession, session_id: uuid.UUID) -> dict[str, Any]:
        loaded = await self.load(db, session_id)
        if loaded.renewal_pending:
            return await self.render_state(db, loaded)
        if not loaded.closed and get(loaded.state, "screen") == "narrative":
            # Polled while the booth waits for the AI: start or end the wait here.
            return await self.finish(db, loaded, triage_of(loaded.state), "narrative")
        if not loaded.closed and get(loaded.state, "screen") == "red_core":
            # Read again by the booth when the core's time is up: the API's clock ends it here.
            return await self.finish(db, loaded, triage_of(loaded.state), "red_core")
        return await self.render_state(db, loaded)

    async def give_consent(
        self,
        db: AsyncSession,
        session_id: uuid.UUID,
        terms_version: str,
        scopes: list[str],
        text_sha256: dict[str, str],
        research_interest: bool = False,
    ) -> dict[str, Any]:
        loaded = await self.load_open(db, session_id)
        if not loaded.renewal_pending:
            self.require_screen(loaded, "consent")
        self.require_terms_language(loaded, terms_version)
        wanted = list(dict.fromkeys(scopes))
        unknown = [s for s in wanted if s not in consent.BOOTH_SCOPES]
        if unknown:
            raise invalid("unknown_scope")
        if any(r not in wanted for r in consent.REQUIRED_SCOPES):
            raise SafeError(
                "consent_required",
                "Devam etmek için sağlık verisi işleme onayı gerekiyor.",
                status_code=422,
                ids={"scope": consent.HEALTH_DATA},
            )
        if any(not _HEX64.match(text_sha256.get(s, "")) for s in wanted):
            raise invalid("consent_text_hash_required")
        if loaded.renewal_pending:
            return await self._renew_consent(db, loaded, terms_version, wanted, text_sha256)
        triage_before, screen_before = triage_of(loaded.state), get(loaded.state, "screen")
        for scope in wanted:
            await consent.record(
                db,
                session_id,
                scope,
                "granted",
                actor="patient",
                terms_version=terms_version,
                text_sha256=text_sha256[scope],
            )
        # The engine asks the research question after signing only for this marker. It is routing
        # only: the research consent itself is recorded at POST /research with its own text hash.
        # Every patient is offered research while it is on (owner 2026-12-24, superseding decision 99's
        # exclusion of test patients); ``research.allow_test_patients`` off leaves test sessions out.
        ask = [ENGINE_RESEARCH_ASK] if research_interest and await self.research_offered(loaded) else []
        await self.append(
            db,
            loaded,
            "consent_given",
            {
                "terms_version": terms_version,
                "scopes": [*wanted, ENGINE_CARE_ALIAS, *ask],
                "text_sha256": {s: text_sha256[s] for s in wanted},
            },
        )
        if previsit_flow.flow_of(loaded) == previsit_flow.FLOW and self.s.previsit is not None:
            # The department and what else the appointment gave are never asked.
            await self.s.previsit.enter_interview(self, db, loaded)
        return await self.finish(db, loaded, triage_before, screen_before)

    async def _renew_consent(
        self,
        db: AsyncSession,
        loaded: Loaded,
        terms_version: str,
        wanted: list[str],
        text_sha256: dict[str, str],
    ) -> dict[str, Any]:
        """The consent asked again in a session resumed after a booth reset (its texts changed since):
        the ledger gets the new grants, a scope granted before and not ticked now is withdrawn, and the
        interview goes on where it stopped (the engine's state is untouched)."""
        session_id = loaded.session_id
        before = await self.scopes(db, session_id)
        for scope in wanted:
            await consent.record(
                db,
                session_id,
                scope,
                "granted",
                actor="patient",
                terms_version=terms_version,
                text_sha256=text_sha256[scope],
            )
        dropped = [s for s in consent.BOOTH_SCOPES if s in before and s not in wanted]
        for scope in dropped:
            await consent.record(db, session_id, scope, "withdrawn", actor="patient")
        await self.append(
            db,
            loaded,
            "consent_renewed",
            {"terms_version": terms_version, "text_sha256": {s: text_sha256[s] for s in wanted}},
        )
        if consent.VOICE in dropped:
            await research.delete_session_intake(db, self.s.storage, session_id)
            if get(loaded.state, "mode") == "voice":
                await self.append(db, loaded, "mode_set", {"mode": "typed"})
        projection = await project(db, session_id, loaded.events, loaded.state, self.s.settings.resume_days)
        return await self.render_state(db, loaded, projection.progress_fraction)

    async def withdraw_consent(
        self, db: AsyncSession, session_id: uuid.UUID, scopes: list[str]
    ) -> dict[str, Any]:
        loaded = await self.load_open(db, session_id)
        current = await self.scopes(db, session_id)
        for scope in scopes:
            if scope not in consent.SCOPES:
                raise invalid("unknown_scope")
        if {consent.RESEARCH, consent.RESEARCH_PASSAGE} & set(scopes):
            # The research record is not linked to the session: only the withdrawal code reaches it
            # (POST /research/withdraw). Withdrawing here would leave the record without its consent.
            raise invalid("research_withdraw_needs_code", "Araştırma onayı geri çekme koduyla geri çekilir.")
        for scope in scopes:
            if scope in current:
                await consent.record(db, session_id, scope, "withdrawn", actor="patient")
        if consent.VOICE in scopes or consent.HEALTH_DATA in scopes:
            await research.delete_session_intake(db, self.s.storage, session_id)
        if consent.HEALTH_DATA in scopes:
            await self.append(db, loaded, "session_closed", {"reason": "consent_withdrawn"})
            if not _terminal_recorded(loaded):
                record_terminal(loaded, "withdrawn")
        if consent.VOICE in scopes and get(loaded.state, "mode") == "voice" and not loaded.closed:
            await self.append(db, loaded, "mode_set", {"mode": "typed"})
        projection = await project(db, session_id, loaded.events, loaded.state, self.s.settings.resume_days)
        return await self.render_state(db, loaded, projection.progress_fraction)

    async def set_department(self, db: AsyncSession, session_id: uuid.UUID, code: str) -> dict[str, Any]:
        loaded = await self.load_open(db, session_id)
        await self.require_scope(db, session_id, consent.HEALTH_DATA)
        self.require_screen(loaded, "department")
        if code not in {d["code"] for d in departments_list(self.s.registry)}:
            raise invalid("unknown_department")
        before = triage_of(loaded.state), get(loaded.state, "screen")
        await self.append(db, loaded, "department_set", {"code": code})
        return await self.finish(db, loaded, *before)

    async def set_mode(self, db: AsyncSession, session_id: uuid.UUID, mode: str) -> dict[str, Any]:
        loaded = await self.load_open(db, session_id)
        if mode == "voice":
            await self.require_scope(db, session_id, consent.VOICE)
        before = triage_of(loaded.state), get(loaded.state, "screen")
        await self.append(db, loaded, "mode_set", {"mode": mode})
        return await self.finish(db, loaded, *before)

    async def narrative(
        self,
        db: AsyncSession,
        session_id: uuid.UUID,
        text: str | None,
        source: str,
        stt_run_id: str | None,
        done: bool = False,
    ) -> dict[str, Any]:
        """One turn of the opening narrative (``text``), and/or the patient saying they are done
        (``done``, or a "nothing more" reply such as "Başka yok" after the first turn). Facts are
        extracted after every turn and stay pending until the single batched check; the narrative
        ends on done, the signed turn limit or the signed time limit, whichever comes first."""
        loaded = await self.load_open(db, session_id)
        loaded.story = True  # decision 159: the story's reading is waited for
        await self.require_scope(db, session_id, consent.HEALTH_DATA)
        if source == "voice" and text is not None:
            await self.require_scope(db, session_id, consent.VOICE)
        self.require_screen(loaded, "narrative")
        if text is not None:
            text = mask_contacts(text)  # sim review r29 (R4): read and stored without contact details
        # RB-47: in a paediatric visit with child mode on, who answers is chosen before the first words.
        await answerer_view.ensure(self, db, loaded)
        before = triage_of(loaded.state), get(loaded.state, "screen")
        if await self.sync_ai_wait(db, loaded):
            await self._after_narrative(db, loaded)
            self.require_screen(loaded, "narrative")
        first = not any(e.type == "narrative_submitted" for e in loaded.events)
        if text is not None and not first and is_done_phrase(text):
            done = True
        elif text is not None and ai_waiting(loaded):
            # The AI is warming up: the turn is kept (the patient loses nothing) and read by the
            # deterministic fills at once; the model reads it once the GPU is ready (sim review r6,
            # R6-M1). A red flag ends the wait at once and the red flag is asked first.
            ref = await self._submit_turn(db, loaded, text, source, stt_run_id, first)
            if await self._extract_turn(db, loaded, text, ref, source, model=False):
                await self.end_ai_wait(db, loaded, "red_flag")
                if get(loaded.state, "screen") == "narrative":
                    await self.append(db, loaded, "narrative_finished", {"reason": "red_flag"})
        elif text is not None:
            ref = await self._submit_turn(db, loaded, text, source, stt_run_id, first)
            # Sim review r9 C4: no wait (the GPU is minutes away) or the wait is over and the GPU
            # still warms: the rules read the turn at once and the model reads it once the GPU is
            # ready (reextract_story), instead of a lane call that cannot answer yet.
            model = not await self._warming_after_wait(db, loaded)
            # Owner decision 159: the turn waits for the model's reading (``model.story_reading`` = ``wait``,
            # the default). With ``background`` the rules read the turn at once and, when they see no red flag
            # in it, the model reads it while the booth goes on.
            streamed = model and await self._streams_turn(db, loaded)
            owed = STREAMED if streamed else AI_WARMING
            red = await self._extract_turn(
                db, loaded, text, ref, source, model=model and not streamed, owed=owed
            )
            if streamed and (red or await self._rules_red_flags(loaded, text)):
                # Words the rules see a red flag in wait for the model's reading before the booth goes on,
                # for ``ONVIZIT_NARRATIVE_WAIT_S`` at most (site run 2026-12-22: a long story's reading took
                # 30 s and the booth's answer never came). The red flag the rules saw is asked first either
                # way; a reading still running then lands as the turn's late read.
                NARRATIVE_EXTRACTION.labels(mode="red_flag").inc()
                job = await self.optional(
                    db,
                    loaded,
                    "streamed_turn",
                    None,
                    self._start_streamed_turn,
                    db,
                    loaded,
                    text,
                    ref,
                    source,
                )
                if job is not None:
                    await self._wait_streamed(db, loaded, job)
            elif streamed:
                await self.optional(
                    db,
                    loaded,
                    "streamed_turn",
                    None,
                    self._start_streamed_turn,
                    db,
                    loaded,
                    text,
                    ref,
                    source,
                )
            elif model:
                NARRATIVE_EXTRACTION.labels(mode="wait").inc()
                if self._reading_failed(loaded, ref):
                    await self._wait_cut(db, loaded, text, ref, source)
        if (
            R33_DECLINED_PATH
            and text is not None
            and get(loaded.state, "screen") == "narrative"
            and department_code(loaded.state) in declined.DEPARTMENTS
            and declined.declines_to_talk(text)
        ):
            # Pack revision 33 (signed, owner decision 160; on-site sim item 6): "Konuşmak istemiyorum" in
            # psikiyatri ends the story; only the open red flags are asked (``declined.py``), and the staff
            # are told.
            await self.append(db, loaded, "finish_early_requested", {"reason": declined.REASON})
            done = True
        if done and get(loaded.state, "screen") == "narrative":
            # While the AI wait is open the engine holds the narrative until the queued turns are in.
            await self.append(db, loaded, "narrative_finished", {"reason": "patient_done"})
        await self._after_narrative(db, loaded)
        return await self.finish(db, loaded, *before)

    async def _warming_after_wait(self, db: AsyncSession, loaded: Loaded) -> bool:
        """The session's AI wait is over (ended, or never started because the GPU's estimate was
        beyond the maximum) while the GPU still warms, with AI consent: a story turn is then read by
        the rules only and owed to the model (sim review r9 C4)."""
        if ai_waiting(loaded) or not wait_ended(loaded):
            return False
        if consent.AI_CROSS_BORDER not in await self.scopes(db, loaded.session_id):
            return False
        return (await self.s.ai.current()).state == WARMING

    async def _after_narrative(self, db: AsyncSession, loaded: Loaded) -> None:
        """Once the narrative closed with extracted turns, the planner runs (once)."""
        if get(loaded.state, "screen") == "narrative" or not self._narrative_extracted(loaded):
            return
        if loaded.planned:
            return
        loaded.planned = True
        # The planner only adds questions: optional (sim review r11, C1).
        await self.optional(
            db, loaded, "planner", None, self._plan, db, loaded, department_code(loaded.state) or ""
        )

    def reader_terms(
        self, loaded: Loaded, spec: dict[str, Any], question: dict[str, Any] | None = None
    ) -> ItemTerms:
        """``item_terms_of`` with the red-flag item's alert cues from the department's decision table: a
        clause that says one is read as the flag affirmed, never a "no" (sim review r5, R5-C1)."""
        if question and question.get("item_id") in ONSET_ITEMS and (dept := department_code(loaded.state)):
            # Kit 3f.2e: the onset question names the complaint ("Ağrınız ne zaman başladı?"), shown only.
            # The reader judges the premise on the pack's signed onset question, as before: "belim değil
            # karnım dedim" stays a site correction, never read against a presupposed pain.
            item = self.s.registry.pack(dept).items.get(question["item_id"])
            if item is not None and item.text_tr:
                question = {**question, "text_tr": item.text_tr}
        terms = item_terms_of(spec, question)
        entry = self.s.decision.get(department_code(loaded.state)) if terms.red_flag else None
        return table_terms(entry[0], terms) if entry is not None else terms

    async def story_terms(self, db: AsyncSession, loaded: Loaded, terms: ItemTerms) -> ItemTerms:
        """Sim review r23: the reader's terms with what the story says. The relative a proxy story is
        written for (M5: their clause is the patient's, never set aside as someone else's) and, for a
        red flag, whether the story's own alert cue named it (C4: a "no" against it is read only from a
        bare no word, checked; the staff view shows the conflict once it is recorded)."""
        story = await self.narrative_text(db, loaded)
        if not story.strip():
            return terms
        dept = department_code(loaded.state) or ""
        entry = self.s.decision.get(dept) if terms.red_flag else None
        alert = False
        pediatric = bool(_PEDIATRIC.search(fold(dept))) or proxy_story(story)
        if entry is not None and terms.item_id in match_alerts(entry[0], story):
            # Only a cue the story affirms (sim review r18 M2: "bayılma falan da olmadı" is none), or one
            # whose finding is the negated verb itself ("bebek kıpırdamıyo").
            cues = alert_cues(entry[0], terms.item_id)
            # Pack revision 21: each row with what it signs beside its cues (N2 deny, N4 subject).
            rows = alert_rows(entry[0], terms.item_id)
            affirmed = bool(cues) and alert_fact_from_narrative(
                story, terms.item_id, cues, pediatric, rows=rows
            )
            alert = bool(affirmed) or negated_symptom_said(terms, story)
        if entry is not None and not alert:
            # Pack revision 20 (review of the build): the story told it in the reader's own forms.
            alert = story_symptom_fact(story, terms.item_id, "", pediatric) is not None
        return replace(terms, proxy=proxied_relative(story), story_alert=alert)

    async def red_flag_items(self, loaded: Loaded, text: str) -> tuple[str, ...]:
        """The red-flag items whose decision-table alerts ``text`` says (a deterministic mention)."""
        entry = self.s.decision.get(department_code(loaded.state))
        if entry is None:
            return ()
        said = match_alerts(entry[0], text)
        # Pack revision 20 (review of the build): a red flag of the table's alerts told in the forms its
        # signed cues do not say ("bebek hiç kıpırdamadı"), read by code (``story_symptom_fact``).
        dept = department_code(loaded.state) or ""
        pediatric = bool(_PEDIATRIC.search(fold(dept))) or proxy_story(text)
        said += tuple(
            i
            for i in dict.fromkeys(i for alert in entry[0].alerts for i in alert.items)
            if i not in said and story_symptom_fact(text, i, "", pediatric) is not None
        )
        # Sim review r13 M6: breathlessness at rest said only of the night ("geceleri nefes alamıyorum,
        # uyanıyorum") is an episode, not a rest symptom now: it does not end the story (the question
        # is still asked in its turn).
        awake = awake_clauses(text) if any(i in AT_REST_NOW_ITEMS for i in said) else []
        return tuple(
            i
            for i in said
            if i not in AT_REST_NOW_ITEMS or any(i in match_alerts(entry[0], c) for c in awake)
        )

    # ------------------------------------------------------------------ AI readiness gate

    async def ai_view(self, db: AsyncSession, loaded: Loaded, scopes: set[str]) -> dict[str, Any]:
        """The ``ai`` block of the session state: ``warming`` means the booth waits (at the opening
        narrative). A session without AI consent is ``unavailable``. Once the session's wait ended
        with the GPU still warming (sim review r7 C2), ``warming`` with ``late_read: "pending"`` while
        a story turn only the rules read can still be read by the model (:meth:`reextract_story`), so
        staff and the harness can tell a late read is coming; ``unavailable`` when none can."""
        found = await self.s.ai.current()
        if consent.HEALTH_DATA in scopes and consent.AI_CROSS_BORDER not in scopes:
            return {"state": UNAVAILABLE, "eta_s": None}
        if found.state == WARMING and wait_ended(loaded):
            if consent.AI_CROSS_BORDER in scopes and late_read_possible(loaded):
                return {**found.as_dict(), "late_read": "pending"}
            return {"state": UNAVAILABLE, "eta_s": None}
        return found.as_dict()

    async def ai_seen(self, db: AsyncSession, loaded: Loaded) -> dict[str, Any]:
        """Sim review r23 C5: ``{"ai_state", "ai_eta_s"}`` as this session sees the AI now: ``ready``,
        ``warming`` (with the estimate), ``unavailable``, or ``no_consent`` (the patient did not allow
        it). Empty when the readiness cannot be read: recording it never costs the patient's turn."""
        try:
            scopes = await self.scopes(db, loaded.session_id)
            if consent.AI_CROSS_BORDER not in scopes:
                return {"ai_state": staff_view.AI_NO_CONSENT, "ai_eta_s": None}
            found = await self.s.ai.current()
        except Exception as exc:  # noqa: BLE001 - a record for staff, never the patient's turn
            self._step_failed(loaded, "ai_seen", exc)
            return {}
        return {"ai_state": found.state, "ai_eta_s": found.eta_s}

    async def ai_notice(self, loaded: Loaded, scopes: set[str]) -> dict[str, Any] | None:
        """Sim review r23 C5: the staff notice while a session is opened and the story is told: the AI
        cannot be reached, or its estimate is beyond the signed story time limit, so the model will
        not read this story in time and the intake runs on the rules. Staff only (Turkish), never
        patient text; nothing is blocked and no GPU is started or kept running for it. None when the
        AI is ready or near, when the patient chose to go without it, and after the story."""
        if loaded.closed or get(loaded.state, "screen") not in _AI_NOTICE_SCREENS:
            return None
        if consent.HEALTH_DATA in scopes and consent.AI_CROSS_BORDER not in scopes:
            return None
        found = await self.s.ai.current()
        cap = (narrative_limits(self.s.settings) or {}).get("time_cap_s")
        return staff_view.ai_notice(found.state, found.eta_s, cap)

    async def sync_ai_wait(self, db: AsyncSession, loaded: Loaded) -> bool:
        """Start or end the session's AI wait at the opening narrative. One wait per session, only
        with AI consent: it starts while the GPU is warming and ends when it is ready, unavailable,
        or after ``ONVIZIT_AI_MAX_WAIT_S``. True when this call ended it (the queue was drained).

        Sim review r9 C4 (patients held 5–10 minutes on the story screen after "done"): a GPU whose
        ``eta_s`` is beyond the maximum wait never starts one. The booth then goes on with the rules
        at once (``ai_wait_ended`` reason ``eta_over_max``, no start: the engine ignores it, so no
        time is paused), and the model still reads the story later once the GPU is ready
        (:meth:`reextract_story`). Every poll of the state at the story checks the maximum."""
        if loaded.closed or get(loaded.state, "screen") != "narrative":
            return False
        waiting = ai_waiting(loaded)
        max_wait = self.s.settings.ai_max_wait_s
        if not waiting and (wait_ended(loaded) or max_wait <= 0):
            return False
        ai_ok = consent.AI_CROSS_BORDER in await self.scopes(db, loaded.session_id)
        if not waiting and not ai_ok:
            return False
        found = await self.s.ai.current()
        if not waiting:
            if found.state != WARMING:
                return False
            if wait_too_long(found.eta_s, max_wait):
                await self.append(
                    db,
                    loaded,
                    "ai_wait_ended",
                    {"reason": "eta_over_max", "waited_s": 0, "eta_s": found.eta_s},
                )
                AI_WAIT.labels(outcome="eta_over_max").inc()
                return False
            await self.append(db, loaded, "ai_wait_started", {"reason": "warming", "eta_s": found.eta_s})
            AI_WAIT.labels(outcome="started").inc()
            return False
        if found.state == READY:
            reason = "ready"
        elif found.state == UNAVAILABLE or not ai_ok:
            reason = "unavailable"
        elif waited_s(loaded) >= max_wait:
            reason = "max_wait"
        else:
            return False
        return await self.end_ai_wait(db, loaded, reason)

    async def end_ai_wait(self, db: AsyncSession, loaded: Loaded, reason: str) -> bool:
        """End the open AI wait (``reason``) and extract the queued narrative turns, in order. Under
        the session's chain lock and on a fresh log, so concurrent polls end it once."""
        await lock_chain(db, f"events:{loaded.session_id}")
        loaded.events = await eventstore.load(db, loaded.session_id)
        loaded.state = self.replay(loaded.events)
        if not ai_waiting(loaded):
            return False
        waited = waited_s(loaded)
        ended: dict[str, Any] = {"reason": reason, "waited_s": int(waited)}
        if reason == "max_wait" and any(
            e.type == "facts_extracted" and e.payload.get("skipped") == AI_WARMING for e in loaded.events
        ):
            # Sim review r23: the wait is over but the GPU still warms and the turns told meanwhile stay
            # queued for the model: the time caps stay paused while the story is open.
            ended["queued"] = True
        await self.append(db, loaded, "ai_wait_ended", ended)
        AI_WAIT.labels(outcome=reason).inc()
        AI_WAIT_SECONDS.observe(waited)
        extracted = sum(
            1
            for e in loaded.events
            if e.type == "facts_extracted" and e.payload.get("origin", "narrative") == "narrative"
        )
        turns = [e for e in loaded.events if e.type == "narrative_submitted"]
        # Turns queued without any reading (a log from before R6-M1): extracted now, in order.
        for turn in turns[extracted:]:
            ref = str(turn.payload.get("text_ref") or "")
            text = await self._turn_text(db, ref)
            await self._extract_turn(db, loaded, text, ref, turn.payload.get("source"))
        await self.reextract_story(db, loaded)
        return True

    async def _turn_text(self, db: AsyncSession, ref: str) -> str:
        vault_ref = parse_text_ref(ref)
        text = await self.s.vault.get(db, vault_ref) if vault_ref is not None else ""
        return str(text or "")

    async def reextract_story(self, db: AsyncSession, loaded: Loaded) -> None:
        """Sim review r6, R6-M1: story turns only the rules could read (told while the GPU warmed, or
        with the extraction lane down) are read by the model once the GPU is ready, while the
        session is still in the story or the questions and before the end check. Each read is one
        ``facts_extracted`` event with ``origin: "late"`` (the turn's ``text_ref``, the lane's
        ``run_id``), so replay never calls a model (P15). Its facts are told and unconfirmed, like
        any story fact (P2); items already answered, skipped, asked or told are left out (the
        engine refuses them too), so nothing the patient said or decided is overwritten. A turn is
        read once: a read that finds nothing is logged too; a lane failure is retried later."""
        if loaded.closed or get(loaded.state, "screen") not in {"narrative", "question"}:
            return
        if get(loaded.state, "final_check") or ai_waiting(loaded) or not self._owed_now(loaded):
            return
        if time.monotonic() - _LATE_FAILED.get(loaded.session_id, float("-inf")) < _LATE_RETRY_S:
            return
        if (await self.s.ai.current()).state != READY:
            return
        if not await self.ai_allowed(db, loaded.session_id, "extraction"):
            return
        # Under the session's chain lock and on a fresh log, so concurrent requests read a turn once.
        await lock_chain(db, f"events:{loaded.session_id}")
        loaded.events = await eventstore.load(db, loaded.session_id)
        loaded.state = self.replay(loaded.events)
        for ref, source in self._owed_now(loaded):
            if (loaded.session_id, ref) in _LATE_PENDING:
                continue  # its cut reading is still coming (site round 6): never a second call
            if loaded.closed or get(loaded.state, "screen") not in {"narrative", "question"}:
                return
            if get(loaded.state, "final_check"):
                return
            read = await self._late_turn(db, loaded, ref, source)
            if read and (loaded.session_id, ref) in _LATE_PENDING:
                return  # cut at the budget, merged when it comes: one model call per request
            if not read:
                # The lane failed: the turn stays owed and is tried again after a pause, once in all
                # with its own reading (site retest 2026-12-22, finding 5); then it is given up.
                if len(_LATE_FAILED) > 10_000:
                    _LATE_FAILED.clear()
                    _LATE_TRIES.clear()
                key = (loaded.session_id, ref)
                _LATE_TRIES[key] = _LATE_TRIES.get(key, 0) + 1
                if _LATE_TRIES[key] >= late_tries_allowed(loaded, ref):
                    await self._late_given_up(db, loaded, ref, source)
                    continue
                _LATE_FAILED[loaded.session_id] = time.monotonic()
                _LANE_FAILED[loaded.session_id] = time.monotonic()
                return
        _LATE_FAILED.pop(loaded.session_id, None)
        _LANE_FAILED.pop(loaded.session_id, None)

    async def _late_given_up(self, db: AsyncSession, loaded: Loaded, ref: str, source: Any) -> None:
        """The model could not read the owed turn ``ref`` in its tries: the turn is logged as read with
        nothing (its rules facts stand), so it is no longer owed and no request waits on the model."""
        _LATE_TRIES.pop((loaded.session_id, ref), None)
        payload = {"run_id": None, "facts": [], "yellow_review": [], "skipped": "lane_unavailable"}
        await self.append(
            db, loaded, "facts_extracted", {**payload, "origin": "late", "text_ref": ref, "source": source}
        )
        AI_LATE_READS.labels(outcome="given_up").inc()

    def _late_specs(self, loaded: Loaded, dept: str) -> list[dict[str, Any]]:
        """The items a late reading of a story turn may still fill: eligible, and not answered, skipped,
        asked or already told."""
        state = loaded.state
        taken = (
            set(to_plain(get(state, "answers")) or {})
            | set(to_plain(get(state, "skipped")) or [])
            | {e.payload.get("item_id") for e in loaded.events if e.type == "question_presented"}
            | {
                f.get("item_id")
                for e in loaded.events
                if e.type == "facts_extracted"
                for f in e.payload.get("facts") or []
            }
        )
        return [
            c
            for c in catalogue(self.s.registry, dept, eligible_ids(state))
            if not c.get("derived_from") and c["item_id"] not in taken
        ]

    async def _late_turn(
        self, db: AsyncSession, loaded: Loaded, ref: str, source: Any, res: LaneResult | None = None
    ) -> bool:
        """Read one owed story turn with the model (see :meth:`reextract_story`); False when the
        extraction lane failed and nothing was logged. ``res``: a streamed turn's reading, made while the
        booth went on (:meth:`_start_streamed_turn`); its facts are kept for the items still open now."""
        dept = department_code(loaded.state) or ""
        if not dept:
            return False
        specs = self._late_specs(loaded, dept)
        facts: list[dict[str, Any]] = []
        yellow: list[Any] = []
        run_id: str | None = None
        if specs:
            text = await self._turn_text(db, ref)
            facts, yellow, run_id, skipped = await self._extract(
                db, loaded, text, specs, ref, (ref, source), res=res
            )
            if skipped is not None:
                return skipped == "late_pending"  # cut: merged in the background, never tried again
            facts, yellow = self._late_kept(loaded, dept, text, specs, facts, yellow)
        await self._log_late(db, loaded, ref, source, run_id, facts, yellow, specs)
        return True

    def _late_kept(
        self,
        loaded: Loaded,
        dept: str,
        text: str,
        specs: list[dict[str, Any]],
        facts: list[dict[str, Any]],
        yellow: list[Any],
    ) -> tuple[list[dict[str, Any]], list[Any]]:
        """The model's facts of a late read that may be told: items of ``specs`` only (nothing answered,
        skipped, asked or told), each once, valid, with the cue a "yes" needs, plausible."""
        validate = getattr(self.s.engine, "validate_answer", None)
        by_id = {c["item_id"]: c for c in specs}
        seen: set[str] = set()
        kept: list[dict[str, Any]] = []
        for f in facts:
            item_id = f.get("item_id")
            if item_id not in by_id or item_id in seen or f.get("value") == "not_understood":
                continue
            if callable(validate) and not validate(loaded.state, item_id, f.get("value")):
                continue
            if _cue_missing(f, text):
                continue  # sim review r8, F6: "uyku mafi" is no drowsiness, never a red-flag close
            seen.add(item_id)
            kept.append(f)
        yellow = [y for y in yellow if (y.get("item_id") if isinstance(y, dict) else y) in by_id]
        return self._plausible(loaded, dept, kept), yellow

    async def _log_late(
        self,
        db: AsyncSession,
        loaded: Loaded,
        ref: str,
        source: Any,
        run_id: str | None,
        facts: list[dict[str, Any]],
        yellow: list[Any],
        specs: list[dict[str, Any]],
    ) -> None:
        """Log one late read of the story turn ``ref`` (``facts_extracted`` origin ``late``)."""
        await self.append(
            db,
            loaded,
            "facts_extracted",
            {
                "run_id": run_id,
                "facts": facts,
                "yellow_review": yellow,
                "skipped": None,
                "origin": "late",
                "text_ref": ref,
                "source": source,
            },
        )
        AI_LATE_READS.labels(outcome="facts" if facts else "nothing_new").inc()
        # A red flag the model read in a story still open ends it, so its question comes next (P6/P9).
        red_flags = {c["item_id"] for c in specs if c.get("red_flag")}
        if get(loaded.state, "screen") == "narrative" and any(
            f.get("item_id") in red_flags and f.get("value") == "yes" for f in facts
        ):
            logger.info("narrative_red_flag session_id=%s", loaded.session_id)
            await self.append(db, loaded, "narrative_finished", {"reason": "red_flag"})

    async def _merge_late(
        self,
        task: asyncio.Future[Any],
        session_id: uuid.UUID,
        ref: str,
        source: Any,
        text: str,
        specs: list[dict[str, Any]],
    ) -> None:
        """Site round 6 (2026-12-23): a story reading cut at its request's budget arrives later: its facts
        are merged into the visit as the turn's late read (P15), with its run (provenance), in a
        transaction of its own under the session's chain lock. What still applies is kept, as for any
        late read: nothing over an item answered, skipped, asked or told, so a red flag already handled
        is neither asked again nor skipped; a red flag told "yes" is asked next (P6/P9). Once the end
        check has begun, or the visit is closed, nothing is merged (logged). The lane failing in the
        end leaves the turn owed to the one late read."""
        try:
            res = await task
        except Exception:  # noqa: BLE001 - the lane failed: the turn stays owed
            logger.info("extraction_late_failed session_id=%s", session_id)
            return
        if not getattr(res, "ok", False):
            logger.info("extraction_late_failed session_id=%s", session_id)
            return
        sessionmaker = getattr(self.s, "sessionmaker", None)
        if sessionmaker is None:
            return
        async with sessionmaker() as db, db.begin():
            await lock_chain(db, f"events:{session_id}")
            loaded = await self.load(db, session_id)
            read = {
                e.payload.get("text_ref")
                for e in loaded.events
                if e.type == "facts_extracted" and e.payload.get("origin") == "late"
            }
            if ref in read:
                logger.info("extraction_late_dropped session_id=%s reason=already_read", session_id)
                return
            screen = get(loaded.state, "screen")
            if loaded.closed or get(loaded.state, "final_check") or screen not in {"narrative", "question"}:
                # Owner decision 207 (T2-VERIFY note 3): never dropped silently. What the reading found
                # that the patient can no longer be asked goes to the row's staff lines for a check.
                await self._late_after_end(db, loaded, ref, res, specs)
                logger.info("extraction_late_dropped session_id=%s reason=moved_on", session_id)
                return
            run_id = str(res.run_id)
            dept = department_code(loaded.state) or ""
            taken = (
                set(to_plain(get(loaded.state, "answers")) or {})
                | set(to_plain(get(loaded.state, "skipped")) or [])
                | {e.payload.get("item_id") for e in loaded.events if e.type == "question_presented"}
                | {
                    f.get("item_id")
                    for e in loaded.events
                    if e.type == "facts_extracted"
                    for f in e.payload.get("facts") or []
                }
            )
            open_specs = [c for c in specs if c["item_id"] not in taken]
            facts, yellow, valid = await self._accept_facts(
                db,
                session_id,
                res.body or {},
                [c["item_id"] for c in open_specs],
                ref,
                run_id,
                text,
                open_specs,
            )
            await self.medlog_lane(
                db, loaded, res, valid, "items:" + ",".join(sorted(f["item_id"] for f in facts))
            )
            facts, yellow = self._late_kept(loaded, dept, text, open_specs, facts, yellow)
            await self._log_late(db, loaded, ref, source, run_id, facts, yellow, open_specs)
            stored = next(e for e in reversed(loaded.events) if e.type == "facts_extracted")
            kept = len(stored.payload.get("facts") or [])
            logger.info("extraction_late_merged session_id=%s kept=%d", session_id, kept)

    def _owed_now(self, loaded: Loaded) -> list[tuple[str, Any]]:
        """The owed story turns a late read may take now: not those the model is reading already
        (``streamed``: their reading is applied when it answers, :meth:`_apply_streamed`)."""
        running = {j.ref for j in self.s.streamed_turns.pending(loaded.session_id)}
        return [(ref, source) for ref, source in owed_turns(loaded) if ref not in running]

    # ------------------------------------------------------------------ booth latency: streamed story turns

    async def story_reading(self) -> str:
        """Owner decision 159: ``wait`` (the default) or ``background``, the admin setting
        ``model.story_reading`` (the pod's runtime settings). Without them, or when they cannot be read:
        ``wait``."""
        if self.s.live is None:
            return "wait"
        try:
            value = (await self.s.live.get()).get(STORY_READING)
        except Exception as exc:  # noqa: BLE001 - the settings unreadable: the safe default
            logger.warning("story_reading_unread error=%s", type(exc).__name__)
            return "wait"
        return "background" if value == "background" else "wait"

    async def _streams_turn(self, db: AsyncSession, loaded: Loaded) -> bool:
        """Booth latency (``model.story_reading`` = ``background``): whether this story turn may be read by
        the model while the booth goes on. Whether it is depends on the rules' reading of its words
        (:meth:`_rules_red_flags`, the red flag that closes the story)."""
        if ai_waiting(loaded) or not await self._reads_in_background(db, loaded):
            return False
        return await self.story_reading() == "background"

    async def _reads_in_background(self, db: AsyncSession, loaded: Loaded) -> bool:
        """Can the model read a story turn of this session while the booth goes on (the pod's flow, a
        department, the model ready and allowed)?"""
        if previsit_flow.flow_of(loaded) != previsit_flow.FLOW:
            return False  # the pod's flow only: the cloud product's staff alert reads the story at once
        if not department_code(loaded.state) or (await self.s.ai.current()).state != READY:
            return False
        return await self.ai_allowed(db, loaded.session_id, "extraction")

    @staticmethod
    def _reading_failed(loaded: Loaded, ref: str) -> bool:
        """Was the story turn ``ref`` logged with the rules' reading only because the model's reading did not
        come (the extraction lane's deadline passed, or the lane failed)?"""
        return any(
            e.type == "facts_extracted"
            and e.payload.get("text_ref") == ref
            and e.payload.get("skipped") == "lane_unavailable"
            and e.payload.get("origin", "narrative") == "narrative"
            for e in loaded.events
        )

    async def _wait_cut(self, db: AsyncSession, loaded: Loaded, text: str, ref: str, source: Any) -> None:
        """Owner decision 159: the story turn waited for the model's reading, at most the extraction lane's
        deadline (``model.timeout_ms.extraction`` + 3 s), and it did not come. The booth goes on with the
        rules' reading (a red flag they read closes the story as ever), a ``narrative_wait_cut`` line says so
        (codes only, never the patient's words) and, on the pod, the model reads the turn again in the
        background: its facts land as the turn's late read (:meth:`_apply_streamed`), a red flag among them
        closing a story still open or asked as the next question, and no later answer waits for it
        (elsewhere the late read of :meth:`reextract_story` takes the turn)."""
        NARRATIVE_EXTRACTION.labels(mode="wait_cut").inc()
        # Site P0 2026-12-22 (a story turn is read by the model at most twice): the lane that just failed is
        # not asked again at once; after its pause the late read of :meth:`reextract_story` takes the turn.
        # A reading cut at its deadline (slow, not failed) is read again at once; a failed lane waits.
        paused = time.monotonic() - _LANE_FAILED.get(loaded.session_id, float("-inf")) < _LATE_RETRY_S
        background = not paused and await self.optional(
            db, loaded, "late_reading", False, self._reads_in_background, db, loaded
        )
        logger.warning(
            "narrative_wait_cut session_id=%s mode=wait late_read=%s",
            loaded.session_id,
            "background" if background else "next_request",
        )
        if background:
            await self.optional(
                db, loaded, "streamed_turn", None, self._start_streamed_turn, db, loaded, text, ref, source
            )

    async def _rules_red_flags(self, loaded: Loaded, text: str) -> bool:
        """Do the story's red-flag rules see one in ``text`` (the department's alert cues, read by code)?
        Such words, like those whose rules' reading closed the story on a red flag, wait for the model's
        reading before the booth goes on, as before. Unsure (the check failed): they wait too."""
        try:
            return bool(await self.red_flag_items(loaded, text))
        except Exception as exc:  # noqa: BLE001 - unsure: the turn waits for the model, as before
            self._step_failed(loaded, "streamed_red_check", exc)
            return True

    async def _start_streamed_turn(
        self, db: AsyncSession, loaded: Loaded, text: str, ref: str, source: Any
    ) -> ReplyJob | None:
        """Start the model's reading of a streamed story turn; it is applied when it answers
        (:meth:`_apply_streamed`), or by the request that ends the questions (:meth:`settle_streamed_turns`).
        Until then the turn is owed to the model, as a turn told while the GPU warmed (R6-M1)."""
        dept = department_code(loaded.state) or ""
        seq = next(
            (
                e.seq
                for e in reversed(loaded.events)
                if e.type == "facts_extracted" and e.payload.get("text_ref") == ref
            ),
            None,
        )
        specs = self._late_specs(loaded, dept) if dept else []
        if seq is None or not specs:
            return None
        idents = await self.known_identifiers(db, loaded)
        call = self.s.inference.extract(
            loaded.session_id, anonymise(text, idents), dept, specs, idents, self.language_of(loaded)
        )
        task = asyncio.get_running_loop().create_task(call, context=step_timing.detached())
        job = ReplyJob(loaded.session_id, seq, "", text, ref, str(source or "typed"), list(specs), task)
        if not self.s.streamed_turns.start(job, self._apply_streamed):
            return None
        NARRATIVE_EXTRACTION.labels(mode="streamed").inc()
        return job

    async def _wait_streamed(self, db: AsyncSession, loaded: Loaded, job: ReplyJob) -> bool:
        """Wait for a streamed turn's reading in this request, ``narrative_wait_s`` at most, and apply it
        here when it came. False when it did not: it is applied when it answers, the booth goes on with
        the rules' reading and a ``narrative_wait_cut`` line (closed codes only) says so."""
        try:
            await asyncio.wait_for(
                asyncio.shield(asyncio.gather(job.model, return_exceptions=True)),
                self.s.settings.narrative_wait_s,
            )
        except TimeoutError:
            NARRATIVE_EXTRACTION.labels(mode="wait_cut").inc()
            logger.warning(
                "narrative_wait_cut session_id=%s wait_s=%s",
                loaded.session_id,
                self.s.settings.narrative_wait_s,
            )
            return False
        if job.applied:
            return False
        job.applied = True
        return bool(
            await self.optional(
                db, loaded, "streamed_late_facts", False, self._apply_streamed_job, db, loaded, job, "taken"
            )
        )

    async def _apply_streamed(self, job: ReplyJob) -> None:
        """The model read a streamed turn: its facts are added in a transaction of their own, under the
        session's log lock, to the log as it is now; then, once the story has closed, the planner runs
        (it waited for the model's reading) and the screen's likely answers are played ahead."""
        async with self.s.sessionmaker() as db, db.begin():
            await eventstore.lock(db, job.session_id)
            if job.applied:
                return
            job.applied = True
            loaded = await self.load(db, job.session_id)
            applied = await self._apply_streamed_job(db, loaded, job, "applied")
            closed = get(loaded.state, "screen") != "narrative"
        if applied and closed:
            await self._plan_after_streamed(job.session_id)
        if applied and self.s.inference.prefetch is not None:
            await self.lookahead(job.session_id)

    async def settle_streamed_turns(self, db: AsyncSession, loaded: Loaded) -> None:
        """The questions end: a story turn's reading still running is waited for and applied in this
        request, so its facts are in the end check; ``narrative_wait_s`` at most, then the end check
        begins with what is in (the asked questions and the rules' reading)."""
        jobs = self.s.streamed_turns.pending(loaded.session_id)
        if not jobs:
            return
        last = await eventstore.lock(db, loaded.session_id)
        if loaded.events and last != loaded.events[-1].seq:
            loaded.events[:] = await eventstore.load(db, loaded.session_id)
            loaded.state = self.replay(loaded.events)
        for job in jobs:
            if not job.applied:
                await self._wait_streamed(db, loaded, job)

    async def _apply_streamed_job(self, db: AsyncSession, loaded: Loaded, job: ReplyJob, how: str) -> bool:
        """A streamed turn's reading on the log as it is now (:meth:`_late_turn`, the R6-M1 late read):
        only for the items still open now. False when nothing was applied (the reading failed, or the
        session moved past where facts are taken; the turn then stays owed to the model)."""
        task = job.model
        if not task.done() or task.cancelled() or task.exception() is not None:
            NARRATIVE_EXTRACTION.labels(mode="failed").inc()
            return False
        if (
            loaded.closed
            or get(loaded.state, "final_check")
            or get(loaded.state, "screen") not in {"narrative", "question", "confirm"}
            or job.ref not in {ref for ref, _ in owed_turns(loaded)}
        ):
            NARRATIVE_EXTRACTION.labels(mode="stale").inc()
            return False
        if not await self._late_turn(db, loaded, job.ref, job.mode, res=task.result()):
            NARRATIVE_EXTRACTION.labels(mode="failed").inc()
            return False
        await project(db, loaded.session_id, loaded.events, loaded.state, self.s.settings.resume_days)
        NARRATIVE_EXTRACTION.labels(mode=how).inc()
        return True

    async def _plan_after_streamed(self, session_id: uuid.UUID) -> None:
        """The planner for a story that closed before the model's reading of a streamed turn was in: asked
        outside the session's lock (the patient's answers never wait for it) and merged only when what it
        was asked still holds (the same planned items and triage level)."""
        async with self.s.sessionmaker() as db:
            loaded = await self.load(db, session_id)
            dept = department_code(loaded.state) or ""
            if loaded.closed or not dept or get(loaded.state, "screen") != "question":
                return
            if not self._narrative_extracted(loaded) or not await self.ai_allowed(db, session_id, "planner"):
                return
            asked = self.plan_inputs(loaded, dept)
        res = await self.s.inference.plan(session_id, dept, *asked)
        async with self.s.sessionmaker() as db, db.begin():
            await eventstore.lock(db, session_id)
            loaded = await self.load(db, session_id)
            if (
                loaded.closed
                or get(loaded.state, "final_check")
                or get(loaded.state, "screen") != "question"
                or self.plan_inputs(loaded, dept) != asked
            ):
                NARRATIVE_EXTRACTION.labels(mode="plan_stale").inc()
                return
            await self.optional(db, loaded, "planner", None, self._merge_plan, db, loaded, res)
            await project(db, session_id, loaded.events, loaded.state, self.s.settings.resume_days)

    # ------------------------------------------------------------------ booth latency: prefetch

    async def lookahead(self, session_id: uuid.UUID, settled: int | None = None) -> None:
        """Booth latency (prefetch.py): the screen's likely answers played through the engine on a copy of
        the log, and the lane calls each future would make started ahead (background priority). Read only:
        nothing is written. A future with a red flag or another triage level is never played ahead.
        ``settled``: the event seq of the step just taken; the calls made for its other answers and not made
        again here are cancelled at the end."""
        try:
            await self._lookahead(session_id)
        finally:
            if settled is not None:
                self.s.prefetch.prune(session_id, settled)

    async def _lookahead(self, session_id: uuid.UUID) -> None:
        async with self.s.sessionmaker() as db:
            async with db.begin():
                # The session's log lock is free once the step that started this has committed (or rolled
                # back): the futures start from the log the patient's screen shows.
                await eventstore.lock(db, session_id)
            loaded = await self.load(db, session_id)
            if loaded.closed or not loaded.events or get(loaded.state, "red") is not None:
                return
            seq = loaded.events[-1].seq
            level = triage_of(loaded.state)["level"]
            for events in self._futures(loaded):
                state = await asyncio.to_thread(self.replay, events)
                future = Loaded(session_id, events, state)
                if get(state, "red") is not None or triage_of(state)["level"] != level:
                    continue
                if get(state, "screen") == "confirm" and not get(state, "final_check"):
                    # The likely answer to the end check is "all correct": its future too.
                    events = events + self._decided_all(future)
                    state = await asyncio.to_thread(self.replay, events)
                    future = Loaded(session_id, events, state)
                    if get(state, "red") is not None or triage_of(state)["level"] != level:
                        continue
                await self._prefetch_future(db, loaded, future, seq)
            await self._warm_next_lines(db, loaded)

    async def _warm_next_lines(self, db: AsyncSession, loaded: Loaded) -> None:
        """The next two questions in the engine's order, while the patient answers this one: each is played
        on a copy of the log as presented (nothing written) and its line is made ready as the booth would
        speak it (``speak``): its pre-rendered clip, or the live line, which the speech service then has
        cached when the kiosk asks for it. Only what this session may speak (``session_speech``)."""
        if get(loaded.state, "screen") != "question":
            return
        shown = (to_plain(get(loaded.state, "question")) or {}).get("item_id")
        eligible = set(eligible_ids(loaded.state))
        order = [c for c in to_plain(get(loaded.state, "candidates")) or [] if c in eligible and c != shown]
        language = self.language_of(loaded)
        for item_id in order[:NEXT_LINES]:
            events = self._ahead(loaded, [("question_presented", {"item_id": item_id, "chosen_by": "ahead"})])
            state = await asyncio.to_thread(self.replay, events)
            question = to_plain(get(state, "question")) or {}
            text = question.get("text_tr")
            if question.get("item_id") != item_id or not isinstance(text, str) or not text:
                continue
            rendered = self.render_question(question, language, department_code(state))
            if rendered.get("clip_url"):
                continue  # a pre-rendered clip: the kiosk fetches a file
            try:
                said, lang = await self.session_speech(db, loaded.session_id, text)
                await self.speak(db, loaded.session_id, said, lang)
                PREFETCH.labels(lane="tts", outcome="started").inc()
            except Exception:  # noqa: BLE001 - not allowed or no voice: the kiosk asks when it needs it
                PREFETCH.labels(lane="tts", outcome="failed").inc()

    def _futures(self, loaded: Loaded) -> list[list[StoredEvent]]:
        """The logs after the screen's likely answers: "that's all" to the story once it was read;
        "no", "yes" (and "I don't know" where it is allowed) to a yes/no question, the first two options of
        a single choice; of a checklist (revisions 31 and 32 end the questions with the history block's
        checklists) its "none of these" (``none``), its "I don't know" where it is allowed, and its first
        option alone, in that order (the last history checklist answered "Bilmiyorum" had no future, and
        its end check's note and story were asked again once it was answered); "I don't know" to a single
        choice that allows it, after its two options; "all correct" to the end check."""
        state = loaded.state
        screen = get(state, "screen")
        if screen == "narrative":
            if not self._narrative_extracted(loaded) or self.s.streamed_turns.pending(loaded.session_id):
                return []
            return [self._ahead(loaded, [("narrative_finished", {"reason": "patient_done"})])]
        if screen == "confirm":
            return [self._ahead(loaded, [])] if get(state, "pending_confirmations") else []
        question = to_plain(get(state, "question")) or {}
        if screen != "question" or not question.get("item_id"):
            return []
        if question.get("kind") == "yes_no":
            values: list[Any] = ["no", "yes"] + (["unknown"] if question.get("allow_unknown") else [])
        elif question.get("kind") == "single_choice":
            values = [o.get("code") for o in question.get("options") or [] if isinstance(o, dict)][:2]
        elif question.get("kind") == "multi_choice":
            codes = [o.get("code") for o in question.get("options") or [] if isinstance(o, dict)]
            # The likeliest first: "none of these", then "I don't know" where allowed, then the first option;
            # the prefetch cap (``prefetch_max_inflight``) may drop the last future's calls.
            values = [["none"]] if "none" in codes else []
            values += ["unknown"] if question.get("allow_unknown") else []
            values += [[c] for c in codes[:1] if c and c != "none"]
        else:
            return []
        if question.get("kind") == "single_choice" and question.get("allow_unknown"):
            values.append("unknown")
        mode = get(state, "mode") or "typed"
        return [
            self._ahead(
                loaded,
                [
                    (
                        "answer_recorded",
                        {
                            "item_id": question["item_id"],
                            "value": value,
                            "skipped": False,
                            "mode": mode,
                            "client_ts": "prefetch",
                        },
                    )
                ],
            )
            for value in values
            if value is not None
        ]

    @staticmethod
    def _ahead(loaded: Loaded, added: list[tuple[str, dict[str, Any]]]) -> list[StoredEvent]:
        """``loaded``'s log with ``added`` after it, as events that are never stored."""
        events = list(loaded.events)
        last = events[-1]
        for type_, payload in added:
            events.append(
                StoredEvent(
                    last.session_id, events[-1].seq + 1, type_, payload, utcnow(), events[-1].hash, "ahead"
                )
            )
        return events

    def _decided_all(self, loaded: Loaded) -> list[StoredEvent]:
        pending = to_plain(get(loaded.state, "pending_confirmations")) or []
        added = [("fact_decided", {"fact_id": f["fact_id"], "decision": "confirm"}) for f in pending]
        return self._ahead(loaded, added)[len(loaded.events) :]

    async def _prefetch_future(self, db: AsyncSession, now: Loaded, future: Loaded, seq: int) -> None:
        """Start the lane calls ``future`` makes: the planner when the story closes, the note and the story
        when the questions are done."""
        inference = self.s.inference
        dept = department_code(future.state) or ""
        if (
            get(now.state, "screen") == "narrative"
            and get(future.state, "screen") != "narrative"
            and dept
            and await self.ai_allowed(db, now.session_id, "planner")
        ):
            with inference.speculating(now.session_id, seq):
                await inference.plan(now.session_id, dept, *self.plan_inputs(future, dept))
        flow2 = self.s.previsit if previsit_flow.flow_of(future) == previsit_flow.FLOW else None
        if flow2 is not None and flow2.finished(future):
            await flow2.prefetch_texts(self, db, future, seq)

    def late_alerts(
        self, loaded: Loaded, body: Mapping[str, Any], specs: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        """The items a late story reading found that the visit does not hold: a red flag told "yes"
        that the patient's answer does not say, or any fact of an item nobody answered, skipped or
        told. Item ids, signed labels and the red-flag mark only; never the patient's words."""
        by_id = {c["item_id"]: c for c in specs}
        answers = to_plain(get(loaded.state, "answers")) or {}
        held = (
            set(answers)
            | set(to_plain(get(loaded.state, "skipped")) or [])
            | {
                f.get("item_id")
                for e in loaded.events
                if e.type == "facts_extracted"
                for f in e.payload.get("facts") or []
            }
        )
        validate = getattr(self.s.engine, "validate_answer", None)
        out: dict[str, dict[str, Any]] = {}
        for fact in body.get("facts") or []:
            if not isinstance(fact, Mapping):
                continue
            item_id, value = str(fact.get("item_id") or ""), fact.get("value")
            spec = by_id.get(item_id)
            if spec is None or item_id in out:
                continue
            if callable(validate) and not validate(loaded.state, item_id, value):
                continue
            red = bool(spec.get("red_flag"))
            found = answers.get(item_id)
            said = found.get("value") if isinstance(found, dict) else found
            if (red and str(value).lower() == "yes" and str(said).lower() != "yes") or item_id not in held:
                out[item_id] = {
                    "item_id": item_id,
                    "label_tr": str(spec.get("label_tr") or item_id),
                    "red_flag": red,
                }
        return list(out.values())

    async def _late_after_end(
        self, db: AsyncSession, loaded: Loaded, ref: str, res: Any, specs: list[dict[str, Any]]
    ) -> None:
        """A late story reading arrived after the end check began: what it found is kept for the staff
        (``late_story_alert``) and the row is written again with it; the red column is never changed."""
        items = self.late_alerts(loaded, res.body or {}, specs)
        logger.warning(
            "late_story_reading_after_end session_id=%s items=%d red_flags=%d",
            loaded.session_id,
            len(items),
            sum(1 for i in items if i["red_flag"]),
        )
        if not items:
            return
        await self.append(
            db, loaded, "late_story_alert", {"text_ref": ref, "run_id": str(res.run_id), "items": items}
        )
        if previsit_flow.flow_of(loaded) == previsit_flow.FLOW:
            await self.s.previsit.checkpoint(self, db, loaded)

    async def skip_ai_wait(self, db: AsyncSession, session_id: uuid.UUID, staff_sub: str) -> dict[str, Any]:
        """Staff override: stop waiting for the AI and go on with the deterministic fallback (audited)."""
        loaded = await self.load_open(db, session_id)
        before = triage_of(loaded.state), get(loaded.state, "screen")
        if await self.end_ai_wait(db, loaded, "staff_override"):
            await audit.write(
                db,
                audit.DATA_ACCESS,
                actor_sub=staff_sub,
                actor_realm="staff",
                action="session.ai_wait_skipped",
                target_type="session",
                target_id=str(session_id),
            )
            await self._after_narrative(db, loaded)
        return await self.finish(db, loaded, *before)

    @staticmethod
    def _narrative_extracted(loaded: Loaded) -> bool:
        """Whether any narrative turn reached the extraction lane, at the time or read again once
        the GPU was ready (R6-M1); the planner then runs once."""
        return any(
            e.type == "facts_extracted"
            and (
                (e.payload.get("origin", "narrative") == "narrative" and e.payload.get("skipped") is None)
                or (e.payload.get("origin") == "late" and e.payload.get("run_id") is not None)
            )
            for e in loaded.events
        )

    async def _submit_turn(
        self, db: AsyncSession, loaded: Loaded, text: str, source: str, stt_run_id: str | None, first: bool
    ) -> str:
        """Store one narrative turn (sealed in the vault) and log it; returns its text ref."""
        ref = await self.s.vault.put_text(db, loaded.session_id, "narrative", text)
        payload: dict[str, Any] = {"text_ref": ref, "source": source, "stt_run_id": stt_run_id}
        # Sim review r23 C5: the AI state the session saw when the turn was told, in its own log (the
        # engine ignores it), so a rules-only intake shows in the staff view whatever the GPU does later.
        payload |= await self.ai_seen(db, loaded)
        if not _PEDIATRIC.search(fold(department_code(loaded.state) or "")) and proxy_story(
            f"{await self.narrative_text(db, loaded)}\n{text}"
        ):
            # Pack revision 20 (sign-off item 7): a relative types for the patient ("dedem için
            # yazıyorum", as ``proxy_informant`` reads the story). Written into the log, so the engine
            # asks the signed third-person wordings on replay too (P15); it never reads the story.
            payload["informant"] = "proxy"
        if first:
            # The signed limits in force are written into the log, so replay never depends on the
            # policy file of the day (P15).
            payload |= narrative_limits(self.s.settings) or {}
        offered = (to_plain(get(loaded.state, "narrative")) or {}).get("follow_prompt")
        if not first and isinstance(offered, dict) and offered.get("n") is not None:
            # RB-22: the turn answers the follow prompt the state offered; the engine then moves on to
            # the next one (or none), never asking the same prompt twice.
            payload["follow_prompt"] = int(offered["n"])
        await self.append(db, loaded, "narrative_submitted", payload)
        # C-FLOW v1.0.1 (harm_view): the turn read with the signed harm-words table of whoever told it.
        await harm_view.check(self, db, loaded, text, ref, harm_view.informant_of(loaded.state))
        return ref

    async def _extract_turn(
        self,
        db: AsyncSession,
        loaded: Loaded,
        text: str,
        ref: str,
        source: Any,
        model: bool = True,
        owed: str = "ai_warming",
    ) -> bool:
        """Extraction lane plus the deterministic fills over one turn → its ``facts_extracted``.
        ``model=False`` (the GPU is warming): the fills only, ``skipped: "ai_warming"``; the model
        reads the turn later (:meth:`reextract_story`). True when the turn told a red flag (the
        narrative is then finished).

        Sim review r11 (C2): the turn is already stored (:meth:`_submit_turn`) and the deterministic
        red-flag check reads the words first; every enrichment step after it (the model, site
        localisation, the medicine and complaint fills, …) is optional (:meth:`optional`). A step that
        raises is skipped; if the turn's reading as a whole fails, the turn is logged rules-only
        (``skipped: "lane_unavailable"``, owed to the model) and a red flag still closes the story."""
        dept = department_code(loaded.state) or ""
        red_items = await self.optional(None, loaded, "red_flag_rules", (), self.red_flag_items, loaded, text)
        specs: list[dict[str, Any]] = []
        try:
            specs = catalogue(self.s.registry, dept, eligible_ids(loaded.state)) if dept else []
        except Exception as exc:  # noqa: BLE001 - the turn and its red flag are kept whatever failed
            self._step_failed(loaded, "catalogue", exc)
        specs = [c for c in specs if not c.get("derived_from")]  # filled only from an answer's words
        facts = await self.optional(
            db,
            loaded,
            "turn_reading",
            None,
            self._read_turn,
            db,
            loaded,
            dept,
            text,
            specs,
            ref,
            source,
            model,
            owed,
        )
        if facts is None:
            # The rules-only reading: the told red flags and gating cues in the patient's words (no
            # model, no site table), owed to the model; with nothing read, the turn alone.
            facts = await self.optional(
                db, loaded, "cue_fill", [], self._cue_fill, loaded, dept, text, specs, [], ref
            )
            facts = flank_not_chest(dept, text, facts)
            payload: dict[str, Any] = {
                "run_id": None,
                "facts": facts,
                "yellow_review": [],
                "skipped": "lane_unavailable" if model else owed,
                "text_ref": ref,
                "source": source,
            }
            if not model and owed == AI_WARMING and not ai_waiting(loaded):
                payload["queued"] = True  # sim review r23: the time caps pause (see ``_read_turn``)
            if not await self.optional(
                db, loaded, "rules_reading", False, self._append_true, db, loaded, "facts_extracted", payload
            ):
                facts = []
                await self.append(db, loaded, "facts_extracted", {**payload, "facts": facts})
        # A red flag told in any story turn (not only during the AI wait) ends the story, so its
        # question comes next (P6/P9): a decision-table alert in the words, or a "yes" extracted for a
        # red-flag item. The engine holds the close until every queued turn is extracted.
        red_flags = {c["item_id"] for c in specs if c.get("red_flag")}
        said = {f.get("item_id") for f in facts if f.get("item_id") in red_flags and f.get("value") == "yes"}
        said |= set(red_items or ())
        if said and get(loaded.state, "screen") == "narrative":
            # Sim review r20 C2: a table alert cue alone ("nefesim kesiliyo" for chest pain) tells no red
            # flag: the story stays open; the told fact is still asked first. Should the check fail, the
            # story closes as before.
            said = await self.optional(
                db,
                loaded,
                "alert_symptom",
                said,
                self._told_red_flags,
                db,
                loaded,
                dept,
                text,
                ref,
                said,
                facts,
            )
        if get(loaded.state, "screen") == "narrative" and said:
            logger.info("narrative_red_flag session_id=%s", loaded.session_id)
            await self.append(db, loaded, "narrative_finished", {"reason": "red_flag"})
            return True
        return False

    async def _told_red_flags(
        self,
        db: AsyncSession,
        loaded: Loaded,
        dept: str,
        text: str,
        ref: str,
        said: set[Any],
        facts: list[dict[str, Any]],
    ) -> set[Any]:
        """Sim review r20 C2: the red flags of ``said`` the story told, without those a decision-table
        alert cue only names (``alert_without_symptom``: "merdiven çıkarken nefesim kesiliyo" names no
        chest pain), unless the model read the item itself."""
        model = {f.get("item_id") for f in facts if f.get("run_id") and f.get("value") == "yes"}
        before = await self._story_before(db, loaded, ref)
        pediatric = bool(_PEDIATRIC.search(fold(dept))) or proxy_story(f"{before}\n{text}")
        return {
            i
            for i in said
            if i in model or not (isinstance(i, str) and alert_without_symptom(i, text, before, pediatric))
        }

    async def _read_turn(
        self,
        db: AsyncSession,
        loaded: Loaded,
        dept: str,
        text: str,
        specs: list[dict[str, Any]],
        ref: str,
        source: Any,
        model: bool,
        owed: str = "ai_warming",
    ) -> list[dict[str, Any]]:
        """The model's reading and the deterministic fills over one story turn, logged as its
        ``facts_extracted`` (P15); returns the turn's facts. Each enrichment step is optional (sim
        review r11, C2): one that raises adds nothing and the others still read the turn. Without the
        model the turn is owed to it, ``skipped`` ``owed`` (``ai_warming``, or ``streamed``: the model reads
        it while the booth goes on)."""

        async def opt(step: str, default: Any, fn: Any, *args: Any) -> Any:
            return await self.optional(db, loaded, step, default, fn, *args)

        if model and self._story_first_sent(loaded, text):
            read = await opt("extraction", None, self._extract, db, loaded, text, specs, ref, (ref, source))
            facts, yellow, run_id, skipped = read if read is not None else ([], [], None, "lane_unavailable")
            if skipped == "late_pending":
                skipped = "lane_unavailable"  # owed; the background reading is merged as its late read
        elif model:
            # Site P0 2026-12-22: the same words were sent already (their answer never reached the booth):
            # the rules read them now, and the model never again (the earlier turn's reading, or its one
            # late read, has them): ``repeated_words`` is not owed to the late read.
            facts, yellow, run_id, skipped = [], [], None, "repeated_words"
        else:
            facts, yellow, run_id, skipped = [], [], None, owed
        facts = [
            f
            for f in facts
            if not (
                f.get("item_id") == COMPLAINT_ITEM
                and isinstance(f.get("value"), str)
                and self._said_elsewhere(loaded, f["value"], specs, facts)
            )
        ]
        # Live bug 2026-12-12: a site item the model read from words that name no such site ("ağrım
        # var" as back pain or a headache) is dropped; the site waits for the patient's words. Should the
        # check fail, the facts stay pending for the patient's batched check as before (P2).
        facts = await opt("site_supported", facts, site_localise.drop_unsupported, facts, text)
        follow = self._follow_answered(loaded, dept, ref)
        if follow is not None and self._background_prompt(dept, follow):
            # Sim review r26 N3: the answer to the background prompt (illnesses, operations, medicines)
            # tells history, never the complaint ("hastalığım yok" was stitched into it).
            facts = [f for f in facts if f.get("item_id") != COMPLAINT_ITEM]
        else:
            facts += await opt(
                "complaint_fill", [], self._complaint_fill, db, loaded, text, specs, facts, ref
            )
        facts += await opt("onset_fill", [], self._onset_fill, loaded, text, specs, facts, ref)
        before = await opt("story_before", "", self._story_before, db, loaded, ref)
        facts += await opt("cue_fill", [], self._cue_fill, loaded, dept, text, specs, facts, ref, before)
        site_facts, site_note = await opt(
            "site_fill", ([], None), self._site_fill, loaded, dept, text, specs, facts, ref, "narrative_text"
        )
        facts += site_facts
        facts += await opt("child_sex_fill", [], self._child_sex_fill, loaded, text, specs, facts, ref)
        facts += await opt("male_pregnancy", [], self._male_pregnancy_staff, db, loaded, text, ref)
        facts += await opt(
            "medicine_fill", [], self._medicine_fill, db, loaded, dept, text, specs, facts, ref
        )
        facts += await opt("age_fill", [], self._age_fill, loaded, dept, text, specs, facts, ref)
        if follow is not None:
            facts += await opt(
                "follow_fill", [], self._follow_fill, loaded, dept, text, specs, facts, ref, follow
            )
        # Sim review r8, F6: a "yes" whose item needs a real cue ("uyku mafi" is no drowsiness,
        # ``item_vocab.YES_CUES``) is dropped, whoever offered it, before the turn's event (P15): the
        # story closes on a red flag only from facts that survived the guards.
        facts = [f for f in facts if not _cue_missing(f, text)]
        facts = self._plausible(loaded, dept, facts)
        facts = flank_not_chest(dept, text, facts)
        facts = _mark_told_parts(text, facts)
        payload: dict[str, Any] = {
            "run_id": run_id,
            "facts": facts,
            "yellow_review": yellow,
            "skipped": skipped,
            "text_ref": ref,
            "source": source,
        }
        if skipped == AI_WARMING and not ai_waiting(loaded):
            # Sim review r23 (challenger note: P4, P5, P7 lost their optional questions and P7's story
            # closed on the time cap while the turns sat queued for a warming GPU): the turn is queued for
            # the model with no AI wait open, so the engine pauses the story's time cap and the pack's
            # time budget until the story closes or the late read arrives (``FactsExtracted.queued``).
            payload["queued"] = True
        if site_note is not None:
            payload[site_localise.NOTE_KEY] = site_note.payload()
        placed = await opt("localise_story", None, localise_booth.story, self, db, loaded, text)
        if placed is not None:
            payload[localise_booth.NOTE_KEY] = placed
        await self.append(db, loaded, "facts_extracted", payload)
        return facts

    def _follow_answered(self, loaded: Loaded, dept: str, ref: str) -> Any | None:
        """Sim review r26 N3: the signed RB-22 follow prompt the story turn ``ref`` answers (its
        ``narrative_submitted.follow_prompt``), or None."""
        n = next(
            (
                e.payload.get("follow_prompt")
                for e in reversed(loaded.events)
                if e.type == "narrative_submitted" and e.payload.get("text_ref") == ref
            ),
            None,
        )
        follows = getattr(self.s.registry, "open_prompts", None)
        entries = follows.follow.get(dept, ()) if follows is not None else ()
        return entries[n - 1] if isinstance(n, int) and 0 < n <= len(entries) else None

    def _background_prompt(self, dept: str, follow: Any) -> bool:
        """A follow prompt that asks only history (no item of the complaint section): prompt 2."""
        items = self.s.registry.pack(dept).items
        return all(i in items and items[i].section != "complaint" for i in follow.covers)

    def _follow_fill(
        self,
        loaded: Loaded,
        dept: str,
        text: str,
        specs: list[dict[str, Any]],
        facts: list[dict[str, Any]],
        ref: str,
        follow: Any,
    ) -> list[dict[str, Any]]:
        """Sim review r26 N3: the answer to a follow prompt read for the prompt's own ``covers`` by each
        item's reply reader (``follow_answer_facts``): the told severity ("orta şiddette": the verbal one;
        "beş gibi": the 0-10 one), an operation ("sezaryen oldum"), a denial ("hastalığım yok") as a told
        "no". Pending told facts for the end check (P2), so none is asked again cold; never a red flag, an
        item this turn already filled or one already answered. No model run."""
        items = self.s.registry.pack(dept).items
        covers = [*follow.covers]
        if "severity" in covers:
            covers.append(SEVERITY_VERBAL_ITEM)
        by_id = {c["item_id"]: c for c in specs}
        done = {f.get("item_id") for f in facts} | set(to_plain(get(loaded.state, "answers")) or {})

        def term(i: str) -> Any:
            return item_terms_of(
                by_id[i], {"text_tr": items[i].text_tr, "min": items[i].min, "max": items[i].max}
            )

        known = [i for i in covers if i in by_id and i in items]
        terms = [term(i) for i in known if i not in done and not by_id[i].get("red_flag")]
        # Sim review r27 N10: the covers already filled still compete for a clause that names them
        # ("tiroidim var" is the illness the cue fill read, never an operation).
        rivals = [term(i) for i in known if i in done]
        return [
            {
                "fact_id": str(uuid7()),
                "item_id": item_id,
                "value": value,
                "spans": [{"start": start, "end": end}],
                "source_text_ref": ref,
                "run_id": None,
                "filled_by": "narrative_text",
            }
            for item_id, value, start, end in follow_answer_facts(text, terms, self.lexicons, rivals)
        ]

    def _onset_fill(
        self,
        loaded: Loaded,
        text: str,
        specs: list[dict[str, Any]],
        facts: list[dict[str, Any]],
        ref: str,
    ) -> list[dict[str, Any]]:
        """When the story says one unambiguous start ("birkaç aydır", "iki gündür") and no extracted
        fact covers the onset, fill its bucket from the patient's words: pending facts for the
        batched check (P2), so the booth does not ask again what the patient already said. The
        derived unit and amount the same clause states ride on the onset fact as ``related`` and are
        recorded only when the patient confirms it (pack revision 7, A4a). No model run. Site walkthrough
        2026-12-22: when the model read the same start ("iki haftadır": ``weeks``), the number it left
        out ("Başlayalı geçen hafta": 2) is still filled, so it is not asked again."""
        if not any(c["item_id"] == ONSET_ITEM and c.get("kind") == "single_choice" for c in specs):
            return []
        earlier = (
            f
            for e in loaded.events
            if e.type == "facts_extracted" and e.payload.get("origin", "narrative") == "narrative"
            for f in e.payload.get("facts") or []
        )
        if any(f.get("item_id") == ONSET_ITEM for f in earlier):
            return []
        found = onset_facts_from_narrative(text)
        model = {str(f.get("value")) for f in facts if f.get("item_id") == ONSET_ITEM}
        if model and model != {str(v) for i, v, _s, _e in found if i == ONSET_ITEM}:
            return []  # the model read another start, or the words say none the rules can read
        # Items derived from an answer (onset unit and amount, ``derived_from: onset``) are never
        # story facts of their own: they ride on the onset fact (README "Derived items").
        dept = department_code(loaded.state) or ""
        known = self.pack_items(dept, derived=False)
        derived = self.pack_items(dept) - known
        taken = {f.get("item_id") for f in facts}
        out: list[dict[str, Any]] = []
        for item_id, value, start, end in found:
            if item_id not in known or item_id in taken:
                continue
            fact: dict[str, Any] = {
                "fact_id": str(uuid7()),
                "item_id": item_id,
                "value": value,
                "spans": [{"start": start, "end": end}],
                "source_text_ref": ref,
                "run_id": None,
                "filled_by": "narrative_text",
            }
            related = [
                {"item_id": i, "value": v}
                for i, v, _s, _e in found
                if i in derived and self.related_ok(loaded, {"item_id": i, "value": v})
            ]
            if item_id == ONSET_ITEM and related:
                fact["related"] = related
            out.append(fact)
        return out

    def _site_fill(
        self,
        loaded: Loaded,
        dept: str,
        text: str,
        specs: list[dict[str, Any]],
        facts: list[dict[str, Any]],
        ref: str,
        filled_by: str,
        correction: bool = False,
    ) -> tuple[list[dict[str, Any]], site_localise.SiteNote | None]:
        """Live bug 2026-12-12: where the complaint is. A generic symptom with no site ("ağrım var")
        fills no site item and waits for one (the note); a site said with it, in a later clause or turn,
        or in a reply ("dizim", "karın, biraz", "gotum agriyor") fills the pack's site items as pending
        told facts (P2), in the same event as the note (P15). Never a red flag, never over a fact of
        this turn. Returns the facts and the new note (None when unchanged)."""
        note = site_localise.note_of(loaded.events)
        told = site_localise.told_values(to_plain(get(loaded.state, "pending_confirmations")) or [])
        usable = [c for c in specs if not c.get("red_flag") and not c.get("derived_from")]
        pediatric = bool(_PEDIATRIC.search(fold(dept)))
        reading = site_localise.read(
            text, usable, note, told, pediatric, correction, reply=filled_by == "reply_text"
        )
        taken = {str(f.get("item_id")) for f in facts}
        urgent = getattr(self.s.engine, "urgent_items", None)
        try:
            first = urgent(self.s.registry.pack(dept)) if callable(urgent) else frozenset()  # type: ignore[attr-defined]
        except (AttributeError, KeyError):
            first = frozenset()
        # A generic "a pain now" is never told where a told pain is asked first and directly (kardiyoloji:
        # the chest-pain screen comes first); the item is asked as usual.
        taken |= {"pain_present"} & set(first)
        new = site_localise.fact_dicts(reading, taken, ref, filled_by, uuid7)
        after = site_localise.next_note(note, reading)
        return new, (after if after != note else None)

    async def _male_pregnancy_staff(
        self, db: AsyncSession, loaded: Loaded, text: str, ref: str
    ) -> list[dict[str, Any]]:
        """Owner bug of 2026-12-26: in a man's session (the appointment's sex, or his own answer, "erkek")
        story words that state his own pregnancy ("hamileyim"; never "eşim hamile", C-MED F-b) go to the
        staff line ``pregnancy_stated_outside`` with his words, and open nothing: the engine drops the
        pregnancy fact
        and records only its staff value (``SessionEngine._sex_gate_drop``)."""
        answers = to_plain(get(loaded.state, "answers")) or {}
        dept = department_code(loaded.state) or ""
        try:
            items = self.s.registry.pack(dept).items
        except KeyError:
            return []
        if _STATED_OUTSIDE_ITEM not in items or not is_male(answers):
            return []
        # C-MED F-b: only his own statement ("hamileyim"), never someone else's ("eşim hamile"): a note
        # beside a wife's pregnancy would have staff "check" a sex that is right.
        if not pregnancy_stated_now(text, proxy=get(loaded.state, "informant") == "proxy"):
            return []
        words = await self._joined_statements(db, loaded, answers.get(_STATED_OUTSIDE_ITEM), text.strip())
        return [
            {
                "fact_id": str(uuid7()),
                "item_id": _PREGNANCY_ITEM,
                "value": "yes",
                "spans": [{"start": 0, "end": len(text)}],
                "source_text_ref": ref,
                "run_id": None,
                "filled_by": "narrative_text",
                "related": [{"item_id": _STATED_OUTSIDE_ITEM, "value": words}],
            }
        ]

    def _child_sex_fill(
        self,
        loaded: Loaded,
        text: str,
        specs: list[dict[str, Any]],
        facts: list[dict[str, Any]],
        ref: str,
    ) -> list[dict[str, Any]]:
        """Paediatrics (round 2, R2-M7): a parent's "oğlum"/"kızım" in the story is a pending fact for
        the child's sex (checked at the end, P2), so it is not asked again. Only one child named (a
        son or a daughter, not both), and only when no fact covers the item yet. No model run."""
        dept = department_code(loaded.state) or ""
        if not _PEDIATRIC.search(fold(dept)):
            return []
        spec = next((c for c in specs if c["item_id"] == SEX_ITEM and c.get("kind") == "single_choice"), None)
        codes = {o.get("code") for o in (spec or {}).get("options") or []}
        if spec is None or not {"erkek", "kadin"} <= codes:
            return []
        earlier = (
            f
            for e in loaded.events
            if e.type == "facts_extracted" and e.payload.get("origin", "narrative") == "narrative"
            for f in e.payload.get("facts") or []
        )
        if any(f.get("item_id") == SEX_ITEM for f in [*facts, *earlier]):
            return []
        found = child_sex_from_story(text)
        if found is None:
            return []
        value, start, end = found
        return [
            {
                "fact_id": str(uuid7()),
                "item_id": SEX_ITEM,
                "value": value,
                "spans": [{"start": start, "end": end}],
                "source_text_ref": ref,
                "run_id": None,
                "filled_by": "narrative_text",
            }
        ]

    def _alert_row_inputs(self, dept: str, table: Any) -> frozenset[str]:
        """Pack revision 21 (N2): the items of the table's alert rows that name no red flag and are read
        by a RED rule of the department's pack (``decision_model.validate_table`` accepts such a row for
        that reason alone). Never a gate item of a row that names a red flag (``pregnancy``)."""
        try:
            pack = self.s.registry.pack(dept)
            items, reads = pack.items, red_rule_inputs(pack)
        except (AttributeError, KeyError, TypeError, ValueError):  # test doubles without a compiled pack
            return frozenset()
        return frozenset(
            i
            for alert in table.alerts
            if not any(j in items and items[j].red_flag for j in alert.items)
            for i in alert.items
            if i in items and not items[i].red_flag and i in reads
        )

    def _cue_fill(
        self,
        loaded: Loaded,
        dept: str,
        text: str,
        specs: list[dict[str, Any]],
        facts: list[dict[str, Any]],
        ref: str,
        before: str = "",
    ) -> list[dict[str, Any]]:
        """Items that gate a module or a rule (chest pain, smoking, leg numbness, urination change,
        pain sites; headache, fever, where chest pain spreads, a hand that would not hold: sim review
        r3 M6) named in the story's own words when extraction produced nothing for them: a pending
        fact for the batched check (P2), in the same event (P15). The one red flag it names
        (one-sided weakness) stays urgent: asked directly and first, with the told fact shown
        (P6/P9). Only the department's pack items; no model run (sim review r2 M4)."""
        taken = {f.get("item_id") for f in facts}
        # Sim review r18 m5: a parent's story for their child ("oğlum için yazıyorum") reads as pediatric.
        pediatric = bool(_PEDIATRIC.search(fold(dept))) or proxy_story(f"{before}\n{text}")
        entry = self.s.decision.get(dept)
        # Pack revision 21 (N2): an item of an alert row with a deny list ("burun spreyi") is told only
        # when the story tells it without the denied words.
        found = cue_facts_for_table(entry[0] if entry is not None else None, text, specs, pediatric, before)
        # Pack revision 10 (round-8 F18): the universal bleeding red flag said in the words of the
        # department table's alert ("kanama durmuyor") is a told fact, so its question is asked first
        # (its precedence rows hold only while the story told no bleeding).
        # Sim review r9 M10: every red flag the story says in the words of the table's alerts ("dilim
        # dolaştı" while the weakness closed the story) is a told "yes" too: asked directly and first
        # (P6/P9), shown "told, not confirmed" on the summary, never "Sorulmadı"; never triage (P2).
        if entry is not None:
            named = {f[0] for f in found}
            # Pack revision 21 (N2): the item of an alert row that names no red flag and is a RED-rule
            # input (the reliever rows' ``reliever_failing``) is told from the row's cues too, so the
            # forms only the signed row says ("spreyin etkisi azaldı") are asked first like the others.
            row_inputs = self._alert_row_inputs(dept, entry[0])
            for c in specs:
                item_id = c.get("item_id")
                flagged = c.get("red_flag") or item_id in row_inputs
                if not flagged or item_id in named or c.get("kind") != "yes_no":
                    continue
                cues = alert_cues(entry[0], item_id)
                rows = alert_rows(entry[0], item_id)
                told = alert_fact_from_narrative(text, item_id, cues, pediatric, rows=rows) if cues else None
                if told is None and cues:
                    # Pack revision 20 (review of the build): the forms the signed cues do not say
                    # ("bebek hiç kıpırdamadı", "bebeğin hareketleri çok azaldı"), read by code.
                    told = story_symptom_fact(text, item_id, before, pediatric)
                if told is not None:
                    found = [*found, told]
        out = []
        for item_id, value, start, end in found:
            if item_id in taken:
                continue
            fact = {
                "fact_id": str(uuid7()),
                "item_id": item_id,
                "value": value,
                "spans": [{"start": start, "end": end}],
                "source_text_ref": ref,
                "run_id": None,
                "filled_by": "narrative_text",
            }
            # C-SIM verify-5 finding 13: a chest pain told lasting 20 minutes or more, no word of rest: the
            # told check states the duration and asks the rest (wording only).
            part = told_part(item_id, value, text, start, end)
            if part is not None:
                fact["told_part"] = part
            out.append(fact)
        return out

    def _rules_taken(self, loaded: Loaded, facts: list[dict[str, Any]]) -> set[str]:
        """Items a rules fill leaves alone (sim review r7 M2): a fact of this turn (the model's or an
        earlier fill's), a model fact of an earlier story turn, or an item answered or skipped. A
        rules fact never overrides what the model read or the patient decided."""
        state = loaded.state
        earlier = {
            f.get("item_id")
            for e in loaded.events
            if e.type == "facts_extracted"
            for f in e.payload.get("facts") or []
            if f.get("run_id")
        }
        return (
            {f.get("item_id") for f in facts}
            | earlier
            | set(to_plain(get(state, "answers")) or {})
            | set(to_plain(get(state, "skipped")) or [])
        )

    async def _medicine_fill(
        self,
        db: AsyncSession,
        loaded: Loaded,
        dept: str,
        text: str,
        specs: list[dict[str, Any]],
        facts: list[dict[str, Any]],
        ref: str,
    ) -> list[dict[str, Any]]:
        """Sim review r7 M2: the patient's own medicines in the story ("her gün aspirin içiyom …
        metformin kullanıyom"), read by the rules when the model read nothing for them (the GPU
        warming, the lane down): a told "yes" for regular medicines and the told list, joined from the
        own medicine clauses by the model lane's merge (``merge_medicine_text``). Pending facts for the
        end check (P2), in the same event (P15); the list is vaulted like the complaint (no PHI in
        the log). No model run."""
        taken = self._rules_taken(loaded, facts)
        free = [c for c in specs if c["item_id"] not in taken]
        found = medicine_facts_from_narrative(
            text, free, bool(_PEDIATRIC.search(fold(dept))), self.lexicons
        ) + allergy_facts_from_narrative(text, free, self.lexicons)
        # Sim review r14 m5: dust and animals the story names ("pisik", "toz") are the exposure options.
        found += exposure_facts_from_narrative(text, free, self.lexicons)
        kinds = {c["item_id"]: c.get("kind") for c in specs}
        out = []
        for item_id, value, spans in found:
            # Only the free-text list is vaulted; a coded told "yes" (diabetes, antipyretic) is not.
            if isinstance(value, str) and kinds.get(item_id) == "free_text":
                value = await self.s.vault.put_text(db, loaded.session_id, "answer_text", value)
            out.append(
                {
                    "fact_id": str(uuid7()),
                    "item_id": item_id,
                    "value": value,
                    "spans": [{"start": a, "end": b} for a, b in spans],
                    "source_text_ref": ref,
                    "run_id": None,
                    "filled_by": "narrative_text",
                }
            )
        return out

    def _age_fill(
        self,
        loaded: Loaded,
        dept: str,
        text: str,
        specs: list[dict[str, Any]],
        facts: list[dict[str, Any]],
        ref: str,
    ) -> list[dict[str, Any]]:
        """Sim review r7 M2 (P5 "4 yaşında"): the age a story says, within the age item's own bounds
        (adults and children), as a pending fact for the end check (P2), never over a model fact or
        an answer. No model run."""
        if AGE_ITEM in self._rules_taken(loaded, facts):
            return []
        if not any(c["item_id"] == AGE_ITEM and c.get("kind") == "number" for c in specs):
            return []
        try:
            item = self.s.registry.pack(dept).items[AGE_ITEM]  # type: ignore[attr-defined]
        except (AttributeError, KeyError):
            return []
        low, high = getattr(item, "min", None), getattr(item, "max", None)
        if low is None or high is None:
            return []
        # Sim review r18 m5: "oğlum için yazıyorum 16 yaşında": the age of the patient written for.
        found = age_from_narrative(text, low, high, bool(_PEDIATRIC.search(fold(dept))) or proxy_story(text))
        if found is None:
            return []
        value, start, end = found
        return [
            {
                "fact_id": str(uuid7()),
                "item_id": AGE_ITEM,
                "value": value,
                "spans": [{"start": start, "end": end}],
                "source_text_ref": ref,
                "run_id": None,
                "filled_by": "narrative_text",
            }
        ]

    async def _story_before(self, db: AsyncSession, loaded: Loaded, ref: str) -> str:
        """The story turns submitted before the turn ``ref`` (decrypted for the deterministic cue fill
        only, never logged): "belim ağrıyor" before "sağ bacağa iniyor" (sim review r6, R6-M7)."""
        parts = []
        for e in loaded.events:
            if e.type != "narrative_submitted":
                continue
            if e.payload.get("text_ref") == ref:
                break
            vault_ref = parse_text_ref(e.payload.get("text_ref"))
            value = await self.s.vault.get(db, vault_ref) if vault_ref is not None else None
            if isinstance(value, str):
                parts.append(value)
        return "\n".join(parts)

    def pack_items(self, department: str, derived: bool = True) -> set[str]:
        """Item ids of the department's compiled pack (empty for a registry without one);
        ``derived=False`` leaves out items derived from another item's answer."""
        try:
            pack = self.s.registry.pack(department)  # type: ignore[attr-defined]
        except KeyError:
            return set()
        items = getattr(pack, "items", None)
        if not isinstance(items, Mapping):
            return set()
        return {i for i, it in items.items() if derived or getattr(it, "derived_from", None) is None}

    async def _complaint_fill(
        self,
        db: AsyncSession,
        loaded: Loaded,
        text: str,
        specs: list[dict[str, Any]],
        facts: list[dict[str, Any]],
        ref: str,
    ) -> list[dict[str, Any]]:
        """The complaint is never asked after a narrative: when no extracted fact of this turn covers
        it (the model was cold or down, missed ASCII Turkish, or kept the complaint of an earlier
        turn), the patient's own words of this turn, in standard written form and without the small
        talk around them, fill it; the engine joins the turns into one fact. A pending fact like the
        others (P2), in the same ``facts_extracted`` event (P15); no model run."""
        if not any(c["item_id"] == COMPLAINT_ITEM and c.get("kind") == "free_text" for c in specs):
            return []
        if any(f.get("item_id") == COMPLAINT_ITEM for f in facts):
            return []
        # Sim review r8 F14: a later turn of history alone adds nothing to the complaint.
        # Sim review r10 M10: "kızım, …" addresses the listener outside pediatrics (the child there).
        pediatric = bool(_PEDIATRIC.search(fold(department_code(loaded.state) or "")))
        words = complaint_from_narrative(
            text, history_alone=not self._complaint_told(loaded), pediatric=pediatric
        )
        if words is None:
            return []
        value, start, end = words
        if self._said_elsewhere(loaded, value, specs, facts):
            return []
        value = self.display_text(loaded, value)
        return [
            {
                "fact_id": str(uuid7()),
                "item_id": COMPLAINT_ITEM,
                "value": await self.s.vault.put_text(db, loaded.session_id, "answer_text", value),
                "spans": [{"start": start, "end": end}],
                "source_text_ref": ref,
                "run_id": None,
                "filled_by": "narrative_text",
            }
        ]

    @staticmethod
    def _complaint_told(loaded: Loaded) -> bool:
        """An earlier story turn already gave the complaint."""
        return any(
            f.get("item_id") == COMPLAINT_ITEM
            for e in loaded.events
            if e.type == "facts_extracted" and e.payload.get("origin", "narrative") == "narrative"
            for f in e.payload.get("facts") or []
        )

    @staticmethod
    def _said_elsewhere(
        loaded: Loaded, words: str, specs: list[dict[str, Any]], facts: list[dict[str, Any]]
    ) -> bool:
        """Sim review round 3, m4: a later story turn whose every content word names an item the same
        turn already filled ("tansiyonum var" → hypertension) adds nothing to the complaint an earlier
        turn gave. The first complaint is never left out."""
        if not BoothService._complaint_told(loaded):
            return False
        by_id = {c["item_id"]: c for c in specs}
        others = [
            (
                str(f["item_id"]),
                [by_id[f["item_id"]].get("label_tr") or "", *(by_id[f["item_id"]].get("label_texts") or [])],
            )
            for f in facts
            if f.get("item_id") != COMPLAINT_ITEM and f.get("item_id") in by_id
        ]
        return covered_by_items(words, others)

    def _model_budget(self, loaded: Loaded) -> float | None:
        """Site P0 2026-12-22: the seconds this request may still wait for a model (None: no budget set)."""
        budget = float(getattr(self.s.settings, "extract_request_deadline_s", 0.0) or 0.0)
        if budget <= 0:
            return None
        return budget - (time.monotonic() - loaded.started)

    async def _story_budget_ms(self, loaded: Loaded) -> int | None:
        """``model.interactive_budget_ms`` for a reading the patient waits on in a request other than a
        story turn; None in POST /narrative (owner decision 159) or with a client that has no budget."""
        if loaded.story:
            return None
        budget = getattr(self.s.inference, "interactive_budget_ms", None)
        return int(await budget()) if callable(budget) else None

    @staticmethod
    def _story_first_sent(loaded: Loaded, text: str) -> bool:
        """Site P0 2026-12-22: True the first time these story words go to the model in this visit (they
        are marked sent); False when the same words were sent already (see :data:`_STORY_SENT`)."""
        if len(_STORY_SENT) > 10_000:
            _STORY_SENT.clear()
        sent = _STORY_SENT.setdefault(loaded.session_id, set())
        digest = sha256_hex(fold(" ".join(text.split())).encode())
        if digest in sent:
            return False
        sent.add(digest)
        return True

    async def _extract(
        self,
        db: AsyncSession,
        loaded: Loaded,
        text: str,
        specs: list[dict[str, Any]],
        ref: str,
        late: tuple[str, Any] | None = None,
        origin: str = "narrative",
        res: LaneResult | None = None,
        interactive: bool = False,
    ) -> tuple[list[dict[str, Any]], list[Any], str | None, str | None]:
        """Run the extraction lane over ``text`` → (facts, yellow candidates, run id, skipped reason).
        ``late`` (a story turn: its text ref and source): a reading cut at the request's budget goes on in
        the background and is merged as the turn's late read (skipped ``late_pending``); any other reading
        cut there goes on too, its answer unused, so the model server never sees a cancelled call.
        ``res``: the lane's answer already in hand (a streamed story turn's reading): checked the same way
        against ``specs``, without calling the lane again.
        ``interactive`` (a reply the next question waits on): cut at ``model.interactive_budget_ms``
        (``interactive_budget_cut``); the rules' reading stands then."""
        session_id = loaded.session_id
        if not await self.ai_allowed(db, session_id, "extraction"):
            return [], [], None, "no_ai_consent"
        if not specs:
            return [], [], None, "empty_catalogue"
        if res is None:
            dept = department_code(loaded.state) or ""
            idents = await self.known_identifiers(db, loaded)
            deadline = self._model_budget(loaded)
            if deadline is not None and deadline <= 0:
                logger.warning("extraction_deadline session_id=%s deadline_s=0", session_id)
                OPTIONAL_STEP_FAILED.labels(step="extraction_deadline").inc()
                _LATE_FAILED[session_id] = time.monotonic()
                _mark_lane_failed(session_id)  # the budget is spent: not asked again in this request
                return [], [], None, "lane_unavailable"
            if session_id in _EXTRACT_BUSY:
                # Site P0 2026-12-22: this visit already waits for the model (a parallel request): the rules
                # read these words; never a second call of the same visit on the model server.
                logger.warning("extraction_busy session_id=%s", session_id)
                OPTIONAL_STEP_FAILED.labels(step="extraction_busy").inc()
                return [], [], None, "lane_unavailable"
            limit = int(getattr(self.s.settings, "extract_max_concurrent", 0) or 0)
            language = self.language_of(loaded)

            async def guarded() -> Any:
                try:
                    slots = _extract_slots(limit)
                    if slots is None:
                        return await self.s.inference.extract(
                            session_id,
                            anonymise(text, idents),
                            dept,
                            specs,
                            idents,
                            language,
                            origin=origin,
                            interactive=interactive,
                        )
                    async with slots:
                        return await self.s.inference.extract(
                            session_id,
                            anonymise(text, idents),
                            dept,
                            specs,
                            idents,
                            language,
                            origin=origin,
                            interactive=interactive,
                        )
                finally:
                    _EXTRACT_BUSY.discard(session_id)

            # Kit 3c on the pod: outside POST /narrative a story reading (an owed turn's late read, a queued
            # turn) blocked /confirmations and /answers for up to its 28 s; the patient waits for it, or for a
            # reply's reading, no longer than the interactive budget; a story reading is merged when it comes
            # (``late`` below), a reply's is left to the rules.
            budget_ms = await self._story_budget_ms(loaded) if late is not None or interactive else None
            wait = deadline
            if budget_ms is not None:
                # The budget counts from the start of the request (what it already spent is gone), less the
                # margin the speech service is given too, so the booth has its answer within the budget.
                spent = time.monotonic() - loaded.started
                left = max(0.1, (budget_ms - INTERACTIVE_MARGIN_MS) / 1000 - spent)
                wait = left if deadline is None else min(deadline, left)
            _EXTRACT_BUSY.add(session_id)
            # The call (its wait for a slot included) is cancelled at the deadline and never waited for (its
            # transport may take a while to give up): the request answers in time whatever the model server
            # does.
            task = asyncio.ensure_future(guarded())
            asked = time.monotonic()
            done, _ = await asyncio.wait({task}, timeout=wait)
            if not done and budget_ms is not None and wait is not None and wait < (deadline or float("inf")):
                # Codes and numbers only, as the api's own cut line (inference.py).
                logger.warning(
                    "interactive_budget_cut lane=extraction path=/internal/extract"
                    " budget_ms=%d latency_ms=%d",
                    budget_ms,
                    int((time.monotonic() - asked) * 1000),
                )
                OPTIONAL_STEP_FAILED.labels(step="interactive_budget").inc()
            if not done:
                # Site P0 2026-12-22: the reading ran past the booth's 30 s (a long complaint, or the model
                # server queueing two kiosks' calls) and the booth got no answer at all (``no_body``). The
                # request goes on with the rules' reading (the complaint kept in the patient's own words) and
                # never asks the model again (the late read waits its pause). Site round 6: the call is not
                # cancelled; it finishes in the background and a story turn's facts are merged then.
                logger.info("extraction_deadline session_id=%s deadline_s=%.1f", session_id, deadline or 0.0)
                OPTIONAL_STEP_FAILED.labels(step="extraction_deadline").inc()
                _LATE_FAILED[session_id] = time.monotonic()
                # Site P0: the request's model budget is spent and the call still runs in the background;
                # the model is never asked again in this request (no background re-read either).
                _mark_lane_failed(session_id)
                if late is None:
                    task.add_done_callback(_quiet)
                    return [], [], None, "lane_unavailable"
                key = (session_id, late[0])
                _LATE_PENDING.add(key)
                merge = asyncio.ensure_future(
                    self._merge_late(task, session_id, late[0], late[1], text, specs)
                )
                _LATE_TASKS.add(merge)
                merge.add_done_callback(_LATE_TASKS.discard)
                merge.add_done_callback(lambda _t: _LATE_PENDING.discard(key))
                merge.add_done_callback(_quiet)
                return [], [], None, "late_pending"
            res = task.result()
        run_id = str(res.run_id)
        if not res.ok:
            _LATE_FAILED[session_id] = time.monotonic()  # no second call in this request (Site P0)
            if res.outcome != "deadline":
                # A lane that failed waits its pause; one that only ran past its own deadline (the call has
                # ended: slow, not failed) is read again in the background at once (decision 159).
                _mark_lane_failed(session_id)
            await self.medlog_lane(db, loaded, res, False, None)
            return [], [], run_id, "lane_unavailable"
        facts, yellow, valid = await self._accept_facts(
            db, session_id, res.body or {}, [c["item_id"] for c in specs], ref, run_id, text, specs
        )
        await self.medlog_lane(
            db, loaded, res, valid, "items:" + ",".join(sorted(f["item_id"] for f in facts))
        )
        return facts, yellow, run_id, None

    async def _reply_facts(
        self,
        db: AsyncSession,
        loaded: Loaded,
        answered: str,
        text: str,
        mode: str,
        any_item: bool = False,
        model: str = "now",
        edit: bool = False,
    ) -> None:
        """A question-phase reply that mentions other items fills them too: pending facts with
        source ``narrative`` and confidence ``needs_check``, not asked again, confirmed in the single
        batched check (P2). Red flags, the answered item and covered items are never offered.
        ``any_item`` (sim review r18 M9, an end-check edit's words): any item of the pack, not only the
        session's active ones, so a finding named there is never lost. ``model`` (sim review r31 F1,
        :meth:`reply_model`): ``now`` reads the words with the model before the next question, ``skip``
        with the rules only, ``later`` with the rules now and the model after the answer is stored.
        ``edit`` (an end-check edit's words): read before the batch is decided and cut at the interactive
        budget, as before owner decision 213, whose wait is the question phase's reply only."""
        validate = getattr(self.s.engine, "validate_answer", None)
        if not callable(validate) or get(loaded.state, "narrative") is None:
            return  # an engine without reply facts
        if get(loaded.state, "screen") not in {"question", "confirm"} or not text.strip():
            return
        dept = department_code(loaded.state)
        if not dept:
            return
        answers = to_plain(get(loaded.state, "answers")) or {}
        if get(loaded.state, "final_check"):
            # The end check has begun: no new facts, so the flow ends after one extra pass. C-MED re-ask
            # ruling: words that describe an item answered «Hayır» are still kept for staff (nothing asked).
            retold = await self._reply_retold(db, loaded, dept, answered, text, answers)
            if retold:
                ref = await self.s.vault.put_text(db, loaded.session_id, "reply", text)
                await self._append_retold(db, loaded, answered, text, mode, retold, ref)
            return
        skipped = set(to_plain(get(loaded.state, "skipped")) or [])
        waiting = {str(f.get("item_id")) for f in to_plain(get(loaded.state, "pending_confirmations")) or []}
        active = set(to_plain(get(loaded.state, "active_items")) or eligible_ids(loaded.state))
        # Pack revision 11 ("shorten the core"): a "Doktor tamamlar" item is never asked, but a value
        # the patient volunteers ("babam şeker hastası") is still kept for the end check.
        active |= doctor_completes_items(self.s.registry, dept)
        if any_item:
            active |= {str(c["item_id"]) for c in catalogue(self.s.registry, dept, [])}
        outstanding = loaded.outstanding_question()
        specs = [
            c
            for c in catalogue(self.s.registry, dept, [])
            if c["item_id"] in active
            and not c.get("red_flag")
            and not c.get("derived_from")
            and c["item_id"] not in answers
            and c["item_id"] not in skipped
            and c["item_id"] not in waiting
            and c["item_id"] not in {answered, outstanding}
        ]
        retold = await self._reply_retold(db, loaded, dept, answered, text, answers)
        if not specs:
            if retold:
                # C-MED re-ask ruling: the words of a denied item are read even with no other item open.
                ref = await self.s.vault.put_text(db, loaded.session_id, "reply", text)
                await self._append_retold(db, loaded, answered, text, mode, retold, ref)
            return
        ref = await self.s.vault.put_text(db, loaded.session_id, "reply", text)
        REPLY_EXTRACTION.labels(mode=model).inc()
        always = self.s.settings.reply_extraction == "always" and not edit
        if model == "now" and self._reply_for_model(loaded, text, every_reply=always):
            # Owner decision 213 (from decisions 159 and 209): a question-phase reply that names a red flag
            # (r31 F1), and any reply with reply_extraction=always, is waited for until the model's reading
            # arrives; the interactive budget (decision 207) does not cut it. Safety first, as for the story.
            # An end-check edit's words are not such a reply: cut at the budget, the rules read them then.
            facts, yellow, run_id, skipped_reason = await self._extract(
                db, loaded, text, specs, ref, origin="reply", interactive=edit
            )
        elif model == "now":
            facts, yellow, run_id, skipped_reason = [], [], None, "not_sent"
        else:
            # Sim review r31 F1: the rules read the words now; ``later``, the model reads them after the
            # answer is stored (``_start_reply_extraction``), and the next question does not wait for it.
            # Site retest 2026-12-22 (``_reply_for_model``): only words the model has not read yet, within
            # the visit's reply-read budget.
            facts, yellow, run_id, skipped_reason = [], [], None, "not_awaited"
            if model == "later" and self._reply_for_model(loaded, text):
                await self._start_reply_extraction(db, loaded, answered, text, specs, ref, mode)
        facts = [f for f in facts if validate(loaded.state, f["item_id"], f["value"])]
        by_id = {c["item_id"]: c for c in specs}
        facts = self._in_answer_scope(loaded, dept, answered, text, facts, by_id)
        yellow = [y for y in yellow if (y.get("item_id") if isinstance(y, dict) else y) in by_id]
        if skipped_reason is not None:
            facts, yellow, run_id = [], [], None  # the model read nothing: the rules still do
        facts += await self._reply_rules(db, loaded, dept, answered, text, specs, facts, ref)
        opened = self._opened_by_reply(loaded, dept, facts, {c["item_id"] for c in specs})
        if opened:
            # Sim review r21 C16: an item of a module this very reply opens ("ateşi var 38.1 ölçtük": the
            # fever told opens "En yüksek ateş") is read from the same words, so it is not asked again.
            more = [
                c
                for c in catalogue(self.s.registry, dept, [])
                if c["item_id"] in opened
                and not c.get("red_flag")
                and not c.get("derived_from")
                and c["item_id"] not in answers
                and c["item_id"] not in skipped
                and c["item_id"] not in waiting
                and c["item_id"] not in {answered, outstanding}
            ]
            if more:
                specs = [*specs, *more]
                by_id = {c["item_id"]: c for c in specs}
                facts += await self._reply_rules(db, loaded, dept, answered, text, more, facts, ref)
        facts += self._reply_red_flags(loaded, dept, answered, text, answers, waiting, ref)
        facts += self._retold_facts(text, retold, ref)
        site_facts, site_note = self._site_fill(loaded, dept, text, specs, facts, ref, "reply_text")
        facts += [f for f in site_facts if validate(loaded.state, f["item_id"], f["value"])]
        # Sim review r9 M5: the number the answered item took is never another item's ("6 kilo,
        # başta dedim" to the weight lost is not the body weight), and an adult's body weight is
        # never a few kilos.
        took = (answers.get(answered) or {}).get("value") if isinstance(answers.get(answered), dict) else None
        facts = [
            f
            for f in facts
            if not (
                (by_id.get(f["item_id"]) or {}).get("kind") in {"number", "scale"}
                and answered_number(f["value"], took)
            )
        ]
        facts = self._plausible(loaded, dept, facts)
        if any(not_positive(f["value"]) for f in facts):
            # Round 2, R2-M2: an item the story already told positively ("tuvalet çok gitmek") is
            # never filled "no"/"unknown"/"none" from a later reply; it is asked or checked instead.
            story = await self.narrative_text(db, loaded)
            facts = [
                f
                for f in facts
                if not (not_positive(f["value"]) and told_positive(item_terms_of(by_id[f["item_id"]]), story))
            ]
        if not (facts or yellow or site_note):
            return
        payload: dict[str, Any] = {
            "run_id": run_id,
            "facts": facts,
            "yellow_review": yellow,
            "skipped": None,
            "origin": "reply",
            "reply_to": answered,
            "text_ref": ref,
            "source": "voice" if mode == "voice" else "typed",
        }
        if site_note is not None:
            payload[site_localise.NOTE_KEY] = site_note.payload()
        await self.append(db, loaded, "facts_extracted", payload)

    def _reply_for_model(self, loaded: Loaded, text: str, every_reply: bool = False) -> bool:
        """Site retest 2026-12-22 (finding 5: a typed "hayır" to each question cost a 13.7 s model call):
        is a question-phase reply sent to the extraction model? Never a bare yes, no, "bilmiyorum" or
        number (``core_words``: it names no other item), never words the model already read in this
        visit, and at most ``extract_max_reply_reads`` replies a visit. The rules read every reply.
        ``every_reply`` (``reply_extraction=always``, owner decision 213: any reply is waited for): a bare
        reply is sent too; the other limits hold."""
        if not every_reply and not core_words(text):
            return False
        limit = getattr(self.s.settings, "extract_max_reply_reads", 8)
        read = sum(
            1
            for e in loaded.events
            if e.type == "facts_extracted" and e.payload.get("origin") == "reply" and e.payload.get("run_id")
        )
        seen = _REPLY_READ.setdefault(loaded.session_id, set())
        digest = sha256_hex(fold(" ".join(text.split())).encode())
        if max(read, len(seen)) >= limit or digest in seen:
            return False
        if len(_REPLY_READ) > 10_000:
            _REPLY_READ.clear()
            _REPLY_READ[loaded.session_id] = seen
        seen.add(digest)
        return True

    def reply_model(
        self, loaded: Loaded, item_id: str, question: Mapping[str, Any], residue: str | None, heard: str
    ) -> str:
        """Sim review r31 F1: how this answer waits for the model's reading of its words (``heard``).

        ``skip``: the reader used every word (a closed answer: "hayır", "evet", "bilmiyorum", a number,
        an option's words; ``residue`` is None), so the model has nothing to add; ``now``: the words name a
        red flag of the department, so they are read before the next question (safety first); ``later``:
        any other free text, read after the answer is stored. ``reply_extraction = always``: ``now``."""
        if self.s.settings.reply_extraction == "always":
            return "now"
        if question.get("kind") != "free_text" and residue is None:
            return "skip"
        if _BARE_REPLY.fullmatch(fold(heard).strip()):
            return "skip"
        if self._names_red_flag(loaded, item_id, heard):
            return "now"
        return "later"

    def _names_red_flag(self, loaded: Loaded, answered: str, text: str) -> bool:
        """Do ``text``'s words name a red-flag item of the department (other than the one answered), or say
        one of the reply red flags (``_REPLY_RED_FLAGS``)? Any mention counts, negated or not."""
        if any(said(text) for said in _REPLY_RED_FLAGS.values()):
            return True
        dept = department_code(loaded.state)
        if not dept:
            return False
        words = mention_tokens(text)
        return any(
            c.get("red_flag") and c["item_id"] != answered and term_score(item_terms_of(c), words) > 0
            for c in catalogue(self.s.registry, dept, [])
        )

    async def _start_reply_extraction(
        self,
        db: AsyncSession,
        loaded: Loaded,
        answered: str,
        text: str,
        specs: list[dict[str, Any]],
        ref: str,
        mode: str,
    ) -> None:
        """Sim review r31 F1: the model reads a reply's words while the patient goes on; its facts are
        added when it answers (``_apply_later``), or by the request that ends the questions."""
        session_id = loaded.session_id
        if not specs or not await self.ai_allowed(db, session_id, "extraction"):
            return
        seq = next(
            (
                e.seq
                for e in reversed(loaded.events)
                if e.type == "answer_recorded" and e.payload.get("item_id") == answered
            ),
            None,
        )
        if seq is None:
            return
        dept = department_code(loaded.state) or ""
        idents = await self.known_identifiers(db, loaded)
        call = self.s.inference.extract(
            session_id, anonymise(text, idents), dept, specs, idents, self.language_of(loaded), "reply"
        )
        job = ReplyJob(session_id, seq, answered, text, ref, mode, list(specs), asyncio.create_task(call))
        self.s.reply_extractions.start(job, self._apply_later)

    async def _apply_later(self, job: ReplyJob) -> None:
        """The model answered: its facts are added in a transaction of their own, under the session's log
        lock, to the log as it is now. Not when a request applied the job already."""
        async with self.s.sessionmaker() as db, db.begin():
            await eventstore.lock(db, job.session_id)
            if job.applied:
                return
            job.applied = True
            loaded = await self.load(db, job.session_id)
            await self._apply_reply_job(db, loaded, job, "applied")

    async def settle_reply_extractions(self, db: AsyncSession, loaded: Loaded) -> None:
        """The questions end (or the story opens again): a reply's reading still running is waited for and
        applied in this request, so its facts are in the end check. The wait is the lane's own deadline."""
        jobs = self.s.reply_extractions.pending(loaded.session_id)
        if not jobs:
            return
        last = await eventstore.lock(db, loaded.session_id)
        if loaded.events and last != loaded.events[-1].seq:
            loaded.events[:] = await eventstore.load(db, loaded.session_id)
            loaded.state = self.replay(loaded.events)
        for job in jobs:
            if job.applied:
                continue
            job.applied = True
            try:
                await asyncio.shield(job.model)
            except Exception:  # noqa: BLE001 - a failed reading leaves the rules' facts, as before
                REPLY_EXTRACTION.labels(mode="failed").inc()
                continue
            await self.optional(
                db, loaded, "reply_late_facts", None, self._apply_reply_job, db, loaded, job, "taken"
            )

    async def _apply_reply_job(self, db: AsyncSession, loaded: Loaded, job: ReplyJob, how: str) -> None:
        """A reply's model facts on the log as it is now: the same checks as a reading the answer waited
        for, over the items still open now (not answered, asked, told or skipped since)."""
        task = job.model
        if not task.done() or task.cancelled() or task.exception() is not None:
            REPLY_EXTRACTION.labels(mode="failed").inc()
            return
        res: LaneResult = task.result()
        if not any(
            e.seq == job.seq and e.type == "answer_recorded" and e.payload.get("item_id") == job.answered
            for e in loaded.events
        ):
            REPLY_EXTRACTION.labels(mode="stale").inc()  # the answer was not stored
            return
        if not res.ok:
            await self.medlog_lane(db, loaded, res, False, None)
            REPLY_EXTRACTION.labels(mode="empty").inc()
            return
        session_id, state = loaded.session_id, loaded.state
        facts, yellow, valid = await self._accept_facts(
            db,
            session_id,
            res.body or {},
            [c["item_id"] for c in job.specs],
            job.ref,
            str(res.run_id),
            job.text,
            job.specs,
        )
        await self.medlog_lane(
            db, loaded, res, valid, "items:" + ",".join(sorted(f["item_id"] for f in facts))
        )
        dept = department_code(state)
        validate = getattr(self.s.engine, "validate_answer", None)
        if (
            not dept
            or not callable(validate)
            or get(state, "red") is not None
            or get(state, "final_check")
            or get(state, "screen") not in {"question", "confirm"}
        ):
            REPLY_EXTRACTION.labels(mode="stale").inc()
            return
        answers = to_plain(get(state, "answers")) or {}
        skipped = set(to_plain(get(state, "skipped")) or [])
        waiting = {str(f.get("item_id")) for f in to_plain(get(state, "pending_confirmations")) or []}
        closed = set(answers) | skipped | waiting | {job.answered, loaded.outstanding_question()}
        by_id = {c["item_id"]: c for c in job.specs if c["item_id"] not in closed}
        facts = [f for f in facts if f["item_id"] in by_id and validate(state, f["item_id"], f["value"])]
        facts = self._in_answer_scope(loaded, dept, job.answered, job.text, facts, by_id)
        yellow = [y for y in yellow if (y.get("item_id") if isinstance(y, dict) else y) in by_id]
        took = (
            (answers.get(job.answered) or {}).get("value")
            if isinstance(answers.get(job.answered), dict)
            else None
        )
        facts = [
            f
            for f in facts
            if not (
                by_id[f["item_id"]].get("kind") in {"number", "scale"} and answered_number(f["value"], took)
            )
        ]
        facts = self._plausible(loaded, dept, facts)
        if any(not_positive(f["value"]) for f in facts):
            story = await self.narrative_text(db, loaded)
            facts = [
                f
                for f in facts
                if not (not_positive(f["value"]) and told_positive(item_terms_of(by_id[f["item_id"]]), story))
            ]
        if not (facts or yellow):
            REPLY_EXTRACTION.labels(mode="empty").inc()
            return
        payload: dict[str, Any] = {
            "run_id": str(res.run_id),
            "facts": facts,
            "yellow_review": yellow,
            "skipped": None,
            "origin": "reply",
            "reply_to": job.answered,
            "text_ref": job.ref,
            "source": "voice" if job.mode == "voice" else "typed",
        }
        await self.append(db, loaded, "facts_extracted", payload)
        await project(db, session_id, loaded.events, loaded.state, self.s.settings.resume_days)
        REPLY_EXTRACTION.labels(mode=how).inc()

    def _reply_red_flags(
        self,
        loaded: Loaded,
        dept: str,
        answered: str,
        text: str,
        answers: Mapping[str, Any],
        waiting: set[str],
        ref: str,
    ) -> list[dict[str, Any]]:
        """Sim review r21 C11: a red flag the reply to a sibling question tells in plain words (to "… hiç
        yapamıyor musunuz?": "yapıyorum ama çok az geliyo, damla damla" is the low urine output flag) is a
        pending told "yes": urgent, so it is asked next with its signed text, and the staff are alerted
        at once (``story_red_flag_alert``). Never triage by itself (P2); never over an answer or a told
        fact; only where the pack has the item."""
        out: list[dict[str, Any]] = []
        validate = getattr(self.s.engine, "validate_answer", None)
        for (asked, flag), said in _REPLY_RED_FLAGS.items():
            if answered == flag or answered != asked and asked != _ANY_QUESTION:
                continue
            if flag in answers or flag in waiting or not said(text):
                continue
            if not callable(validate) or not validate(loaded.state, flag, "yes"):
                continue
            out.append(
                {
                    "fact_id": str(uuid7()),
                    "item_id": flag,
                    "value": "yes",
                    "spans": [{"start": 0, "end": len(text)}],
                    "source_text_ref": ref,
                    "run_id": None,
                    "filled_by": "reply_text",
                    "flag_check": True,
                }
            )
        return out

    async def _reply_retold(
        self,
        db: AsyncSession,
        loaded: Loaded,
        dept: str,
        answered: str,
        text: str,
        answers: Mapping[str, Any],
    ) -> list[tuple[str, int, int]]:
        """C-MED re-ask ruling (owner-approved for v1.0.1): the red flags and red-flag gates (an item whose
        «yes» opens a red flag, ``retold_candidate``; a history gate's words are kept as data only) answered
        «Hayır» that this reply's words describe, as ``(item_id, start, end)`` of the clause that says it. A
        red flag is read with the department's signed alert rows (:meth:`_reply_retold_flags`); a gate with
        the story's own rules reader (``reply_facts_from_text``, its signed cues), never the model. Once per
        item (``retold_flags``), never the item this reply answers, never at the close. Every such reading
        goes to the engine, which asks the item again only in the question phase over the patient's own
        «Hayır» and otherwise keeps the words for staff (``SessionEngine._flag_retold``); with no such words
        nothing changes."""
        if loaded.closed or not text.strip():
            return []
        try:
            pack = self.s.registry.pack(dept)
        except (AttributeError, KeyError, TypeError, ValueError):  # test doubles without a compiled pack
            return []
        done = {
            str(r.get("item_id"))
            for r in to_plain(get(loaded.state, "retold_flags")) or []
            if isinstance(r, Mapping)
        }

        def denied(item_id: str) -> bool:
            # The engine's own check (one function for both): a fact written here is one it takes.
            return item_id != answered and retold_candidate(pack, item_id, answers.get(item_id), done)

        out = self._reply_retold_flags(loaded, dept, text, pack, denied)
        gates = [
            c
            for c in catalogue(self.s.registry, dept, [])
            if c["item_id"] in pack.items and not pack.items[c["item_id"]].red_flag and denied(c["item_id"])
        ]
        if gates:
            story = await self.narrative_text(db, loaded)
            pediatric = bool(_PEDIATRIC.search(fold(dept))) or proxy_story(story)
            for item_id, value, spans in reply_facts_from_text(
                text, gates, pediatric, story, self.lexicons, answered, None
            ):
                if value == "yes" and spans and item_id not in {i for i, _, _ in out}:
                    out.append((item_id, int(spans[0][0]), int(spans[-1][1])))
        return out

    def _reply_retold_flags(
        self, loaded: Loaded, dept: str, text: str, pack: Any, denied: Any
    ) -> list[tuple[str, int, int]]:
        """The red flags of :meth:`_reply_retold` read with the department's signed alert rows only
        (``match_alerts`` and ``alert_fact_from_narrative``, as the story and the RED-core reply are read; a
        cue said in a denied clause tells nothing); breathlessness at rest said only of the night is no rest
        symptom now (as :meth:`red_flag_items`)."""
        entry = self.s.decision.get(dept)
        if entry is None:
            return []
        pediatric = bool(_PEDIATRIC.search(fold(dept))) or proxy_story(text)
        awake: list[str] | None = None
        out: list[tuple[str, int, int]] = []
        for item_id in match_alerts(entry[0], text):
            item = pack.items.get(item_id)
            if item is None or not item.red_flag or item.kind != "yes_no" or not denied(item_id):
                continue
            if item_id in AT_REST_NOW_ITEMS:
                awake = awake_clauses(text) if awake is None else awake
                if not any(item_id in match_alerts(entry[0], c) for c in awake):
                    continue
            cues, rows = alert_cues(entry[0], item_id), alert_rows(entry[0], item_id)
            found = alert_fact_from_narrative(text, item_id, cues, pediatric, rows=rows)
            if found is not None:
                out.append((item_id, found[2], found[3]))
        return out

    @staticmethod
    def _retold_facts(text: str, retold: list[tuple[str, int, int]], ref: str) -> list[dict[str, Any]]:
        """The reply facts of :meth:`_reply_retold_flags`: a told "yes" with ``flag_check`` and ``retold``."""
        return [
            {
                "fact_id": str(uuid7()),
                "item_id": item_id,
                "value": "yes",
                "spans": [{"start": max(0, start), "end": min(len(text), end)}],
                "source_text_ref": ref,
                "run_id": None,
                "filled_by": "reply_text",
                "flag_check": True,
                "retold": True,
            }
            for item_id, start, end in retold
        ]

    async def _append_retold(
        self,
        db: AsyncSession,
        loaded: Loaded,
        answered: str,
        text: str,
        mode: str,
        retold: list[tuple[str, int, int]],
        ref: str,
    ) -> None:
        """The ``facts_extracted`` event of a reply whose only facts are re-told items."""
        payload: dict[str, Any] = {
            "run_id": None,
            "facts": self._retold_facts(text, retold, ref),
            "yellow_review": [],
            "skipped": None,
            "origin": "reply",
            "reply_to": answered,
            "text_ref": ref,
            "source": "voice" if mode == "voice" else "typed",
        }
        await self.append(db, loaded, "facts_extracted", payload)

    def _opened_by_reply(
        self, loaded: Loaded, dept: str, facts: list[dict[str, Any]], have: set[str]
    ) -> set[str]:
        """Sim review r21 C16: items (not in ``have``) whose module a trigger opens over the confirmed
        answers, the pending told facts and this reply's own ``facts`` (planning only, P2)."""
        if not facts:
            return set()
        try:
            pack = self.s.registry.pack(dept)
        except (AttributeError, KeyError, TypeError, ValueError):  # test doubles without a compiled pack
            return set()
        values: dict[str, Any] = {
            str(f.get("item_id")): f.get("value")
            for f in to_plain(get(loaded.state, "pending_confirmations")) or []
            if isinstance(f, Mapping)
        }
        values |= {f["item_id"]: f["value"] for f in facts if isinstance(f.get("item_id"), str)}
        values |= {
            k: (v.get("value") if isinstance(v, Mapping) else v)
            for k, v in (to_plain(get(loaded.state, "answers")) or {}).items()
        }
        modules, items = active_modules(pack, values)
        opened = {i for i, item in pack.items.items() if item.module in modules} | set(items)
        return opened - have

    async def _reply_rules(
        self,
        db: AsyncSession,
        loaded: Loaded,
        dept: str,
        answered: str,
        text: str,
        specs: list[dict[str, Any]],
        facts: list[dict[str, Any]],
        ref: str,
    ) -> list[dict[str, Any]]:
        """Sim review r8 F10: what a reply volunteers for other items, read by the story's own rules
        (cue fill and medicine reader, ``reply_facts_from_text``) whether or not the model read the
        reply: "ama baba şeker hasta" → family history, "kilo gitmek" → weight loss. Only items of
        ``specs`` (active, not answered, skipped, told, asked or a red flag), never over a model fact;
        pending told facts for the end check (P2), in the reply's own event (P15). Free text is
        vaulted (no PHI in the log). No model run."""
        validate = getattr(self.s.engine, "validate_answer", None)
        taken = {f.get("item_id") for f in facts}
        story = await self.narrative_text(db, loaded)
        pediatric = bool(_PEDIATRIC.search(fold(dept))) or proxy_story(story)
        answers = to_plain(get(loaded.state, "answers")) or {}
        took = answers.get(answered)
        # Finding 12 (C-MED ruling (c)): a reply stating a pregnancy answered "no" ("Hamileyim, 26 hafta")
        # puts the pregnancy once again as a check; the week it tells is read too (its told check follows).
        # C-MED (gate of e712bc1ff): a later statement, and one while the question is outside its gate
        # (never asked), keep their words for staff; a relative's reply speaks of the patient.
        stated_before = any(
            f.get("item_id") == _PREGNANCY_ITEM and f.get("told_part") == "restated" for f in facts
        )
        restated = self._pregnancy_statement(loaded, answers, taken, text, stated_before)
        if restated == _STATED_LATER_ITEM and (answers.get(_PREGNANCY_ITEM) or {}).get("value") == "no":
            have = {c["item_id"] for c in specs}
            specs = [
                *specs,
                *(
                    c
                    for c in catalogue(self.s.registry, dept, [])
                    if c["item_id"] == _GESTATION_ITEM
                    and c["item_id"] not in have
                    and c["item_id"] not in answers
                ),
            ]
        found = reply_facts_from_text(
            text,
            [c for c in specs if c["item_id"] not in taken],
            pediatric,
            story,
            self.lexicons,
            answered,
            took.get("value") if isinstance(took, dict) else None,
        )
        found += self._occasional_note(loaded, dept, answered, text, taken, pediatric)
        specs = [
            *specs,
            *(c for c in catalogue(self.s.registry, dept, []) if c["item_id"] in {i for i, _, _ in found}),
        ]
        out = []
        for item_id, value, spans in found:
            if callable(validate) and not validate(loaded.state, item_id, value):
                continue
            if (
                list_capture.list_kind(item_id) == "medicines"
                and isinstance(value, str)
                and ability_only(value, self.lexicons)
            ):
                continue  # sim review r21 C7: "kullanabiliyorum" (I can use my arm) is no medicine
            if isinstance(value, str) and (by := {c["item_id"]: c for c in specs}.get(item_id)):
                if by.get("kind") == "free_text":
                    value = await self.s.vault.put_text(db, loaded.session_id, "answer_text", value)
            out.append(
                {
                    "fact_id": str(uuid7()),
                    "item_id": item_id,
                    "value": value,
                    "spans": [{"start": a, "end": b} for a, b in spans],
                    "source_text_ref": ref,
                    "run_id": None,
                    "filled_by": "reply_text",
                }
            )
        out += await self._told_medicines(db, loaded, dept, answered, text, [*facts, *out], ref, pediatric)
        if restated == _TOLD_PREGNANCY:
            out.append(
                {
                    "fact_id": str(uuid7()),
                    "item_id": _PREGNANCY_ITEM,
                    "value": "yes",
                    "spans": [{"start": 0, "end": len(text)}],
                    "source_text_ref": ref,
                    "run_id": None,
                    "filled_by": "reply_text",
                }
            )
        elif restated is not None:
            words = await self._joined_statements(db, loaded, answers.get(restated), text.strip())
            out.append(
                {
                    "fact_id": str(uuid7()),
                    "item_id": _PREGNANCY_ITEM,
                    "value": "yes",
                    "spans": [{"start": 0, "end": len(text)}],
                    "source_text_ref": ref,
                    "run_id": None,
                    "filled_by": "reply_text",
                    "told_part": "restated",
                    "related": [{"item_id": restated, "value": words}],
                }
            )
        return out

    def _pregnancy_statement(
        self, loaded: Loaded, answers: dict[str, Any], taken: set[Any], text: str, stated_before: bool = False
    ) -> str | None:
        """Finding 12: the staff item a reply's pregnancy statement goes to, or None.
        ``pregnancy_stated_later`` when the pregnancy was answered "no" or stated before (the engine puts the
        check once, then keeps the words only). Owner rulings of 2026-12-26: in a man's session
        ``pregnancy_stated_outside`` for his own statement only (C-MED F-b: never "eşim hamile"), which opens
        nothing; a woman outside the question's age gate (15, 70) tells it as a plain fact
        (:data:`_TOLD_PREGNANCY`), which opens the obstetric red flags at any age. Never over a fact of the
        same reply; for a woman never another person's pregnancy (:func:`pregnancy_stated_now`; a relative
        speaks of the patient)."""
        if is_male(answers):
            # C-MED F-b: his own statement only (a relative's reply: one that speaks of the patient). Once
            # only: the reply is read again for the items it opens, and once the engine kept his staff line a
            # second read wrote it twice; a model's pregnancy fact (refused for a man) never stops it.
            if stated_before:
                return None
            proxy = get(loaded.state, "informant") == "proxy"
            return _STATED_OUTSIDE_ITEM if pregnancy_stated_now(text, proxy=proxy) else None
        if _PREGNANCY_ITEM in taken:
            return None
        if not pregnancy_stated_now(text, proxy=get(loaded.state, "informant") == "proxy"):
            return None
        if (answers.get(_PREGNANCY_ITEM) or {}).get("value") == "no" or _STATED_LATER_ITEM in answers:
            return _STATED_LATER_ITEM
        active = set(to_plain(get(loaded.state, "active_items")) or [])
        skipped = set(to_plain(get(loaded.state, "skipped")) or [])
        if (
            _PREGNANCY_ITEM not in answers
            and _PREGNANCY_ITEM not in active
            and _PREGNANCY_ITEM not in skipped
        ):
            return _TOLD_PREGNANCY
        return None

    async def _joined_statements(self, db: AsyncSession, loaded: Loaded, earlier: Any, words: str) -> str:
        """C-MED (gate of e712bc1ff): the staff line holds every statement of the visit, in order: the first
        alone, then «1. kez: "…"; 2. kez: "…"» (a later one can tell a new week or «ikiz»). Vaulted."""
        before = earlier.get("value") if isinstance(earlier, dict) else None
        old = await self.s.vault.resolve_refs(db, before) if isinstance(before, str) and before else None
        if isinstance(old, str) and old.strip():
            n = old.count(' kez: "')
            joined = f'{old}; {n + 1}. kez: "{words}"' if n else f'1. kez: "{old}"; 2. kez: "{words}"'
        else:
            joined = words
        return await self.s.vault.put_text(db, loaded.session_id, "answer_text", joined)

    async def _told_medicines(
        self,
        db: AsyncSession,
        loaded: Loaded,
        dept: str,
        answered: str,
        text: str,
        taken: list[dict[str, Any]],
        ref: str,
        pediatric: bool,
    ) -> list[dict[str, Any]]:
        """Sim review r12 M4: a medicine a reply to any other question names ("simdi yok. ha aklima
        geldi, tansiyon hapinin adi belok, sabah bir tane iciyrum" → Beloc; ``medicine_names_from_reply``:
        the signed lexicon, exact or ``ok``, never a guess) joins the free-text medicine list as a
        pending told fact (P2): the whole list, the answer's (or the told list's) text and the new
        names. Over an answered list it is an addition (``Fact.appends``: confirmed, it replaces the
        answer; rejected, the answer stands); over a told list it replaces that told fact
        (``Fact.replaces``); with no list yet it is the told list, while the list item is active.
        Never on a reply to the medicine or allergy questions (their own lists are read there), never
        when this reply already told the list. No model run."""
        if self.lexicons is None or answered in (MEDICINES_ITEM, ALLERGY_ITEM, ALLERGY_LIST_ITEM):
            return []
        if is_medicine_item(answered):
            return []
        lists = [
            c
            for c in catalogue(self.s.registry, dept, [])
            if c.get("kind") == "free_text" and is_medicine_item(c["item_id"], [str(c.get("label_tr") or "")])
        ]
        if not lists:
            return []
        item_id = str(lists[0]["item_id"])
        if any(f.get("item_id") == item_id for f in taken):
            return []
        names = medicine_names_from_reply(text, self.lexicons, pediatric)
        if not names:
            return []
        state = loaded.state
        answer = (to_plain(get(state, "answers")) or {}).get(item_id)
        told = [
            f
            for f in to_plain(get(state, "pending_confirmations")) or []
            if isinstance(f, Mapping) and f.get("item_id") == item_id
        ]
        flag: dict[str, Any] = {}
        answered_text = answer.get("value") if isinstance(answer, Mapping) else None
        if isinstance(answered_text, str) and answered_text != "unknown":
            before, flag = answered_text, {"appends": True}
        elif told and isinstance(told[-1].get("value"), str):
            before, flag = told[-1]["value"], {"replaces": True}
        elif item_id in set(to_plain(get(state, "active_items")) or []) and item_id not in set(
            to_plain(get(state, "skipped")) or []
        ):
            before = ""
        else:
            return []
        said = await self.s.vault.resolve_refs(db, before)
        if not isinstance(said, str):
            return []
        known = {e.name for e in parse_medicines(said, self.lexicons) if e.name}
        new = [n for n in names if n not in known and fold(n) not in fold(said)]
        if not new:
            return []
        value = ", ".join([said.strip(), *new]) if said.strip() else ", ".join(new)
        validate = getattr(self.s.engine, "validate_answer", None)
        if callable(validate) and not validate(state, item_id, value):
            return []
        return [
            {
                "fact_id": str(uuid7()),
                "item_id": item_id,
                "value": await self.s.vault.put_text(db, loaded.session_id, "answer_text", value),
                "spans": [{"start": 0, "end": len(text)}],
                "source_text_ref": ref,
                "run_id": None,
                "filled_by": "reply_text",
                **flag,
            }
        ]

    def _occasional_note(
        self, loaded: Loaded, dept: str, answered: str, text: str, taken: set[Any], pediatric: bool
    ) -> list[tuple[str, Any, list[tuple[int, int]]]]:
        """Sim review r9 M7: a "no" to the regular-medicine question because the medicine is taken only
        now and then ("ağrı kesici içiyom arada") keeps the medicine for staff, as the told list's note
        "Ara sıra: ağrı kesici" (a painkiller may be an NSAID). Pending, checked at the end (P2); the
        list item is not asked (the regular-use answer is no)."""
        if answered != MEDICINES_ITEM:
            return []
        answer = (to_plain(get(loaded.state, "answers")) or {}).get(MEDICINES_ITEM) or {}
        if not isinstance(answer, dict) or answer.get("value") != "no":
            return []
        state = loaded.state
        waiting = {str(f.get("item_id")) for f in to_plain(get(state, "pending_confirmations")) or []}
        done = set(to_plain(get(state, "answers")) or {}) | set(to_plain(get(state, "skipped")) or [])
        lists = [
            c
            for c in catalogue(self.s.registry, dept, [])
            if c.get("kind") == "free_text"
            and is_medicine_item(c["item_id"], [str(c.get("label_tr") or "")])
            and c["item_id"] not in taken | waiting | done
        ]
        if not lists:
            return []
        found = medicine_facts_from_narrative(text, lists, pediatric, self.lexicons)
        kept = [
            (i, v, spans)
            for i, v, spans in found
            if isinstance(v, str) and v.startswith(f"{OCCASIONAL_NOTE}:")
        ]
        # Sim review r14 M9: "yok sadece agri kesici iciyom bas icin": the medicine said after the no.
        return kept or medicine_note_after_no(text, lists, pediatric, self.lexicons)

    def _plausible(self, loaded: Loaded, dept: str, facts: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Sim review r9 M5: a told body weight an adult cannot have (under 25 kg; the age answered or
        told, else the department) is left out, whoever offered it. Deterministic, before the event
        is written (P15)."""
        if not any(f.get("item_id") == WEIGHT_ITEM for f in facts):
            return facts
        answers = to_plain(get(loaded.state, "answers")) or {}
        age = (answers.get(AGE_ITEM) or {}).get("value") if isinstance(answers.get(AGE_ITEM), dict) else None
        if age is None:
            told = [
                f.get("value")
                for f in [*(to_plain(get(loaded.state, "pending_confirmations")) or []), *facts]
                if isinstance(f, dict) and f.get("item_id") == AGE_ITEM
            ]
            age = told[0] if told else None
        pediatric = bool(_PEDIATRIC.search(fold(dept)))
        return [
            f
            for f in facts
            if f.get("item_id") != WEIGHT_ITEM or weight_plausible(f.get("value"), age, pediatric)
        ]

    def _in_answer_scope(
        self,
        loaded: Loaded,
        dept: str,
        answered: str,
        text: str,
        facts: list[dict[str, Any]],
        by_id: Mapping[str, dict[str, Any]],
    ) -> list[dict[str, Any]]:
        """Sim review round 3, M1: a fact taken from the reply to one question fills only an item
        related to the one asked (the same pack module) or one the reply names by its own terms
        (``item_vocab``); an "unknown" (or a "Bilmiyorum" option) needs the item named; a number the
        asked number item reads ("bir yetmiş beş" → 175 cm) is never a second unit-bearing item
        (``item_mentions.reply_fact_drop``). Deterministic over the reply's words (P15)."""
        try:
            current: ItemTerms | None = item_terms_of(self.item_spec(loaded, answered))
        except SafeError:
            current = None
        modules = self.pack_modules(dept)
        module = modules.get(answered)
        kept: list[dict[str, Any]] = []
        for f in facts:
            spec = by_id.get(f["item_id"])
            if spec is None:
                continue
            related = module is not None and modules.get(f["item_id"]) == module
            reason = reply_fact_drop(item_terms_of(spec), f["value"], text, current, related)
            if reason is None:
                kept.append(f)
            else:
                REPLY_FACTS_DROPPED.labels(reason=reason).inc()
        return kept

    def pack_modules(self, department: str) -> dict[str, str | None]:
        """``{item_id: module}`` of the department's compiled pack (empty without one)."""
        try:
            pack = self.s.registry.pack(department)  # type: ignore[attr-defined]
        except KeyError:
            return {}
        items = getattr(pack, "items", None)
        if not isinstance(items, Mapping):
            return {}
        return {i: getattr(it, "module", None) for i, it in items.items()}

    async def _accept_facts(
        self,
        db: AsyncSession,
        session_id: uuid.UUID,
        body: dict[str, Any],
        catalogue: list[str],
        source_ref: str,
        run_id: str,
        text: str = "",
        specs: list[dict[str, Any]] | None = None,
    ) -> tuple[list[dict[str, Any]], list[str], bool]:
        allowed = set(catalogue)
        by_id = {c["item_id"]: c for c in specs or []}
        raw = body.get("facts")
        valid = isinstance(raw, list)
        facts: list[dict[str, Any]] = []
        for f in raw if isinstance(raw, list) else []:
            if not isinstance(f, dict) or f.get("item_id") not in allowed:
                valid = False
                continue
            spans = [
                {"start": int(s["start"]), "end": int(s["end"])}
                for s in f.get("spans") or []
                if isinstance(s, dict) and isinstance(s.get("start"), int) and isinstance(s.get("end"), int)
            ]
            value = f.get("value")
            value_tr = str(f.get("value_tr") or "")
            spec = by_id.get(f["item_id"]) or {}
            if (
                isinstance(value, str)
                and text
                and spec.get("kind") == "free_text"
                and not f.get("original_language")
                and is_medicine_item(str(f["item_id"]), [spec.get("label_tr") or ""])
            ):
                # Sim review round 3, m3: the drugs of every medicine clause of the turn, never only
                # the clause the model quoted ("aspirin, ağrı kesici" without the metformin).
                merged, added = merge_medicine_text(
                    value, text, [(s["start"], s["end"]) for s in spans], lexicon=self.lexicons
                )
                if added:
                    value = value_tr = merged
                    spans += [{"start": a, "end": b} for a, b in added]
            display: dict[str, Any] = {
                "label_tr": str(f.get("label_tr") or ""),
                "value_tr": value_tr,
                "confirm_explicitly": bool(f.get("confirm_explicitly", False)),
            }
            if f.get("original_language"):
                # Free text from a non-Turkish narrative: the patient's own words, with the Turkish
                # machine translation kept alongside and flagged.
                display |= {
                    "value_original": str(f.get("value_original") or ""),
                    "original_language": str(f["original_language"]),
                    "value_machine_translated": bool(f.get("value_machine_translated", False)),
                }
            display_ref = text_ref(await self.s.vault.put(db, session_id, "fact_display", display))
            facts.append(
                {
                    "fact_id": str(uuid7()),
                    "item_id": f["item_id"],
                    "value": value,
                    "spans": spans,
                    "source_text_ref": source_ref,
                    "display_ref": display_ref,
                    "run_id": run_id,
                }
            )
        yellow_raw = body.get("yellow_review_candidates") or []
        yellow: list[Any] = []
        for y in yellow_raw:
            if isinstance(y, str) and y in allowed:
                yellow.append(y)
            elif isinstance(y, dict) and y.get("item_id") in allowed:
                yellow.append({"item_id": y["item_id"]})
        return facts, yellow, valid

    def plan_inputs(
        self, loaded: Loaded, dept: str
    ) -> tuple[list[dict[str, Any]], list[str], dict[str, Any]]:
        """What the planner is asked (``/internal/plan``): the department's other items, the planned ones
        and the triage level; signed labels and codes only, never the patient's words."""
        planned = [str(i) for i in get(loaded.state, "active_items") or eligible_ids(loaded.state)]
        # Issue #424: the planner adds only questions of the told complaint's modules (those of the told
        # items, or that a trigger on a told item opens), never another complaint's; nothing told with a
        # module: nothing to plan around, no call. Without a compiled pack, the whole catalogue.
        pack = self.compiled_pack(loaded)
        told = flow_order.told_items(loaded.state) if pack is not None else frozenset()
        scope = flow_order.plan_scope(pack, told) if pack is not None else None
        specs = [
            c
            for c in catalogue(self.s.registry, dept, [])
            if c["item_id"] not in planned
            and not c.get("derived_from")
            and (scope is None or c["item_id"] in scope)
        ]
        context: dict[str, Any] = {"department": dept, "triage_level": triage_of(loaded.state)["level"]}
        if scope is not None:
            context["told_items"] = sorted(told)
        return specs, planned, context

    async def _plan(self, db: AsyncSession, loaded: Loaded, dept: str) -> None:
        if not await self.ai_allowed(db, loaded.session_id, "planner"):
            return
        specs, planned, context = self.plan_inputs(loaded, dept)
        if not specs:
            logger.info("planner_out_of_scope session_id=%s", loaded.session_id)
            return
        budget = self._model_budget(loaded)
        task = asyncio.ensure_future(self.s.inference.plan(loaded.session_id, dept, specs, planned, context))
        done, _ = await asyncio.wait({task}, timeout=None if budget is None else max(0.0, budget))
        if not done:
            # Site P0 2026-12-22: the request's model budget is spent (the story's reading took it): the
            # planner only adds questions, so it is left out and the booth gets its answer in time.
            task.cancel()
            task.add_done_callback(_quiet)
            logger.warning("planner_deadline session_id=%s", loaded.session_id)
            OPTIONAL_STEP_FAILED.labels(step="planner_deadline").inc()
            return
        res = task.result()
        await self._merge_plan(db, loaded, res)

    async def _merge_plan(self, db: AsyncSession, loaded: Loaded, res: LaneResult) -> None:
        """The planner's answer on the log: the items it adds that the engine accepts (only additions)."""
        add = [a for a in (res.body or {}).get("add_items") or [] if isinstance(a, str)]
        if not res.ok:
            await self.medlog_lane(db, loaded, res, False, None)
            return
        merged = self.s.engine.merge_plan(loaded.state, add)
        accepted = [a for a in (merged if isinstance(merged, list | tuple) else add) if isinstance(a, str)]
        accepted = [a for a in accepted if a in add]
        # Issue #424: only the told complaint's modules are kept (a plan made ahead too).
        pack = self.compiled_pack(loaded)
        if pack is not None:
            accepted = flow_order.keep_in_scope(
                accepted, flow_order.plan_scope(pack, flow_order.told_items(loaded.state))
            )
        await self.medlog_lane(
            db, loaded, res, len(accepted) == len(add), "items:" + ",".join(sorted(accepted))
        )
        if len(accepted) != len(add):
            await self.medlog_judge(
                db, loaded, res.run_id, "planner", "partial", f"accepted:{len(accepted)}/{len(add)}"
            )
        if accepted:
            await self.append(db, loaded, "plan_merged", {"run_id": str(res.run_id), "added": accepted})

    async def confirm(
        self, db: AsyncSession, session_id: uuid.UUID, decisions: list[dict[str, Any]]
    ) -> dict[str, Any]:
        """The end check: every decision of the batch whose words the booth can read is recorded; an
        edit it cannot read leaves only that fact pending (``edit_results`` status
        ``needs_clarification``), never the whole batch (sim review round 2, R2-M1)."""
        loaded = await self.load_open(db, session_id)
        await self.require_scope(db, session_id, consent.HEALTH_DATA)
        pending = {f.get("fact_id"): f for f in to_plain(get(loaded.state, "pending_confirmations")) or []}
        if any(d["fact_id"] not in pending for d in decisions):
            raise conflict("unknown_fact")
        before = triage_of(loaded.state), get(loaded.state, "screen")
        # Every edit is read first: a typed value that does not fit fails the call naming its fact
        # (nothing of the batch is written); words that cannot be read hold only their own fact.
        payloads: list[tuple[dict[str, Any], dict[str, Any]]] = []
        results: list[dict[str, Any]] = []
        for d in decisions:
            payload: dict[str, Any] = {"fact_id": d["fact_id"], "decision": d["decision"]}
            if d["decision"] == "edit":
                edit = await self.fact_edit(db, loaded, pending[d["fact_id"]], d.get("value") or {})
                results.append(edit.result)
                if edit.value is None:
                    continue
                payload["value"] = edit.value
                if edit.related:
                    payload["related"] = edit.related
                if edit.note is not None:
                    payload["note"] = await self.s.vault.put_text(db, session_id, "edit_note", edit.note)
            if d["decision"] in ("confirm", "edit"):
                payload |= await self._decided_list(db, loaded, pending[d["fact_id"]], d)
                markers = await self._decided_markers(db, loaded, pending[d["fact_id"]], d)
                if markers:
                    payload["related"] = [*(payload.get("related") or []), *markers]
            payloads.append((d, payload))
        for d in decisions:
            # Sim review r18 M9: an edit naming another item's term ("bulantı" on "Baş ağrısıyla kusma")
            # records that item as told, a pending check like any reply's (never lost to the note). Read
            # before the batch is decided: no new fact is taken once the end check has begun.
            fact = pending[d["fact_id"]]
            said = (d.get("value") or {}).get("text") if d["decision"] == "edit" else None
            if isinstance(said, str) and list_capture.list_kind(str(fact.get("item_id"))) is None:
                if self.item_spec(loaded, fact.get("item_id")).get("kind") != "free_text":
                    await self._reply_facts(
                        db, loaded, str(fact.get("item_id")), said, "typed", any_item=True, edit=True
                    )
                elif fact.get("item_id") == COMPLAINT_ITEM:
                    # Sim review r23 m8 (P7: "… 3 kilo aldım" added to the complaint, "Kısa sürede kilo
                    # alma" left "Sorulmadı"): the words an edit adds to the complaint are read like a
                    # reply's, as pending told facts (P2); the words it kept were read in the story.
                    before_words = await self.s.vault.resolve_refs(db, fact.get("value"))
                    added = added_words(said, before_words if isinstance(before_words, str) else "")
                    if added:
                        await self._reply_facts(
                            db, loaded, COMPLAINT_ITEM, added, "typed", any_item=True, edit=True
                        )
        for d, payload in payloads:
            await self.append(db, loaded, "fact_decided", payload)
            fact_run = pending[d["fact_id"]].get("run_id") or self._fact_run(loaded, d["fact_id"])
            if fact_run and d["decision"] in ("reject", "edit"):
                stage = "contradicted" if d["decision"] == "reject" else "partial"
                await self.medlog_judge(
                    db,
                    loaded,
                    uuid.UUID(fact_run),
                    "extraction",
                    stage,
                    f"fact:{d['fact_id']}:{d['decision']}",
                )
        # Sim review r14 M4: a told pain gate rejected or changed away from "yes" at the end check takes
        # back what its module alone opened ("Ağrının sıklığı", "Ağrının niteliği" never stay beside it).
        for d, payload in payloads:
            fact = pending[d["fact_id"]]
            gate = str(fact.get("item_id"))
            changed = d["decision"] == "reject" or (d["decision"] == "edit" and payload.get("value") != "yes")
            if gate in PAIN_GATES and fact.get("value") == "yes" and changed:
                reason = "gate_rejected" if d["decision"] == "reject" else "gate_changed"
                await self.retract_after_gate(db, loaded, gate, reason)
        state = await self.finish(db, loaded, *before)
        return {**state, "edit_results": results}

    async def _decided_list(
        self, db: AsyncSession, loaded: Loaded, fact: dict[str, Any], decision: dict[str, Any]
    ) -> dict[str, Any]:
        """Sim review r10 C3: a told medicine, allergy or condition list the patient confirmed or edited
        at the end check is read with the same lexicon as an answer (``_list_payload``), so staff get its
        entries and the "Doktor dikkatine" checks. An edit's own entries (``value.entries``, as on
        ``POST /answers``) are taken like an answer's; else the server's reading, "unconfirmed"."""
        item_id = str(fact.get("item_id"))
        if list_capture.list_kind(item_id) is None:
            return {}
        body = decision.get("value") if isinstance(decision.get("value"), dict) else {}
        if decision["decision"] == "edit":
            words = self._edit_words(body)
        else:
            told = await self.s.vault.resolve_refs(db, fact.get("value"))
            words = told if isinstance(told, str) else ""
        raw = body.get("entries") if decision["decision"] == "edit" else None
        entries = None
        if raw is not None:
            try:
                entries = [e.model_dump() for e in _ENTRIES.validate_python(raw)]
            except ValidationError:
                raise invalid("invalid_answer") from None
        # Sim review r14 M8: a name the patient hedged in the answer ("belok galiba") stays hedged when
        # the end check confirms the list it is in.
        prior = (await staff_view.stored_list_entries(self, db, loaded)).get(item_id)
        hedged = [str(e["name"]) for e in (prior[1] if prior else []) if e.get("uncertain") and e.get("name")]
        return await self._list_payload(db, loaded, item_id, words, entries, None, hedged)

    async def _decided_markers(
        self, db: AsyncSession, loaded: Loaded, fact: dict[str, Any], decision: dict[str, Any]
    ) -> list[dict[str, Any]]:
        """Pack revision 16 (sign-off item 13, sim review r18 C6): a told medicine or allergy list the
        patient confirmed (or edited) at the end check sets the same staff-only markers as an answer
        (``context_markers``: ``on_blood_thinner``, ``allergy_group_clash``), read from the confirmed
        words; never from a list the patient rejected."""
        item_id = str(fact.get("item_id"))
        if item_id not in ("medicine_list", "allergy_list"):
            return []
        if decision["decision"] == "edit":
            body = decision.get("value") if isinstance(decision.get("value"), dict) else {}
            words: Any = self._edit_words(body)
        else:
            words = await self.s.vault.resolve_refs(db, fact.get("value"))
        return await self.context_markers(db, loaded, item_id, words if isinstance(words, str) else None)

    def item_spec(self, loaded: Loaded, item_id: Any) -> dict[str, Any]:
        dept = department_code(loaded.state)
        for spec in catalogue(self.s.registry, dept, []) if dept else []:
            if spec["item_id"] == item_id:
                return {
                    **spec,
                    "allow_unknown": spec.get("allow_unknown", True),
                    **self.item_bounds(dept, item_id),
                }
        raise invalid("invalid_answer")

    def item_bounds(self, dept: str | None, item_id: Any) -> dict[str, Any]:
        """The item's signed ``min`` / ``max`` (owner report 2026-12: a number outside them is refused
        on every path); empty when the registry exposes no compiled pack."""
        try:
            item = self.s.registry.pack(dept).items[item_id]  # type: ignore[attr-defined]
        except (AttributeError, KeyError, TypeError):
            return {}
        return {k: v for k in ("min", "max") if (v := getattr(item, k, None)) is not None}

    async def fact_edit(
        self, db: AsyncSession, loaded: Loaded, fact: dict[str, Any], body: dict[str, Any]
    ) -> FactEdit:
        """An end-check edit → the engine's typed value, the derived values its words state, the
        note to keep and the per-fact result for the booth. ``{"value": typed}`` that does not fit:
        422 ``edit_not_understood`` naming the fact. ``{"text": ...}`` is read like an answer (the
        deterministic reader, no model, ``read_edit``); words it cannot read give the result
        ``needs_clarification`` and no value."""
        item_id = fact.get("item_id")
        spec = self.item_spec(loaded, item_id)
        result: dict[str, Any] = {
            "fact_id": str(fact.get("fact_id")),
            "item_id": str(item_id),
            "status": "needs_clarification",
            "value": None,
            "value_tr": None,
            "unmatched": [],
            "noted": False,
        }
        text = body.get("text") if "value" not in body else None
        if "value" in body or not isinstance(text, str):
            try:
                value = await self.typed_edit_value(db, loaded.session_id, spec, body)
            except SafeError as exc:
                if exc.code != "invalid_answer":
                    raise
                raise SafeError(
                    "edit_not_understood",
                    "Düzeltmeniz anlaşılamadı. Lütfen seçeneklerden birini seçin ya da farklı yazın.",
                    status_code=422,
                    ids={"fact_id": str(fact.get("fact_id")), "item_id": str(item_id)},
                ) from None
            typed = body.get("value")
            result |= {"status": "applied", "value": typed, "value_tr": self.shown(spec, typed)}
            return FactEdit(value, [], None, result)
        reading = self.read_edit(loaded, spec, fact.get("value"), text)
        result["unmatched"] = list(reading.unmatched)
        if reading.value is None:
            return FactEdit(None, [], None, result)
        if list_capture.list_kind(str(item_id)) == "medicines" and isinstance(reading.value, str):
            # Sim review r14 m7: the edit's words through the medicine reader ("bi kere de majesik
            # ictim" → "Majezik"): the names the reader takes, as the lexicon writes them.
            reading = replace(reading, value=lexicon_named_text(reading.value, self.lexicons))
        value = await self._validate_answer(db, loaded.session_id, spec, reading.value, False)
        related = self.derived_values(loaded, str(item_id), {}, value, text)
        note = text if reading.noted else None
        # Sim review r7 (R7-M6): words that read as the value the fact already held change nothing; the
        # words are kept (``noted``), the status says so.
        told_related = {
            (str(r.get("item_id")), repr(r.get("value")))
            for r in fact.get("related") or []
            if isinstance(r, dict)
        }
        unchanged = reading.value == fact.get("value") and all(
            (str(r["item_id"]), repr(r["value"])) in told_related for r in related
        )
        # Sim review r8 F16: the result reads as the summary will ("3 gün önce", not the bucket "Birkaç
        # gün önce"); an edit whose words state derived values (the amount) changed the record.
        shown = self.shown(spec, reading.value)
        if shown is not None and related:
            stated = {str(item_id): {"value": value}} | {
                str(r["item_id"]): {"value": r["value"]} for r in related
            }
            shown = composed_value(str(item_id), shown, stated, "tr")
        result |= {
            # Sim review r15 M2 (a): "noted" only when words were kept; the same value said again with
            # nothing more is applied as it stands.
            "status": "noted" if unchanged and note is not None else "applied",
            "value": reading.value,
            "value_tr": shown,
            "noted": note is not None,
        }
        return FactEdit(value, related, note, result)

    @staticmethod
    def shown(spec: dict[str, Any], value: Any) -> str | None:
        """An edit's value as the booth reads it back ("Şöyle anladım: …"), in Turkish."""
        return render_value(spec, {"language": "tr"}, value)

    def read_edit(self, loaded: Loaded, spec: dict[str, Any], previous: Any, text: str) -> EditReading:
        """The patient's typed words on an end-check fact → a value of the item's kind, or None.

        Exact option or yes/no words (and "bilmiyorum") first. Then, by kind (sim review round 2,
        R2-M1): a multi choice adds to the fact's ``previous`` options unless a removal word is said,
        and reports the words no option explains (kept as a note); a yes/no is read by
        ``understand`` only (never the keyword "no"), or "yes" with a note when it abstains and the
        words hold the item's term; other kinds take ``understand``'s single reading, then the
        keyword reading's. Free text is its standard written form. A coded reading (yes/no, single
        choice) whose words carry more than the code ("evet kirk senedur iciyrum") keeps them as a
        note (sim review round 3, M3)."""
        kind = spec.get("kind")
        if kind == "free_text":
            shown = self.list_text(str(spec.get("item_id")), self.display_text(loaded, text))
            return EditReading(shown if text.strip() else None)
        exact = text_to_value(spec, text)
        terms = self.reader_terms(loaded, spec)
        if kind == "multi_choice":
            if exact == "unknown" and value_fits(spec, exact):
                return EditReading(exact)
            choice = read_choice_edit(terms, previous, text)
            if choice.ambiguous:
                # Sim review r22 C8: one compound read as two new options ("kol bileği"): never committed;
                # the fact stays pending and is shown again as a check (``needs_clarification``).
                return EditReading(None, choice.unmatched)
            codes = choice.codes if choice.codes and value_fits(spec, choice.codes) else None
            if codes is None and value_fits(spec, exact):
                codes = exact
            if (
                codes is None
                and choice.unmatched
                and isinstance(previous, list)
                and value_fits(spec, previous)
            ):
                # Sim review r16 M9: words that name no option ("kırmızı" said of "Kırmızı ve kabarık" in
                # part) keep the fact as it was and go with it as the patient's note (status ``noted``),
                # never lost and never a coded option.
                return EditReading(list(previous), choice.unmatched, True)
            if codes and isinstance(previous, list) and set(codes) == set(previous) and text.strip():
                # Sim review r17 M1: words that map to the codes the fact already held ("Sızlama, bazen
                # zonklama" where "sızlama" is an alias of Diğer) change nothing: the fact stays as it was
                # and the patient's words are kept as the note (status ``noted``, never "applied").
                return EditReading(list(previous), choice.unmatched, True)
            # Sim review r15 M2 (c): "Babam şeker hastası" on the family item keeps whose illness it is.
            noted = bool(codes) and (bool(choice.unmatched) or choice.kin)
            return EditReading(codes, choice.unmatched, noted)
        if value_fits(spec, exact):
            return EditReading(exact)
        if kind in ("yes_no", "single_choice", "number", "scale") and says_not_known(text):
            # Sim review r18 M9: "bilmiyorum, doktor bişey demedi" on "Yüksek kolesterol: Hayır" is not
            # known, never the "Hayır" it replaces; a yes said with it ("bilmiyorum ama var galiba")
            # stays a yes (never weakened). The words are kept as the note.
            yes = kind == "yes_no" and read_yes_no_edit(terms, text).value == "yes"
            # A red flag told "yes" is never weakened to "unknown" here: the words are read as before.
            # C-MED ruling (b) on decision 218: the exertional chest pain follow-ups are protected alike.
            kept_yes = careful_spec(spec) and previous == "yes"
            if not yes and not kept_yes and value_fits(spec, "unknown"):
                return EditReading("unknown", (), yes_no_reply(text) != "unknown")
        if kind == "yes_no":
            # Sim review r23 C3: an abstained edit never leaves a red flag's "no" standing (unknown).
            yn = read_yes_no_edit(terms, text, previous)
            fits = yn.value is not None and value_fits(spec, yn.value)
            # Sim review round 3, M3: "evet zikzak ışıklar" is a yes with detail the code cannot hold.
            detail = fits and bool(edit_residue(terms, yn.value, text))
            return EditReading(yn.value if fits else None, (), fits and (yn.noted or detail))
        reading = understand(terms, text, lexicon=self.lexicons).candidates
        derived = any(c.related for c in reading)
        if kind in ("scale", "number"):
            return self.number_edit(spec, terms, text, reading)
        for values in ([c.value for c in reading], [c.value for c in interpret_answer(terms, text)]):
            if len(set(map(repr, values))) == 1 and value_fits(spec, values[0]):
                # "evet kirk senedur iciyrum" is ``current`` smoking, "haftada 3" ``weekly``: the same
                # code, and the words it cannot hold are kept as a note (sim review round 3, M3).
                coded = kind == "single_choice" and values[0] != "unknown"
                detail = coded and bool(edit_residue(terms, values[0], text, numbers_used=derived))
                return EditReading(values[0], (), detail)
        return EditReading(None)

    @staticmethod
    def number_edit(spec: dict[str, Any], terms: ItemTerms, text: str, reading: Sequence[Any]) -> EditReading:
        """Sim review r15 M2 (a, d): a scale or number edit in words. One number read: that number;
        several ("şu an 3, gece 7-8", "şimdi yok, merdivende olunca 6-7"): the reader's first (for a
        question about now, the number said for now), never a dead end. Words the number does not say
        (the night's 7-8, "merdivende olunca") are kept as a note, so the edit never reads "noted"
        without one; the peak said beside it is the derived value (``derived_values``)."""
        values = [c.value for c in reading if value_fits(spec, c.value)]
        if not values:
            values = [v for v in (c.value for c in interpret_answer(terms, text)) if value_fits(spec, v)]
        if not values:
            return EditReading(None)
        value = values[0]
        several = len(set(map(repr, values))) > 1
        residue = [w for w in edit_residue(terms, value, text, numbers_used=True) if not _UNIT_WORD.match(w)]
        return EditReading(value, (), several or bool(residue))

    async def typed_edit_value(
        self, db: AsyncSession, session_id: uuid.UUID, spec: dict[str, Any], body: dict[str, Any]
    ) -> Any:
        """``{"value": typed}`` or ``{"text": "..."}`` (what the patient typed) → the engine's typed
        value for the item kind: yes/no, an option code, a list of codes, a number or vaulted free text."""
        if "value" in body:
            raw = body["value"]
        elif isinstance(body.get("text"), str):
            text = body["text"]
            raw = text_to_value(spec, text)
        else:
            raise invalid("invalid_answer")
        return await self._validate_answer(db, session_id, spec, raw, False)

    @staticmethod
    def _fact_run(loaded: Loaded, fact_id: str) -> str | None:
        for e in loaded.events:
            if e.type == "facts_extracted":
                for f in e.payload.get("facts", []):
                    if f.get("fact_id") == fact_id:
                        # A fact filled without a model run (``run_id: null``) is never judged.
                        return f.get("run_id", e.payload.get("run_id"))
        return None

    async def answer(
        self,
        db: AsyncSession,
        session_id: uuid.UUID,
        item_id: str,
        value: Any,
        mode: str,
        client_ts: str,
        skipped: bool,
        text: str | None = None,
        entries: list[dict[str, Any]] | None = None,
        earlier_text: str | None = None,
        premise: bool = False,
    ) -> dict[str, Any]:
        """Record the answer to the presented question. ``text`` (the patient's own words, typed or
        transcribed; a free-text answer is its own text) may also fill other items it mentions.
        ``entries`` (list items): the medicines, allergies or conditions as the patient confirmed
        them, kept for staff (vault) with the lexicon version and match results (event).
        ``earlier_text``: the words of earlier replies to this question the reader could not read, read
        for not knowing (``unsure``, sim review r7 R7-M1) and, since sim review r12 M4, like the answer's
        own words for what they volunteer (pending told facts, a medicine named) and for the staff-only
        residue (vaulted); never the answer itself."""
        loaded = await self.load_open(db, session_id)
        await self.require_scope(db, session_id, consent.HEALTH_DATA)
        # Sim review r29 (R4): the patient's words are read and stored without contact details.
        text, earlier_text = (mask_contacts(t) if isinstance(t, str) else t for t in (text, earlier_text))
        if isinstance(value, str):
            value = mask_contacts(value)
        for e in loaded.events:
            if (
                e.type == "answer_recorded"
                and item_id in {e.payload.get("item_id"), e.payload.get("list_denied")}
                and e.payload.get("client_ts") == client_ts
            ):
                return await self.render_state(db, loaded)
        if mode == "voice":
            await self.require_scope(db, session_id, consent.VOICE)
        if closing_question.is_closing(item_id):
            # Owner decision 106: the closing question; never a clinical answer, never red.
            if not closing_question.due(self, loaded, get(loaded.state, "screen")):
                raise conflict("question_mismatch", "Bu soru şu an sorulmuyor.")
            before = triage_of(loaded.state), get(loaded.state, "screen")
            await closing_question.answer(self, db, loaded, value, text, skipped)
            return await self.finish(db, loaded, *before)  # the row is written again with the answer
        if premise_check.is_check(item_id) or premise_check.pending(loaded) is not None:
            # Owner decision 105: Vela's check of an earlier yes comes before anything else.
            before = triage_of(loaded.state), get(loaded.state, "screen")
            await premise_check.answer(self, db, loaded, item_id, value, mode, client_ts)
            return await self.finish(db, loaded, *before)
        if followups.is_followup(item_id) or followups.pending(loaded) is not None:
            # RB-41: the model-phrased follow-up on screen comes before the next signed question.
            before = triage_of(loaded.state), get(loaded.state, "screen")
            await followups.answer(self, db, loaded, item_id, value, text, mode, skipped)
            return await self.finish(db, loaded, *before)
        if get(loaded.state, "screen") not in ASKING_SCREENS or item_id not in {
            loaded.current_question(),
            loaded.outstanding_question(),
        }:
            raise conflict("question_mismatch", "Bu soru şu an sorulmuyor.")
        question = to_plain(get(loaded.state, "question")) or {"item_id": item_id}
        checked = await self.optional(
            db, loaded, "list_told_check", question, self.with_list_told, db, loaded, question
        )
        if (
            checked
            and checked.get("told_list")
            and not skipped
            and isinstance(value, str)
            and fold(value) == fold(str(checked["told"]["value"]))
        ):
            # Sim review r23 M8: "Evet" to the told-list check: the told words are the answer's own
            # (read like a typed list: its entries, the blood-thinner marker), never the "evet".
            text, entries = value, None
        if get(loaded.state, "screen") == "red_core":
            # Sim review r13 m2: the RED core's time limit passed while this question was open: the core
            # ends with ``time_limit`` (its closed reason, never null) and the answer is still kept.
            await self.end_red_core_if_due(db, loaded)
        if premise:
            return await self._premise_answer(db, loaded, item_id, question, mode, client_ts, text)
        parent = self._denied_list_parent(loaded, item_id, question, value, text, skipped)
        if parent is not None:
            return await self._list_denied_answer(db, loaded, item_id, parent, mode, client_ts, text, value)
        # A free-text answer is stored in its standard written form (display, read-back, summary); the
        # patient's verbatim words are kept as the quote (evidence).
        verbatim = value
        if question.get("kind") == "free_text" and isinstance(value, str) and not skipped:
            verbatim = text if isinstance(text, str) and text.strip() else value
            if item_id in RED_CORE_ONLY_ITEMS:
                # Pack revision 20 (sign-off item 6): the reply to the open closing question of the RED
                # core goes to the staff word for word: stored as said, never tidied or shortened.
                value = verbatim.strip()
            else:
                value = self.list_text(item_id, self.display_text(loaded, value))
        stored = await self._validate_answer(db, session_id, question, value, skipped)
        told_kept = (
            not skipped
            and stored == "unknown"
            and await self._told_injury_kept(db, loaded, item_id, text, earlier_text)
        )
        if told_kept:
            # Sim review r29 S1 (R29_TOLD_INJURY_KEPT, signed in revision 29): after "düşmedim" was asked
            # again, the told sprain or blow stays the answer; checked again at the end.
            stored = "yes"
        payload: dict[str, Any] = {
            "item_id": item_id,
            "value": stored,
            "skipped": skipped,
            "mode": mode,
            "client_ts": client_ts,
        }
        if told_kept:
            payload |= {"told_kept": True, "check": True, "uncertain": True}
        verbal = (
            self._verbal_severity(loaded, text)
            if not skipped and stored == "unknown" and item_id in _ZERO_TO_TEN and isinstance(text, str)
            else None
        )
        if verbal is not None:
            # Display only (the stored answer stays the signed "Bilmiyorum", triage reads it as that): the
            # end check and the summary show the told verbal word ("Orta") for it (``verbal_shown``).
            payload["verbal"] = verbal
        if isinstance(verbatim, str) and verbatim != value:
            payload["quote"] = await self.s.vault.put_text(db, session_id, "answer_quote", verbatim)
        if (
            not skipped
            and question.get("kind") in {"number", "scale"}
            and isinstance(stored, int | float)
            and isinstance(text, str)
            and (bounded_number(text) or number_words_kept(text))
        ):
            # Sim review r8 F17: "20 günden fazla, neredeyse her gün" is not exactly 20: the words go
            # with the answer as a note (staff see "Hastanın sözleri: …"), the value stays as confirmed.
            # Sim review r15 (M1, m4): so do a range ("üç dört ay") and numbers said for different times
            # ("şimdi bir şey yok, çıkarken olsa 6 7 olur"): the episode's numbers are never lost.
            payload["note"] = await self.s.vault.put_text(db, session_id, "answer_note", text)
        elif not skipped and item_id == "onset" and isinstance(text, str) and onset_range_said(text):
            # C-TRAIN test_m3 (v1.0.0 hotfix): "4 5 ay oldu" to the onset question is stored as the signed
            # bucket; the words go with it as a note (as a range said to a number, r15 M1), so the
            # read-back repeats "4-5 ay önce" and staff see the patient's words.
            payload["note"] = await self.s.vault.put_text(db, session_id, "answer_note", text)
        elif (
            not skipped
            and isinstance(text, str)
            and self.threshold_said(loaded, item_id, question, stored, text)
        ):
            # Sim review r16 M1: "biraz tutuk oluyo ama 10 dk sonra aciliyo" to "… yarım saatten uzun …?":
            # the no read from the stated duration keeps the patient's words as a note.
            payload["note"] = await self.s.vault.put_text(db, session_id, "answer_note", text)
        elif not skipped and isinstance(text, str) and other_words(question, stored, text):
            # A choice answered "Diğer" / "Başka bir hastalık" in the patient's own words ("babamda
            # kanser vardı"): the words go with the answer as a note, so the summary, the read-back and
            # the staff view carry them; never dropped because no option names them. Sim review r12
            # (minor): without the said-words ("boğaz dedim ya" → "boğaz").
            note = strip_said_words(text)
            payload["note"] = await self.s.vault.put_text(db, session_id, "answer_note", note)
        told_names = (
            await self._told_list_names(db, loaded, item_id)
            if not skipped and question.get("kind") == "free_text"
            else []
        )
        if not skipped and question.get("kind") == "free_text" and isinstance(value, str):
            said_words = verbatim if isinstance(verbatim, str) else None
            payload |= await self._list_payload(db, loaded, item_id, value, entries, said_words)
        residue = None
        if not skipped:
            # Sim review r12 M4: the replies the reader could not read (``earlier_text``, an abstain:
            # "simdi yok. ha aklima geldi, tansiyon hapinin adi belok …") keep their unused words too.
            parts = [self.answer_residue(question, item_id, stored, t) for t in (earlier_text, text)]
            residue = "; ".join(dict.fromkeys(p for p in parts if p)) or None
        before = triage_of(loaded.state), get(loaded.state, "screen")
        in_core = before[1] == "red_core"
        if in_core and not skipped and "note" not in payload and question.get("kind") != "free_text":
            # Sim review r23 M6 (P1: "sekeri var, bide atesi var gibi … cisi de az yapiyo" kept as a bare
            # "Evet"): on the RED core there is no end check and no later question, so the staff item
            # always carries the whole reply, verbatim (a bare yes/no or number says nothing more).
            whole = "; ".join(
                dict.fromkeys(t.strip() for t in (earlier_text, text) if isinstance(t, str) and core_words(t))
            )
            residue = whole or residue
        if residue is not None:
            # Sim review r11b M4: the words of the reply the answer did not use ("yok ağrı yok, kaşıntı
            # var" → "kaşıntı var"), verbatim, for the staff brief only (never the patient's summary,
            # never triage); the engine ignores the key.
            payload["residue"] = await self.s.vault.put_text(db, loaded.session_id, "answer_residue", residue)
        related = [] if skipped else self.derived_values(loaded, item_id, question, stored, text)
        if not skipped:
            related += await self.context_markers(db, loaded, item_id, text, entries)
        if related:
            payload["related"] = related
        if self._unsure_none(stored, text) or self._unsure_none(stored, earlier_text):
            payload["unsure"] = True
        if not skipped and item_id == "pain_location" and isinstance(text, str):
            side = location_side(text, stored)
            if side is not None:
                # Sim review r13 m4: the side the reply said ("sağ diz"), for the told pain site.
                payload["side"] = side
        words = text if text is not None else verbatim if question.get("kind") == "free_text" else None
        if not skipped and not in_core and self.end_check_needed(loaded, item_id, question, stored, words):
            # Sim review r13 M4: an answer read from words with a check also waits in the end check.
            payload["check"] = True
        if not skipped and self.hedged_answer(loaded, item_id, question, stored, text):
            # Sim review r14 M8: "galiba", "sanki": the hedge is kept with the answer (audit, P15).
            payload["uncertain"] = True
        told_red_flag = self._told_red_flag(loaded, item_id)
        holder = harm_view.informant_of(loaded.state)  # who answered (before a handover's last answer)
        try:
            await self.append(db, loaded, "answer_recorded", payload)
        except eventstore.DuplicateAnswer:
            raise conflict("duplicate_answer") from None
        if not skipped and isinstance(words, str):
            # C-FLOW v1.0.1 (harm_view): the reply read with the signed harm-words table of who answered.
            await harm_view.check(self, db, loaded, words, None, holder)
        if checked and checked.get("told_list_gate") and not skipped and stored == "yes":
            # Sim review r23 M8: "Evet" to the gate put as the check of the told medicine list confirms
            # that list too (the blood-thinner marker with it), so RED is not one question later. Sim
            # review r24 F2: so does a yes that only names the told medicines ("evet coumadin iciyorum
            # her aksam"); a new exact name beside them is added to the list.
            await self._confirm_told_list(db, loaded, str(checked["told_list_gate"]), text)
        ANSWERS.labels(mode=mode, skipped=str(skipped).lower()).inc()
        if item_id == "allergy_more" and not skipped and isinstance(text, str):
            await self._allergy_more_append(db, loaded, text, mode)
        said = text if text is not None else verbatim if question.get("kind") == "free_text" else None
        # Sim review r12 M4: what the abstained replies to this question volunteered (a medicine, a
        # told item) is read with the answer's own words, as pending told facts (P2).
        heard = "\n".join(t.strip() for t in (earlier_text, said) if isinstance(t, str) and t.strip())
        if not skipped and heard and get(loaded.state, "red") is None:
            # Sim review r31 F1: the answer waits for the model only where its reading can change what is
            # asked next (``reply_model``).
            how = self.reply_model(loaded, item_id, question, residue, heard)
            await self._reply_facts(db, loaded, item_id, heard, mode, model=how)
        elif in_core and not skipped and stored == "yes" and isinstance(said, str):
            await self._core_told_list(db, loaded, item_id, said, mode)
        if in_core and not skipped and heard:
            # Sim review r23 M6: what a core reply volunteers beside its answer (a fever, a medicine) is
            # kept as told facts for staff ("Hasta anlattı (doğrulanmadı)"); the rules only, optional.
            await self.optional(
                db, loaded, "core_reply_facts", None, self._core_reply_facts, db, loaded, item_id, heard, mode
            )
        if verbal is not None:
            await self._verbal_severity_fact(db, loaded, item_id, verbal, str(text), mode)
        if not skipped and item_id == SEVERITY_ITEM and isinstance(text, str) and no_pain_said(text):
            # Sim review r23 M11 (P8: "agrim yok ki. ama cok korkuyorum, 10", then "… en kötü olduğunda ne
            # kadar şiddetli?" twice): the patient said there is no pain; the worst-severity follow-up
            # is not asked (``item_covered``; the engine refuses a triage input, P10).
            await self.optional(db, loaded, "no_pain_cover", None, self._no_pain_cover, db, loaded, item_id)
        if not skipped and question.get("kind") == "free_text" and isinstance(value, str):
            await self._list_to_check(db, loaded, item_id, value, entries, mode, told_names)
        if told_red_flag and stored == "no":
            await self._reopen_story(db, loaded, item_id)
        if (
            not skipped
            and item_id in PAIN_GATES
            and stored == "no"
            and any(
                e.type == "answer_recorded"
                and e.payload.get("item_id") == item_id
                and e.payload.get("value") == "yes"
                for e in loaded.events
            )
        ):
            # Sim review r14 M4: a pain gate corrected from "yes" to "no" takes back the answers its
            # module alone opened (a first "no" beside told details leaves them to the end check, P2).
            await self.retract_after_gate(db, loaded, item_id, "gate_no")
        state = await self.finish(db, loaded, *before)
        # RB-41: one model-phrased follow-up to this reply, when the pod allows it; optional, never
        # waited past its deadline, never in place of a signed question.
        spec = {**question, "red_flag": self.item_spec(loaded, item_id).get("red_flag")}
        if not skipped and await self.optional(
            db, loaded, "followup", False, followups.propose, self, db, loaded, item_id, spec, said
        ):
            state = await self.render_state(db, loaded)
        return state

    def _denied_list_parent(
        self,
        loaded: Loaded,
        item_id: str,
        question: Mapping[str, Any],
        value: Any,
        text: str | None,
        skipped: bool,
    ) -> str | None:
        """Sim review r16 M4: the list's yes/no parent (``LIST_OPENERS``: ``chronic_illness`` for
        ``chronic_illness_list``) when the free-text reply to the list denies having anything to list
        ("ne hastalığı? benim hastalığım yok ki", ``list_denied``); None otherwise."""
        kind = list_kind(item_id)
        if skipped or kind is None or question.get("kind") != "free_text":
            return None
        if get(loaded.state, "screen") != "question":
            return None  # the RED core counts its own list question: answered as it stands
        said = text if isinstance(text, str) and text.strip() else value
        if not isinstance(said, str) or not list_denied(kind, said, self.lexicons):
            return None
        parent = next((p for p, child in LIST_OPENERS.items() if child == item_id), None)
        if parent is None:
            return None
        try:
            spec = self.item_spec(loaded, parent)
        except SafeError:
            return None
        return parent if spec.get("kind") == "yes_no" else None

    async def _list_denied_answer(
        self,
        db: AsyncSession,
        loaded: Loaded,
        item_id: str,
        parent: str,
        mode: str,
        client_ts: str,
        text: str | None,
        value: Any,
    ) -> dict[str, Any]:
        """Sim review r16 M4: a list reply that denies having anything ("benim hastalığım yok ki") sets
        the parent to "no" (the list item no longer applies) and stores no list; the patient's words go
        with the "no" as a note for staff ("Hastanın sözleri"). The engine drops a list told before
        (``_drop_child_list``)."""
        said = text if isinstance(text, str) and text.strip() else str(value)
        payload: dict[str, Any] = {
            "item_id": parent,
            "value": "no",
            "skipped": False,
            "mode": mode,
            "client_ts": client_ts,
            "list_denied": item_id,
        }
        if len(said.split()) > _BARE_DENIAL_WORDS:
            # A bare "yok" / "ek bilgim yok" adds nothing to the "no"; longer words go with it for staff.
            payload["note"] = await self.s.vault.put_text(db, loaded.session_id, "answer_note", said)
        before = triage_of(loaded.state), get(loaded.state, "screen")
        try:
            await self.append(db, loaded, "answer_recorded", payload)
        except eventstore.DuplicateAnswer:
            raise conflict("duplicate_answer") from None
        ANSWERS.labels(mode=mode, skipped="false").inc()
        return await self.finish(db, loaded, *before)

    async def _list_to_check(
        self,
        db: AsyncSession,
        loaded: Loaded,
        item_id: str,
        value: str,
        entries: list[dict[str, Any]] | None,
        mode: str,
        told_names: Sequence[str] = (),
    ) -> None:
        """Sim review r14 m1: ``told_names``, the lexicon names of the list the story or a reply told
        before the question (``_told_list_names``); those the answer leaves out ("belok" after a told
        "ator") join the checked list, so a list told in part is never lost to the answer.

        Sim review r13 M5: a medicine list answered with a name read only as close to a lexicon name
        ("ventalin" → Ventolin, "majesik" → Majezik) that the patient did not confirm on the booth's card
        goes to the end check: a pending reply fact over the answer (``Fact.appends``: confirmed, it
        replaces the answer; rejected, the answer stands) holding the patient's own words with each such
        name as the lexicon writes it ("Ventolin bir de largopen"), so the patient sees the name the booth
        read. An ambiguous name keeps the patient's word (staff see every candidate). Deterministic; no
        model run; never on a RED or once the end check has begun."""
        if self.lexicons is None or list_capture.list_kind(item_id) != "medicines":
            return
        state = loaded.state
        if get(state, "red") is not None or get(state, "final_check") or get(state, "screen") != "question":
            return
        try:
            kept = (
                list_capture.confirmed_entries(self.lexicons, item_id, entries, self.med_checks)
                if entries is not None
                else list_capture.unconfirmed_entries(self.lexicons, item_id, self.language_of(loaded), value)
            )
        except ValueError:
            return
        read = parse_medicines(value, self.lexicons)
        said = {fold(e.name) for e in read if e.name} | {e.ingredient for e in read if e.ingredient}
        missing = [
            n
            for n in dict.fromkeys(told_names)
            if fold(n) not in said and self.lexicons.medicines.ingredient_of(n) not in said
        ]
        fuzzy = any(e.get("match") == "fuzzy" and e.get("decision") in (None, "unconfirmed") for e in kept)
        if not fuzzy and not missing:
            return
        shown, pos = [], 0
        for e in parse_medicines(value, self.lexicons):
            if e.match != "fuzzy" or not e.name or e.reason == "ambiguous" or e.start < pos:
                continue
            at = value.find(e.heard, e.start, e.end) if e.heard else -1
            if at < 0:
                continue
            shown += [value[pos:at], e.name]
            pos = at + len(e.heard)
        checked = "".join([*shown, value[pos:]])
        if missing:
            checked = f"{checked.rstrip(' ,.')}, {', '.join(missing)}"
        validate = getattr(self.s.engine, "validate_answer", None)
        if callable(validate) and not validate(state, item_id, checked):
            return
        ref = await self.s.vault.put_text(db, loaded.session_id, "reply", value)
        fact = {
            "fact_id": str(uuid7()),
            "item_id": item_id,
            "value": await self.s.vault.put_text(db, loaded.session_id, "answer_text", checked),
            "spans": [{"start": 0, "end": len(value)}],
            "source_text_ref": ref,
            "run_id": None,
            "filled_by": "reply_text",
            "appends": True,
        }
        await self.append(
            db,
            loaded,
            "facts_extracted",
            {
                "run_id": None,
                "facts": [fact],
                "yellow_review": [],
                "skipped": None,
                "origin": "reply",
                "reply_to": item_id,
                "text_ref": ref,
                "source": "voice" if mode == "voice" else "typed",
            },
        )

    async def _told_list_names(self, db: AsyncSession, loaded: Loaded, item_id: str) -> list[str]:
        """Sim review r14 m1: the lexicon names (said exactly or heard as the lexicon's own sound) of the
        medicine list told for ``item_id`` and still waiting for the end check, in the order told."""
        if self.lexicons is None or list_capture.list_kind(item_id) != "medicines":
            return []
        out: list[str] = []
        for f in to_plain(get(loaded.state, "pending_confirmations")) or []:
            if not isinstance(f, Mapping) or f.get("item_id") != item_id or f.get("origin") == "answer_check":
                continue
            text = await self.s.vault.resolve_refs(db, f.get("value"))
            if not isinstance(text, str):
                continue
            for e in parse_medicines(text, self.lexicons):
                if e.name and e.reason != "ambiguous" and (e.match == "exact" or e.status == "ok"):
                    out.append(e.name)
        return list(dict.fromkeys(out))

    def threshold_said(
        self, loaded: Loaded, item_id: str, question: Mapping[str, Any], stored: Any, text: str
    ) -> bool:
        """Sim review r16 M1: a yes/no answered with a duration against the question's threshold
        (``threshold_words_kept``); never for a tapped answer or "unknown"."""
        if question.get("kind") != "yes_no" or stored not in ("yes", "no") or not text.strip():
            return False
        try:
            spec = self.item_spec(loaded, item_id)
        except SafeError:
            return False
        return threshold_words_kept(self.reader_terms(loaded, spec, dict(question)), text)

    def end_check_needed(
        self, loaded: Loaded, item_id: str, question: Mapping[str, Any], stored: Any, text: str | None
    ) -> bool:
        """Sim review r13 M4: an answer the patient's words gave only with a check goes to the end check
        too, so a wrong reading confirmed inline ("Yani …, doğru mu?" → "Evet") can still be fixed: a
        multi-choice value the deterministic reader does not give confidently and exactly from the
        words, and a red-flag "no" the words gave only with a check. Since sim review r14 (M2, M8), also a
        yes/no the reader marks ``end_check`` (a hedged answer, a yes read past a premise correction).
        Nothing without the words (a tapped option), never "unknown", never a red-flag "yes" (RED
        decides at once).

        Sim review r18 M3: also the medicine and allergy answers read from the patient's words (the
        lists, and the regular-medicine yes/no unless the words were only "evet"/"hayır"), and any
        yes/no or number the reader gave only with a check ("3 hafta galiba")."""
        if not isinstance(text, str) or not text.strip() or stored == "unknown":
            return False
        try:
            spec = self.item_spec(loaded, item_id)
        except SafeError:
            return False
        kind = spec.get("kind")
        if item_id in _END_CHECK_LISTS and kind == "free_text" and isinstance(stored, str):
            return True
        if item_id == "current_medicines" and stored in ("yes", "no") and yes_no_reply(text) is None:
            return True
        if kind in ("yes_no", "scale", "number") and not (careful_spec(spec) and stored == "yes"):
            terms = self.reader_terms(loaded, spec, dict(question))
            read = understand(terms, text, lexicon=self.lexicons).candidates
            if any(c.value == stored and c.confidence == "needs_check" for c in read):
                return True
        if kind == "multi_choice" and isinstance(stored, list):
            terms = self.reader_terms(loaded, spec, dict(question))
            read = understand(terms, text, lexicon=self.lexicons).candidates
            exact = {str(c.value) for c in read} == {str(v) for v in stored}
            return not (exact and all(c.confidence == "confident" for c in read))
        if kind == "yes_no" and stored in ("yes", "no") and not (careful_spec(spec) and stored == "yes"):
            # Sim review r14 (M2, M8): a hedged yes/no ("öksürünce artıyo galiba", "yok galiba") or a yes
            # read past a premise correction ("haftalardır değil. bu 5 günde biraz arttı gibi").
            terms = self.reader_terms(loaded, spec, dict(question))
            read = understand(terms, text, lexicon=self.lexicons).candidates
            if any(c.value == stored and c.end_check for c in read):
                return True
            if any(c.value == "unknown" and c.end_check for c in read):
                return True  # Sim review r15 m4: a yes/no confirmed over a not-known reading ("bilmiyorum")
        if kind in ("scale", "number") and isinstance(stored, int | float) and not isinstance(stored, bool):
            # Sim review r14 M6: "şu an 3 falan, geceleri 7 8 oluyo" to a question about now: the number
            # for now was picked from several, so it waits in the end check too.
            terms = self.reader_terms(loaded, spec, dict(question))
            if not asks_now(terms):
                return False
            read = understand(terms, text, lexicon=self.lexicons).candidates
            return len({c.value for c in read}) > 1
        if careful_spec(spec) and kind == "yes_no" and stored == "no":
            if yes_no_reply(text) == "no":
                return False
            # Only a "no" the words themselves gave with a check: words that read no answer to this
            # question ("Bir de şekerim var", said beside a tapped "Hayır") left the answer to the tap.
            terms = self.reader_terms(loaded, spec, dict(question))
            read = understand(terms, text, lexicon=self.lexicons).candidates
            if any(c.value == "no" and c.confidence == "confident" for c in read):
                return False
            return any(c.value == "no" for c in read) or any(
                c.value == "no" for c in interpret_answer(terms, text)
            )
        return False

    def hedged_answer(
        self, loaded: Loaded, item_id: str, question: Mapping[str, Any], stored: Any, text: str | None
    ) -> bool:
        """Sim review r14 M8: the words gave the stored yes/no only with a hedge ("galiba", "sanki",
        "bilmiyorum. yok galiba"); never for a tapped answer (no words) or "unknown"."""
        if not isinstance(text, str) or not text.strip() or stored not in ("yes", "no"):
            return False
        try:
            spec = self.item_spec(loaded, item_id)
        except SafeError:
            return False
        if spec.get("kind") != "yes_no":
            return False
        terms = self.reader_terms(loaded, spec, dict(question))
        # Sim review r15 m4: "bilmiyorum. yok galiba" to the allergy question reads "unknown" (hedged); a
        # "no" the patient confirms over it keeps the hedge.
        return any(
            c.hedged and c.value in (stored, "unknown")
            for c in understand(terms, text, lexicon=self.lexicons).candidates
        )

    def _told_red_flag(self, loaded: Loaded, item_id: str) -> bool:
        """Sim review r13 M6: ``item_id`` is a red flag the story told "yes" and closed on (a pending told
        fact; ``narrative_finished`` reason ``red_flag``)."""
        narrative = to_plain(get(loaded.state, "narrative")) or {}
        if narrative.get("closed_reason") != "red_flag":
            return False
        return any(
            f.get("item_id") == item_id and f.get("value") == "yes" and f.get("origin") != "answer_check"
            for f in to_plain(get(loaded.state, "pending_confirmations")) or []
        )

    async def _reopen_story(self, db: AsyncSession, loaded: Loaded, item_id: str) -> None:
        """Sim review r13 M6: the red flag that closed the story was answered "no": once no other told
        red flag waits for its question, the story opens again for its remaining turns with the signed
        story prompt (``narrative_reopened``; the engine refuses it after RED, once the end check began,
        with no turn left or a second time)."""
        state = loaded.state
        if get(state, "red") is not None or get(state, "screen") not in ("question", "confirm"):
            return
        narrative = to_plain(get(state, "narrative")) or {}
        if narrative.get("closed_reason") != "red_flag":
            return
        if REOPEN_AFTER_RED_FLAGS and narrative.get("story_reopen") is None:
            # Site retest P0: the story opens again only once the engine says so: no red-flag question
            # is due (what the same story told beside the denied flag, a chest pain and its red flags, is
            # asked first). ``finish`` tries again after every answer.
            return
        if int(narrative.get("turns") or 0) >= int(narrative.get("max_turns") or 0):
            return
        if any(
            e.type == "narrative_reopened" and e.payload.get("follow_prompt") is None for e in loaded.events
        ):
            return
        answers = to_plain(get(state, "answers")) or {}
        dept = department_code(state)
        red = (
            {c["item_id"] for c in catalogue(self.s.registry, dept, []) if c.get("red_flag")}
            if dept
            else set()
        )
        for f in to_plain(get(state, "pending_confirmations")) or []:
            other = f.get("item_id")
            if other in red and other != item_id and f.get("value") == "yes" and other not in answers:
                return  # another told red flag is still to be asked
        if any(
            (v.get("value") if isinstance(v, Mapping) else v) == "yes" for i, v in answers.items() if i in red
        ):
            return
        await self.append(db, loaded, "narrative_reopened", {"item_id": item_id})

    async def _core_told_list(
        self, db: AsyncSession, loaded: Loaded, item_id: str, text: str, mode: str
    ) -> None:
        """Sim review r12 M8: on the RED core, a "yes" to a list-opening question that already names the
        list ("penisilin var kızım", "aspirin kardiyo, glukofen") keeps the names as the told list, a
        pending reply fact (P2: never an answer; staff see it unconfirmed), and the core passes over the
        list question (``red_core_started.skip_told``). Only the lexicon's names, never a guess from the
        words around them; the reply itself stays the answer's residue for staff. Deterministic."""
        target = LIST_OPENERS.get(item_id)
        kind = list_kind(target) if target else None
        if target is None or kind is None or self.lexicons is None:
            return
        if kind == "conditions" and self.language_of(loaded) != "tr":
            return
        state = loaded.state
        answers = to_plain(get(state, "answers")) or {}
        waiting = {str(f.get("item_id")) for f in to_plain(get(state, "pending_confirmations")) or []}
        if target in answers or target in waiting or target in set(to_plain(get(state, "skipped")) or []):
            return
        names: list[str] = []
        spans: list[dict[str, int]] = []
        for e in parse_list(kind, text, self.lexicons):
            if e.reason == "relative" or not e.name or e.match not in ("exact", "fuzzy"):
                continue
            # A fuzzy name is kept as heard (staff check it); an exact one as the lexicon writes it.
            name = e.name if e.match == "exact" else e.heard
            if fold(name) not in {fold(n) for n in names}:
                names.append(name)
                spans.append({"start": e.start, "end": e.end})
        if not names:
            return
        validate = getattr(self.s.engine, "validate_answer", None)
        value = ", ".join(names)
        if callable(validate) and not validate(loaded.state, target, value):
            return
        ref = await self.s.vault.put_text(db, loaded.session_id, "reply", text)
        fact = {
            "fact_id": str(uuid7()),
            "item_id": target,
            "value": await self.s.vault.put_text(db, loaded.session_id, "answer_text", value),
            "spans": spans,
            "source_text_ref": ref,
            "run_id": None,
            "filled_by": "reply_text",
        }
        payload: dict[str, Any] = {
            "run_id": None,
            "facts": [fact],
            "yellow_review": [],
            "skipped": None,
            "origin": "reply",
            "reply_to": item_id,
            "text_ref": ref,
            "source": "voice" if mode == "voice" else "typed",
        }
        await self.append(db, loaded, "facts_extracted", payload)

    async def _core_reply_facts(
        self, db: AsyncSession, loaded: Loaded, answered: str, text: str, mode: str
    ) -> None:
        """Sim review r23 M6: on the RED core, what a reply tells for other items of the pack ("sekeri
        var, bide atesi var gibi …" to the long-term illness question: the fever) is read by the story's
        own rules (``reply_facts_from_text``, no model: nothing may slow the core) and kept as pending
        reply facts (P2: never an answer, never triage), which the staff handoff lists as "Hasta anlattı
        (doğrulanmadı)". Any item of the pack that is no red flag, not derived, not answered, skipped,
        told or on screen (and, for a list question or its opener, no other list or opener); the reply
        itself stays with the answered item for staff (its residue)."""
        validate = getattr(self.s.engine, "validate_answer", None)
        dept = department_code(loaded.state)
        if not callable(validate) or not dept or get(loaded.state, "red") is None or not text.strip():
            return
        state = loaded.state
        answers = to_plain(get(state, "answers")) or {}
        taken = set(answers) | set(to_plain(get(state, "skipped")) or [])
        taken |= {str(f.get("item_id")) for f in to_plain(get(state, "pending_confirmations")) or []}
        taken |= {answered, loaded.outstanding_question(), loaded.current_question()}
        lists = set(LIST_OPENERS) | set(LIST_OPENERS.values())
        if answered in lists:
            # Second review: a list reply (or its opener's) is never read as another list ("penisilin" to
            # the allergy list is no told medicine list, though the lexicon knows it as a medicine).
            taken |= lists
        specs = [
            c
            for c in catalogue(self.s.registry, dept, [])
            if not c.get("red_flag") and not c.get("derived_from") and c["item_id"] not in taken
        ]
        if not specs:
            return
        ref = await self.s.vault.put_text(db, loaded.session_id, "reply", text)
        facts = await self._reply_rules(db, loaded, dept, answered, text, specs, [], ref)
        facts = [
            f
            for f in self._plausible(loaded, dept, facts)
            # C-MED: a pregnancy statement keeps its words for staff after RED (the engine asks nothing).
            if f["item_id"] not in taken or f.get("told_part") == "restated"
        ]
        facts += self._core_reply_flags(loaded, dept, text, taken, ref)
        if not facts:
            return
        payload: dict[str, Any] = {
            "run_id": None,
            "facts": facts,
            "yellow_review": [],
            "skipped": None,
            "origin": "reply",
            "reply_to": answered,
            "text_ref": ref,
            "source": "voice" if mode == "voice" else "typed",
        }
        await self.append(db, loaded, "facts_extracted", payload)

    def _core_reply_flags(
        self, loaded: Loaded, dept: str, text: str, taken: set[Any], ref: str
    ) -> list[dict[str, Any]]:
        """Pack revision 22 (sign-off item SC4, sim review r24 F4; P3's closing reply "konuşurken nefesim
        yetmiyor"): a red flag a RED-core reply says in the words of the department table's alert rows
        (``match_alerts``, each row with its own conditions) is a pending told "yes" for staff, so the
        signed pre-alert "Doğrulanmamış kırmızı bayrak (hikâyeden): <label>" shows
        (``story_red_flag_alert``). Never an answer, never triage (P2); never over an answer or a told
        fact; a cue said only in a denied clause tells nothing (``alert_fact_from_narrative``). Cloud flow
        only: on-prem (decision 1) there is no RED core."""
        entry = self.s.decision.get(dept)
        try:
            items = self.s.registry.pack(dept).items
        except (AttributeError, KeyError, TypeError, ValueError):  # test doubles without a compiled pack
            return []
        if entry is None:
            return []
        pediatric = bool(_PEDIATRIC.search(fold(dept))) or proxy_story(text)
        out: list[dict[str, Any]] = []
        for item_id in match_alerts(entry[0], text):
            item = items.get(item_id)
            if item is None or not item.red_flag or item_id in taken or item.kind != "yes_no":
                continue
            cues, rows = alert_cues(entry[0], item_id), alert_rows(entry[0], item_id)
            if alert_fact_from_narrative(text, item_id, cues, pediatric, rows=rows) is None:
                continue
            out.append(
                {
                    "fact_id": str(uuid7()),
                    "item_id": item_id,
                    "value": "yes",
                    "spans": [{"start": 0, "end": len(text)}],
                    "source_text_ref": ref,
                    "run_id": None,
                    "filled_by": "reply_text",
                    "flag_check": True,
                }
            )
        return out

    async def _no_pain_cover(self, db: AsyncSession, loaded: Loaded, by: str) -> None:
        """Sim review r23 M11: the worst-severity follow-up (``severity_worst``) is covered once the
        patient said there is no pain in the words of the severity reply (:func:`no_pain_covers`). An
        ``item_covered`` event (rule ``code:no_pain``), so replay never reads this code (P15); the engine
        refuses an item a RED or YELLOW rule reads (the colic rule's input in uroloji is still asked), a
        red flag, or one answered, told or on screen."""
        try:
            pack = self.s.registry.pack(department_code(loaded.state))
        except (AttributeError, KeyError, TypeError, ValueError):  # test doubles without a compiled pack
            return
        for item_id, cover in no_pain_covers(pack, loaded.state, by):
            await self.append(
                db, loaded, "item_covered", {"item_id": item_id, "by": list(cover), "rule": "code:no_pain"}
            )

    @staticmethod
    def answer_residue(question: Mapping[str, Any], item_id: str, value: Any, text: str | None) -> str | None:
        """Sim review r11b M4: the clauses of the patient's reply whose words the answer did not use
        (``narrative_fill.reply_residue``: the item's signed label, question and option texts are the
        answer's own words), as the patient wrote them; None for a free-text answer or nothing left."""
        if not isinstance(text, str) or not text.strip():
            return None
        chosen = value if isinstance(value, list) else [value]
        choice = question.get("kind") in ("single_choice", "multi_choice")
        labels = [
            str(question.get("label_tr") or ""),
            str(question.get("text_tr") or ""),
            *(
                str(o.get("text_tr") or "")
                for o in question.get("options") or []
                # Sim review r16 M9: on a choice, only the chosen options' words are the answer's own; a
                # word of an option not taken ("kırmızı" of "Kırmızı ve kabarık" said in part) stays in
                # the staff words.
                if isinstance(o, Mapping) and (not choice or o.get("code") in chosen)
            ),
        ]
        return reply_residue(text, item_id, labels, question.get("kind"), value)

    async def _premise_answer(
        self,
        db: AsyncSession,
        loaded: Loaded,
        item_id: str,
        question: dict[str, Any],
        mode: str,
        client_ts: str,
        text: str | None,
    ) -> dict[str, Any]:
        """A correction of the booth (``AnswerBody.premise``): the words are read again here, never taken
        from the booth. The told facts first (pending, P2), then the asked item passed over as not
        applicable where the engine allows it, else ``not_understood`` (asked again, never a "no": P9)."""
        if question.get("kind") == "free_text" or not isinstance(text, str) or not text.strip():
            raise invalid("premise_not_read", "Bu cevap bir düzeltme olarak okunamadı.")
        spec = self.item_spec(loaded, item_id)
        understood = understand(
            self.reader_terms(loaded, spec, question), text, self.answered_terms(loaded, item_id)
        )
        if understood.intent != PREMISE_DENIED or understood.premise is None:
            raise invalid("premise_not_read", "Bu cevap bir düzeltme olarak okunamadı.")
        plan = await self.premise_plan(db, loaded, item_id, understood.premise)
        before = triage_of(loaded.state), get(loaded.state, "screen")
        if not plan.skip and premise_check.eligible(self, loaded, item_id, plan.premise_item):
            # Owner decision 105: nothing is recorded from the words; Vela asks once whether the earlier
            # yes still holds, and the item waits for that answer.
            assert plan.premise_item is not None
            await premise_check.ask(self, db, loaded, item_id, plan.premise_item)
            return await self.finish(db, loaded, *before)
        await self.record_premise(db, loaded, item_id, plan, mode)
        payload: dict[str, Any] = {"item_id": item_id, "mode": mode, "client_ts": client_ts}
        if plan.skip:
            payload |= {"value": None, "skipped": True, "not_applicable": True}
            if plan.premise_item is not None:
                payload["premise_item"] = plan.premise_item
            if plan.gone:
                payload["premise_gone"] = True
        else:
            payload |= {"value": "not_understood", "skipped": False}
            if understood.premise.denied is not None:
                # Sim review r10 M2: the premise the patient denied, kept with the re-ask (P15) so the
                # later answer can be labelled for sign-off (``ONVIZIT_PREMISE_NOTE``).
                payload["premise_denied"] = understood.premise.denied
        try:
            await self.append(db, loaded, "answer_recorded", payload)
        except eventstore.DuplicateAnswer:
            raise conflict("duplicate_answer") from None
        ANSWERS.labels(mode=mode, skipped=str(plan.skip).lower()).inc()
        if plan.gate is not None:
            await self.retract_after_gate(db, loaded, plan.gate, "premise_denied")
        return await self.finish(db, loaded, *before)

    @staticmethod
    def _unsure_none(value: Any, text: str | None) -> bool:
        """A "Hiçbiri" whose words say the patient does not know or never saw a doctor ("ben bilmiyorum,
        hiç doktor yok. hiçbiri yani"): the engine then implies no "no" from it (sim review r6, R6-M5).
        Also when an earlier, unread reply to the same question said so ("ben bilmemek", then "hiçbiri",
        sim review r7 R7-M1). Deterministic over the patient's words, recorded in the event (P15)."""
        none = isinstance(value, list) and any(c in _NONE_CODES for c in value)
        return none and isinstance(text, str) and says_not_known(text)

    async def _list_payload(
        self,
        db: AsyncSession,
        loaded: Loaded,
        item_id: str,
        value: str,
        entries: list[dict[str, Any]] | None,
        said: str | None = None,
        hedged: Iterable[str] = (),
    ) -> dict[str, Any]:
        """The ``answer_recorded`` fields of a list answer: ``entries_ref`` (the entries, vaulted),
        ``entries`` (match, score and decision per entry, no names) and ``lexicon_version`` (P15).
        Without the booth's ``entries`` the server's own reading is kept, every entry ``unconfirmed``.
        ``said``: the patient's words as typed (sim review r14 M8: a hedge the stored text drops, "belok
        galiba", marks its entry ``uncertain`` for staff)."""
        if list_capture.list_kind(item_id) is None:
            return {}
        if entries is not None:
            try:
                kept = list_capture.confirmed_entries(self.lexicons, item_id, entries, self.med_checks)
            except ValueError:
                raise invalid("invalid_answer") from None
        else:
            kept = list_capture.unconfirmed_entries(self.lexicons, item_id, self.language_of(loaded), value)
        kept = list_capture.mark_uncertain(self.lexicons, item_id, kept, said or value, hedged)
        if not kept:
            return {}
        ref = await self.s.vault.put(db, loaded.session_id, "answer_entries", {"entries": kept})
        return {
            "entries_ref": text_ref(ref),
            "entries": list_capture.event_meta(kept),
            "lexicon_version": self.lexicons.version if self.lexicons is not None else None,
        }

    async def _allergy_more_append(self, db: AsyncSession, loaded: Loaded, text: str, mode: str) -> None:
        """Pack revision 15 (sign-off item 13): the reply to "Başka alerjiniz var mı?" ADDS to the
        allergy list the patient already answered (never replaces it): the allergy list is re-recorded
        as its own words, a comma, then the new reply, read with the same lexicon (``summary_edited``,
        ``via: allergy_more``). A reply that names no allergy ("yok") changes nothing.

        Sim review r17 m1: only the allergies the list does not hold already are added, each in the
        patient's own word ("pisik ve toz dedim ya, başka yok" after "kedi, toz" adds nothing); "dedim ya"
        and "başka yok" never reach the list."""
        if self.lexicons is None or allergy_more_none(text) or not parse_allergies(text, self.lexicons):
            return
        answers = to_plain(get(loaded.state, "answers")) or {}
        before = answers.get("allergy_list")
        if not isinstance(before, Mapping):
            return
        old = await self.s.vault.resolve_refs(db, before.get("value"))
        if not isinstance(old, str) or not old.strip():
            return
        added = new_allergies(text, old, self.lexicons)
        if not added:
            return
        combined = f"{old.strip().rstrip(',.;')}, {', '.join(e.said or e.name or '' for e in added)}"
        spec = self.item_spec(loaded, "allergy_list")
        stored = await self._validate_answer(db, loaded.session_id, spec, combined, False)
        payload: dict[str, Any] = {
            "item_id": "allergy_list",
            "value": stored,
            "via": "allergy_more",
            "mode": mode,
        }
        payload |= await self._list_payload(db, loaded, "allergy_list", combined, None)
        await self.append(db, loaded, "summary_edited", payload)

    async def correct_answer(
        self,
        db: AsyncSession,
        session_id: uuid.UUID,
        item_id: str,
        value: Any,
        mode: str,
        client_ts: str,
    ) -> dict[str, Any]:
        """Replace an answer the patient already confirmed, mid-interview, and re-run the engine.
        Triage re-evaluates; a RED already raised stays latched until staff acknowledge it."""
        loaded = await self.load_open(db, session_id)
        await self.require_scope(db, session_id, consent.HEALTH_DATA)
        for e in loaded.events:
            if (
                e.type == "summary_edited"
                and e.payload.get("item_id") == item_id
                and e.payload.get("client_ts") == client_ts
            ):
                return await self.render_state(db, loaded)
        if mode == "voice":
            await self.require_scope(db, session_id, consent.VOICE)
        # "story" is a screen of flow 2 only: a fact corrected while the story is read back.
        if get(loaded.state, "screen") not in {
            "narrative",
            "confirm",
            "question",
            "red_core",
            "red",
            "story",
        }:
            raise conflict("invalid_screen", "Bu adım şu an yapılamaz.")
        answers = to_plain(get(loaded.state, "answers")) or {}
        if item_id not in answers:
            raise conflict("not_answered", "Bu soru henüz yanıtlanmadı.")
        spec = self.item_spec(loaded, item_id)
        if isinstance(value, dict):
            stored = await self.typed_edit_value(db, session_id, spec, value)
        else:
            if not isinstance(value, str):
                raw = value
            elif spec.get("kind") == "free_text":
                raw = self.display_text(loaded, value)
            else:
                raw = text_to_value(spec, value)
            stored = await self._validate_answer(db, session_id, spec, raw, False)
        before = triage_of(loaded.state), get(loaded.state, "screen")
        # The engine's answer-replacing event; RED stays latched (engine invariant).
        payload = {
            "item_id": item_id,
            "value": stored,
            "via": "correction",
            "mode": mode,
            "client_ts": client_ts,
        }
        # Sim review r10 C3: a corrected list is read with the same lexicon as an answer.
        payload |= await self._list_payload(db, loaded, item_id, self._edit_words(value), None)
        await self.append(db, loaded, "summary_edited", payload)
        ANSWER_CORRECTIONS.inc()
        return await self.finish(db, loaded, *before)

    async def _validate_answer(
        self, db: AsyncSession, session_id: uuid.UUID, q: dict[str, Any], value: Any, skipped: bool
    ) -> Any:
        kind = q.get("kind")
        if skipped:
            if not q.get("allow_skip", False):
                raise invalid("skip_not_allowed")
            return None
        codes = {o.get("code") for o in q.get("options") or [] if isinstance(o, dict)}
        if q.get("allow_unknown", True):
            codes |= {"unknown"}
        if kind == "yes_no":
            if value not in YES_NO:
                raise invalid("invalid_answer")
        elif kind == "single_choice":
            if value not in codes:
                raise invalid("invalid_answer")
        elif kind == "multi_choice":
            if multi_unknown(q, value):
                # Sim review r13 m5: "Bilmiyorum" to a multi-choice question (the chip, or the reader's
                # candidate posted as ``["unknown"]``) is the item's unknown, where the item allows it.
                return "unknown"
            options = codes - {"unknown"}  # "unknown" only alone (the engine's rule)
            if isinstance(value, str) and value in options:
                # Sim review r21 C17: one option the reader matched beside "ne alakası var" ("giyinirken
                # zorlanıyom …, yürümekle ne alakası var"), offered back alone and posted as its code: the
                # chosen option, never a 422.
                value = [value]
            if not isinstance(value, list) or not value or any(v not in options for v in value):
                raise invalid("invalid_answer")
        elif kind in ("number", "scale"):
            if isinstance(value, bool) or not isinstance(value, int | float) and value != "unknown":
                raise invalid("invalid_answer")
            if out_of_range(q, value):
                raise range_error(q)
        elif kind == "free_text":
            if not isinstance(value, str) or not value.strip():
                raise invalid("invalid_answer")
            return await self.s.vault.put_text(db, session_id, "answer_text", value)
        return value

    async def interpret(
        self,
        db: AsyncSession,
        session_id: uuid.UUID,
        item_id: str,
        text: str,
        stt_words: list[dict[str, Any]] | None = None,
        *,
        check_shown: bool = False,
    ) -> dict[str, Any]:
        """Free-text answer → candidate values for the patient to confirm. Records nothing: the
        confirmed value comes back through ``POST /answers`` and only that reaches triage.

        A list item (medicines, allergies, conditions) also gets its ``entries`` read against the
        signed lexicon, each ``ok`` / ``check`` / ``unknown``; a number heard with low speech-to-text
        confidence (``stt_words``) sets ``stt_unsure`` and every candidate needs a check."""
        loaded = await self.load_open(db, session_id)
        await self.require_scope(db, session_id, consent.HEALTH_DATA)
        if get(loaded.state, "screen") not in ASKING_SCREENS or item_id not in {
            loaded.current_question(),
            loaded.outstanding_question(),
        }:
            raise conflict("question_mismatch", "Bu soru şu an sorulmuyor.")
        language = self.language_of(loaded)
        spec = self.item_spec(loaded, item_id)
        question = to_plain(get(loaded.state, "question")) or {}
        question = (
            await self.optional(
                db, loaded, "list_told_check", question, self.with_list_told, db, loaded, question
            )
            or {}
        )
        if not check_shown and told_absent_check(question):
            # Review of pack revision 22 (SC8): the check of a told "no" was not shown (the plain question
            # after "Hayır", or an older booth): the reply answers the question itself, never the told "no".
            question = {k: v for k, v in question.items() if k != "confirm_tr"}
        red_flag = careful_spec(spec)
        terms = self.reader_terms(loaded, spec, question)
        terms = await self.optional(None, loaded, "story_terms", terms, self.story_terms, db, loaded, terms)
        # 1. Deterministic understanding (no model, works with the GPU cold): an intent, candidates, or
        # a deliberate abstention ("dedim ya merdivende sıkışıyor … şu an yok" without an item term,
        # "şimdi yok" to a past-event question). An abstention is final: neither the model lane nor
        # the keyword reader may turn its bare "yok" into an absolute no (sim-review r2, R2-C1).
        understood = understand(terms, text, self.answered_terms(loaded, item_id), self.lexicons)
        intent = understood.intent
        abstain = understood.abstain
        # The patient corrects the booth ("basim agriyo dedim belim degil" to "Bel ağrınızla birlikte …"):
        # what posting it with ``premise: true`` does (the same plan), never an answer (live booth
        # 2026-12-12).
        premise = None
        if intent == PREMISE_DENIED and understood.premise is not None:
            plan = await self.premise_plan(db, loaded, item_id, understood.premise)
            premise = {
                "skip": plan.skip,
                "noted": [self.noted_text(loaded, i, v, language) for i, v in plan.noted],
                # Owner decision 105: the denial contradicts the patient's own earlier yes: Vela asks once.
                "confirm": not plan.skip and premise_check.eligible(self, loaded, item_id, plan.premise_item),
            }
            if self.s.settings.site_ask and understood.premise.denied is None:
                # "dedim ya gotum agriyo diye basta" (doctor panel 5, D1-D9): a restatement, not a
                # denial. The booth says the draft "Evet, {label} …" with the site's neutral label
                # (never the patient's word), then the same question again.
                premise["restated"] = True
                premise["site_label"] = plan.site_label
        # "ateş yok dedim" about an item answered before: surfaced for the booth, never applied (the
        # record changes only through the end check or POST /answers), sim-review r3 C1.
        correction = (
            {"item_id": understood.corrects_item[0], "value": understood.corrects_item[1]}
            if understood.corrects_item
            else None
        )
        candidates: list[dict[str, Any]] = [
            {
                "value": c.value,
                "quote": c.quote,
                "confirm_explicitly": red_flag,
                "confidence": c.confidence,
                "related": [{"item_id": i, "value": v} for i, v in c.related],
            }
            for c in understood.candidates
        ]
        # Sim review r23 M8: the question is the check of a told medicine list ("Anlattığınıza göre:
        # Kullanılan ilaçlar: Coumadin …. Doğru mu?"): a plain yes is the told list, a plain no is no list
        # answer (the question is then asked as usual), never "no medicines".
        list_yes = False
        if question.get("told_list") and not intent and yes_no_reply(text) in ("yes", "no"):
            list_yes = yes_no_reply(text) == "yes"
            abstain, correction = None, None
            candidates = (
                [
                    {
                        "value": question["told"]["value"],
                        "quote": text.strip(),
                        "confirm_explicitly": False,
                        "confidence": "confident",
                        "related": [],
                    }
                ]
                if list_yes
                else []
            )
        # Sim review r10 M7: "dedim ya terleyirum" abstains (said_before); when the story or an earlier
        # reply names the item in the patient's own, undenied words, the booth puts the told-check
        # ("Anlattığınıza göre: …: Evet. Doğru mu?") instead of the same question again. Nothing is
        # recorded until the patient says "Evet, doğru" (P2).
        told_check = None
        if abstain == "said_before" and not intent and spec.get("kind") == "yes_no":
            told = await self.told_before(db, loaded, terms)
            label = str(question.get("label_tr") or spec.get("label_tr") or "")
            shown = render_value(spec, question, "yes")
            directory = getattr(self.s.registry, "phrases_dir", None)
            if told is not None and label and shown and directory is not None:
                told_check = told_confirm_text(directory, language, label, shown)
                if told_check is not None:
                    candidates = [
                        {
                            "value": "yes",
                            "quote": told,
                            "confirm_explicitly": True,
                            "confidence": "needs_check",
                            "related": [],
                        }
                    ]
        # Owner decision 98: a related side question ("bu ciddi mi?", "ilacımı içebilir miyim?", "sıra bana
        # ne zaman gelecek?") or a remark about something else ("Fenerbahçe maçı", "çay var mı") is no
        # answer ("ilacımı …" is never a "yes" to the medicines question): the booth replies with its
        # signed line (``side``) and asks the same question again.
        topic = None
        why = intent == "why_asked" and dialogue.asks_why(text)
        if (
            premise is None
            and not list_yes
            and told_check is None
            and intent in (None, "why_asked")
            and not why
            and dialogue.clarify(text)
        ):
            # Owner test 3f.2e: «ne soruyorsun?» at the allergies question was answered as a note for the
            # doctor. A clarification request (topic ``clarify``) is the same question again in plain words
            # (``not_understood``: its help text), before any model call; never a side line, never recorded.
            intent, candidates, abstain, correction = "not_understood", [], None, None
        if (
            premise is None
            and not list_yes
            and told_check is None
            and intent in (None, "why_asked")
            and not why
        ):
            topic = dialogue.side_question(text)
            if topic is not None:
                intent = "side_question"
            elif intent is None and (dialogue.off_topic(text) or off_topic_narrative(terms, text)):
                # On-site round 17: "dün bizim sokakta düğün vardı" is a narrative, never a "yes".
                intent, topic = "off_topic", "off_topic"
            elif abstain != "question" and (topic := dialogue.question_back(text)) is not None:
                # On-site round 17: a question put back to the staff ("…, sizin sistemde yok mu?") is never
                # answered by its "yok"; "felç mi bu?" keeps the reader's ``question`` abstention.
                intent = "side_question"
            if topic is not None:
                candidates, abstain, correction = [], None, None
                if intent == "side_question":
                    # Sim review r25 D4: "evet yanıyo, kanser mi bu yoksa?": the answer said beside the side
                    # question is kept (checked) and the side line is said; never dropped.
                    candidates = self._answer_beside(loaded, item_id, terms, text, red_flag)
        source = "rules" if intent or candidates or abstain or correction else "none"
        if question.get("told_list") and yes_no_reply(text) == "no" and not intent:
            source = "rules"  # the check was declined: nothing to read, no model call
        if source == "none" and spec.get("kind") != "free_text" and dialogue.restated(text):
            # "karnım ağrıyor dedim zaten": acknowledged, then the same question (never "anlayamadım").
            intent, source = "restated", "rules"
        # 2. Only when that found nothing: the model lane classifies the reply (a value or an intent).
        if source == "none" and await self.ai_allowed(db, session_id, "extraction"):
            idents = await self.known_identifiers(db, loaded)
            res = await self.s.inference.interpret(
                session_id, spec, anonymise(text, idents), language, idents
            )
            body = res.body or {}
            if res.ok and not body.get("degraded"):
                await self.medlog_lane(db, loaded, res, True, f"item:{item_id}")
                said = body.get("intent")
                if said in LLM_INTENTS:
                    intent, source = str(said), "llm"
                    topic = "off_topic" if said == "off_topic" else None
                else:
                    candidates = [
                        {**c, "confidence": "needs_check", "related": []}
                        for c in body.get("candidates") or []
                        if isinstance(c, dict)
                    ]
                    source = "llm" if candidates else "none"
            elif not res.ok:
                await self.medlog_lane(db, loaded, res, False, None)
        # 3. Model unavailable or empty: the looser keyword reading, always checked with the patient.
        # Sim review r16 C1: never for a red flag or a yes/no about a time window (``keyword_fallback``):
        # there the empty deterministic reading is an abstention and the question is asked again.
        if source == "none":
            rules = [
                {
                    "value": c.value,
                    "quote": c.quote,
                    "confirm_explicitly": c.confirm_explicitly,
                    "confidence": "needs_check",
                    "related": [],
                }
                for c in keyword_fallback(terms, text)
            ]
            if rules:
                candidates, source = rules, "rules"
        if list_yes:
            pass  # the told list as it stands: nothing of the "evet" is merged into it
        elif spec.get("kind") == "free_text" and is_medicine_item(item_id, [str(spec.get("label_tr") or "")]):
            # Sim review r8 F11: a list is one answer, never alternatives ("tansiyon hapı … bi de ağrı
            # kesici içiyom arada" keeps both): one joined value, the entries carry the names.
            candidates = self.one_list_candidate(candidates, text)
        words = stt_words or []
        stt_unsure = list_capture.unsure_numbers(spec.get("kind"), text, words)
        out = []
        # A clear yes/no said with "why are you asking?" keeps its answer next to the intent (R2-C3);
        # every other intent comes alone.
        # Sim review r13 M4: a multi-choice reading is one answer: every option read is kept (other kinds
        # show at most three alternatives).
        shown_max = len(candidates) if spec.get("kind") == "multi_choice" else 3
        for c in (
            candidates[:shown_max] if not intent or intent in ANSWER_WITH_INTENT | {"side_question"} else []
        ):
            value = c.get("value")
            if out_of_range(spec, value):
                continue  # owner report 2026-12: a number outside the item's bounds is never offered
            if spec.get("kind") == "free_text" and isinstance(value, str):
                # Shown and read aloud in standard spelling; a model's orthographic value stays as is.
                # Sim review r12 (minor): a list's read-back without the said-words ("Yani: glifo,
                # coraspin", never "Yani: dedim ya glifo, coraspin"), the value the answer stores.
                value = self.list_text(item_id, self.display_text(loaded, value))
            shown = render_value(spec, question, value)
            if shown is None:
                continue
            shown = self.site_shown(item_id, question, value, text, shown)
            coded = spec.get("kind") in {"yes_no", "single_choice", "multi_choice"} or value == "unknown"
            confident = c.get("confidence") == "confident" and not red_flag and not stt_unsure
            related = [r for r in c.get("related") or [] if self.related_ok(loaded, r)]
            out.append(
                {
                    "code": value if coded else None,
                    "value": None if coded else value,
                    "label": shown,
                    "quote": str(c.get("quote") or ""),
                    "confirm_explicitly": bool(c.get("confirm_explicitly")) or red_flag,
                    "confidence": "confident" if confident else "needs_check",
                    "related": related,
                }
            )
            said = stated_label(item_id, value, shown, related, language)
            if said is not None:
                # Sim review r23 m6: "bi hafta oldu" was read back as "Yani: Birkaç hafta önce"; the
                # read-back says what the answer will store ("1 hafta önce"), as the summary reads it.
                out[-1]["said_label"] = said
        # Sim review r15 M8: the question was put as the told check ("Anlattığınıza göre: …: Evet. Doğru
        # mu?") and the reply reads exactly the told value: that reply is the patient's explicit
        # confirmation (P2), so no second "Yani …, doğru mu?" and no red-flag re-ask with its options.
        # Second review (M8): the gate put as the check of the told medicine list ("Anlattığınıza göre:
        # Kullanılan ilaçlar: Coumadin. Doğru mu?"): a "no" with words denies the named list, not medicine
        # use ("yok coumadin degil xarelto", "hayır yanlış"), so no reading of it, from any lane, is the
        # gate's "Hayır"; the medicines the words name are still read (``list_reply`` below).
        told_declined = False
        if question.get("told_list_gate") and list_check_declined(text, self.lexicons):
            kept = [c for c in out if c.get("code") != "no"]
            told_declined, out = len(kept) != len(out), kept
            if told_declined and not out:
                source = "rules"
        if (
            item_id == _INJURY_ITEM
            and any(c.get("code") == "no" for c in out)
            and fall_only_denied(item_id, text)
            and await self._injury_verb_told(db, loaded)
        ):
            # Sim review r28 (N9 remainder): "düşmedim" denies the fall only; it never overturns the sprain
            # or blow the story told ("dizim burkuldu"): no reading, the told "yes" stays and the question
            # is asked again (a combined read-back line would need sign-off).
            out = [c for c in out if c.get("code") != "no"]
            source = "rules"
        if (
            not out
            and not intent
            and not correction
            and item_id in _ZERO_TO_TEN
            and spec.get("allow_unknown")
        ):
            if (verbal := self._verbal_severity(loaded, text)) is not None and (
                shown := render_value(spec, question, "unknown")
            ):
                # Sim review r29 (N12): "orta" / "hafif" to a 0-10 question, read with the signed words of
                # the verbal severity: no number is given, so the reply is the signed "Bilmiyorum" (it opens
                # the verbal question, t_severity_verbal), the words go with it; never asked in a loop.
                # The receipt shows the told word, the signed option label ("Orta"), not "Bilmiyorum":
                # display only, the code stays "unknown".
                shown = self.verbal_label(loaded, verbal, self.language_of(loaded)) or shown
                out = [
                    {
                        "code": "unknown",
                        "value": None,
                        "label": shown,
                        "quote": text.strip(),
                        "confirm_explicitly": False,
                        "confidence": "needs_check",
                        "related": [],
                    }
                ]
                source, abstain = "rules", None
        if item_id == _SITE_ITEM and department_code(loaded.state) == _FLANK_DEPT and bare_flank_said(text):
            # Pack revision 22 (P6, option (i)): a bare "böğrüm" in urology is the flank, never the chest.
            out = [c for c in out if c.get("code") != _CHEST_CODE]
        told_confirmed = told_check_confirmed(question, spec, out, intent, abstain, correction, stt_unsure)
        plain = told_confirmed and self._plain_absent_confirm(loaded, item_id, text)
        if told_confirmed and told_absent_check(question) and not plain:
            # Review of pack revision 22 (SC8): a told "no" is taken unchecked only on a plain "evet" /
            # "doğru" / "aynen" / "tamam" to the check, and never on an item a RED rule reads.
            told_confirmed = False
        if told_confirmed:
            for c in out:
                c["confidence"], c["confirm_explicitly"] = "confident", False
        # List items: what the words name, each to confirm, correct or type (never stored here).
        entries = None if intent else self.list_entries(language, item_id, spec, text, words)
        if question.get("told_list") and yes_no_reply(text) in ("yes", "no"):
            entries = None  # "evet"/"hayır" to the told-list check names no medicine
        # A list-opening yes/no answered by its entries ("metoklioprit"): yes plus those, to confirm.
        reply = None
        if not intent and not abstain and not correction and spec.get("kind") == "yes_no":
            if all(c.get("code") == "yes" for c in out):
                reply = await self.list_reply(db, loaded, item_id, language, text, words, not out)
        side = (
            None
            if topic is None
            else await side_replies.reply(self, db, loaded, item_id, spec, question, topic, text)
        )
        result = {
            "item_id": item_id,
            "language": language,
            "candidates": out,
            "needs_confirmation": True,
            "intent": intent,
            # Owner decisions 98, 99: the reply to a side question or an off-topic remark.
            "side": side,
            "source": source if out or intent or abstain or correction or told_declined else "none",
            # Why the reader gave no answer on purpose (the booth asks again / offers the choices).
            "abstain": abstain,
            # The reply restates an earlier yes/no answer ("ateş yok dedim"): not applied, not an answer.
            "correction": correction,
            # "dedim ya …" about what the story told (r10 M7): the told-check text, else None.
            "told_check": told_check,
            # Sim review r15 M8: the reply confirms the told value the question was put as a check of.
            "told_confirmed": told_confirmed,
            # A correction of the question's premise (``intent: "premise_denied"``): skip or ask again.
            "premise": premise,
            # The reply in standard written form, to show or read back instead of the raw typing.
            "display": self.list_text(item_id, self.display_text(loaded, text)),
            # The whole reply is only a yes/no ("he", "aynen", "yoo"): the answer to a pending
            # "Yani …, doğru mu?", never a free-text answer.
            "yes_no": yes_no_reply(text),
            # Sim review r13 M4: the read-back of a multi-choice reply names every option read, never
            # only the first ("Yani: Göbeğin altı, kasığın ortası" without "Yan taraf, bele doğru").
            "readback": ", ".join(str(c["label"]) for c in out)
            if spec.get("kind") == "multi_choice" and out
            else None,
            "entries": entries,
            "lexicon_version": self.lexicons.version
            if entries is not None and self.lexicons is not None
            else None,
            "stt_unsure": stt_unsure,
            # Yes plus the entries the reply named (``list_capture.list_reply``); None for any other reply.
            "list_reply": reply,
        }
        # RB-50: the reply, de-identified, and how it was read (pod only; records nothing for the booth).
        await traces.reading(self, db, loaded, item_id, text, result)
        return result

    def site_shown(self, item_id: str, question: Mapping[str, Any], value: Any, text: str, shown: str) -> str:
        """Sim review r11b m1: "Yani: Diğer" means nothing to the patient. With ONVIZIT_SITE_ASK (the
        body-site labels are draft), a site item's "Diğer"/"Başka bir yer" read from words that name a
        site with no option of its own shows that site's neutral label with its side: "Diğer: Sağ
        diz". Display only: the code stays, the patient's words are kept with the answer as its note."""
        if not self.s.settings.site_ask:
            return shown
        from onvizit_protocols.body_sites import load_body_sites

        table = load_body_sites()
        codes = value if isinstance(value, list) else [value]
        fallback = [c for c in codes if isinstance(c, str) and c in site_localise.FALLBACK_CODES]
        if item_id not in table.site_items() or not fallback:
            return shown
        option = next(
            (
                str(o.get("text_tr"))
                for o in question.get("options") or []
                if isinstance(o, Mapping) and o.get("code") == fallback[0] and o.get("text_tr")
            ),
            None,
        )
        named = []
        for hit in table.sites_in(tokens(text)):
            if not table.settled(hit) or not (
                set(table.item_values(item_id, [hit], fallback)) & set(fallback)
            ):
                continue
            named.append(site_localise.side_label(table, hit))
        if option is None or not named or option not in shown:
            return shown
        return shown.replace(option, f"{option}: {', '.join(dict.fromkeys(named))}", 1)

    def one_list_candidate(self, candidates: list[dict[str, Any]], text: str) -> list[dict[str, Any]]:
        """The candidates of a free-text medicine list as one value: every reading's words joined in
        the order given (a reading inside another dropped), plus every other medicine clause of the
        reply (``merge_medicine_text``). Checked with the patient when it joined anything."""
        values = [c for c in candidates if isinstance(c.get("value"), str) and str(c["value"]).strip()]
        if not values:
            return candidates
        parts: list[str] = []
        for c in values:
            v = str(c["value"]).strip()
            if fold(v) not in fold(", ".join(parts)):
                parts = [p for p in parts if fold(p) not in fold(v)] + [v]
        covered = []
        for c in values:
            quote = str(c.get("quote") or c["value"])
            at = text.find(quote)
            if at >= 0:
                covered.append((at, at + len(quote)))
        merged, added = merge_medicine_text(", ".join(parts), text, covered, lexicon=self.lexicons)
        first = values[0]
        joined = len(values) > 1 or bool(added)
        return [
            {
                **first,
                "value": merged,
                "quote": text.strip() if joined else first.get("quote"),
                "confirm_explicitly": any(bool(c.get("confirm_explicitly")) for c in values),
                "confidence": "needs_check" if joined else first.get("confidence"),
                "related": [],
            }
        ]

    async def list_reply(
        self,
        db: AsyncSession,
        loaded: Loaded,
        item_id: str,
        language: str,
        text: str,
        words: list[dict[str, Any]],
        unread: bool,
    ) -> dict[str, Any] | None:
        """The reply to a list-opening yes/no item read as "yes plus these entries": the rules first
        (lexicon, fuzzy and near-start names, ICD-10 codes); with nothing read (``unread``) and the GPU
        warm, the list-name lane may name the unmatched words from the lexicon's nearest names, else
        they are shown as the patient's own words, unverified. Never recorded here (P2)."""
        found = list_capture.list_reply(self.lexicons, item_id, language, text, words)
        if found is not None or not unread or self.lexicons is None:
            return found
        unknown = list_capture.model_words(self.lexicons, item_id, language, text)
        if unknown is None:
            return None
        phrase, kind, names = unknown
        if (await self.s.ai.current()).state != READY:
            return None
        if not await self.ai_allowed(db, loaded.session_id, "extraction"):
            return None
        idents = await self.known_identifiers(db, loaded)
        res = await self.s.inference.list_name(
            loaded.session_id, anonymise(phrase, idents), kind, names, language, idents
        )
        body = res.body or {}
        if not res.ok or body.get("degraded"):
            if not res.ok:
                await self.medlog_lane(db, loaded, res, False, None)
            return None
        await self.medlog_lane(db, loaded, res, True, f"item:{item_id}")
        name = body.get("name") if isinstance(body.get("name"), str) else None
        if name is None and body.get("looks_like_name") is not True:
            return None
        return list_capture.model_reply(self.lexicons, item_id, phrase, name)

    def list_entries(
        self, language: str, item_id: str, spec: dict[str, Any], text: str, words: list[dict[str, Any]]
    ) -> list[dict[str, Any]] | None:
        if spec.get("kind") != "free_text":
            return None
        found = list_capture.interpret_entries(self.lexicons, item_id, language, text, words)
        if self.med_checks is not None:
            found = list_capture.mark_clarify(item_id, text, found)
        return found

    def _answer_beside(
        self, loaded: Loaded, item_id: str, terms: Any, text: str, red_flag: bool
    ) -> list[dict[str, Any]]:
        """Sim review r25 D4: the reading of the pieces of ``text`` that are no question, as checked
        candidates; [] when nothing is left or it is no plain answer (an intent, an abstention)."""
        rest = dialogue.answer_part(text)
        if not rest or rest == text.strip():
            return []
        if not red_flag and not answer_beside_said(terms, rest):
            return []  # on-site r17: "doktorum emekli oldu dediler, kim bakacak?" answers nothing
        got = understand(terms, rest, self.answered_terms(loaded, item_id), self.lexicons)
        if got.intent is not None or got.abstain is not None or got.corrects_item or not got.candidates:
            return []
        return [
            {
                "value": c.value,
                "quote": text.strip(),
                "confirm_explicitly": red_flag,
                "confidence": "needs_check",
                "related": [],
            }
            for c in got.candidates
        ]

    async def clarify(
        self,
        db: AsyncSession,
        session_id: uuid.UUID,
        item_id: str,
        entry: dict[str, Any],
        history: list[Any],
        mode: str,
    ) -> dict[str, Any]:
        """The next step of the clarification of one medicine of the list answer being given
        (``list_capture.clarify_step``): lexicon names to pick, a narrowing question or the end.
        Records nothing (P2): the taps come back with ``POST /answers`` and are recomputed there."""
        loaded = await self.load_open(db, session_id)
        await self.require_scope(db, session_id, consent.HEALTH_DATA)
        if self.med_checks is None or self.lexicons is None:
            raise SafeError("not_found", "Bulunamadı.", status_code=404)
        if list_capture.list_kind(item_id) != "medicines":
            raise invalid("invalid_answer")
        if get(loaded.state, "screen") != "question" or item_id not in {
            loaded.current_question(),
            loaded.outstanding_question(),
        }:
            raise conflict("question_mismatch", "Bu soru şu an sorulmuyor.")
        return list_capture.clarify_step(self.lexicons, self.med_checks, entry, history, mode)

    def answered_terms(self, loaded: Loaded, current: str) -> list[ItemTerms]:
        """Reader terms of the yes/no items answered so far, other than ``current``: what a reply may
        restate ("ateş yok dedim")."""
        answered = {
            e.payload.get("item_id")
            for e in loaded.events
            if e.type == "answer_recorded"
            and e.payload.get("item_id") != current
            and e.payload.get("value") != "not_understood"
        }
        dept = department_code(loaded.state)
        if not answered or not dept:
            return []
        return [
            item_terms_of(spec)
            for spec in catalogue(self.s.registry, dept, [])
            if spec["item_id"] in answered and spec.get("kind") == "yes_no"
        ]

    async def premise_plan(
        self, db: AsyncSession, loaded: Loaded, item_id: str, premise: Premise
    ) -> PremisePlan:
        """The effect of a correction of the booth (live booth 2026-12-12: "basim agriyo dedim belim
        degil" to "Bel ağrınızla birlikte …"). The denied premise becomes a told "no" for the pack's
        yes/no item that names it ("Bel ağrısı"), the restated words are read again by the story rules
        (told facts; else kept as the complaint note when the complaint is not told yet), all pending
        for the end check (P2). The asked item is passed over as not applicable only where the engine
        takes it (``premise_skip_allowed``: never a red flag or RED-rule item unless its opening trigger
        reads the denied premise, P6); it is never recorded as a "no" (P9)."""
        state = loaded.state
        dept = department_code(state)
        try:
            pack = self.s.registry.pack(dept) if dept else None  # type: ignore[attr-defined]
        except KeyError:
            pack = None
        if not dept or pack is None or not isinstance(getattr(pack, "items", None), Mapping):
            return PremisePlan(False, None, (), (), premise.said)
        specs = catalogue(self.s.registry, dept, [])
        answers = {
            k: (v.get("value") if isinstance(v, dict) else v)
            for k, v in (to_plain(get(state, "answers")) or {}).items()
        }
        skipped = set(to_plain(get(state, "skipped")) or [])
        pending = to_plain(get(state, "pending_confirmations")) or []
        waiting = {str(f.get("item_id")) for f in pending}
        told = {str(f.get("item_id")): f.get("value") for f in pending}
        taken = set(answers) | skipped | waiting | {item_id, loaded.outstanding_question()}
        premise_item = None
        if premise.denied is not None:
            premise_item = next(
                (
                    c["item_id"]
                    for c in specs
                    if c.get("kind") == "yes_no"
                    and c["item_id"] != item_id
                    and premise_label(premise.denied, str(c.get("label_tr") or ""))
                ),
                None,
            )
        facts: list[tuple[str, Any, tuple[tuple[int, int], ...]]] = []
        validate = getattr(self.s.engine, "validate_answer", None)
        # Once triage is RED (the RED core interview), no told facts are taken from a reply, as for any
        # answer: only the asked item's skip is decided.
        final = bool(get(state, "final_check")) or get(state, "red") is not None
        by_id = {c["item_id"]: c for c in specs}
        replaced: set[str] = set()
        gate = await self._denied_gate(db, loaded, pack, item_id, premise, answers, by_id)
        if gate is not None:
            # Sim review r14 M3: "ağrı yok ki, kaşıntı var dedim" to "Ağrınız nerede?" answers the gate
            # itself ("Şu anda ağrı: Hayır", pending, P2): a told or implied "yes" steps aside for it.
            premise_item = gate
            if not final and gate not in answers and told.get(gate) != "no":
                facts.append((gate, "no", ()))
                if gate in waiting:
                    replaced.add(gate)
                told = {**told, gate: "no"}
        elif (
            premise_item is not None
            and not final
            and premise_item not in taken
            and not by_id[premise_item].get("red_flag")
        ):
            facts.append((premise_item, "no", ()))
            told = {**told, premise_item: "no"}
        noted: list[tuple[str, Any]] = []
        site_label: str | None = None
        if premise.said and not final:
            active = set(to_plain(get(state, "active_items")) or eligible_ids(state))
            fill = [
                c
                for c in specs
                if c["item_id"] in active
                and not c.get("red_flag")
                and not c.get("derived_from")
                and c["item_id"] not in taken | {premise_item}
            ]
            story = await self.narrative_text(db, loaded)
            pediatric = bool(_PEDIATRIC.search(fold(dept)))
            for told_id, value, spans in reply_facts_from_text(
                premise.said, fill, pediatric, story, self.lexicons, item_id
            ):
                if callable(validate) and not validate(state, told_id, value):
                    continue
                facts.append((told_id, value, tuple(spans)))
                noted.append((told_id, value))
            # Live bug 2026-12-12: the site the words name ("gotum agriyo", "dizim dedim") fills the
            # site items; a told site the patient corrects is replaced, never kept beside the new one.
            site_specs = [
                c
                for c in specs
                if c["item_id"] in active
                and not c.get("red_flag")
                and not c.get("derived_from")
                and c["item_id"] not in set(answers) | skipped | {item_id}
            ]
            note = site_localise.note_of(loaded.events)
            reading = site_localise.read(premise.said, site_specs, note, told, pediatric, correction=True)
            done = {f[0] for f in facts}
            for told_id, value, a, b, replaces in reading.facts:
                if told_id in done or (told_id in taken and not replaces):
                    continue
                if callable(validate) and not validate(state, told_id, value):
                    continue
                facts.append((told_id, value, ((a, b),)))
                noted.append((told_id, value))
                if replaces:
                    replaced.add(told_id)
            site_label = site_localise.site_label(site_localise.load_body_sites(), reading)
            complaint = by_id.get(COMPLAINT_ITEM)
            if not noted and complaint is not None and COMPLAINT_ITEM not in taken:
                note = self.display_text(loaded, premise.said)
                facts.append((COMPLAINT_ITEM, note, ((0, len(premise.said)),)))
                noted.append((COMPLAINT_ITEM, None))
        # Sim review r27 D1: the patient told Vela's check the earlier yes is gone (kept for red flags).
        gone = answers.get(premise_item) == "yes" and premise_check.gone(loaded, premise_item)
        skip = premise.denied is not None and premise_skip_allowed(
            pack, item_id, premise_item, answers, told, gone
        )
        return PremisePlan(
            skip,
            premise_item,
            tuple(facts),
            tuple(noted),
            premise.said,
            frozenset(replaced),
            site_label,
            gate if gate is not None and not final and gate not in answers else None,
            skip and gone,
        )

    async def _denied_gate(
        self,
        db: AsyncSession,
        loaded: Loaded,
        pack: Any,
        item_id: str,
        premise: Premise,
        answers: Mapping[str, Any],
        by_id: Mapping[str, Mapping[str, Any]],
    ) -> str | None:
        """Sim review r14 M3: the pain gate (``told_derivations.gate_of``: "Şu anda ağrı" for the generic
        pain block, "Göğüs ağrısı" for the chest-pain set) a denied pain on one of its follow-ups answers
        "no". None when the denial is of another part, the gate is a red flag or was answered by the
        patient (their confirmed answer stands, as ``premise_skip_allowed`` says), or when the restated
        words are themselves what the chest-pain item asks ("ağrı yok, sıkışma var": a pressure is a
        "Göğüs ağrısı" by its signed text) outside a breathing story (sim review r14 M5)."""
        if premise.denied is None:
            return None
        gate = gate_of(pack, item_id)
        if gate is None or gate not in PAIN_GATES or gate not in by_id or by_id[gate].get("red_flag"):
            return None
        if premise.denied != PAIN and not premise_label(
            premise.denied, str(by_id[gate].get("label_tr") or "")
        ):
            return None
        if gate in answers:
            return None
        said = tokens(premise.said or "")
        if gate == CHEST_PAIN_ITEM and tightness_named(said):
            story = await self.narrative_text(db, loaded)
            if not asthma_story([tokens(story)]):
                return None
        return gate

    async def retract_after_gate(self, db: AsyncSession, loaded: Loaded, gate: str, reason: str) -> None:
        """Sim review r14 M3/M4: once ``gate`` is no longer "yes" (a denied pain, a rejected or changed
        told fact at the end check, an answered "no"), the answers and pending facts of what its module
        alone opened are taken back in one ``answers_retracted`` event (P7, P15), so the summary never
        holds "Şu anda ağrı: Hayır" beside "Ağrının sıklığı: Gelip gidiyor". Never after RED; the engine
        checks the same rule again (``told_derivations.gate_retractions``)."""
        if get(loaded.state, "red") is not None:
            return
        dept = department_code(loaded.state)
        try:
            pack = self.s.registry.pack(dept) if dept else None  # type: ignore[attr-defined]
        except KeyError:
            return
        if pack is None or not isinstance(getattr(pack, "items", None), Mapping):
            return
        gone = gate_retractions(pack, loaded.state, gate)
        if gone:
            await self.append(
                db, loaded, "answers_retracted", {"gate": gate, "item_ids": gone, "reason": reason}
            )

    def noted_text(self, loaded: Loaded, item_id: str, value: Any, language: str) -> str:
        """What ``correction_noted`` says was noted, from signed pack texts only (never the patient's
        words): the item's label in ``language`` (Turkish when that language has none), with the
        signed option texts of a choice value ("Ağrının yeri: Baş")."""
        dept = department_code(loaded.state) or ""
        localized = getattr(self.s.registry, "localized", None)
        for lang in dict.fromkeys((language, "tr")):
            try:
                loc = localized(dept, lang) if callable(localized) else None
            except (KeyError, ValueError):
                continue
            label = loc.labels.get(item_id) if loc is not None else None
            if not label:
                continue
            codes = value if isinstance(value, list) else [value] if isinstance(value, str) else []
            options = [loc.options.get(item_id, {}).get(str(c)) for c in codes]
            shown = [o for o in options if o]
            return f"{label}: {', '.join(shown)}" if shown and len(shown) == len(codes) else str(label)
        spec = next((c for c in catalogue(self.s.registry, dept, []) if c["item_id"] == item_id), {})
        return str(spec.get("label_tr") or item_id)

    async def record_premise(
        self, db: AsyncSession, loaded: Loaded, item_id: str, plan: PremisePlan, mode: str
    ) -> None:
        """The told facts of a correction (``premise_plan``), in the reply's own event (P15); the
        restated words are vaulted (no PHI in the log), free-text values too."""
        if not plan.facts:
            return
        ref = await self.s.vault.put_text(db, loaded.session_id, "reply", plan.said or "-")
        by_id = {c["item_id"]: c for c in catalogue(self.s.registry, department_code(loaded.state) or "", [])}
        facts = []
        for told_id, value, spans in plan.facts:
            if isinstance(value, str) and (by_id.get(told_id) or {}).get("kind") == "free_text":
                value = await self.s.vault.put_text(db, loaded.session_id, "answer_text", value)
            facts.append(
                {
                    "fact_id": str(uuid7()),
                    "item_id": told_id,
                    "value": value,
                    "spans": [{"start": a, "end": b} for a, b in spans],
                    "source_text_ref": ref,
                    "run_id": None,
                    "filled_by": "premise_denied",
                    **({"replaces": True} if told_id in plan.replaces else {}),
                }
            )
        await self.append(
            db,
            loaded,
            "facts_extracted",
            {
                "run_id": None,
                "facts": facts,
                "yellow_review": [],
                "skipped": None,
                "origin": "reply",
                "reply_to": item_id,
                "text_ref": ref,
                "source": "voice" if mode == "voice" else "typed",
            },
        )

    @staticmethod
    def list_text(item_id: str, text: str) -> str:
        """A list item's free text without the patient's said-words ("ağrı kesici dedim. adını bilmem"
        → "ağrı kesici. adını bilmem", sim review r7 R7-m6); any other text as it is."""
        if item_id == "allergy_more" and allergy_more_none(text):
            return "Yok"  # Sim review r17 m1: "yok başka yok" is no other allergy, never an allergy's name
        if list_capture.list_kind(item_id) is None and item_id not in SAID_FILLER_LISTS:
            return text
        # Sim review r12 M8: "kızım", "evladım", "saydım ya" never stay in a stored list either.
        return strip_list_filler(strip_said_words(text))

    def tidy_complaint(self, loaded: Loaded, obj: Any) -> Any:
        """Sim review r9 m6: the complaint row of a summary in standard written form as a whole
        (``display_text`` over the joined story fragments, the punctuation of the joins tidied:
        "bakmak., bir de" → "bakmak. bir de"). Display only; the verbatim turns stay the evidence."""
        if isinstance(obj, list):
            return [self.tidy_complaint(loaded, x) for x in obj]
        if not isinstance(obj, dict):
            return obj
        out = {k: self.tidy_complaint(loaded, v) for k, v in obj.items()}
        if out.get("item_id") == COMPLAINT_ITEM and isinstance(out.get("value_tr"), str):
            out["value_tr"] = tidy_joins(self.display_text(loaded, out["value_tr"]))
        return out

    def display_text(self, loaded: Loaded, text: str) -> str:
        """Patient text in its standard written form (Turkish sessions: ``normalise_tr``, deterministic,
        no model). For display, read-back and summary only; the verbatim text stays the evidence."""
        # Pack revision 22 (P6, option (i)): the quote is never respelled to another organ ("bogrum").
        return normalise_tr(text, respell_organs=False) if self.language_of(loaded) == "tr" else text

    def derived_values(
        self, loaded: Loaded, item_id: str, question: dict[str, Any], value: Any, text: str | None
    ) -> list[dict[str, Any]]:
        """Values of ``item_id``'s derived items that this answer's own words state ("6 gündür" on
        ``onset`` → ``onset_unit`` gun, ``onset_amount`` 6). Only when the deterministic reader finds
        exactly one reading of ``text`` and it is the confirmed ``value``; never from the model."""
        if not isinstance(text, str) or not text.strip() or value in (None, "unknown"):
            return []
        dept = department_code(loaded.state)
        derived = (
            {c["item_id"] for c in catalogue(self.s.registry, dept, []) if c.get("derived_from") == item_id}
            if dept
            else set()
        )
        if not derived:
            return []
        spec = self.item_spec(loaded, item_id)
        if item_id == SEVERITY_ITEM and SEVERITY_PEAK_ITEM in derived:
            # Sim review r8 F10: "şu an 3 ama ağrı tutunca 8 9" → severity 3, worst moment 9.
            peak = peak_from_reply(text, value, spec.get("min") or 0, spec.get("max") or 10)
            related = {"item_id": SEVERITY_PEAK_ITEM, "value": peak}
            return [related] if peak is not None and self.related_ok(loaded, related) else []
        read = understand(item_terms_of(spec, question), text, lexicon=self.lexicons).candidates
        if len(read) != 1 or read[0].value != value:
            return []
        return [
            {"item_id": i, "value": v}
            for i, v in read[0].related
            if i in derived and self.related_ok(loaded, {"item_id": i, "value": v})
        ]

    async def context_markers(
        self,
        db: AsyncSession,
        loaded: Loaded,
        item_id: str,
        text: str | None,
        entries: list[dict[str, Any]] | None = None,
    ) -> list[dict[str, Any]]:
        """Pack revision 15 (sign-off items 1 and 4): the staff-only markers a medicine or allergy list
        answer sets (``allergy_group_clash``: a medicine of a signed allergy group the patient is
        allergic to, which opens the current-reaction red flags; ``on_blood_thinner``: an
        anticoagulant or antiplatelet, which opens the bleeding question). Exact lexicon readings of
        the answer's own words and of the other list's recorded entries only; "yes" only, never "no"."""
        if item_id not in ("medicine_list", "allergy_list") or not isinstance(text, str) or not text.strip():
            return []
        lex, checks = self.lexicons, self.med_checks
        if lex is None:
            return []
        from .staff_view import stored_list_entries

        derived = self._derived_of(loaded, item_id)
        out: list[dict[str, Any]] = []
        meds: list[str] = []
        allergies: list[str] = []
        if item_id == "medicine_list":
            read = [e for e in parse_medicines(text, lex) if e.match == "exact" and e.ingredient]
            meds = [str(e.ingredient) for e in read]
            # Sim review r18 C2: the blood-thinner marker (the staff story's "Kan sulandırıcı …" line) only
            # from an entry the patient kept: with the booth's entries sent, one of those confirmed,
            # corrected, picked or typed; a denied name ("coraspin değil") is never read at all.
            kept = _kept_ingredients(entries, lex)
            thinners = [e for e in read if kept is None or e.ingredient in kept]
            if "on_blood_thinner" in derived and any(
                e.drug_class in mc.BLOOD_THINNER_CLASSES for e in thinners
            ):
                out.append({"item_id": "on_blood_thinner", "value": "yes"})
        else:
            allergies = [
                str(e.ingredient or e.code)
                for e in parse_allergies(text, lex)
                if e.match == "exact" and (e.ingredient or e.code)
            ]
        if "allergy_group_clash" in derived and checks is not None and (meds or allergies):
            other = "allergy_list" if item_id == "medicine_list" else "medicine_list"
            stored = await stored_list_entries(self, db, loaded)
            for x in stored.get(other, (None, []))[1]:
                key = x.get("ingredient") or (x.get("code") if other == "allergy_list" else None)
                if isinstance(key, str):
                    (allergies if other == "allergy_list" else meds).append(key)
            if mc.allergy_group_clash(meds, allergies, lex, checks):
                out.append({"item_id": "allergy_group_clash", "value": "yes"})
        return [r for r in out if self.related_ok(loaded, r)]

    def _derived_of(self, loaded: Loaded, item_id: str) -> set[str]:
        """The derived items ``item_id``'s answer may fill (``derived_from`` or ``derived_also_from``)."""
        dept = department_code(loaded.state)
        if not dept:
            return set()
        return {
            c["item_id"]
            for c in catalogue(self.s.registry, dept, [])
            if c.get("derived_from") == item_id or item_id in (c.get("derived_also_from") or ())
        }

    def related_ok(self, loaded: Loaded, related: dict[str, Any]) -> bool:
        """A related value is offered only for an item of this pack that it renders for."""
        try:
            spec = self.item_spec(loaded, related.get("item_id"))
        except SafeError:
            return False
        return render_value(spec, {}, related.get("value")) is not None

    async def finish_early(self, db: AsyncSession, session_id: uuid.UUID, reason: str) -> dict[str, Any]:
        loaded = await self.load_open(db, session_id)
        self.require_screen(loaded, "question")
        before = triage_of(loaded.state), get(loaded.state, "screen")
        await self.append(db, loaded, "finish_early_requested", {"reason": reason})
        FINISH_EARLY.inc()
        return await self.finish(db, loaded, *before)

    # ------------------------------------------------------------------ summary, readback, signature

    async def patient_summary(self, db: AsyncSession, session_id: uuid.UUID) -> dict[str, Any]:
        """``GET /summary``: the patient's summary, only from the end check on (sim review r11, C3).
        Before it, the triage level is the engine's default (GREEN) and the closing line the pack's, so
        an empty or failed intake would read as a verdict: 409 ``invalid_screen``."""
        loaded = await self.load(db, session_id)
        await self.require_scope(db, session_id, consent.HEALTH_DATA)
        self.require_screen(loaded, *SUMMARY_SCREENS)
        return await self.summary(db, session_id, loaded)

    async def readback_speech(self, db: AsyncSession, session_id: uuid.UUID) -> tuple[str, str]:
        """The text "Dinle" reads aloud: the patient's own read-back, built here (the client never chooses
        what is sent). In the cloud speech is rendered by a provider abroad, so the AI / cross-border
        consent of this session is required; without it nothing is sent (owner decision on gap G3,
        2026-12-14). On the pod the voice is the hospital's own and needs no such consent
        (``consent.speech_needs_ai``)."""
        loaded = await self.load(db, session_id)
        await self.require_scope(db, session_id, consent.HEALTH_DATA)
        self.require_screen(loaded, *SUMMARY_SCREENS)
        if consent.speech_needs_ai(self.s.settings):
            await self.require_scope(db, session_id, consent.AI_CROSS_BORDER)
        summary = await self.summary(db, session_id, loaded)
        return str(summary["readback_text_tr"]), str(summary["language"])

    async def session_speech(self, db: AsyncSession, session_id: uuid.UUID, text: str) -> tuple[str, str]:
        """Other speech of a session (chat bubbles, the RED script fallback), in the session language.
        In the cloud: with the AI / cross-border consent any text is spoken; without it only a signed static
        text (owner decision on gap G14, 2026-12-14); otherwise 403 and nothing is sent. On the pod the voice
        is the hospital's own, so any text is spoken without that consent (``consent.speech_needs_ai``)."""
        loaded = await self.load(db, session_id)
        language = self.language_of(loaded)
        if not consent.speech_needs_ai(self.s.settings) or consent.AI_CROSS_BORDER in await self.scopes(
            db, session_id
        ):
            return text, language
        if static_speech.is_static(self.s.settings, language, text):
            return static_speech.norm(text), language
        raise consent_required(consent.AI_CROSS_BORDER)

    async def speak(
        self,
        db: AsyncSession,
        session_id: uuid.UUID,
        text: str,
        language: str,
        *,
        speaker: str | None = None,
        live: bool = False,
    ) -> dict[str, str]:
        """One line spoken in this session, and who speaks it (owner decision 103). The intended speaker is
        the host: her own cloud clip of the exact text when it exists (with a clip manifest), else live
        speech by the session's live speaker. When Viva's cloud voice fails mid-session the line goes to
        Vela, never to an on-prem imitation of Viva; when no voice answers, 503 and the text stays.
        ``live``: the booth could not play the stored clip (#425: a pod whose clip files are missing
        answers every clip with 503), so the line is spoken live and the stored clip is not offered again.

        ``speaker="vela"`` (owner addendum 2026-12-22, item 7): the booth has no playable pre-rendered clip
        for the line (its own clip is missing on this pod, or the line is Vela's). Vela says it, live, with
        the on-prem voice only: never a stored clip of the text, never the host's voice in her place.

        Owner decision 202: a told confirmation (:meth:`told_confirmation`) is Vida's. On the pod, with the
        colleague part of the booth, he says it live in his own male voice of the pod's text-to-speech (the
        speech service keeps it, so a repeat plays at once); when he has no such voice it is Vela's, as
        before."""
        loaded = await self.load(db, session_id)
        if (
            self.s.settings.deployment == "onprem"
            and self.told_confirmation(text, language)
            and await self.colleague_on(db, loaded)
        ):
            url = await self.s.inference.tts(text, language, voices.TOLD_CONFIRM_SPEAKER)
            if url is not None:
                return {"clip_url": url, "speaker": voices.TOLD_CONFIRM_SPEAKER}
        if speaker == "vela":
            # Owner decision 181: her own shipped (cloud) clip of exactly this text, under her own key.
            shipped = self.vela_clip(loaded, text, language)
            if shipped is not None:
                return {"clip_url": shipped, "speaker": "vela"}
            url = await self.s.inference.tts(text, language, "vela")
            if url is None:
                raise SafeError(
                    "voice_unavailable",
                    "Sesli okuma şu anda kullanılamıyor.",
                    status_code=503,
                    retryable=True,
                )
            return {"clip_url": url, "speaker": "vela"}
        pin = voice_identity.pin_of(self, loaded)
        decided = pin.resolve("viva", None)
        if not live and (self.s.settings.clips_manifest or self.s.catalogue is not None):
            try:
                sha = clip_sha256(normalise_clip_text(text, language), language)
            except (ValueError, KeyError):
                sha = None
            if sha is not None and (
                sha in shipped_clips(self.s.settings.clips_manifest)
                or (self.s.catalogue is not None and sha in self.s.catalogue.voice_assets)
            ):
                decided, url = voice_identity.line(self, pin, sha, language, clip_url=clip_url(sha))
                if url is not None:
                    return {"clip_url": url, "speaker": decided.speaker}
        # Owner decision 183: on the pod a live line of the host is asked as hers first (no speaker named):
        # the speech service answers with her shipped clip or her own female on-prem voice where there is
        # one, else Vela, and says who.
        first = "viva" if self.s.settings.deployment == "onprem" else decided.speaker
        for speaker in dict.fromkeys((first, "vela")):
            said = getattr(self.s.inference, "tts_said", None)
            if said is not None:
                url, who = await said(text, language, speaker)
            else:
                url, who = await self.s.inference.tts(text, language, speaker), speaker
            if url is not None:
                return {"clip_url": url, "speaker": who}
        raise SafeError(
            "voice_unavailable", "Sesli okuma şu anda kullanılamıyor.", status_code=503, retryable=True
        )

    def told_confirmation(self, text: str, language: str) -> bool:
        """Owner decision 202: ``text`` is a told confirmation, the check of what the story already told: the
        signed templates ``told_confirm`` ("Anlattığınıza göre: …: …. Doğru mu?", the told-list check too)
        and ``told_confirm_absent``, or a pack item's own signed told line (``item:<id>:told``,
        ``item:<id>:told_proxy``: "…söylediniz. Doğru anladım mı?") in the session language."""
        directory = getattr(self.s.registry, "phrases_dir", None)
        if directory is not None and is_told_confirm(directory, language, text):
            return True
        try:
            key = clip_sha256(normalise_clip_text(text, language), language)
        except (ValueError, KeyError):
            return False
        return key in told_line_keys(self.s.registry, language)

    async def summary(
        self, db: AsyncSession, session_id: uuid.UUID, loaded: Loaded | None = None
    ) -> dict[str, Any]:
        """The patient's own read-back summary in the session language (what they read and sign).
        Every answered item records its source and confirmation (data integrity, inside the hash)."""
        loaded = loaded or await self.load(db, session_id)
        await self.require_scope(db, session_id, consent.HEALTH_DATA)
        language = self.language_of(loaded)
        base = await self._summary_view(db, loaded, language)
        if self.s.settings.premise_note and language == "tr":
            staff_view.apply_premise_notes(base, staff_view.premise_notes(loaded))
        await self._provenance(db, loaded, base)
        if not isinstance(base.get("readback_text_tr"), str):
            # The read-back is patient-facing and signed: never model-written (owner rule, 2026-12-12). An
            # engine without the story brief reads the deterministic text from the answered rows. Owner
            # report 2026-12: the engine's brief history may be empty (nothing but the story's own words
            # was confirmed); it is never replaced by the raw rows.
            base["readback_text_tr"] = deterministic_readback(base)
        base["language"] = language
        base["document_hash"] = document_hash(base)
        return base

    async def _summary_view(self, db: AsyncSession, loaded: Loaded, language: str) -> dict[str, Any]:
        lists = await staff_view.list_entries_by_item(self, db, loaded)
        try:
            # The medicine entries recorded with the list answer, for the story brief's medicine clauses.
            raw = self.s.engine.patient_summary(loaded.state, language, lists=lists)  # type: ignore[call-arg]
        except TypeError:
            try:
                raw = self.s.engine.patient_summary(loaded.state, language)  # type: ignore[call-arg]
            except TypeError:  # an engine without languages renders Turkish
                raw = self.s.engine.patient_summary(loaded.state)
        raw = to_plain(raw) or {}
        raw.pop("document_hash", None)
        base = self.tidy_complaint(loaded, await self.s.vault.resolve_refs(db, raw))
        if isinstance(base.get("readback_text_tr"), str):
            # The story brief with the patient's own words put in: no doubled full stop (display only).
            base["readback_text_tr"] = tidy_story_text(base["readback_text_tr"])
        base.setdefault("sections", [])
        rows = [i for sec in base["sections"] for i in sec.get("items") or [] if isinstance(i, dict)]
        if language == "tr":
            self.list_rows_shown(rows)
        verbal = self.verbal_shown(loaded)
        for row in rows:
            code = verbal.get(str(row.get("item_id")))
            if code is not None and row.get("status") == "unknown":
                # Sim review r29 (N12): "orta" said to a 0-10 question is stored as the signed
                # "Bilmiyorum"; the patient reads the word they said, the signed option label of the
                # verbal severity ("Orta"). Display only: the stored answer and triage are unchanged.
                row["value_tr"] = self.verbal_label(loaded, code, language) or row.get("value_tr")
        for section in base["sections"]:
            for item in section.get("items") or []:
                notes = [
                    self.display_text(loaded, str(e["ref"]))
                    for e in item.get("evidence") or []
                    if isinstance(e, Mapping) and e.get("kind") == "note" and isinstance(e.get("ref"), str)
                ]
                if notes and item.get("status") == "answered":
                    # The patient's own words kept with a coded answer ("Başka bir hastalık (babamda
                    # kanser vardı)"): in the summary they read and sign and in the read-back, never dropped.
                    item["value_tr"] = f"{item.get('value_tr')} ({'; '.join(notes)})"
        if isinstance(base.get("readback_text_tr"), str):
            # Sim review r17 m3: "4 5 ay" read back as the range said, never one end of it.
            answers = to_plain(get(loaded.state, "answers")) or {}
            base["readback_text_tr"] = with_onset_range(base["readback_text_tr"], rows, answers, language)
        text = base.get("readback_text_tr")
        own = self._own_words(loaded, base)
        if isinstance(text, str) and text and not keeps_patient_words(text, own):
            # Sim review r15 m6: first the brief with its medicine and allergy sentences reading the rows
            # (the complaint, the onset and the told findings stay); only when that still drops a word
            # the old fallback below, which reads the onset and the lists alone.
            swapped = brief_with_list_rows(text, rows, language)
            if keeps_patient_words(swapped, own):
                base["readback_text_tr"] = swapped
            else:
                # The brief reads the medicines from the lexicon entries, so it can leave out a word the
                # lexicon does not know ("zırtapozin"): read it again from the rows, which carry every
                # word (never dropped). Owner report 2026-12: only the rows the brief history reads.
                READBACK_DROPPED.inc()
                base["readback_text_tr"] = deterministic_readback(base, BRIEF_ROWS)
        base.setdefault("triage", {"level": triage_of(loaded.state)["level"], "patient_text_tr": ""})
        return base

    def list_rows_shown(self, rows: list[dict[str, Any]]) -> None:
        """Sim review r15 M3, m5: the answered medicine, allergy and condition rows show the entries the
        lexicon reader takes, the rest as the patient's note ("Beloc (tansiyon hapı), Ator; …"), and
        "Uzun süreli hastalıklar" names the known conditions answered "yes" on their own rows. Display
        only: the stored words stay the evidence, triage never reads these."""
        for row in rows:
            kind = list_capture.list_kind(str(row.get("item_id")))
            if kind is None or row.get("status") != "answered" or not isinstance(row.get("value_tr"), str):
                continue
            if self.lexicons is not None:
                said = row["value_tr"]
                row["value_tr"] = list_display_tr(kind, said, self.lexicons)
                if kind == "allergies":
                    row["value_tr"] = _with_denials(row["value_tr"], said)
        shown = condition_list_shown(rows)
        if shown is not None:
            for row in rows:
                if row.get("item_id") == "chronic_illness_list":
                    row["value_tr"] = shown

    async def _provenance(self, db: AsyncSession, loaded: Loaded, summary: dict[str, Any]) -> None:
        """Where each answered fact came from (``narrative`` or ``answer``) and whether the patient
        confirmed it; facts still awaiting confirmation are listed by item id. Not a clinician view."""
        for section in summary.get("sections") or []:
            for item in section.get("items") or []:
                if item.get("status") not in {"answered", "unknown"}:
                    continue
                evidence = [e for e in item.get("evidence") or [] if isinstance(e, dict)]
                narrative = any(
                    e.get("kind") in ("narrative_span", "reply_span", "audio_segment") for e in evidence
                )
                implied = any(e.get("kind") == "implied" for e in evidence)
                item["source"] = "narrative" if narrative else "implied" if implied else "answer"
                item["confirmed"] = True  # the engine records an answer only after confirmation
        pending = to_plain(get(loaded.state, "pending_confirmations")) or []
        summary["unconfirmed"] = sorted({str(f.get("item_id")) for f in pending if isinstance(f, dict)})

    def _own_words(self, loaded: Loaded, base: Mapping[str, Any]) -> list[str]:
        """The texts of the summary the read-back must carry word for word: the answered lists the
        brief history reads (owner report 2026-12: medicines and allergies, ``BRIEF_ROWS``), with the
        words kept with them. Every other answer, an "other" choice's words included, reads in its own
        summary row, never in the brief."""
        dept = department_code(loaded.state)
        free = {
            str(spec["item_id"])
            for spec in (catalogue(self.s.registry, dept, []) if dept else [])
            if spec.get("kind") == "free_text"
        }
        out: list[str] = []
        for sec in base.get("sections") or []:
            for i in sec.get("items") or []:
                if i.get("status") != "answered" or i.get("item_id") not in BRIEF_LISTS:
                    continue
                if i.get("item_id") in free and isinstance(i.get("value_tr"), str):
                    out.append(i["value_tr"])
                out += [
                    str(e["ref"])
                    for e in i.get("evidence") or []
                    if isinstance(e, Mapping) and e.get("kind") == "note" and isinstance(e.get("ref"), str)
                ]
        return out

    async def edit_summary(
        self,
        db: AsyncSession,
        session_id: uuid.UUID,
        item_id: str,
        value: Any,
        entries: list[dict[str, Any]] | None = None,
    ) -> dict[str, Any]:
        loaded = await self.load_open(db, session_id)
        await self.require_scope(db, session_id, consent.HEALTH_DATA)
        self.require_screen(loaded, "summary")
        spec = self.item_spec(loaded, item_id)
        if isinstance(value, dict):
            stored = await self.typed_edit_value(db, session_id, spec, value)
        else:
            # typed value for choice/number items; only free_text is vaulted (as a txt_ reference)
            raw = text_to_value(spec, value) if isinstance(value, str) else value
            stored = await self._validate_answer(db, session_id, spec, raw, False)
        before = triage_of(loaded.state), get(loaded.state, "screen")
        payload = {"item_id": item_id, "value": stored}
        payload |= await self._list_payload(db, loaded, item_id, self._edit_words(value), entries)
        await self.append(db, loaded, "summary_edited", payload)
        await self.finish(db, loaded, *before)
        return await self.summary(db, session_id, loaded)

    @staticmethod
    def _edit_words(value: Any) -> str:
        """The words of an edit or correction (a typed string, or ``{"text": …}``/``{"value": …}``)."""
        if isinstance(value, dict):
            value = value.get("text") if isinstance(value.get("text"), str) else value.get("value")
        return value if isinstance(value, str) else ""

    async def approve(
        self, db: AsyncSession, session_id: uuid.UUID, section_ids: list[str] | str, document_hash: str
    ) -> dict[str, Any]:
        loaded = await self.load_open(db, session_id)
        self.require_screen(loaded, "summary")
        # RB-47: a child's red-flag, medicine and allergy answers are confirmed by a parent first.
        await answerer_view.require_parent_check(self, db, loaded)
        current = await self.summary(db, session_id, loaded)
        if current["document_hash"] != document_hash:
            raise conflict("document_changed", "Özet değişti. Lütfen yeniden kontrol edin.")
        before = triage_of(loaded.state), get(loaded.state, "screen")
        await self.append(
            db,
            loaded,
            "summary_approved",
            {"section_ids": section_ids, "document_hash": document_hash, "language": current["language"]},
        )
        return await self.finish(db, loaded, *before)

    async def readback(
        self,
        db: AsyncSession,
        session_id: uuid.UUID,
        audio: bytes,
        content_type: str,
        document_hash: str,
        duration_ms: int,
        transcript: str | None,
    ) -> dict[str, Any]:
        loaded = await self.load_open(db, session_id)
        await self.require_scope(db, session_id, consent.VOICE)
        self.require_screen(loaded, "readback")
        if len(audio) == 0 or len(audio) > self.s.settings.max_audio_bytes:
            raise invalid("invalid_audio")
        if content_type.split(";")[0].strip() not in ("audio/webm", "audio/ogg"):
            raise SafeError("unsupported_media_type", "Ses kaydı biçimi desteklenmiyor.", status_code=415)
        summary = await self.summary(db, session_id, loaded)
        if summary["document_hash"] != document_hash:
            raise conflict("document_changed", "Özet değişti. Lütfen yeniden kontrol edin.")
        recording_id = uuid7()
        digest = sha256_hex(audio)
        key = f"readback/{session_id}/{recording_id}.webm"
        await self.s.storage.put(key, audio, "audio/webm")
        # The patient reads the readback in the session language; STT ran in that language.
        match = transcript_match(summary.get("readback_text_tr", ""), transcript or "")
        db.add(
            Recording(
                id=recording_id,
                session_id=session_id,
                object_key=key,
                sha256=digest,
                document_hash=document_hash,
                duration_ms=duration_ms,
                transcript_match=match,
                created_at=utcnow(),
            )
        )
        before = triage_of(loaded.state), get(loaded.state, "screen")
        await self.append(
            db,
            loaded,
            "readback_recorded",
            {
                "recording_id": str(recording_id),
                "audio_sha256": digest,
                "document_hash": document_hash,
                "duration_ms": duration_ms,
                "transcript_match": match,
            },
        )
        await self.finish(db, loaded, *before)
        return {"recording_id": str(recording_id), "transcript_match": match}

    async def intake_recording(
        self, db: AsyncSession, session_id: uuid.UUID, audio: bytes, content_type: str
    ) -> dict[str, Any]:
        """Raw voice during the conversation, kept only until the research answer (or 24 h)."""
        if not (await self._research())[0]:
            raise SafeError("research_disabled", "Araştırma katılımı şu an açık değil.", status_code=404)
        loaded = await self.load_open(db, session_id)
        await self.require_scope(db, session_id, consent.VOICE)
        self.require_screen(loaded, "narrative", "confirm", "question")
        if len(audio) == 0 or len(audio) > self.s.settings.max_audio_bytes:
            raise invalid("invalid_audio")
        media = content_type.split(";")[0].strip().lower()
        if media not in research.AUDIO_TYPES:
            raise SafeError("unsupported_media_type", "Ses kaydı biçimi desteklenmiyor.", status_code=415)
        recording_id = uuid7()
        key = f"intake/{session_id}/{recording_id}.webm"
        await self.s.storage.put(key, audio, media)
        db.add(
            IntakeRecording(
                id=recording_id,
                session_id=session_id,
                object_key=key,
                content_type=media,
                sha256=sha256_hex(audio),
                bytes=len(audio),
                created_at=utcnow(),
                language=self.language_of(loaded),
            )
        )
        await db.flush()
        INTAKE_RECORDINGS.labels(outcome="stored").inc()
        return {"recording_id": str(recording_id)}

    async def sign(
        self,
        db: AsyncSession,
        session_id: uuid.UUID,
        document_hash: str,
        attestations: list[str],
        signature_png_b64: str,
        signed_at_client: str,
    ) -> dict[str, Any]:
        loaded = await self.load_open(db, session_id)
        await self.require_scope(db, session_id, consent.HEALTH_DATA)
        if loaded.signed:
            raise conflict("already_signed")
        # The engine shows "readback" only once every summary section is approved for this document.
        self.require_screen(loaded, "readback")
        if set(attestations) != REQUIRED_ATTESTATIONS:
            raise invalid("attestations_required")
        try:
            png = base64.b64decode(signature_png_b64, validate=True)
        except (binascii.Error, ValueError):
            raise invalid("invalid_signature_image") from None
        if not png.startswith(PNG_MAGIC) or len(png) > self.s.settings.max_signature_bytes:
            raise invalid("invalid_signature_image")
        summary = await self.summary(db, session_id, loaded)
        if summary["document_hash"] != document_hash:
            raise conflict("document_changed", "Özet değişti. Lütfen yeniden kontrol edin.")
        readbacks = [
            e
            for e in loaded.events
            if e.type == "readback_recorded" and e.payload.get("document_hash") == document_hash
        ]
        doc_id = uuid7()
        signed_at = utcnow()
        image_hash = sha256_hex(png)
        language = self.language_of(loaded)
        document = {
            # v2: records the session language of the read-back the patient read and signed.
            "schema": "onvizit.signed_document.v2",
            "signed_document_id": str(doc_id),
            "session_id": str(session_id),
            "language": language,
            "readback_text": summary.get("readback_text_tr"),
            "document_hash": document_hash,
            "summary": summary,
            "triage": triage_of(loaded.state),
            "readback_recording_sha256": readbacks[-1].payload["audio_sha256"] if readbacks else None,
            "readback_mode": "recorded" if readbacks else "attested",
            "signature_image_sha256": image_hash,
            "attestations": sorted(attestations),
            "consents": await consent.ledger_summary(db, session_id),
            "pack_hash": self.model_version(loaded),
            "signed_at_client": signed_at_client,
            "signed_at": iso(signed_at),
        }
        message = canonical_json(document)
        signature, key_id = await self.s.signer.sign(message)
        image_key = f"signatures/{session_id}/{doc_id}.png"
        await self.s.storage.put(image_key, png, "image/png")
        doc_ref = await self.s.vault.put(db, session_id, "signed_document", document)
        payload_sha = sha256_hex(message)
        db.add(
            SignedDocument(
                id=doc_id,
                session_id=session_id,
                document_hash=document_hash,
                payload_sha256=payload_sha,
                document_ref=doc_ref,
                signature=signature,
                key_id=key_id,
                signature_image_key=image_key,
                signed_at=signed_at,
            )
        )
        before = triage_of(loaded.state), get(loaded.state, "screen")
        await self.append(
            db,
            loaded,
            "signed",
            {
                "signed_document_id": str(doc_id),
                "document_hash": document_hash,
                "payload_sha256": payload_sha,
                "key_id": key_id,
                "signature_image_sha256": image_hash,
            },
        )
        await self.link_outcomes(db, loaded, f"signed:{payload_sha}")
        await self.finish(db, loaded, *before)
        SIGNATURES.inc()
        record_terminal(loaded, "completed")
        return {
            "signed_document_id": str(doc_id),
            "server_signature": base64.b64encode(signature).decode(),
            "key_id": key_id,
        }

    async def link_outcomes(self, db: AsyncSession, loaded: Loaded, outcome_ref: str) -> None:
        for run_id, stages in (await medlog.runs_for_session(db, loaded.session_id)).items():
            if "validated" in stages and "outcome_linked" not in stages:
                first = await medlog.first_record(db, run_id)
                await medlog.write(
                    db,
                    MedlogEntry(
                        run_id=run_id,
                        lane=first.lane,
                        stage="outcome_linked",
                        model_id=first.model_id,
                        model_version=first.model_version,
                        input_ref=first.input_ref,
                        output_ref=outcome_ref,
                        session_id=loaded.session_id,
                    ),
                )

    async def research(
        self,
        db: AsyncSession,
        session_id: uuid.UUID,
        agree: bool,
        terms_version: str | None,
        text_sha256: str | None,
        passage_consent: bool = False,
        passage_text_sha256: str | None = None,
    ) -> tuple[dict[str, Any], research.ResearchJob]:
        """Records the answer; the caller runs the returned job after commit (research.process).

        ``passage_consent`` is the screen's own line for the read-aloud passage recording: a separate
        ledger scope with its own text hash, only together with the research consent."""
        if not (await self._research())[0]:
            raise SafeError("research_disabled", "Araştırma katılımı şu an açık değil.", status_code=404)
        loaded = await self.load_open(db, session_id)
        # The pod has no signature: there the patient's decision on the story ends the questions (RB-37).
        story_decided = previsit_flow.flow_of(loaded) == previsit_flow.FLOW and any(
            e.type == "story_decided" for e in loaded.events
        )
        if not (loaded.signed or story_decided):
            raise conflict("not_signed")
        if any(e.type == "research_consented" for e in loaded.events):
            raise conflict("research_already_answered")
        if passage_consent and not agree:
            raise invalid("passage_needs_research_consent")
        code: str | None = None
        job = research.ResearchJob(session_id=session_id, agree=False)
        if agree:
            if not text_sha256 or not _HEX64.match(text_sha256):
                raise invalid("consent_text_hash_required")
            if passage_consent and (not passage_text_sha256 or not _HEX64.match(passage_text_sha256)):
                raise invalid("consent_text_hash_required")
            self.require_terms_language(loaded, terms_version)
            code = consent.new_withdrawal_code()
            await consent.record(
                db,
                session_id,
                consent.RESEARCH,
                "granted",
                actor="patient",
                terms_version=terms_version,
                text_sha256=text_sha256,
                withdrawal_code=code,
                hasher=self.s.code_hasher,
            )
            if passage_consent:
                await consent.record(
                    db,
                    session_id,
                    consent.RESEARCH_PASSAGE,
                    "granted",
                    actor="patient",
                    terms_version=terms_version,
                    text_sha256=passage_text_sha256,
                )
            research_id = uuid.uuid4()
            record_hash = await codehash.record_hash(self.s.code_hasher, code)
            job = research.ResearchJob(
                session_id=session_id,
                agree=True,
                research_id=research_id,
                code_hash=record_hash,
                terms_version=terms_version,
            )
            db.add(
                research.placeholder(
                    research_id, record_hash, self.language_of(loaded), self.is_test_session(loaded)
                )
            )
        before = triage_of(loaded.state), get(loaded.state, "screen")
        await self.append(
            db,
            loaded,
            "research_consented",
            {"consent": agree, "ethics_approval_ref": self.s.settings.ethics_approval_ref},
        )
        await self.finish(db, loaded, *before)
        return {"withdrawal_code": code}, job

    async def research_passage(
        self,
        db: AsyncSession,
        session_id: uuid.UUID,
        withdrawal_code: str,
        passage_id: str,
        passage_version: str,
        duration_ms: int | None,
        audio: bytes,
        content_type: str,
    ) -> research.PassageJob:
        """The read-aloud passage, after the research answer. The booth proves the record with the
        withdrawal code it was just shown (the session never stores the research id). The caller runs
        the returned job after commit (research.process_passage); raw audio is never stored."""
        if not (await self._research())[0]:
            raise SafeError("research_disabled", "Araştırma katılımı şu an açık değil.", status_code=404)
        loaded = await self.load_open(db, session_id)
        if await consent.session_for_withdrawal_code(db, withdrawal_code, self.s.code_hasher) != session_id:
            raise SafeError("withdrawal_code_unknown", "Kod bulunamadı.", status_code=404)
        scopes = await self.scopes(db, session_id)
        for scope in (consent.RESEARCH, consent.RESEARCH_PASSAGE):
            if scope not in scopes:
                raise consent_required(scope)
        if len(audio) == 0 or len(audio) > self.s.settings.max_audio_bytes:
            raise invalid("invalid_audio")
        media = content_type.split(";")[0].strip().lower()
        if media not in research.AUDIO_TYPES:
            raise SafeError("unsupported_media_type", "Ses kaydı biçimi desteklenmiyor.", status_code=415)
        try:
            research_id = await research.reserve_passage(db, withdrawal_code, self.s.code_hasher)
        except research.PassageTaken:
            raise conflict("passage_already_recorded") from None
        if research_id is None:
            raise conflict("research_record_unavailable")
        grant = await consent.latest(db, session_id, consent.RESEARCH_PASSAGE)
        return research.PassageJob(
            session_id=session_id,
            research_id=research_id,
            passage_id=passage_id,
            passage_version=passage_version,
            language=self.language_of(loaded),
            terms_version=grant.terms_version if grant is not None else None,
            duration_ms=duration_ms,
            audio=audio,
            content_type=media,
        )

    async def staff_summary(self, db: AsyncSession, session_id: uuid.UUID, staff_sub: str) -> dict[str, Any]:
        """Staff/clinician view (R2-C2): the summary with every told but unconfirmed fact marked
        "Hasta anlattı (doğrulanmadı)", plus the handoff (trigger, complaint, medicines, conflicts).
        Never signed or hashed; reading it is audited as ``session.staff_summary_viewed``."""
        loaded = await self.load(db, session_id)
        await self.require_scope(db, session_id, consent.HEALTH_DATA)
        summary = self.tidy_complaint(loaded, await staff_view.staff_summary(self, db, loaded))
        if self.s.settings.premise_note:
            staff_view.apply_premise_notes(summary, staff_view.premise_notes(loaded))
        handoff = self.tidy_complaint(loaded, await staff_view.handoff(self, db, loaded, summary))
        await audit.write(
            db,
            audit.DATA_ACCESS,
            actor_sub=staff_sub,
            actor_realm="staff",
            action="session.staff_summary_viewed",
            target_type="session",
            target_id=str(session_id),
        )
        triage = to_plain(get(loaded.state, "triage")) or {}
        level = triage.get("level") or triage_of(loaded.state)["level"]
        staff_level = to_plain(get(loaded.state, "staff_triage"))
        shown: dict[str, Any] = {
            "level": level,
            "rules_fired": list(triage.get("rules_fired") or []),
            "yellow_review": list(triage.get("yellow_review") or []),
        }
        if isinstance(staff_level, dict):
            # Owner decision 145 (the pod): the severity is red or non-red only, never a level.
            shown = {
                "clinical_severity": staff_level.get("clinical_severity") or "non_red",
                "rules_fired": list(staff_level.get("rules_fired") or []),
            }
            handoff["level"] = None
            handoff["clinical_severity"] = shown["clinical_severity"]
        red_flags = self.red_flag_status(loaded) if level in ("GREEN", None) else "answered"
        if red_flags == "not_asked":
            # Sim review r11 (C3): a session whose department red flags were all left unasked (an empty
            # or failed intake) is marked for staff review: the cloud's staff-started flow shows it as
            # YELLOW, never GREEN (the fail-safe stays). Owner decision 145: on the pod a mark, never a level.
            shown["red_flags_not_asked"] = True
            handoff["red_flags_not_asked"] = True
            if not isinstance(staff_level, dict):
                shown["level"] = handoff["level"] = "YELLOW"
        elif red_flags == "not_applicable":
            # Sim review r17 m5: a finished intake where no red-flag question ever opened (a knee pain:
            # every orthopaedic red flag is in the back, limb or injury modules) stays GREEN, marked.
            shown["red_flags_not_applicable"] = True
        # RB-47: the answers a child gave to red-flag, medicine, allergy, dose and numeric questions.
        child_rows = answerer_view.mark_staff_summary(self, loaded, summary)
        story_text = tidy_story_text(str(summary.get("readback_text_tr") or ""))
        # Sim review r23 m9: a condition the list already names is not stated a second time.
        story_text = staff_view.condition_once(story_text, summary)
        proxy = await self.proxy_informant(db, loaded)
        if proxy:
            # Sim review r18 m5: a story written by a parent ("oğlum için yazıyorum") is no "Hasta …
            # kendi sözleriyle": the complaint reads in the signed staff sentence of a told complaint.
            story_text = story_text.replace(_OWN_WORDS_STAFF_TR, _TOLD_STAFF_TR, 1)
        return {
            "session_id": str(session_id),
            "language": "tr",
            "sections": summary.get("sections") or [],
            "triage": shown,
            "handoff": handoff,
            # The same story brief as the patient's, in the third person, told facts last and marked
            # unconfirmed (story.py). Staff only; never signed or hashed.
            "story_text_tr": story_text,
            # Sim review r18 m5: who told the story: the patient, or a parent writing for them.
            "informant": "proxy" if proxy else "patient",
            # Sim review r23 C5: whether the model read anything in this session ("rules-only intake").
            "ai": staff_view.ai_record(loaded.events),
            # RB-47: who answered (null: an adult visit), every change of answerer, the child's answers
            # that are marked for the doctor and the line of them for the doctor note.
            "answerer": get(loaded.state, "answerer"),
            "answerer_log": to_plain(get(loaded.state, "answerer_log")) or [],
            "child_reported": child_rows,
            "child_reported_tr": answerer_view.note_line(child_rows),
            # C-MED re-ask ruling: each red flag re-asked after its «Hayır» (the «Hayır», the words, the
            # answer since), also on the flag's own row (``retold``).
            **({"retold_flags": summary["retold_flags"]} if summary.get("retold_flags") else {}),
        }

    async def proxy_informant(self, db: AsyncSession, loaded: Loaded) -> bool:
        """Sim review r18 m5: the story was written for the patient by a parent ("oğlum için yazıyorum",
        ``proxy_story``) outside the pediatric packs (there the parent is always the informant)."""
        if _PEDIATRIC.search(fold(department_code(loaded.state) or "")):
            return False
        return proxy_story(await self.narrative_text(db, loaded))

    def red_flag_answered(self, loaded: Loaded) -> bool:
        """Whether the patient answered (or skipped) any of the department's red-flag items."""
        dept = department_code(loaded.state)
        if not dept:
            return False
        red = {c["item_id"] for c in catalogue(self.s.registry, dept, []) if c.get("red_flag")}
        answered = set(to_plain(get(loaded.state, "answers")) or {})
        answered |= set(to_plain(get(loaded.state, "skipped")) or [])
        return bool(red & answered)

    def red_flag_status(self, loaded: Loaded) -> str:
        """``answered`` (a department red flag answered or skipped), ``not_applicable`` or ``not_asked``.

        Sim review r17 m5: ``not_applicable`` only when the intake ran to its end on its own (the
        questions done and the end check settled: no finish-early, nothing pending) and no red-flag item
        ever opened (none active, none told). Anything else with no red flag answered is ``not_asked``
        and escalates to staff review (r11 C3): an empty, failed or cut-short intake, a red-flag module
        opened and left unasked, or a red flag the story told and the patient has not checked."""
        if self.red_flag_answered(loaded):
            return "answered"
        dept = department_code(loaded.state)
        if not dept:
            return "not_asked"
        state = loaded.state
        red = {c["item_id"] for c in catalogue(self.s.registry, dept, []) if c.get("red_flag")}
        active = set(to_plain(get(state, "active_items")) or [])
        pending = to_plain(get(state, "pending_confirmations")) or []
        told = {str(f.get("item_id")) for f in pending if isinstance(f, Mapping)}
        finished = (
            bool(get(state, "stop"))
            and not get(state, "finish_early")
            and not pending
            and get(state, "screen") in _FINISHED_SCREENS
        )
        if not finished or red & (active | told):
            return "not_asked"
        return "not_applicable"

    async def acknowledge_red(
        self, db: AsyncSession, session_id: uuid.UUID, staff_sub: str
    ) -> dict[str, Any]:
        loaded = await self.load_open(db, session_id)
        self.require_screen(loaded, "red", "red_core")
        if get(loaded.state, "screen") == "red_core":
            # A staff member took over during the RED core: it ends at once (owner instruction 2026-12-12).
            await self.append(db, loaded, "red_core_ended", {"reason": "staff_arrived"})
            RED_CORE.labels(outcome="staff_arrived").inc()
        if not any(e.type == "red_acknowledged" for e in loaded.events):
            red = self.render_red(to_plain(get(loaded.state, "red"))) or {}
            event = await eventstore.append(
                db,
                session_id,
                "red_acknowledged",
                {"staff_sub": staff_sub, "script_id": red.get("script_id")},
            )
            loaded.events.append(event)
            if not any(e.type == "signed" for e in loaded.events):
                record_terminal(loaded, "red")
            await audit.write(
                db,
                audit.ADMIN,
                actor_sub=staff_sub,
                actor_realm="staff",
                action="red.acknowledged",
                target_type="session",
                target_id=str(session_id),
                details={"script_id": red.get("script_id"), "seq": event.seq},
            )
            await project(db, session_id, loaded.events, loaded.state, self.s.settings.resume_days)
        return await self.render_state(db, loaded)

    async def done(self, db: AsyncSession, session_id: uuid.UUID) -> dict[str, Any]:
        loaded = await self.load(db, session_id)
        if not loaded.closed:
            before = triage_of(loaded.state), get(loaded.state, "screen")
            if not _terminal_recorded(loaded):
                # The pod's pre-visit has no signature: one whose questions are done is complete.
                record_terminal(
                    loaded, "completed" if previsit_flow.PrevisitFlow.finished(loaded) else "abandoned"
                )
            if self.s.previsit is not None:
                await self.s.previsit.close(self, db, loaded)
            await self.append(db, loaded, "session_closed", {"reason": "done"})
            await self.finish(db, loaded, *before)
        if not any(e.type == "research_consented" for e in loaded.events):
            await research.delete_session_intake(db, self.s.storage, session_id)
        return {"visit_time": None, "location_tr": None}


#: Sim review r17 m5: the screens of an intake that ran to its end (the questions and the end check done).
_FINISHED_SCREENS = frozenset({"summary", "readback", "research", "done"})

_YES_WORDS = {"evet", "var", "yes", "oldu", "olur", "yeah", "да", "есть", "نعم", "أجل"}
_NO_WORDS = {"hayir", "hayır", "yok", "no", "olmadi", "olmadı", "нет", "لا"}
_UNKNOWN_WORDS = {
    "bilmiyorum",
    "emin degilim",
    "emin değilim",
    "unknown",
    "i don't know",
    "i do not know",
    "not sure",
    "не знаю",
    "لا أعرف",
}


#: The free-text long-term illness list of ``common.yaml``.
CONDITIONS_LIST_ITEM = "chronic_illness_list"
#: Sim review r11b M2: conditions lexicon codes (signed) with a yes/no item of their own that the list
#: states. Diabetes and blood pressure stay with the history answers' own implications (``engine``).
CONDITION_ITEMS = {"cholesterol": "high_cholesterol"}
#: Sim review r11b M1 (iv): the complaint items a picked pain site states, found through the body-site
#: table's fills (pain at that site); only yes/no items, never the site items themselves.
_PAIN_SYMPTOM = "pain"


def site_complaints(pack: Any, codes: Iterable[str]) -> dict[str, str]:
    """``{item: "yes"}``: the yes/no complaint items that pain at the picked ``pain_sites`` codes fills
    in the body-site table (``bas`` → ``headache_present``, ``karin`` → ``abdominal_pain``, ``gogus`` →
    ``chest_pain_present``). A code stands for the sites whose pain fills it; only what every settled
    one of those sites fills counts ("Diğer" stands for many sites and states nothing)."""
    from onvizit_protocols.body_sites import SiteHit, load_body_sites

    table = load_body_sites()
    specs = [
        {
            "item_id": i,
            "kind": it.kind,
            "red_flag": it.red_flag,
            "derived_from": it.derived_from,
            "options": [{"code": o.code} for o in it.options],
        }
        for i, it in pack.items.items()
    ]
    out: dict[str, str] = {}
    for code in codes:
        hits = [
            hit
            for site in sorted(table.item_sites("pain_sites", [code]))
            if table.settled(hit := SiteHit(site, frozenset(), 0, 1, table.site_ask.get(site)))
        ]
        found: set[str] | None = None
        for hit in hits:
            fills = {i for i, v in table.fills(_PAIN_SYMPTOM, [hit], specs).items() if v == "yes"}
            found = fills if found is None else found & fills
        for item_id in sorted(found or ()):
            out[item_id] = "yes"
    return out


def _fold(text: str) -> str:
    return " ".join(fold(text).replace("’", "'").split())


def value_fits(spec: dict[str, Any], value: Any) -> bool:
    """Whether ``value`` is a valid typed value of the item's kind (``_validate_answer``'s rule)."""
    kind = spec.get("kind")
    codes = {o.get("code") for o in spec.get("options") or [] if isinstance(o, dict)}
    if spec.get("allow_unknown", True):
        codes |= {"unknown"}
    if kind == "yes_no":
        return value in {"yes", "no"} or value == "unknown" and "unknown" in codes
    if kind == "single_choice":
        return isinstance(value, str) and value in codes
    if kind == "multi_choice":
        if multi_unknown(spec, value):
            return True
        options = codes - {"unknown"}  # "unknown" only alone (r13 m5)
        return isinstance(value, list) and bool(value) and all(v in options for v in value)
    if kind in ("number", "scale"):
        if out_of_range(spec, value):
            return False  # owner report 2026-12: never a number outside the item's bounds
        return value == "unknown" or isinstance(value, int | float) and not isinstance(value, bool)
    return isinstance(value, str) and bool(value.strip())


def multi_unknown(spec: dict[str, Any], value: Any) -> bool:
    """Sim review r13 m5: a multi-choice "Bilmiyorum" (``"unknown"`` or ``["unknown"]``) on an item that
    allows unknown; stored as the plain ``"unknown"`` every other kind takes."""
    if spec.get("kind") != "multi_choice" or not spec.get("allow_unknown", True):
        return False
    return value == "unknown" or value == ["unknown"]


def text_to_value(spec: dict[str, Any], text: str) -> Any:
    """Map typed text to a value of the item's kind; unmappable text is returned unchanged and then
    refused by answer validation (422)."""
    kind = spec.get("kind")
    folded = _fold(text)
    if folded in {_fold(w) for w in _UNKNOWN_WORDS} and kind != "free_text":
        return "unknown"
    if kind == "yes_no":
        if folded in {_fold(w) for w in _YES_WORDS}:
            return "yes"
        if folded in {_fold(w) for w in _NO_WORDS}:
            return "no"
        return text
    options = {
        _fold(str(t)): o.get("code")
        for o in spec.get("options") or []
        if o.get("code")
        for t in [o.get("text_tr") or "", *(o.get("texts") or [])]
        if t
    }
    codes = {str(o.get("code")) for o in spec.get("options") or []}
    if kind == "single_choice":
        return text if text in codes else options.get(folded, text)
    if kind == "multi_choice":
        parts = [p.strip() for p in text.split(",") if p.strip()]
        mapped = [p if p in codes else options.get(_fold(p)) for p in parts]
        return mapped if mapped and all(mapped) else text
    if kind in ("number", "scale"):
        try:
            number = float(text.replace(",", ".").strip())
        except ValueError:
            return text
        return int(number) if number.is_integer() else number
    return text


#: Replies after the first narrative turn that mean "nothing more to add" (folded, punctuation dropped).
_DONE_PHRASES = frozenset(
    _fold(p)
    for p in (
        "yok",
        "hayır",
        "hayır yok",
        "başka yok",
        "hayır başka yok",
        "yok başka",
        "başka bir şey yok",
        "bu kadar",
        "hepsi bu",
        "hepsi bu kadar",
        "yok bu kadar",
        "no",
        "nothing else",
        "that's all",
        "that is all",
        "нет",
        "это всё",
        "это все",
        "больше ничего",
        "لا",
        "لا شيء",
    )
)
_PUNCT = re.compile(r"[^\w\s']+")


#: Paediatric departments (the parent tells the child's story).
_PEDIATRIC = re.compile(r"pediatri|cocuk")
#: Sim review r18 C2: the list entry decisions that say the patient kept the entry.
_KEPT_DECISIONS = frozenset({"confirmed", "corrected", "picked", "typed"})


def _kept_ingredients(entries: list[dict[str, Any]] | None, lex: Any) -> set[str] | None:
    """Sim review r18 C2: the ingredients (sent, or of the name in the lexicon) of the entries the booth
    sent as kept by the patient; None when the booth sent no entries (the answer's words are read)."""
    if not entries:
        return None
    out: set[str] = set()
    for e in entries:
        if not isinstance(e, Mapping) or e.get("decision") not in _KEPT_DECISIONS:
            continue
        found = [e.get("ingredient")]
        found += [lex.medicines.ingredient_of(e[k]) for k in ("name", "said") if isinstance(e.get(k), str)]
        out.update(v for v in found if isinstance(v, str))
    return out


#: Multi-choice codes that mean "none of these" (the engine's ``_NONE_CODES``).
_NONE_CODES = frozenset({"none", "hicbiri"})
SEX_ITEM = "sex"
# "oğlum", "oğlumun", "kızım", "kızımın" … (the parent's own child), any case, with or without
# Turkish letters.
_SON = re.compile(r"(?<!\w)o[gğ]l[uü]m\w{0,4}(?!\w)", re.IGNORECASE)
_DAUGHTER = re.compile(r"(?<!\w)k[ıi]z[ıi]m(?:[ıi]n|[ıi]|a|da|dan|la)?(?!\w)", re.IGNORECASE)


def child_sex_from_story(text: str) -> tuple[str, int, int] | None:
    """(sex code, start, end) when the story names exactly one kind of child ("oğlum" → erkek,
    "kızım" → kadin), else None."""
    sons = list(_SON.finditer(text))
    daughters = list(_DAUGHTER.finditer(text))
    if bool(sons) == bool(daughters):
        return None
    m = (sons or daughters)[0]
    return ("erkek" if sons else "kadin"), m.start(), m.end()


def _cue_missing(fact: dict[str, Any], text: str) -> bool:
    """A story fact whose "yes" needs a real cue its clause lacks (sim review r8, F6:
    ``item_vocab.yes_cue_missing``): "uyku mafi" read as ``drowsy_confused``."""
    spans = [
        (int(s["start"]), int(s["end"]))
        for s in fact.get("spans") or []
        if isinstance(s, dict) and isinstance(s.get("start"), int) and isinstance(s.get("end"), int)
    ]
    return yes_cue_missing(str(fact.get("item_id") or ""), fact.get("value"), text, spans)


def not_positive(value: Any) -> bool:
    """A "no", "unknown" or multi-choice "none" value (what an unrelated reply tends to invent)."""
    if isinstance(value, list):
        return any(v in {"none", "hicbiri", "unknown"} for v in value)
    return value in {"no", "unknown"}


def is_done_phrase(text: str) -> bool:
    """Whether a narrative reply only says the patient has nothing to add."""
    return " ".join(_PUNCT.sub(" ", _fold(text)).split()) in _DONE_PHRASES


@cache
def _policy(path: str, env: str) -> dict[str, int] | None:
    from onvizit_protocols.narrative_policy import load_narrative_policy, read_policy_signoff

    file = Path(path)
    if not file.is_file():
        logger.warning("narrative_policy_missing: single-turn narrative")
        return None
    try:
        policy = load_narrative_policy(file)
    except (OSError, ValueError):
        logger.warning("narrative_policy_invalid")
        return None
    signed = policy.signed and policy.hash in read_policy_signoff(file.parent / "SIGNOFF.md").signed
    if not signed:
        if env == "production":
            logger.warning("narrative_policy_unsigned: single-turn narrative in production")
            return None
        logger.warning("narrative_policy_unsigned: serving proposed limits (%s)", env)
    return policy.limits()


def narrative_limits(settings: Any) -> dict[str, int] | None:
    """``{"max_turns", "time_cap_s"}`` of the signed narrative policy; None means a single turn (no
    file, or unsigned values in production)."""
    path = settings.narrative_policy or str(Path(settings.packs_dir).parent / "interview" / "narrative.yaml")
    return _policy(path, settings.env)


_REASONING_MAX = 16000


def doctor_completes_items(registry: Any, dept: str) -> set[str]:
    """The pack's "Doktor tamamlar" items outside a module (DSL ``doctor_completes``): never asked, but
    a value the patient volunteers in a reply is kept for the end check."""
    fn = getattr(registry, "pack", None)
    try:
        pack = fn(dept) if callable(fn) else None
    except Exception:  # noqa: BLE001 - a stub registry or an unknown department
        return set()
    items = getattr(pack, "items", None)
    if not isinstance(items, Mapping):
        return set()
    return {
        i
        for i, it in items.items()
        if getattr(it, "doctor_completes", None) and getattr(it, "module", None) is None
    }


def bounded_reasoning(raw: Any) -> Any:
    """The ranker's reasoning as stored in the event: JSON only, at most ``_REASONING_MAX`` characters
    once serialised (an oversized v2 reasoning keeps its hypotheses only); anything else is dropped."""
    if raw is None or not isinstance(raw, str | list | dict):
        return None
    try:
        text = json.dumps(raw, ensure_ascii=False)
    except (TypeError, ValueError):
        return None
    if len(text) <= _REASONING_MAX:
        return raw
    if isinstance(raw, dict) and "hypotheses" in raw:
        return bounded_reasoning({"hypotheses": raw["hypotheses"], "truncated": True})
    return None


#: Sim review r23 M11: the worst-severity follow-up of the severity question.
SEVERITY_WORST_ITEM = "severity_worst"
#: Sim review r26 N3: the verbal severity a follow prompt's "severity" is also read for ("orta şiddette").
SEVERITY_VERBAL_ITEM = "severity_verbal"
#: Words a clause may hold before its pain denial ("ya ağrım yok ki", "ne şiddeti ya ağrı yok").
_NO_PAIN_LEAD = frozenset(
    {"ya", "yok", "hayir", "yoo", "benim", "hic", "ne", "siddeti", "siddet", "ki", "yani"}
)
#: Filler a clause may hold after the denial ("ağrım yok ki"); any other word there cancels it.
_NO_PAIN_TAIL = frozenset({"ki", "ya", "yani", "valla", "vallahi", "hic"})
_NO_PAIN_NOUN = re.compile(r"^agri(?:m|si|sim)?$")
_NO_PAIN_VERB = re.compile(r"^agrimiyo\w*$")
#: A word of pain or of a pain-like complaint: in a clause that is no denial, it cancels the denial.
_PAIN_WORD = re.compile(
    r"\b(?:agri|sanci|sizi|sizla|sizli|zonkl|yaniyo|yanma|batiyo|batma|aciyo|acidi)\w*|\bac[iı](?:m|si)?\b"
)


def no_pain_said(text: str) -> bool:
    """Sim review r23 M11: the reply says there is no pain at all, as its own clause: "ağrım yok ki. ama
    çok korkuyorum, 10", "ne şiddeti ya ağrı yok", "hiç ağrımıyor". Conservative on both sides of the
    denial: nothing but filler before it in its clause (never "karın ağrım yok", "gece ağrı yok": a site
    or a time scopes it) and nothing but filler after it (second review: never "ağrım yok değil",
    "ağrım yok şu an", "ağrım yok ilacı alınca", "ağrım yok ama çok sızlıyor", "ağrı yok mu diyorsun var
    tabi"), and no other clause with a word of pain ("ağrım yok ama başım ağrıyor", "ağrı yok, sancı
    çok")."""
    denied = False
    for words in (c.split() for c in re.split(r"[.!?,;\n]+", fold(text))):
        k = next((n for n, w in enumerate(words) if _NO_PAIN_NOUN.match(w) or _NO_PAIN_VERB.match(w)), None)
        if k is None:
            if _PAIN_WORD.search(" ".join(words)):
                return False
            continue
        rest = [x for x in words[k + 1 :] if x != "hic"]
        verb = bool(_NO_PAIN_VERB.match(words[k]))
        tail = rest if verb else rest[1:]
        if (
            all(x in _NO_PAIN_LEAD for x in words[:k])
            and (verb or rest[:1] == ["yok"])
            and all(x in _NO_PAIN_TAIL for x in tail)
        ):
            denied = True
        else:
            return False  # a pain said, scoped or qualified: the question is asked
    return denied


def no_pain_covers(pack: Any, state: Any, by: str) -> list[tuple[str, tuple[str, ...]]]:
    """``[(item, by)]``: sim review r23 M11. The worst-severity follow-up (``severity_worst``) is not
    asked once the patient said there is no pain. ``by``: the answered severity whose reply denied the
    pain (checked by the caller). Second review: never from "Şu anda ağrı: Hayır" alone: the signed
    follow-up asks the complaint's worst moment, not a pain (breathlessness, palpitations). The API
    writes it as an ``item_covered`` event (P15); the engine refuses a red flag, a derived item or a
    triage input (P6, P10: uroloji's colic rule reads the item, so it is still asked there). Never
    over an item answered, told, skipped, waived or on screen; never during the end check or after
    RED."""
    items = getattr(pack, "items", None)
    if (
        not isinstance(items, Mapping)
        or SEVERITY_WORST_ITEM not in items
        or by != SEVERITY_ITEM
        or by not in items
        or get(state, "red") is not None
        or get(state, "final_check")
        or get(state, "screen") not in {"question", "confirm"}
    ):
        return []
    answers = to_plain(get(state, "answers")) or {}
    held = answers.get(by)
    value = held.get("value") if isinstance(held, Mapping) else held
    if value in (None, "", "unknown"):
        return []
    reads = {
        i
        for r in [*getattr(pack, "red_rules", ()), *getattr(pack, "yellow_rules", ())]
        for i in predicate_items(r.when)
    }
    told = {str(f.get("item_id")) for f in to_plain(get(state, "pending_confirmations")) or []}
    taken = set(answers) | told | set(to_plain(get(state, "skipped")) or [])
    taken |= set(to_plain(get(state, "waived")) or {})
    taken |= {
        str(q.get("item_id")) for q in to_plain(get(state, "presented")) or [] if isinstance(q, Mapping)
    }
    if SEVERITY_WORST_ITEM in taken or SEVERITY_WORST_ITEM in reads:
        return []
    return [(SEVERITY_WORST_ITEM, (by,))]


#: A reply that denies medicine use itself ("yok hiç ilaç kullanmıyorum", "ilaç içmiyorum").
_NO_MEDICINE_USE = re.compile(r"\b(?:ilac\w*|hap\w*|kullanm[iı]yo\w*|icmiyo\w*|almiyo\w*)\b")
_LIST_DENIED = re.compile(r"\b(?:degil\w*|yanlis\w*|oyle\s+demedim|demedim)\b")


def list_check_declined(text: str, lexicons: Any) -> bool:
    """Second review (M8): is a reply to the regular-medicine gate, shown as the check of the told list
    ("Anlattığınıza göre: Kullanılan ilaçlar: Coumadin. Doğru mu?"), a "no" that may deny the named list
    instead of medicine use? Everything but a bare no (the booth asks the gate's own question on it,
    then a bare no is its answer) and a plain denial of medicine use that names no medicine and corrects
    nothing ("yok hiç ilaç kullanmıyorum"). Only meaningful for a reply read as "no"."""
    if yes_no_reply(text) is not None:
        return False
    said = fold(text)
    if _LIST_DENIED.search(said) or not _NO_MEDICINE_USE.search(said):
        return True
    return lexicons is not None and any(e.ingredient for e in parse_medicines(text, lexicons))


def added_words(edit: str, before: str) -> str:
    """Sim review r23 m8: the clauses of an end-check edit of the complaint that its earlier text did
    not hold (letters folded), in the order written; "" when the edit adds nothing."""
    old = fold(before)
    parts = [c.strip() for c in re.split(r"[.,;!?\n]+", edit) if c.strip()]
    return ". ".join(c for c in parts if fold(c) not in old)


def core_words(text: str) -> bool:
    """Sim review r23 M6: a RED-core reply that says more than a bare yes, no, "I don't know" or number."""
    said = text.strip()
    return bool(said) and yes_no_reply(said) is None and not re.fullmatch(r"[\d\s.,]+", said)


async def drain_late() -> None:
    """Await the background merges of cut story readings (tests; a clean shutdown)."""
    while _LATE_TASKS:
        await asyncio.gather(*list(_LATE_TASKS), return_exceptions=True)


def _extract_slots(limit: int) -> asyncio.Semaphore | None:
    """Site P0 2026-12-22: the process-wide extraction slots of this event loop (None: no cap)."""
    if limit <= 0:
        return None
    key = (id(asyncio.get_running_loop()), limit)
    slots = _EXTRACT_SLOTS.get(key)
    if slots is None:
        if len(_EXTRACT_SLOTS) > 64:
            _EXTRACT_SLOTS.clear()
        slots = _EXTRACT_SLOTS[key] = asyncio.Semaphore(limit)
    return slots


def _quiet(task: asyncio.Future[Any]) -> None:
    """Site P0 2026-12-22: read the outcome of an extraction call cut at its deadline, so its cancellation
    or error is never reported as an unretrieved task exception (it carries no patient words)."""
    if not task.cancelled():
        task.exception()


def ai_waiting(loaded: Loaded) -> bool:
    """An AI wait is open (started and not ended)."""
    for e in reversed(loaded.events):
        if e.type in ("ai_wait_started", "ai_wait_ended"):
            return e.type == "ai_wait_started"
    return False


def wait_ended(loaded: Loaded) -> bool:
    return any(e.type == "ai_wait_ended" for e in loaded.events)


_JOIN_DOT_COMMA = re.compile(r"([.!?])\s*,+")
_JOIN_COMMAS = re.compile(r",\s*,+")
_JOIN_SPACE = re.compile(r"\s+([,.;:!?])")


def tidy_joins(text: str) -> str:
    """The punctuation of joined story fragments tidied (sim review r9 m6): ".," → ".", ",," → ",",
    no space before a mark. Words are never changed."""
    text = _JOIN_DOT_COMMA.sub(r"\1", text)
    text = _JOIN_COMMAS.sub(",", text)
    return _JOIN_SPACE.sub(r"\1", text)


def stated_label(
    item_id: str, value: Any, shown: str, related: Iterable[Mapping[str, Any]], language: str
) -> str | None:
    """Sim review r23 m6: the reading as the summary will show it once stored, when the same words
    state the derived values too ("bi hafta oldu" → ``onset`` weeks with amount 1, unit hafta: "1 hafta
    önce", never only the bucket "Birkaç hafta önce"). The signed summary wording
    (``summary.composed_value``); None when it reads like the option's own label."""
    stated = {str(item_id): {"value": value}} | {
        str(r["item_id"]): {"value": r.get("value")} for r in related if r.get("item_id")
    }
    if len(stated) < 2:
        return None
    try:
        composed = composed_value(str(item_id), shown, stated, language)
    except (KeyError, TypeError, ValueError):
        return None
    return composed if isinstance(composed, str) and composed and composed != shown else None


def told_related(state: Any) -> set[str]:
    """Sim review r23 m9: the items the told facts waiting at the end check state along with their own
    (``related``: the amount and unit of "3 gündür"), not yet answered, skipped or waiting themselves.
    The confirm stores them with the fact, so the count at the end check holds them (display only)."""
    pending = [p for p in to_plain(get(state, "pending_confirmations")) or [] if isinstance(p, Mapping)]
    known = (
        set(to_plain(get(state, "answers")) or {})
        | {str(i) for i in to_plain(get(state, "skipped")) or []}
        | {str(p.get("item_id")) for p in pending}
    )
    stated = {
        str(r["item_id"])
        for p in pending
        for r in p.get("related") or []
        if isinstance(r, Mapping) and r.get("item_id")
    }
    return stated - known


#: Sim review r23 C5: the screens a session is opened and the story told on (the staff notice shows).
_AI_NOTICE_SCREENS = frozenset({"consent", "department", "narrative"})


def wait_too_long(eta_s: int | None, max_wait_s: int) -> bool:
    """Sim review r9 C4: a GPU that says it needs longer than the maximum wait is not waited for (an
    unknown ``eta_s`` is, up to the maximum)."""
    return eta_s is not None and eta_s > max_wait_s


def waited_s(loaded: Loaded) -> float:
    """Seconds since the open wait started (0 without one)."""
    started = next((e.at for e in reversed(loaded.events) if e.type == "ai_wait_started"), None)
    return max(0.0, (utcnow() - started).total_seconds()) if started is not None else 0.0


#: ``skipped`` of a story turn read by the deterministic fills only, while the GPU warmed (R6-M1).
AI_WARMING = "ai_warming"
#: Booth latency: a story turn the rules read at once while the model reads it as the booth goes on.
STREAMED = "streamed"
#: Owner decision 159: the admin setting that says how a story turn is read (``wait``, the default).
STORY_READING = "model.story_reading"
#: Booth latency: the lines of this many next questions are made ready while the patient answers.
NEXT_LINES = 2
#: Story turns the model still owes a reading: told while the GPU warmed, or with the lane down.
_OWED = frozenset({AI_WARMING, STREAMED, "lane_unavailable"})


def owed_turns(loaded: Loaded) -> list[tuple[str, Any]]:
    """``(text_ref, source)`` of the story turns only the rules read and the model has not read
    again yet (sim review r6, R6-M1), in the order told."""
    read = {
        e.payload.get("text_ref")
        for e in loaded.events
        if e.type == "facts_extracted" and e.payload.get("origin") == "late"
    }
    return [
        (str(e.payload["text_ref"]), e.payload.get("source"))
        for e in loaded.events
        if e.type == "facts_extracted"
        and e.payload.get("origin", "narrative") == "narrative"
        and e.payload.get("skipped") in _OWED
        and e.payload.get("text_ref")
        and e.payload.get("text_ref") not in read
    ]


def late_tries_allowed(loaded: Loaded, ref: str) -> int:
    """Site retest 2026-12-22 (finding 5): the late reads a story turn may have: one when the model was
    already asked at the time (the lane failed: ``skipped: "lane_unavailable"``), two when it was not (the
    GPU was warming), so the model reads a turn at most twice in all."""
    asked = any(
        e.type == "facts_extracted"
        and e.payload.get("text_ref") == ref
        and e.payload.get("origin", "narrative") == "narrative"
        and e.payload.get("skipped") == "lane_unavailable"
        for e in loaded.events
    )
    return 1 if asked else 2


def late_read_possible(loaded: Loaded) -> bool:
    """Can a story turn only the rules read still be read by the model once the GPU is ready (the
    guards of ``BoothService.reextract_story``, sim review r7 C2)?"""
    if loaded.closed or get(loaded.state, "screen") not in {"narrative", "question"}:
        return False
    return not get(loaded.state, "final_check") and not ai_waiting(loaded) and bool(owed_turns(loaded))


def queued_turns(loaded: Loaded) -> int:
    """Story turns kept while the booth waits for the AI and not read by the model yet: queued
    without a reading (logs from before R6-M1) or read by the rules only while the GPU warmed."""
    submitted = sum(1 for e in loaded.events if e.type == "narrative_submitted")
    extracted = sum(
        1
        for e in loaded.events
        if e.type == "facts_extracted" and e.payload.get("origin", "narrative") == "narrative"
    )
    warming = sum(1 for ref, _ in owed_turns(loaded) if ref in _warming_refs(loaded))
    return max(0, submitted - extracted) + warming


def _warming_refs(loaded: Loaded) -> set[str]:
    return {
        str(e.payload.get("text_ref"))
        for e in loaded.events
        if e.type == "facts_extracted" and e.payload.get("skipped") == AI_WARMING
    }


def render_narrative(raw: Any, screen: str, limits: dict[str, int] | None = None) -> dict[str, Any]:
    """The narrative block of the session state (signed labels only, never free text). ``limits``:
    the signed policy limits, shown before the first turn (the log holds them from that turn on)."""
    n = raw if isinstance(raw, dict) else {}
    is_open = bool(n.get("open", screen == "narrative"))
    max_turns = int(n.get("max_turns") or 1)
    time_left = n.get("time_left_s")
    if limits and is_open and not n.get("turns"):
        max_turns = int(limits.get("max_turns") or max_turns)
        time_left = limits.get("time_cap_s") if time_left is None else time_left
    return {
        "open": is_open,
        "turns": int(n.get("turns") or 0),
        "max_turns": max_turns,
        "time_left_s": time_left,
        "closed_reason": n.get("closed_reason"),
        "follow_prompt": render_follow_prompt(n.get("follow_prompt")) if is_open else None,
        "covered": [
            {
                "item_id": str(c.get("item_id")),
                "label_tr": str(c.get("label_tr") or ""),
                "status": str(c.get("status") or "pending"),
            }
            for c in n.get("covered") or []
            if isinstance(c, dict)
        ],
    }


def render_follow_prompt(raw: Any) -> dict[str, Any] | None:
    """RB-22: the next signed follow prompt of the open story (its number and signed words only)."""
    if not isinstance(raw, dict) or not raw.get("n") or not raw.get("text_tr"):
        return None
    return {"n": int(raw["n"]), "text_tr": str(raw["text_tr"])}


def render_context(raw: Any) -> dict[str, str] | None:
    """Lead-in context of a follow-up: only the item id and signed label of a related fact."""
    if not isinstance(raw, dict) or not raw.get("about_item") or not raw.get("about_label"):
        return None
    return {"about_item": str(raw["about_item"]), "about_label": str(raw["about_label"])}


def render_told(raw: Any) -> dict[str, Any] | None:
    """What the patient already told for an item that is still asked directly (sim review r3 M6):
    the item's signed label and the rendered value, never the patient's words; with the told value
    (an option code, "yes" or a number) and its fact id (pack revision 10, F7)."""
    if not isinstance(raw, dict) or not raw.get("label_tr") or not raw.get("value_tr"):
        return None
    out: dict[str, Any] = {
        "label_tr": str(raw["label_tr"]),
        "value_tr": str(raw["value_tr"]),
        "origin": str(raw.get("origin") or "narrative"),
    }
    if raw.get("fact_id") is not None and raw.get("value") is not None:
        out |= {"value": raw["value"], "fact_id": str(raw["fact_id"])}
    if raw.get("part"):
        # C-SIM verify-5 finding 13 (C-MED ruling): a check of the part the story told; the kiosk takes its
        # "Hayır" as the answer "no" (no re-ask of the signed question).
        out["part"] = str(raw["part"])
    return out


def flank_not_chest(dept: str | None, text: str, facts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Pack revision 22 (item P6 of the review of revision 21, option (i)): in urology a bare "böğrüm" /
    "boğrum" (no side, no other chest word: ``understand.bare_flank_said``) is the flank, never the chest:
    the chest site and a told chest pain read from it are dropped (the sided flank options are then
    asked). Any other department, or a chest word said, reads as before."""
    if dept != _FLANK_DEPT or not bare_flank_said(text):
        return facts
    out = []
    for f in facts:
        if f.get("item_id") == _SITE_ITEM and isinstance(f.get("value"), list):
            kept = [c for c in f["value"] if c != _CHEST_CODE]
            if not kept:
                continue
            f = {**f, "value": kept}
        elif f.get("item_id") == "chest_pain_present" and f.get("value") == "yes":
            continue
        out.append(f)
    return out


def told_absent_check(question: Mapping[str, Any]) -> bool:
    """Review of pack revision 22 (SC8): is the question a yes/no item put as the check of a told "no"?"""
    told = question.get("told")
    return (
        question.get("kind") == "yes_no"
        and isinstance(told, Mapping)
        and told.get("value") == "no"
        and bool(str(question.get("confirm_tr") or "").strip())
    )


#: Review of pack revision 22 (SC8): the plain confirmations of a told "no" taken without a read-back.
_PLAIN_ABSENT_CONFIRM = frozenset({"evet", "dogru", "dogrudur", "aynen", "tamam", "tamamdir"})


_TOLD_KEYS: dict[tuple[int, str], frozenset[str]] = {}


def told_line_keys(registry: Any, language: str) -> frozenset[str]:
    """The clip keys of every pack item's own told line in ``language`` (owner decision 202; pack revision
    38's ``text_told_tr`` / ``text_told_proxy_tr``), across the departments; read once per registry."""
    key = (id(registry), language)
    if key not in _TOLD_KEYS:
        found: set[str] = set()
        try:
            codes = [d.code for d in registry.departments()]
        except (AttributeError, TypeError):
            codes = []
        for code in codes:
            try:
                clips = (
                    registry.pack(code).clips
                    if language == "tr"
                    else registry.localized(code, language).clips
                )
            except (AttributeError, KeyError, ValueError):
                continue
            found |= {
                c.sha256
                for k, c in clips.items()
                if k.endswith((":told", ":told_proxy", ":told_duration", ":told_proxy_duration"))
            }
        _TOLD_KEYS[key] = frozenset(found)
    return _TOLD_KEYS[key]


def told_check_confirmed(
    question: Mapping[str, Any],
    spec: Mapping[str, Any],
    shown: list[dict[str, Any]],
    intent: Any,
    abstain: Any,
    correction: Any,
    stt_unsure: bool,
) -> bool:
    """Sim review r15 M8: whether a reply to a question put as the told check (``question.told`` with
    its signed ``confirm_tr``: "Anlattığınıza göre: …: Evet. Doğru mu?") reads exactly the told value:
    one candidate (every option of the told list for a multi-choice), no intent, abstention, correction
    or unsure number. The check itself was the explicit question, so this reply is its confirmation."""
    told = render_told(question.get("told"))
    if told is None or "value" not in told or not str(question.get("confirm_tr") or "").strip():
        return False
    if intent or abstain or correction or stt_unsure or not shown:
        return False
    value = told["value"]
    codes = [c.get("code") if c.get("code") is not None else c.get("value") for c in shown]
    if spec.get("kind") == "multi_choice" and isinstance(value, list):
        return sorted(map(str, codes)) == sorted(map(str, value))
    return len(codes) == 1 and codes[0] == value


def _terminal_recorded(loaded: Loaded) -> bool:
    return any(e.type in ("signed", "red_acknowledged") for e in loaded.events)


def record_terminal(loaded: Loaded, outcome: str) -> None:
    """Session SLIs: completed (signed), red, withdrawn or abandoned; duration from first consent."""
    department = department_code(loaded.state) or "none"
    mode = get(loaded.state, "mode") or "typed"
    consented = next((e.at for e in loaded.events if e.type == "consent_given"), None)
    started = consented or (loaded.events[0].at if loaded.events else None)
    SESSIONS_COMPLETED_TOTAL.labels(department=department, outcome=outcome).inc()
    if started is not None:
        seconds = max(0.0, (utcnow() - started).total_seconds())
        SESSION_DURATION.labels(department=department, outcome=outcome, mode=mode).observe(seconds)


def document_hash(summary: dict[str, Any]) -> str:
    """Hash of the summary content; per-section approval flags and the hash itself are excluded."""
    basis = {k: v for k, v in summary.items() if k != "document_hash"}
    basis["sections"] = [
        {k: v for k, v in sec.items() if k != "approved"} if isinstance(sec, dict) else sec
        for sec in basis.get("sections") or []
    ]
    return hash_obj(basis)


@cache
def rendered_clips(manifest: str) -> frozenset[str] | None:
    """Clip keys in content/clips/manifest.json; None when no manifest is configured."""
    if not manifest:
        return None
    try:
        return frozenset(json.loads(Path(manifest).read_text(encoding="utf-8")))
    except (OSError, ValueError):
        logger.warning("clips_manifest_unreadable")
        return frozenset()


def careful_spec(spec: dict[str, Any]) -> bool:
    """A red flag, or a RED input read and checked as carefully as one (C-MED P3 on decision 218: the
    exertional chest pain follow-ups, ``EDIT_PROTECTED_RED_INPUTS``). Never shown as a red flag."""
    return bool(spec.get("red_flag")) or spec.get("item_id") in EDIT_PROTECTED_RED_INPUTS


def item_terms_of(spec: dict[str, Any], question: dict[str, Any] | None = None) -> ItemTerms:
    """Catalogue spec (labels and options in every language) → answer-support terms; the range
    (``min``/``max``) comes from the question as asked."""
    question = question or {}
    # C-MED P3 on decision 218: the exertional chest pain follow-ups are read as carefully as a red flag.
    careful = careful_spec(spec)
    return ItemTerms(
        item_id=str(spec["item_id"]),
        kind=str(spec.get("kind") or "free_text"),
        labels=tuple(t for t in [spec.get("label_tr"), *(spec.get("label_texts") or [])] if t),
        options={
            str(o["code"]): tuple(
                t for t in [o.get("text_tr"), *(o.get("aliases") or []), *(o.get("texts") or [])] if t
            )
            for o in spec.get("options") or []
            if o.get("code")
        },
        unit=(spec.get("unit") or {}).get("code"),
        red_flag=careful,
        min=_number_or_none(question.get("min")),
        max=_number_or_none(question.get("max")),
        # "Şu anda ne kadar şiddetli?": the number said for now is offered first (sim review r2 M3)
        question=str(question.get("text_tr") or ""),
        # From the question as asked ("… oldu mu?"): "şimdi yok" does not answer it.
        past_event=bool(question) and asks_past_event(question.get("text_tr"), careful),
        # The story told "yes", still pending (sim review r9, C1): on a red flag a "no" needs a no word.
        told_yes=isinstance(question.get("told"), dict) and question["told"].get("value") == "yes",
        # Sim review r23 M4: the told value the question checks ("…: 56 kez. Doğru mu?"): a yes is that value.
        # Review of pack revision 22 (SC8): a told "no" only when its check is the question as shown.
        told_value=question["told"].get("value")
        if isinstance(question.get("told"), dict)
        and (question["told"].get("value") != "no" or str(question.get("confirm_tr") or "").strip())
        else None,
    )


def _number_or_none(v: Any) -> float | None:
    return float(v) if isinstance(v, int | float) and not isinstance(v, bool) else None


# What the model lane may say instead of a value: an enum, never text shown to the patient.
LLM_INTENTS = frozenset({*INTENTS, "off_topic"})


_SHOWN_YES_NO = {
    "tr": {"yes": "Evet", "no": "Hayır", "unknown": "Bilmiyorum"},
    "en": {"yes": "Yes", "no": "No", "unknown": "I don't know"},
    "ar": {"yes": "نعم", "no": "لا", "unknown": "لا أعرف"},
    "ru": {"yes": "Да", "no": "Нет", "unknown": "Не знаю"},
}


#: Sim review r29 (N12): the 0-10 items a verbal severity word ("orta", "hafif") is said to.
_ZERO_TO_TEN = frozenset({"severity", "severity_worst", "pain_score"})
#: Sim review r28 (N9 remainder): the recent-injury question, whose bare "düşmedim" denies a fall only.
_INJURY_ITEM = "recent_injury"
#: Sim review r29 S1: an "I don't know" after a re-asked "düşmedim" keeps the told sprain or blow as the
#: answer (``BoothService._told_injury_kept``). It records a value the patient did not confirm at that
#: question, which a YELLOW rule reads (ortopedi ``y_injury_blood_thinner``), so it needed the owner: signed
#: in revision 29 (decision 130, docs/review/signoff-r29.md item S1; content/packs/SIGNOFF.md). Escalation
#: only.
R29_TOLD_INJURY_KEPT = True
#: Pack revision 33 (on-site sim item 6, ``onvizit_protocols.declined``): a psikiyatri patient who only says
#: they do not want to talk gets the safety questions only. Signed by the owner in the clinician role on
#: 2026-12-23 (decision 160; docs/review/signoff-r33.md, content/packs/SIGNOFF.md revision 33).
R33_DECLINED_PATH = True


#: Sim review r13 m4: the items the code derivations newly fill (``told_derivations``); a table that waives
#: one of them now (``covers``) wins over the derivation.
_R13_DERIVED = frozenset({"pain_score", "pain_sites"})


def location_side(text: str, location: Any) -> str | None:
    """Sim review r13 m4: the one side (``sag``/``sol``) ``text`` gives the site that is the
    orthopaedic ``pain_location`` ``location`` ("sağ dizim" for ``knee``), read with the body-site
    table; None with no side, both sides or another site."""
    if not isinstance(location, str) or not text:
        return None
    from onvizit_protocols.body_sites import load_body_sites

    table = load_body_sites()
    sides: set[str] = set()
    for hit in table.sites_in(tokens(text)):
        if len(hit.sides) == 1 and location in table.item_values("pain_location", [hit], [location]):
            sides |= set(hit.sides)
    return next(iter(sides)) if len(sides) == 1 else None


def render_value(spec: dict[str, Any], question: dict[str, Any], value: Any) -> str | None:
    """A candidate value as the patient sees it, in the question's language; None if invalid."""
    kind = spec.get("kind")
    lang = str(question.get("language") or "tr")
    if value == "unknown" and kind != "free_text" and spec.get("allow_unknown", True):
        return _SHOWN_YES_NO.get(lang, _SHOWN_YES_NO["tr"])["unknown"]
    if kind == "yes_no":
        return _SHOWN_YES_NO.get(lang, _SHOWN_YES_NO["tr"]).get(str(value))
    if kind in {"single_choice", "multi_choice"}:
        shown = {
            str(o.get("code")): str(o.get("text_tr") or o.get("code"))
            for o in question.get("options") or spec.get("options") or []
        }
        codes = value if isinstance(value, list) else [value]
        if not codes or any(str(c) not in shown for c in codes):
            return None
        return ", ".join(shown[str(c)] for c in codes)
    if kind in {"number", "scale"}:
        if isinstance(value, bool) or not isinstance(value, int | float):
            return None
        unit = question.get("unit") or {}
        unit_text = unit.get("text_tr") if isinstance(unit, dict) else None
        number = f"{value:g}"
        return f"{number} {unit_text}" if unit_text else number
    return str(value).strip() or None


def clip_url(sha256: Any) -> str | None:
    return f"/api/v1/clips/{sha256}.mp3" if isinstance(sha256, str) and _HEX64.match(sha256) else None


#: What a session waiting for its consent again may still record: the end of the session (consent
#: withdrawn, the patient left) and the answer mode.
_RENEWAL_OPEN = frozenset({"session_closed", "mode_set"})
#: The RED screens: the RED core (core questions while staff come) and the RED takeover.
RED_SCREENS = frozenset({"red_core", "red"})
#: Screens the patient's ``GET /summary`` answers on: the end check and after (sim review r11, C3).
SUMMARY_SCREENS = frozenset({"confirm", "summary", "readback", "research", "done"})
#: Screens with a question the patient answers through ``POST /answers``.
ASKING_SCREENS = frozenset({"question", "red_core"})
#: Sim review r15 M2: unit words of a number edit ("75 kilo", "45 yaşındayım"): the number's own, no note.
_UNIT_WORD = re.compile(
    r"^(?:(?:kilo|kg|cm|santim|metre|yas|sene|yil|gun|hafta|saat|dakika|tane|kez|kere|defa|puan)\w*"
    r"|ay(?:dir|dur|da|lik)?|boy\w{0,3}|uzerinden|olarak)$"
)
#: Sim review r14 m8: free-text lists outside the lexicon lists whose stored text drops the said filler
#: too ("sezaryen dedim ya" → "sezaryen").
SAID_FILLER_LISTS = frozenset({"surgery_list", "allergy_more"})


def _answered_since(loaded: Loaded, presented: StoredEvent) -> bool:
    """The presented item was answered after ``presented`` (a "not_understood" is no answer)."""
    item = presented.payload.get("item_id")
    return any(
        e.type == "answer_recorded"
        and e.seq > presented.seq
        and e.payload.get("item_id") == item
        and e.payload.get("value") != "not_understood"
        for e in loaded.events
    )


def keeps_patient_words(text: str, own: Iterable[str]) -> bool:
    """Does ``text`` carry every word (three letters or more, Turkish letters folded) of each of the
    patient's own texts? A model read-back that drops "yumos" from "Alerjiler: yumos" does not."""
    said = fold(text)
    return all(w in said for t in own for w in re.findall(r"[^\W\d_]{3,}", fold(t)))


#: Option codes whose meaning is "something the options do not name" ("Diğer", "Başka bir hastalık").
OTHER_CODES = frozenset({"other", "diger"})


def other_words(question: Mapping[str, Any], value: Any, text: str) -> bool:
    """Did the patient answer a choice item's "other" option with words of their own (not only the
    option's text)? Then the words are kept with the answer as a note."""
    if question.get("kind") not in {"single_choice", "multi_choice"} or not text.strip():
        return False
    codes = value if isinstance(value, list) else [value]
    if not any(c in OTHER_CODES for c in codes):
        return False
    shown = {
        fold(str(o.get("text_tr") or o.get("label") or o.get("code") or ""))
        for o in question.get("options") or []
        if isinstance(o, Mapping)
    }
    said = fold(text).strip(" .,!")
    parts = {p.strip() for p in re.split(r"[,;]", said) if p.strip()}
    return not parts <= shown


#: Owner report 2026-12 (end-check read-back too long and raw): the lists the brief history reads, and
#: the rows its deterministic fallback reads (the onset once, the medicines, the allergies).
BRIEF_LISTS = frozenset({"medicine_list", "allergy_list"})
BRIEF_ROWS = frozenset({"onset", "onset_amount", "onset_unit", *BRIEF_LISTS})


def deterministic_readback(summary: dict[str, Any], only: Collection[str] | None = None) -> str:
    """Patient-view paragraph from answered items only (used when the summary lane is unavailable),
    without the lines another line already says (``readback_text``, sim review r8 F15); ``only``: just
    those rows. Owner report 2026-12: never the chief complaint's free text (the raw story)."""
    rows = [
        item
        for section in summary.get("sections") or []
        for item in section.get("items") or []
        if isinstance(item, dict)
        and item.get("status") == "answered"
        and item.get("item_id") != COMPLAINT_ITEM
        and (only is None or item.get("item_id") in only)
    ]
    return readback_text(rows)


def anonymise_obj(obj: Any, idents: list[str]) -> Any:
    if isinstance(obj, str):
        return anonymise(obj, idents)
    if isinstance(obj, dict):
        return {k: anonymise_obj(v, idents) for k, v in obj.items()}
    if isinstance(obj, list):
        return [anonymise_obj(v, idents) for v in obj]
    return obj


_WORD = re.compile(r"[^\W_]+")


def transcript_match(expected: str, heard: str) -> float:
    """Token recall of the read-back text in the STT transcript (0.0 when no transcript is supplied).
    Any script: case, diacritics and Arabic vowel marks are folded first."""
    want = _WORD.findall(fold(expected))
    got = set(_WORD.findall(fold(heard)))
    if not want or not got:
        return 0.0
    return round(sum(1 for w in want if w in got) / len(want), 4)
