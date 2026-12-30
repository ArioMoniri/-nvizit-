"""Session event schema as appended by ``services/api`` and replayed by :class:`SessionEngine`.

Fields may sit at the top level of the event dict or inside a ``payload`` object. Unknown extra
fields are ignored; malformed known fields raise :class:`EventError`.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import Annotated, Any, Literal

from pydantic import (
    AwareDatetime,
    BaseModel,
    ConfigDict,
    Field,
    StrictBool,
    StrictInt,
    StrictStr,
    TypeAdapter,
)
from pydantic import ValidationError as _ValidationError

__all__ = ["Event", "EventError", "parse_event"]


class EventError(ValueError):
    """An event dict does not match the event schema."""


class _Base(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    seq: StrictInt
    at: AwareDatetime


class Span(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)
    start: StrictInt
    end: StrictInt


class RelatedValue(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)
    item_id: StrictStr
    value: Any


class Fact(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)
    fact_id: StrictStr
    item_id: StrictStr
    value: Any
    spans: list[Span] = Field(default_factory=list)
    #: Values of the item's derived items that the same story clause states ("2 aydır" on ``onset``
    #: → ``onset_unit`` ay, ``onset_amount`` 2; pack revision 7, A4a). Recorded with the fact's
    #: evidence only when the patient confirms the fact. Older logs have none.
    related: list[RelatedValue] = Field(default_factory=list)
    #: The patient corrected where a complaint is ("dizim dedim" after the booth took the back): this
    #: fact supersedes every pending fact of the same item instead of being folded into it (no conflict
    #: to pick). Still pending until the patient's check (P2). Older logs have none.
    replaces: StrictBool = False
    #: Sim review r12 M4: a reply named another medicine after the free-text list was answered ("ha
    #: aklıma geldi, tansiyon hapının adı belok"): the value is the whole list (the answer's text and
    #: the new names). Pending over the answer until the patient's check (P2): confirmed, it replaces
    #: the answer; rejected, the answer stands. Only on a reply fact of an answered free-text item (sim
    #: review r14 m4: or a multi-choice answer, an option the reply named only in part).
    #: Older logs have none.
    appends: StrictBool = False
    #: Sim review r21 C11: a red flag "yes" that a reply to a sibling question told in plain words, read
    #: by a booth rule (never the model): "yapıyorum ama çok az geliyo, damla damla" to the urinary
    #: retention question is the low urine output flag. Pending and urgent: asked next, directly, with its
    #: signed text (P6, P9); never covers the item and never reaches triage (P2). Older logs have none.
    flag_check: StrictBool = False
    #: C-SIM verify-5 finding 13 (C-MED ruling (a)): the part of a two-part red flag the story told, when it
    #: told only that part: ``"duration"`` is a chest pain told lasting 20 minutes or more with no word of
    #: rest (``cp_rest_20min``). Wording only: the told check states that part and asks the other
    #: (``text_told_duration_tr``). The value, the answers and triage are unchanged. Older logs have none.
    told_part: Literal["duration", "restated"] | None = None
    #: C-MED re-ask ruling (owner-approved for v1.0.1): a red flag or complaint gate the patient answered
    #: «Hayır» earlier that the words of a later reply state plainly (read by a booth rule with the
    #: department's signed alert rows or the story's rules reader, never the model), with ``flag_check``.
    #: Once per item, in the question phase, the «Hayır» is taken back and the item is asked again, as a
    #: pending told "yes" is (P6, P9); otherwise the words are kept for staff. Never triage by itself (P2).
    #: Older logs have none.
    retold: StrictBool = False


class SessionStarted(_Base):
    type: Literal["session_started"]
    department_booked: StrictStr | None = None
    language: StrictStr = "tr"
    #: 1: the staff-started flow (RED ends the questions, summary, signature). 2: the pod's flow
    #: (docs/contracts/onprem-v1.md): a session from an appointment lookup, red is only recorded and
    #: the interview goes on to its end, the patient story is read back in place of the summary.
    #: A log without it is flow 1, so every earlier log replays unchanged.
    flow: Literal[1, 2] = 1


class ConsentGiven(_Base):
    type: Literal["consent_given"]
    scopes: list[StrictStr]
    terms_version: StrictStr


class DepartmentSet(_Base):
    type: Literal["department_set"]
    code: StrictStr


class ModeSet(_Base):
    type: Literal["mode_set"]
    mode: StrictStr


class AnswererSet(_Base):
    """RB-47 (owner decision 75): who answers in a paediatric visit, chosen at the start and whenever
    it changes (a child gets stuck and the parent takes over; the parent check at the end). Wording
    only: no rule, threshold, option value or question order reads it. ``reason``: ``start``, ``menu``,
    ``parent_check`` or ``auto`` (the child option was not offered). Older logs have none (the signed
    wording, as before)."""

    type: Literal["answerer_set"]
    answerer: Literal["parent", "child"]
    reason: StrictStr | None = None


class NarrativeSubmitted(_Base):
    """One patient turn of the opening narrative. The first turn may carry the signed narrative
    limits in force (``max_turns``, ``time_cap_s``); without them the narrative is a single turn."""

    type: Literal["narrative_submitted"]
    text_ref: StrictStr
    source: StrictStr
    max_turns: StrictInt | None = Field(default=None, ge=1)
    time_cap_s: StrictInt | None = Field(default=None, ge=1)
    #: Pack revision 20 (sign-off item 7): ``proxy`` when the story so far shows a relative typing for the
    #: patient ("dedem için yazıyorum"; decided by the API from the story's words, which the engine never
    #: reads). From then on every item with a signed third-person wording (``text_proxy_tr``) is asked
    #: with it. Wording only: answers, rules and triage are the same. Older logs have none (P15).
    informant: Literal["patient", "proxy"] | None = None
    #: RB-22: the turn answers the signed follow prompt with this number (1 or 2), the one the state
    #: offered before the turn (``narrative.follow_prompt``); written by the API. Older logs have none.
    follow_prompt: StrictInt | None = Field(default=None, ge=1, le=2)


class NarrativeFinished(_Base):
    """The patient said they are done talking (or the API closed the narrative)."""

    type: Literal["narrative_finished"]
    reason: StrictStr = "patient_done"


class NarrativeReopened(_Base):
    """Sim review r13 M6: the red flag the story told, which closed it (``narrative_finished`` reason
    ``red_flag``), was answered "no": the story opens again for its remaining turns (the signed story
    prompt; no new wording). Once per session, never after RED or once the end check has begun.
    ``item_id``: the red-flag item answered "no" (audit)."""

    type: Literal["narrative_reopened"]
    item_id: StrictStr | None = None
    #: RB-22 (owner decision 111): the story opens again for this follow prompt (one that waits until no
    #: red-flag question is due; ``narrative.follow_waiting``), once per prompt, written by the API.
    follow_prompt: StrictInt | None = Field(default=None, ge=1, le=2)


class FactsExtracted(_Base):
    """Facts from a narrative turn (``origin="narrative"``), from a free-text/voice reply in the
    question phase that mentioned other items (``origin="reply"``), or stated by a confirmed answer
    through a signed decision-table implication (``origin="implied"``, ``text_ref`` ``event:<seq>`` of
    that answer), or read again from an earlier story turn the model could not read at the time
    (``origin="late"``: the GPU was warming or down, sim review r6, R6-M1; ``text_ref`` is that
    turn's). Either way they stay pending until the patient confirms them."""

    type: Literal["facts_extracted"]
    facts: list[Fact]
    yellow_review: list[Any] = Field(default_factory=list)
    origin: Literal["narrative", "reply", "implied", "late"] = "narrative"
    text_ref: StrictStr | None = None
    source: StrictStr | None = None
    #: Sim review r23 (time caps): a story turn only the rules read while the GPU warms with no AI wait
    #: open (the wait ended or never started), queued for the model. The engine pauses the narrative
    #: time cap and the pack's time budget from this turn until the story closes or the model's late
    #: read arrives. Older logs have none, so they replay as they were (P15).
    queued: bool = False


class FactDecided(_Base):
    """The patient's decision on one story fact in the end check. ``related`` (edits only): values
    of the item's derived items that the edit's own words state, as for an answer. Older logs have
    none."""

    type: Literal["fact_decided"]
    fact_id: StrictStr
    decision: Literal["confirm", "reject", "edit"]
    value: Any = None
    related: list[RelatedValue] = Field(default_factory=list)
    #: Vault ref of the edit's own words when the reader left some of them unmapped (or read a
    #: yes/no from an item term): kept with the answer as ``note`` evidence. Older logs have none.
    note: StrictStr | None = None


class QuestionPresented(_Base):
    type: Literal["question_presented"]
    item_id: StrictStr
    chosen_by: StrictStr = "static"


class AnswerRecorded(_Base):
    """The patient's confirmed answer. ``related``: values of the item's derived items that the same
    answer's own words state (``"6 gündür"`` on ``onset`` → ``onset_unit`` and ``onset_amount``),
    read by the API from the text sent with this answer. Older logs have none. ``unsure``: the words sent
    with the answer say the patient does not know or never saw a doctor ("ben bilmiyorum, hiç doktor yok.
    hiçbiri yani"): a "Hiçbiri" so said implies no "no" for the items it would (sim review r6, R6-M5).
    Older logs have none (False)."""

    type: Literal["answer_recorded"]
    item_id: StrictStr
    value: Any = None
    skipped: StrictBool = False
    related: list[RelatedValue] = Field(default_factory=list)
    unsure: StrictBool = False
    #: Vault ref of the answer's own words when the value cannot hold them all: a number said as a
    #: bound or an estimate ("20 günden fazla, neredeyse her gün", sim review r8 F17). Kept with the
    #: answer as ``note`` evidence, like an end-check edit's note. Older logs have none.
    note: StrictStr | None = None
    #: With ``skipped``: the item was passed over as not applicable because the patient denied what its
    #: question presupposes ("Bel ağrınızla birlikte …" answered "basim agriyo dedim belim degil"). Never
    #: a negative (P9). ``premise_item``: the pack's yes/no item for the denied symptom ("Bel ağrısı"),
    #: None when the pack has none. The engine takes it only under ``engine.premise_skip_allowed`` (a
    #: red flag or RED-rule item only when its opening trigger reads the denied premise, P6). Older logs
    #: have neither.
    not_applicable: StrictBool = False
    premise_item: StrictStr | None = None
    #: Sim review r27 D1: with ``not_applicable``, the patient answered the check of ``premise_item``'s
    #: earlier "yes" (owner decision 105) "yes, not now" on a red-flag question, where that yes stays: an
    #: item that is no red flag and no RED-rule input is passed over all the same
    #: (``engine.premise_skip_allowed``). Older logs have none.
    premise_gone: StrictBool = False
    #: Sim review r13 M4: the answer was read from the patient's words with a check (a multi-choice
    #: reading or a red-flag answer said in more than a yes/no word): it also waits in the end check as
    #: a pending fact of the same value, so the patient can still correct it. Older logs have none.
    check: StrictBool = False
    #: Sim review r14 M8: the patient hedged the answer ("öksürünce artıyo galiba", "yok galiba"): the
    #: value stays as confirmed, the hedge is kept for audit and the answer also waits in the end check
    #: (``check``). Older logs have none.
    uncertain: StrictBool = False
    #: Sim review r16 M4: the list item whose free-text reply denied having anything ("benim hastalığım
    #: yok ki"), which set this yes/no parent to "no". Read by the C-MED re-ask ruling only (a list's denial
    #: is not the patient's answer to this question). Older logs have none.
    list_denied: StrictStr | None = None


class ItemCovered(_Base):
    """An item the patient already answered in other words (a signed decision-table ``covers`` rule:
    ``pain_score`` once the complaint's ``severity`` is known): not asked, not shown as "not asked".
    Never a red flag nor an item a triage rule reads; every ``by`` item must be answered or told.
    ``rule``: the table and rule that decided it (audit only)."""

    type: Literal["item_covered"]
    item_id: StrictStr
    by: list[StrictStr] = Field(min_length=1)
    rule: StrictStr | None = None


class AnswersRetracted(_Base):
    """Sim review r14 M3/M4: a pain gate (``gate``: "Şu anda ağrı", "Göğüs ağrısı") is no longer "yes"
    (``reason``: rejected or changed at the end check, answered "no", or a denied pain,
    ``premise_denied``): the answers and pending facts of the items its module alone opened
    (``item_ids``) no longer apply and are taken back, so the summary never holds "Şu anda ağrı: Hayır"
    beside "Ağrının sıklığı: Gelip gidiyor" (P7). The engine checks each again (the gate not "yes", the
    module opened by nothing else, never a red flag). Audit and replay (P15)."""

    type: Literal["answers_retracted"]
    gate: StrictStr
    item_ids: list[StrictStr] = Field(min_length=1)
    reason: StrictStr | None = None


class PlanMerged(_Base):
    type: Literal["plan_merged"]
    added: list[StrictStr]


class FinishEarlyRequested(_Base):
    type: Literal["finish_early_requested"]
    reason: StrictStr | None = None


class ToldCheckRequested(_Base):
    """Pack revision 11 (owner decision 2026-12-12): a told fact still waiting for the end check is put
    to the patient now, as a check of what they told (``question.told``), because the hidden DDx needs
    its confirmed value. Planning only: the fact stays pending until the patient answers (P2); a red
    flag is always asked directly anyway. ``ddx``: the scorer model and weights hash (P15), never more."""

    type: Literal["told_check_requested"]
    item_id: StrictStr


class SummaryEdited(_Base):
    type: Literal["summary_edited"]
    item_id: StrictStr
    value: Any


class SummaryApproved(_Base):
    type: Literal["summary_approved"]
    section_ids: list[StrictStr] | Literal["all"]
    document_hash: StrictStr | None = None
    #: The language of the read-back approved (the session's); staff read the Turkish staff summary.
    language: Literal["tr", "en", "ar", "ru"] | None = None


class ReadbackRecorded(_Base):
    type: Literal["readback_recorded"]
    recording_id: StrictStr


class Signed(_Base):
    type: Literal["signed"]
    signed_document_id: StrictStr


class ResearchConsented(_Base):
    type: Literal["research_consented"]


class SessionClosed(_Base):
    type: Literal["session_closed"]


class IdentityVerified(_Base):
    """Flow 2: what the appointment gave and the patient confirmed on the verification screen, as
    answers, so their questions are never asked. No name and no number: an age and a pack code."""

    type: Literal["identity_verified"]
    age_years: StrictInt | None = Field(default=None, ge=0, le=130)
    sex: Literal["kadin", "erkek"] | None = None


class StoryDecided(_Base):
    """Flow 2: the patient heard their story and approved it, or finished without approving. Holds the
    hash of the story they heard and nothing of its text."""

    type: Literal["story_decided"]
    decision: Literal["approved", "not_approved"]
    story_sha256: StrictStr = Field(pattern=r"^[0-9a-f]{64}$")
    #: The language of the story decided on (the session's) and the hash of the doctor's Turkish text
    #: written from the same facts; absent on events written before they were recorded.
    language: Literal["tr", "en", "ar", "ru"] | None = None
    note_sha256: StrictStr | None = None


class AiWaitStarted(_Base):
    """The booth started waiting for the AI (GPU cold start) at the opening narrative. The engine
    pauses the signed narrative time cap and the pack's time budget until :class:`AiWaitEnded`."""

    type: Literal["ai_wait_started"]
    reason: StrictStr | None = None


class AiWaitEnded(_Base):
    """The wait ended: AI ready, maximum wait, AI unavailable, staff override or a red-flag mention."""

    type: Literal["ai_wait_ended"]
    reason: StrictStr | None = None
    #: Sim review r23 (time caps): the wait ended on its maximum while the GPU still warms and the story
    #: turns told meanwhile stay queued for the model: the time limits stay paused while the story is
    #: open (as ``FactsExtracted.queued``). Older logs have none.
    queued: bool = False


class RedCoreStarted(_Base):
    """The RED core began (owner instruction 2026-12-12): written by the API right after the event that
    decided RED, in the same request as the staff alert. ``slots``: the core items to ask, in order (a
    slot holds alternatives); ``max_questions``: how many may be answered. The engine keeps only pack
    items that are neither red flags nor derived. Old logs have none (the RED screen follows at once)."""

    type: Literal["red_core_started"]
    slots: list[list[StrictStr]] = Field(default_factory=list)
    max_questions: StrictInt = Field(ge=0, le=12)
    #: Sim review r12 M8: list items passed over while a told (pending) fact names them. Old logs: none.
    skip_told: list[StrictStr] = Field(default_factory=list)
    #: Sim review r20 (major): ``{yes/no item: list item}``: the yes/no passed over once its list is
    #: answered with entries ("Hangi ilaçları …" answered: the patient takes medicines). Old logs: none.
    skip_listed: dict[StrictStr, StrictStr] = Field(default_factory=dict)
    #: Sim review r23 M6: the red-flag items among ``slots`` the core may ask (a department slot's signed
    #: red flag, the head-injury flags after a confirmed head strike), each with its signed text once its
    #: module is open. Every other red flag in ``slots`` is dropped as before. Old logs: none.
    flag_slots: list[StrictStr] = Field(default_factory=list)
    #: Pack revision 20 (sign-off item 6): the open closing question, asked once after the slots are done,
    #: within ``max_questions`` (never beyond it, never after ``red_core_ended``). The engine keeps it only
    #: when it is a signed RED-core-only free-text item of the pack. Old logs: none.
    closing_item: StrictStr | None = None
    #: Pack revision 21 (owner decision 64, 2026-12-19): the closing question is always the core's last
    #: question and may be one question beyond ``max_questions`` (a seventh after six slot questions);
    #: the slot questions themselves stay within ``max_questions``. Never after ``red_core_ended``. Logs of
    #: revision 20 have none: their closing question stays inside ``max_questions`` (P15).
    closing_beyond_max: StrictBool = False
    #: Pack revision 20 (sign-off item 5): slot items asked once their module is open by the answers
    #: or by what the story told and the patient has not yet checked (a fall told in the story opens the
    #: weight-bearing question, as it does in the ordinary questions), or once the item itself is told
    #: ("üstüne hiç basamıyorum": asked as a check of the told value). Never a red flag; asking only:
    #: triage reads confirmed answers (P2). Every other slot waits for confirmed answers. Old logs: none.
    told_open_slots: list[StrictStr] = Field(default_factory=list)


class RedCoreEnded(_Base):
    """The RED core ended before it was done: the patient asked to stop and wait (``patient_stop``), a
    staff member took over (``staff_arrived``) or the API's time limit passed (``time_limit``)."""

    type: Literal["red_core_ended"]
    reason: Literal["patient_stop", "staff_arrived", "time_limit"]


class HandoverAccepted(_Base):
    """C-FLOW v1.0.1: in a proxy visit the relative handed the device to the patient for the due
    patient-only questions (``onvizit_protocols.handover``), «Hasta şimdi yanıtlayacak»."""

    type: Literal["handover_accepted"]
    item_ids: list[StrictStr]


class HandoverDeclined(_Base):
    """C-FLOW v1.0.1: the relative said the patient cannot answer now, «Hasta şu anda yanıt veremiyor»: the
    due items stay unanswered (never RED) and the staff are asked to put them face to face."""

    type: Literal["handover_declined"]
    item_ids: list[StrictStr]


class HandoverReturned(_Base):
    """C-FLOW v1.0.1: after the patient's answers, the device is back with the relative."""

    type: Literal["handover_returned"]


class HarmWordsTold(_Base):
    """C-FLOW v1.0.1 (owner, 2026-12-29): words that state the patient thinks of harming themselves or
    someone else, read by the API with a signed table (``onvizit_protocols.harm_words``): the relative's
    in a proxy visit (``proxy_selfharm``), the patient's own otherwise (``firstperson_selfharm``). RED by
    itself, with the item's signed red rule, script and staff text, even where the pack has no such item;
    replayed from this event alone (P15). ``text_ref``: the vaulted words (never the words themselves)."""

    type: Literal["harm_words_told"]
    item_id: Literal["self_harm_thoughts", "harm_to_others"]
    text_ref: StrictStr
    table: Literal["proxy_selfharm", "firstperson_selfharm"]


Event = Annotated[
    SessionStarted
    | ConsentGiven
    | DepartmentSet
    | ModeSet
    | AnswererSet
    | NarrativeSubmitted
    | NarrativeFinished
    | NarrativeReopened
    | FactsExtracted
    | FactDecided
    | QuestionPresented
    | AnswerRecorded
    | ItemCovered
    | AnswersRetracted
    | PlanMerged
    | FinishEarlyRequested
    | ToldCheckRequested
    | SummaryEdited
    | SummaryApproved
    | ReadbackRecorded
    | Signed
    | ResearchConsented
    | SessionClosed
    | AiWaitStarted
    | AiWaitEnded
    | RedCoreStarted
    | RedCoreEnded
    | IdentityVerified
    | StoryDecided
    | HandoverAccepted
    | HandoverDeclined
    | HandoverReturned
    | HarmWordsTold,
    Field(discriminator="type"),
]
_ADAPTER: TypeAdapter[Event] = TypeAdapter(Event)


def parse_event(raw: Mapping[str, Any]) -> Event:
    body = dict(raw)
    payload = body.pop("payload", None)
    if isinstance(payload, Mapping):
        body = {**payload, **body}
    try:
        return _ADAPTER.validate_python(body)
    except _ValidationError as exc:
        seq = raw.get("seq")
        raise EventError(f"malformed event seq={seq!r}: {exc.error_count()} error(s)") from exc
