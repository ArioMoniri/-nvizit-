"""Request/response models for the public contract (docs/contracts/api.md)."""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any, Literal

from pydantic import AwareDatetime, BaseModel, ConfigDict, Field, SecretStr, model_validator


def _has_nul(v: Any) -> bool:
    if isinstance(v, str):
        return "\x00" in v
    if isinstance(v, dict):
        return any(_has_nul(k) or _has_nul(x) for k, x in v.items())
    if isinstance(v, (list, tuple)):
        return any(_has_nul(x) for x in v)
    return False


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")

    @model_validator(mode="before")
    @classmethod
    def _no_nul(cls, data: Any) -> Any:
        # Postgres text cannot hold NUL; a request carrying one is malformed (422, never a 500).
        if _has_nul(data):
            raise ValueError("text must not contain NUL characters")
        return data


class StartSession(Strict):
    first_name: str = Field(min_length=1, max_length=100)
    last_name: str = Field(min_length=1, max_length=100)
    protocol_no: str = Field(min_length=1, max_length=64)
    # Patient language; must be offered (GET /booth/languages) or 422 language_unavailable.
    language: Literal["tr", "en", "ar", "ru"] = "tr"
    booked_department: str | None = Field(default=None, max_length=64)
    mode: Literal["voice", "typed"] = "typed"


class Department(BaseModel):
    code: str | None
    name_tr: str | None
    # Department name in en/ar/ru (null where no translation is loaded).
    names: dict[str, str | None] = {}


class Language(BaseModel):
    code: str
    name: str
    dir: Literal["ltr", "rtl"]
    reviewed: bool


class Phrases(BaseModel):
    lang: str
    phrases: dict[str, str]


class SttWord(Strict):
    """A heard word and its speech-to-text probability (0..1; absent from older relays)."""

    w: str = Field(max_length=64)
    p: float | None = Field(default=None, ge=0.0, le=1.0)


class InterpretBody(Strict):
    text: str = Field(min_length=1, max_length=2000)
    # The final transcript's words with their probability, when the reply was spoken: a list name
    # or a number heard with low confidence is checked with the patient (never logged).
    stt_words: list[SttWord] = Field(default_factory=list, max_length=400)
    # Review of pack revision 22 (SC8): the booth showed the question as the check of a told "no"
    # (``question.confirm_tr``: "Anlattığınıza göre ateş yok, doğru mu?"). Only then is a yes the told "no";
    # otherwise (the plain question after "Hayır", an older booth) the reply answers the question itself.
    check_shown: bool = False


EntryUnit = Literal["mg", "mcg", "g", "ml", "unit", "tablet", "capsule", "drop", "puff"]


class EntryFrequency(BaseModel):
    """How often, as the patient said it ("günde 2", "sabah akşam", "aç karnına")."""

    times: int | None = Field(default=None, ge=0, le=100)
    per: Literal["day", "week", "month"] | None = None
    when: list[Literal["morning", "noon", "evening", "bedtime"]] = Field(default_factory=list, max_length=4)
    food: Literal["fasting", "with_food", "before_meal", "after_meal"] | None = None
    as_needed: bool = False
    every_other_day: bool = False


class ListEntry(BaseModel):
    """One medicine, drug allergy or condition read from a list answer (``medicine_list``,
    ``allergy_list``, ``chronic_illness_list``) against the signed lexicon. Never applied: the
    patient confirms, corrects or types each one before ``POST /answers``."""

    said: str  # the patient's words for it (name, dose and frequency)
    heard: str = ""  # the words of the name itself ("metformil"): what a correction replaces
    name: str | None  # the lexicon's name (brand or ingredient; condition), None when unknown
    ingredient: str | None = None  # active ingredient (medicines)
    code: str | None = None  # condition code (conditions); allergen code (allergy list)
    dose: float | None = None  # as said, never judged
    unit: EntryUnit | None = None
    frequency: EntryFrequency | None = None
    match: Literal["exact", "fuzzy", "unknown"]
    score: float
    # ok: matched (still shown and confirmed by the patient's tap); check: ask "Bunu doğru mu duydum?"
    # (fuzzy, ambiguous, heard with low STT confidence, or said of the patient and a relative:
    # "babam gibi bende de şeker var"); unknown: no name (a class word, "adını bilmiyorum", a name not
    # in the lexicon). A relative's own entry ("şeker babam var") is never returned.
    status: Literal["ok", "check", "unknown"]
    reason: (
        Literal[
            "fuzzy",
            "ambiguous",
            "stt",
            "class_only",
            "no_name",
            "not_in_lexicon",
            "relative",
            # an ICD-10 code mapped to a lexicon condition (checked) / a valid code the table does not map
            "icd",
            "icd_unmapped",
            # the list-name lane's lexicon name (checked) / the patient's own words, not verified
            "model",
            "unverified",
            # revision 14: a vague condition word ("kalp") the booth asks "Hangisi?" about (sim review r19
            # M6: "kalp var tansiyon var" failed the interpret response without it)
            "vague",
        ]
        | None
    ) = None
    drug_class: str | None = None
    suggestions: list[str] = Field(default_factory=list)  # lexicon spellings to tap
    icd: str | None = None  # an ICD-10 code the patient typed or said ("E11"), conditions only
    # Allergy list only: food | environment | contact | drug_class | other.
    category: str | None = None
    # Allergy list only: the lexicon name with the patient's own word ("Domates (pamador)").
    display: str | None = None
    # Medicines with ONVIZIT_MED_CLARIFY: "dig" (anything but an exact, unambiguous hit: lexicon names to
    # pick, then "what is it for?"), "verify" (an exact hit in a short list: "what is it for?" only).
    clarify: Literal["dig", "verify"] | None = None


class ClarifyTap(Strict):
    """One tap of a medicine's clarification: an options card (the ingredients offered and the answer:
    an ingredient, "none" or "unknown") or a question (its id and the answer's codes)."""

    step: Literal["options", "question"]
    offered: list[str] = Field(default_factory=list, max_length=4)
    id: Literal["indication", "prescriber", "times", "timing", "dose", "appearance", "duration"] | None = None
    answer: str | dict[str, Any] | None = None


class ClarifyRecord(Strict):
    """A medicine's clarification as the booth ran it, sent with the answer: recomputed by the server
    from the taps (never taken as the result)."""

    mode: Literal["dig", "verify"] = "dig"
    heard: str | None = Field(default=None, max_length=200)
    status: Literal["ok", "check", "unknown"] | None = None
    reason: str | None = Field(default=None, max_length=32)
    drug_class: str | None = Field(default=None, max_length=32)
    history: list[ClarifyTap] = Field(default_factory=list, max_length=8)


class ClarifyEntry(Strict):
    """The list reader's entry being clarified, as the interpret response gave it."""

    said: str = Field(default="", max_length=200)
    heard: str = Field(default="", max_length=200)
    name: str | None = Field(default=None, max_length=120)
    ingredient: str | None = Field(default=None, max_length=120)
    status: Literal["ok", "check", "unknown"] = "unknown"
    match: Literal["exact", "fuzzy", "unknown"] = "unknown"
    reason: str | None = Field(default=None, max_length=32)
    drug_class: str | None = Field(default=None, max_length=32)
    dose: float | None = Field(default=None, ge=0, le=1_000_000)
    frequency: EntryFrequency | None = None


class ClarifyBody(Strict):
    entry: ClarifyEntry
    mode: Literal["dig", "verify"] = "dig"
    history: list[ClarifyTap] = Field(default_factory=list, max_length=8)


class ClarifyOption(BaseModel):
    name: str  # the lexicon name shown (a brand the words matched, else the first brand, else the ingredient)
    ingredient: str


class ClarifyResult(BaseModel):
    outcome: Literal["picked", "dont_know", "mismatch", "cap", "exhausted"]
    name: str | None = None
    ingredient: str | None = None


class ClarifyStep(BaseModel):
    """The next step of a medicine's clarification: lexicon names to pick (``options``), a question
    (``question``; ``choices`` maps each row to its option codes; ``text``: a typed answer) or the end
    (``done`` with ``result``). Question and option texts are the booth's signed catalogue."""

    kind: Literal["options", "question", "done"]
    options: list[ClarifyOption] = []
    question: (
        Literal["indication", "prescriber", "times", "timing", "dose", "appearance", "duration"] | None
    ) = None
    choices: dict[str, list[str]] = {}
    outcome: Literal["picked", "dont_know", "mismatch", "cap", "exhausted"] | None = None
    picked: str | None = None
    turn: int = 0
    max_turns: int
    result: ClarifyResult | None = None


class ConfirmedEntry(Strict):
    """A list entry as the patient left it (``POST /answers`` ``entries``)."""

    said: str | None = Field(default=None, max_length=200)
    name: str | None = Field(default=None, max_length=120)
    ingredient: str | None = Field(default=None, max_length=120)
    code: str | None = Field(default=None, max_length=64)
    dose: float | None = Field(default=None, ge=0, le=1_000_000)
    unit: EntryUnit | None = None
    frequency: EntryFrequency | None = None
    match: Literal["exact", "fuzzy", "unknown"] = "unknown"
    score: float = Field(default=0.0, ge=0.0, le=1.0)
    icd: str | None = Field(default=None, max_length=8)  # an ICD-10 code as the patient gave it
    # confirmed: the patient tapped "Evet" on the shown entry (a matched one too: the booth never
    # confirms an entry by default; staff read it as "hasta onayladı"); corrected: a suggestion tapped
    # or the heard name edited; typed: the patient typed a name the booth did not know; dont_know:
    # "Bilmiyorum"; picked: a lexicon name tapped on a clarification options card and consistent with
    # what the patient said it is for (the server recomputes it from ``clarify``).
    decision: Literal["confirmed", "corrected", "typed", "dont_know", "picked"]
    clarify: ClarifyRecord | None = None


class RelatedValue(BaseModel):
    item_id: str
    value: Any


class InterpretCandidate(BaseModel):
    code: str | None = None  # single/multi choice and yes_no ("yes" | "no" | "unknown")
    value: Any = None  # number, scale or free text
    label: str  # the value as shown to the patient, in the session language
    quote: str  # the patient's words that support it
    confirm_explicitly: bool  # ask "Yani … doğru mu?" with Evet/Hayır
    # confident: the deterministic reader matched unambiguously; needs_check: typo-corrected, a range,
    # a bucket boundary, a red-flag item or anything from the model lane.
    confidence: Literal["confident", "needs_check"] = "needs_check"
    # Values of other items the same words state ("6 gündür" → onset_unit gun, onset_amount 6):
    # candidates too, applied only through POST /answers.
    related: list[RelatedValue] = Field(default_factory=list)
    # Sim review r23 m6: the reading as the summary will show it once stored, when the same words state
    # the derived values ("bi hafta oldu" → "1 hafta önce", never only "Birkaç hafta önce"): the booth's
    # "Yani …, doğru mu?" reads this instead of ``label``. Absent when it is the label.
    said_label: str | None = Field(default=None, exclude_if=lambda v: v is None)


class ListReply(BaseModel):
    """A reply to a list-opening yes/no item (``current_medicines``, ``allergies``, ``chronic_illness``)
    or a single-diagnosis item (``diabetes``, ``hypertension``) that is only entries ("metoklioprit",
    "parol 500", "E11"): offered as "yes plus these" ("Metoklopramid mi?"). Nothing is recorded until
    the patient confirms; the booth then posts the yes and carries the entries to the list step."""

    list_item_id: str | None  # the list item the yes opens; None for a single-diagnosis item
    kind: Literal["medicines", "allergies", "conditions"]
    entries: list[ListEntry]
    lexicon_version: str
    # rules: the lexicon reader; llm: the list-name lane (a lexicon name, or the words unverified)
    source: Literal["rules", "llm"]


class InterpretCorrection(BaseModel):
    """The reply restates the answer to another yes/no item answered before ("ateş yok dedim")."""

    item_id: str
    value: Literal["yes", "no"]


class InterpretPremise(BaseModel):
    """A correction of the booth (``intent: "premise_denied"``): what posting it with ``premise: true``
    will do. Computed by the same deterministic code as the answer; nothing is recorded here."""

    # The question is passed over as not applicable (else it is asked again: a red flag whose opening
    # condition is not the denied symptom, P6).
    skip: bool
    # Signed labels (session language) of the items the restated words tell, for "{said} olarak not aldım".
    noted: list[str]
    # ONVIZIT_SITE_ASK only: the words restate what was told ("dedim ya gotum agriyo diye basta"), no
    # premise is denied; the booth acknowledges with the site's neutral label and asks the same question.
    restated: bool = False
    site_label: str | None = None
    # Owner decision 105: the denial contradicts the patient's own earlier yes: posting it puts Vela's
    # one check on screen ("Daha önce başınızın ağrıdığını söylemiştiniz; şu an ağrı yok mu?").
    confirm: bool = False


class InterpretSide(BaseModel):
    """The booth's reply to a side question or an off-topic remark (owner decisions 98, 99): the signed
    line ``phrase_id`` (patient-web copy), or on the pod a model variation of it (``text``, which passed
    ``onvizit_protocols.dialogue.check_side_reply``); never medical content. Said by Vela, the off-screen
    voice (owner decisions 103, 104, never Vida), voice only, then ``side_return`` and the same question."""

    topic: Literal["doctor", "medicine", "wait", "off_topic"]
    phrase_id: str
    # The model's variation (Turkish only), or None: say the signed ``phrase_id``.
    text: str | None = None
    source: Literal["signed", "model"] = "signed"
    # Owner decision 103: an on-prem-voiced live line is never Vida's: Vela, off screen, no video.
    speaker: Literal["vela"] = "vela"


class InterpretResult(BaseModel):
    item_id: str
    language: str
    candidates: list[InterpretCandidate]
    needs_confirmation: Literal[True] = True
    # A meta reply instead of an answer; never an answer and never a confirmation.
    # ``premise_denied`` (rules only): the patient corrects the booth, the question's premise is denied
    # or an earlier complaint restated ("basim agriyo dedim belim degil" to "Bel ağrınızla birlikte …");
    # ``premise`` says what posting it does. Never an answer to the question.
    # Owner decision 98: ``side_question`` ("bu ciddi mi?", "ilacımı içebilir miyim?", "doktor ne zaman
    # bakacak?"), ``off_topic`` ("Fenerbahçe maçı") and ``restated`` ("karnım ağrıyor dedim zaten"): the
    # booth says ``side`` (or its signed line), then the same question again. Never an answer.
    intent: (
        Literal[
            "why_asked",
            "not_understood",
            "repeat",
            "stop",
            "off_topic",
            "premise_denied",
            "side_question",
            "restated",
        ]
        | None
    ) = None
    # With ``intent`` ``side_question`` or ``off_topic``: the booth's reply (``InterpretSide``).
    side: InterpretSide | None = None
    source: Literal["llm", "rules", "none"]
    # The reply in standard written form ("basim catliyo" → "başım çatlıyor"; Turkish sessions only,
    # else the reply as sent): what the booth shows and reads back instead of the raw typing.
    display: str | None = None
    # The whole reply is only yes/no/unknown ("he", "hıhı", "aynen", "yoo", "bilmiyorum"): the answer to
    # a pending "Yani …, doğru mu?", never a free-text answer. None for any reply with other content.
    yes_no: Literal["yes", "no", "unknown"] | None = None
    # Sim review r13 M4: a multi-choice reading as one answer, every option read ("Göbeğin çevresi,
    # Yan taraf, bele doğru"), for a "Yani …, doğru mu?" read-back of the whole value (the candidates
    # stay one per option). None for any other kind or with no candidate.
    readback: str | None = None
    # The deterministic reader gave no answer on purpose (a negated verb that is the symptom, an event
    # described beside "şu an yok", "dedim ya" with content, "şimdi yok" to a past-event question): no
    # candidates, and neither the model lane nor the keyword reader was asked. Ask again / offer the
    # explicit choices. Also a relative's history ("babam şeker var": ``other_person``) and a negated or
    # untold option ("şeker hastalığı yok", "bana söylenmedi": ``negated_option``), sim review r4 R4-C1;
    # a red flag only asked about or feared ("felç mi bu?": ``question``), sim review r7 R7-C1; one
    # attribute of a two-attribute option ("kırmızı" for "Kırmızı ve kabarık": ``partial_option``, the
    # patient chooses), sim review r12 M7. Sim review r14: a reply that supports two options that exclude
    # each other (``conflicting_options``, M1), a two-part red flag affirmed in one part and denied in the
    # other (``mixed_parts``, M7), and a negation that only corrects the question's time frame
    # ("haftalardır değil": ``premise_correction``, M2). None otherwise (and on older servers).
    abstain: (
        Literal[
            "symptom_negation",
            "episodic",
            "said_before",
            "past_event",
            "other_person",
            "negated_option",
            "question",
            "partial_option",
            "conflicting_options",
            "mixed_parts",
            "premise_correction",
        ]
        | None
    ) = None
    # The reply restates the answer to an item answered before, not the current one ("ne ateşi? ateş yok
    # dedim" while cough is asked): surfaced only, never applied to the record (the booth may offer the
    # end-check edit); the reply then has no candidates for the current item. None otherwise.
    correction: InterpretCorrection | None = None
    # Sim review r10 M7: "dedim ya terliyorum" (``abstain: "said_before"``) where the story or an earlier
    # reply already names the item: the signed told-confirm text ("Anlattığınıza göre: …: Evet. Doğru
    # mu?") put instead of the same question again; the one candidate ("yes", quoting those words) is
    # taken only on an explicit "Evet, doğru". None otherwise.
    told_check: str | None = None
    # Sim review r15 M8: the question was put as the told check (``question.confirm_tr``) and the reply
    # reads exactly the told value: the explicit confirmation, its candidate ``confident`` (no second
    # "Yani …, doğru mu?", no red-flag re-ask). False otherwise and on older servers.
    told_confirmed: bool = False
    # With ``intent: "premise_denied"``: skip or ask again, and what is noted. None otherwise.
    premise: InterpretPremise | None = None
    # List items only (medicine_list, allergy_list, chronic_illness_list): every entry the words name,
    # with its status. None for other items, older servers, or without the lexicon.
    entries: list[ListEntry] | None = None
    lexicon_version: str | None = None
    # A number item whose number was heard with low STT confidence: ask "Bunu doğru mu duydum?" and
    # offer typing. Candidates are then all needs_check.
    stt_unsure: bool = False
    # Yes/no items only: the reply named list entries (``ListReply``). None otherwise and on older servers.
    list_reply: ListReply | None = None


class Progress(BaseModel):
    answered: int
    estimated_total: int
    fraction: float


class CoveredItem(BaseModel):
    item_id: str
    label_tr: str
    # pending: waits for the end check; will_ask: an urgent item (red flag) told in the story, still
    # asked directly and first; confirmed: decided by the patient.
    status: Literal["pending", "will_ask", "confirmed"]


class FollowPrompt(BaseModel):
    n: int = Field(ge=1, le=2)
    text_tr: str


class NarrativeState(BaseModel):
    open: bool
    turns: int
    max_turns: int
    time_left_s: int | None = None
    closed_reason: Literal["patient_done", "max_turns", "time_cap", "red_flag"] | None = None
    # RB-22: the next signed follow prompt (asked instead of "anything else?"); None: the usual question.
    follow_prompt: FollowPrompt | None = None
    covered: list[CoveredItem] = []
    # Turns kept while the booth waits for the AI, extracted when the wait ends.
    queued: int = 0


class AiStatus(BaseModel):
    """GPU readiness: while ``warming`` at the opening narrative the booth waits (``eta_s`` seconds)."""

    state: Literal["ready", "warming", "unavailable"]
    eta_s: int | None = None
    # Sim review r7 C2: the session's wait ended while the GPU still warms, and a story turn only the
    # rules read can still be read by the model once it is ready. Absent otherwise. The booth does not
    # hold the patient again for it (patient-web treats it like ``unavailable``).
    late_read: Literal["pending"] | None = Field(default=None, exclude_if=lambda v: v is None)


class CollectedProgress(BaseModel):
    done: int
    total: int


class CollectedEntry(BaseModel):
    """One medicine (allergy, condition) of a list answer in the patient's panel: the name as the
    patient confirmed, corrected or typed it, the dose as said (never judged) and the frequency,
    structured; the booth words them in the session language."""

    name: str
    dose: float | None = None
    unit: EntryUnit | None = None
    frequency: EntryFrequency | None = None
    status: Literal["confirmed", "corrected", "typed", "picked"]


class CollectedItem(BaseModel):
    """One row of the patient's "collected information" panel. ``label_tr``/``value_tr`` carry the
    session language's text (signed pack labels, values rendered as ``/summary`` renders them).
    done: answered or confirmed; to_check: told, waiting for the patient's check; asking: the
    current question; upcoming: still to be asked; skipped: the patient skipped it; not_needed: planned
    before the latest turn, now covered or out of scope (one state, struck through)."""

    item_id: str
    label_tr: str
    value_tr: str | None = None
    status: Literal["done", "to_check", "asking", "upcoming", "skipped", "not_needed"]
    # A multi-choice value's option texts, shown as chips (empty otherwise).
    chips: list[str] = []
    # A list answer's entries as the patient confirmed, corrected or typed them (medicine capture);
    # absent for other items and for a list answer without confirmed entries.
    entries: list[CollectedEntry] | None = None
    # What the latest patient turn changed, for one state (absent otherwise). ``not_needed``: a row the
    # previous panel planned that another answer covers (``covered_by``, ``by_label`` its signed label)
    # or that left the plan's scope (``out_of_scope``); never a red flag, never the question budget.
    reason: Literal["covered_by", "out_of_scope"] | None = Field(default=None, exclude_if=lambda v: v is None)
    by_label: str | None = Field(default=None, exclude_if=lambda v: v is None)
    # An upcoming row the turn's answer or story fact opened, with that patient-told item's signed label.
    added: bool | None = Field(default=None, exclude_if=lambda v: v is None)
    added_by_label: str | None = Field(default=None, exclude_if=lambda v: v is None)
    # A corrected answer's old value, rendered as ``value_tr`` is.
    previous_value_tr: str | None = Field(default=None, exclude_if=lambda v: v is None)
    # An upcoming row's place in the asking order (0 first).
    rank: int | None = Field(default=None, exclude_if=lambda v: v is None)


class CollectedSection(BaseModel):
    section_id: str
    title_tr: str
    items: list[CollectedItem]
    progress: CollectedProgress


class Collected(BaseModel):
    """Display only (never signed, never read by triage): what the booth has written down so far, in
    the summary's sections. Null before a department is set and on RED."""

    language: str
    sections: list[CollectedSection]
    progress: CollectedProgress


class SiteAsk(BaseModel):
    """The booth's site question (ONVIZIT_SITE_ASK): which question and its option keys."""

    ask: str
    options: list[str]
    multiple: bool = False


class LocaliseRegion(BaseModel):
    """One region of the body map (RB-59): its code, its name in the session's language, the view it is
    drawn on and its side (``sag`` | ``sol`` | ``orta``)."""

    code: str
    label: str
    view: str
    side: str
    #: RB-59b Kramer mode: the region's zone (1 head and neck … 5 palms and soles).
    zone: int | None = None


class LocaliseFine(BaseModel):
    """A finer part of the hand on the body map and its signed name; it records as its booth region."""

    code: str
    label: str


class Localise(BaseModel):
    """RB-58/59/60 (settings ``localisation.*``, on; signed, decision 123): the booth's place question.
    ``kind``: ``place`` | ``side`` | ``check`` (a place the story told, preselected) | ``question`` (a yes/no
    question the place opened, RB-60). ``map``: the body map is on (``localisation.body_map``).
    ``speaker``/``clip_url`` (owner decision 103): Viva with her rendered clip of ``text`` (the line video is
    keyed by ``clip_sha256``), else Vela live; ``help_*`` the same for ``help`` (the told-place check carries
    the place, so it is always live)."""

    kind: str
    area: str | None = None
    question_id: str | None = None
    text: str
    help: str | None = None
    regions: list[LocaliseRegion] = []
    preset: list[str] = []
    view: str = "front"
    side: str | None = None
    multiple: bool = True
    map: bool = False
    ui: dict[str, str] = {}
    #: Owner decision 135: the body map's finer hand names (``el_parmak2_sag`` …), sent only once signed.
    fine: list[LocaliseFine] = []
    speaker: str = "vela"
    clip_url: str | None = None
    clip_sha256: str | None = None
    help_speaker: str | None = None
    help_clip_url: str | None = None
    help_clip_sha256: str | None = None


class AnswererState(BaseModel):
    """Who answers (``parent`` | ``child``; null: not chosen). ``required``: the booth shows the choice
    "Soruları kim yanıtlayacak?" before anything else. ``options``: who may be chosen (the child option
    needs the minimum age and an approved child wording). ``age_band``: ``unknown`` | ``none`` |
    ``playful`` | ``teen``; ``age_source``: ``appointment`` | ``answer`` | null."""

    value: Literal["parent", "child"] | None = None
    required: bool = False
    options: list[Literal["parent", "child"]] = []
    age_band: Literal["unknown", "none", "playful", "teen"] = "unknown"
    age_source: Literal["appointment", "answer"] | None = None
    can_switch: bool = False


class ChildPresentation(BaseModel):
    """The child-mode presentation contract (docs/design/child-mode.md). The booth renders only what is
    here and in ``question.decoration``; it never invents content."""

    child_mode: Literal["off", "playful", "teen"] = "off"
    audience: Literal["patient", "parent", "child"] = "patient"
    voice_rate: float | None = None
    celebrate: bool = False
    #: ``celebrations.level`` for this session: ``full`` (playful), ``subtle`` (teen), ``off`` (a red-flag
    #: fact was told, or the site set off); null outside child mode.
    celebration_level: Literal["off", "subtle", "full"] | None = None
    #: The mascot expression of the cheer: ``clap`` (the child cheer clip) when playful and full; else null.
    cheer_expression: Literal["clap"] | None = None
    #: The opening question (and its help) in the child's wording, from the approved overlay; null: the
    #: booth asks its own signed phrase.
    narrative_prompt_tr: str | None = None
    narrative_help_tr: str | None = None


class ParentCheck(BaseModel):
    """``child.confirm_with_parent``: the child's red-flag, medicine and allergy answers a parent has
    not confirmed or corrected yet. ``required`` on the summary screen: approving is refused until
    ``POST /sessions/{id}/parent-check``."""

    required: bool = False
    item_ids: list[str] = []


class SessionState(BaseModel):
    session_id: str
    language: str = "tr"
    screen: str
    department: Department | None
    booked_department: Department | None
    progress: Progress
    time_left_s: int | float | None
    mode: str
    question: dict[str, Any] | None
    red: dict[str, Any] | None
    pending_confirmations: list[dict[str, Any]]
    can_finish_early: bool
    consents: list[str] = []
    # Whether the booth shows its research tick for this session (research.allow_test_patients).
    research_offered: bool | None = None
    # Multi-turn narrative: turns, limits in force and the items the patient's words cover so far.
    narrative: NarrativeState | None = None
    # Items a reply mentioned, waiting for the batched check (not asked again).
    deferred: list[str] = []
    ai: AiStatus | None = None
    # Sim review r23 C5 (staff only, Turkish): the AI cannot be reached (``ai_unavailable``) or its
    # estimate is beyond the signed story time limit (``eta_over_story_cap``), so this intake runs on the
    # rules. Null when the AI is ready or near, without AI consent, and after the story.
    ai_notice: dict[str, Any] | None = None
    # The patient's live "collected information" panel (display only); null on RED.
    collected: Collected | None = None
    # The RED core (screen ``red_core``, owner instruction 2026-12-12): when it started, the seconds
    # left before the API ends it, the question budget and why it ended early; null without a core.
    red_core: dict[str, Any] | None = None
    # ONVIZIT_SITE_ASK (default off; live bug 2026-12-12): the booth's own site question, as keys only
    # (``ask``, option ``options``, ``multiple``); its texts are the booth's i18n. Null otherwise.
    site_ask: SiteAsk | None = None
    # RB-58/59/60 (settings ``localisation.*``, on; signed texts only, decision 123): the place question.
    localise: Localise | None = None
    # RB-47 (owner decision 75): who answers in a paediatric visit, the child-mode presentation and the
    # parent check. All null outside a child pack and while ``child.mode_enabled`` is off.
    answerer: AnswererState | None = None
    presentation: ChildPresentation | None = None
    parent_check: ParentCheck | None = None
    # RB-41 (pod): the spoken line of a model-phrased follow-up on screen (onprem-v1 section 7.3);
    # null otherwise.
    utterance: dict[str, Any] | None = None
    # Pack revision 22 (sign-off item SC7): ``proxy`` when a relative types for the patient (revision 20
    # item 7, ``narrative_submitted.informant``); the booth then says the relative's RED-core bridge.
    informant: Literal["patient", "proxy"] = "patient"


class EditResult(BaseModel):
    """One end-check edit as the booth read it (sim review round 2, R2-M1): ``applied`` with the
    value read (``value_tr`` for "Şöyle anladım: …"), ``noted`` when the words read as the value the
    fact already held (the value is unchanged; the words are kept, sim review r7 R7-M6), or
    ``needs_clarification`` (nothing recorded for that fact, it stays pending). ``unmatched``: the
    patient's words no option explains; ``noted`` (the flag): the words were kept with the answer as a
    note."""

    fact_id: str
    item_id: str
    status: Literal["applied", "noted", "needs_clarification"]
    value: Any = None
    value_tr: str | None = None
    unmatched: list[str] = []
    noted: bool = False


class ConfirmationsState(SessionState):
    edit_results: list[EditResult] = []


class WarmResult(BaseModel):
    ai: AiStatus


class BoothReset(BaseModel):
    ok: Literal[True] = True


class SpeechBody(BaseModel):
    """``POST /sessions/{id}/tts``: the text to speak (``language`` is ignored: the session's is used).
    ``speaker: vela``: the line has no playable pre-rendered clip (none exists, or its clip is not on this
    pod), so Vela says it live with the on-prem voice (owner addendum 2026-12-22, item 7); no stored clip
    of the text is offered in her place."""

    text_tr: str = Field(min_length=1, max_length=2000)
    language: str | None = Field(default=None, max_length=8)
    speaker: Literal["vela"] | None = None
    # #425: the booth could not play the line's stored clip here; speak it live instead of offering it again.
    live: bool = False


class SpeechClip(BaseModel):
    """``POST /sessions/{id}/summary/tts`` and ``/tts``: where the booth fetches the line, and who speaks
    it (owner decisions 103, 104): ``viva`` (her own cloud voice) or ``vela`` (off screen, on-prem voice)."""

    clip_url: str
    speaker: Literal["viva", "vida", "vela"] = "viva"


class SessionCreated(BaseModel):
    session_id: str
    resume_until: str
    state: SessionState


class TicketSessionBody(Strict):
    """``POST /booth/sessions`` on the pod: the lookup and the appointment the patient confirmed on the
    verification screen (docs/contracts/onprem-v1.md section 5.4). ``confirmed`` must be true: the
    screen showed name, sex, age, department and doctor and the patient said "this is me"."""

    lookup_id: uuid.UUID
    choice_id: str = Field(min_length=1, max_length=16, pattern=r"^c[0-9]{1,3}$")
    confirmed: Literal[True]
    # Owner rules of 24 Dec 2026: an open, unfinished pre-visit is always resumed, whatever this says. A
    # completed one is answered ``previsit_done`` (an info screen: finish or redo) unless this is ``redo``
    # (``restart`` is the same), which starts a new interview whose write supersedes the completed one.
    # ``resume`` is accepted from booths that still send it and changes nothing.
    on_existing: Literal["restart", "redo", "resume"] | None = None
    language: Literal["tr", "en", "ar", "ru"] = "tr"
    mode: Literal["voice", "typed"] = "typed"
    # The SHA-256 of each consent text the booth shows now (scope -> hex). A session left mid-way and
    # given back asks its consent again when a text it was given to differs, or when this is left out.
    consent_sha256: (
        dict[
            Literal["health_data_processing", "ai_processing_cross_border", "voice_recording"],
            str,
        ]
        | None
    ) = None

    @model_validator(mode="after")
    def _hex_digests(self) -> TicketSessionBody:
        for digest in (self.consent_sha256 or {}).values():
            if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
                raise ValueError("consent_sha256 values are lower-case SHA-256 hex digests")
        return self


class TicketSessionCreated(SessionCreated):
    # True when the booth got back the session it had already started for this appointment.
    resumed: bool = False
    # Site N6: the language asked for is not installed or offered here; the session is in Turkish and the
    # booth says so. None: the session is in the language asked for.
    language_fallback: str | None = None


class StorySentence(BaseModel):
    n: int
    text: str
    # The answers this sentence states: what "Düzelt" corrects (PUT /sessions/{id}/answers/{item_id}).
    fact_ids: list[str]
    # RB-64: the sentence's words as the booth highlights them while it is read (word_index counts here).
    words: list[str] = []


class StoryView(BaseModel):
    """``GET /sessions/{id}/story``: the patient's own story for the read-back. Never the doctor's
    note, a code suggestion or the red value."""

    session_id: str
    language: str
    story_sha256: str
    text: str
    sentences: list[StorySentence]
    # The patient's decision on exactly this story; null before it and after a correction.
    decision: Literal["approved", "not_approved"] | None
    can_decide: bool
    # Owner decision (2026-12-24): the questions the patient asked for the doctor, in their own words as
    # stored (side questions, then the closing question), shown on their end summary.
    patient_questions: list[str] = []


class StoryDecisionBody(Strict):
    decision: Literal["approved", "not_approved"]
    # The hash of the story the patient heard (``StoryView.story_sha256``).
    story_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class ConsentBody(Strict):
    terms_version: str = Field(min_length=1, max_length=64)
    scopes: list[Literal["health_data_processing", "ai_processing_cross_border", "voice_recording"]] = Field(
        min_length=1, max_length=3
    )
    text_sha256: dict[str, str] = Field(default_factory=dict, max_length=3)
    #: The patient ticked "ask me about research". A wish, not a consent: nothing enters the ledger;
    #: the research question (with its own text and consent) follows the signature.
    research_interest: bool = False


class WithdrawBody(Strict):
    scopes: list[
        Literal["health_data_processing", "ai_processing_cross_border", "voice_recording", "research"]
    ] = Field(min_length=1, max_length=4)


class DepartmentBody(Strict):
    code: str = Field(min_length=1, max_length=64)


class NarrativeBody(Strict):
    """One narrative turn (``text``) and/or the patient saying they are done (``done``)."""

    text: str | None = Field(default=None, min_length=1, max_length=8000)
    source: Literal["typed", "voice"] = "typed"
    stt_run_id: str | None = Field(default=None, max_length=64)
    done: bool = False

    @model_validator(mode="after")
    def _text_or_done(self) -> NarrativeBody:
        if self.text is None and not self.done:
            raise ValueError("text or done is required")
        return self


class Decision(Strict):
    fact_id: str = Field(max_length=64)
    decision: Literal["confirm", "reject", "edit"]
    value: dict[str, Any] | None = None


class ConfirmationsBody(Strict):
    # #446: an empty list is the booth's "nothing to decide" (a story that told nothing to check reaches
    # the end check with no pending facts); it ends the check, never a 422.
    decisions: list[Decision] = Field(max_length=100)


class SpotEntry(Strict):
    """v1.0.1 body-map spot: one picked card's tapped spot (``leaf``, ``face``, the dot ``x``, ``y`` and the
    leaf's ``box`` ``[x0, y0, x1, y1]``, fractions of the face's drawing) or ``skipped`` (the patient chose
    «Bilmiyorum / Atla»). The dot is kept for audit only; the doctor reads the signed words
    (onvizit_protocols.body_spot)."""

    code: str = Field(min_length=1, max_length=40)
    skipped: bool = False
    leaf: str | None = Field(default=None, max_length=40)
    face: str | None = Field(default=None, max_length=8)
    x: float | None = Field(default=None, ge=0, le=1)
    y: float | None = Field(default=None, ge=0, le=1)
    box: list[float] | None = Field(default=None, min_length=4, max_length=4)


class AnswerBody(Strict):
    item_id: str = Field(min_length=1, max_length=128)
    value: Any = None
    mode: Literal["voice", "typed"]
    client_ts: str = Field(min_length=1, max_length=64)
    skipped: bool = False
    # The patient's own words for this reply (typed or transcribed); other items it mentions are
    # filled as pending facts. A free-text answer is its own text.
    text: str | None = Field(default=None, min_length=1, max_length=2000)
    # List items only: the entries as the patient confirmed, corrected or typed them (staff view; the
    # value stays the confirmed text). Without them the server keeps its own reading, "unconfirmed".
    entries: list[ConfirmedEntry] | None = Field(default=None, max_length=30)
    # The patient's words in earlier replies to this same question that the reader could not read (the
    # booth asked again, sim review r7 R7-M1): read for not knowing ("ben bilmemek", then a bare
    # "hiçbiri" implies no "no") and, since sim review r12 M4, for what they volunteer (pending told
    # facts, a medicine named) and the staff-only residue (vaulted); never the answer itself.
    earlier_text: str | None = Field(default=None, min_length=1, max_length=2000)
    # The booth read ``text`` as a correction of the question's premise (interpret ``intent:
    # "premise_denied"``, live booth 2026-12-12). The server reads ``text`` again itself and decides: the
    # told facts it states (pending, P2), then the item passed over as not applicable where the engine
    # allows it (``answer_recorded.not_applicable``), else asked again (``not_understood``). ``value`` and
    # ``skipped`` are ignored; 422 ``premise_not_read`` when the words are no such correction.
    premise: bool = False
    # v1.0.1: the body-map spot step of a body-place question (``pain_sites``, ``skin_sites``): at most one
    # entry per picked card; a card with no entry had no spot step. Omitted by older booths: nothing changes.
    # 422 ``spot_mismatch`` for a card not picked or a leaf outside it; record only, never read by a rule.
    spot: list[SpotEntry] | None = Field(default=None, max_length=40)


class CorrectAnswerBody(Strict):
    value: Any = None
    mode: Literal["voice", "typed"]
    client_ts: str = Field(min_length=1, max_length=64)


class StaffEntry(BaseModel):
    item_id: str
    label_tr: str | None = None
    value_tr: str | None = None
    status: str | None = None


class StaffListEntry(BaseModel):
    line_tr: str  # "Glifor (metformin) 1000 mg · günde 2 kez"
    said: str | None = None
    name: str | None = None
    ingredient: str | None = None
    code: str | None = None
    dose: float | None = None
    unit: str | None = None
    frequency_tr: str | None = None
    icd: str | None = None  # an ICD-10 code as the patient gave it ("E11", or one the table does not map)
    atc: str | None = None  # revision 14: the signed ATC code of the medicine's ingredient (staff only)
    icd10: str | None = None  # revision 14: the condition's signed ICD-10 categories, "E10–E14" (staff only)
    category: str | None = None  # allergy list: food | environment | contact | drug_class | other
    category_tr: str | None = None  # "besin", "çevresel", "temas / ev ürünü", "ilaç", "diğer"
    decision: str
    decision_tr: str  # "hasta yazdı", "hasta düzeltti", "hasta onayladı", "doğrulanmadı"
    # Sim review r14 M8: the patient hedged the name ("belok galiba"); ``line_tr`` ends "(doğrulayınız)".
    uncertain: bool = False


class StaffList(BaseModel):
    """A list answer's structured entries (medicines, allergies, conditions) for staff."""

    item_id: str
    label_tr: str | None = None
    lexicon_version: str | None = None
    entries: list[StaffListEntry]


class StaffStoryAlert(BaseModel):
    rule_id: str
    text_tr: str


class StaffTrigger(BaseModel):
    rule_id: str | None
    items: list[StaffEntry]
    #: Sim review r21 C12 (data only): the other answered or told items of the trigger's modules (and of
    #: the modules its items open: "Başa darbeden sonra kusma" beside "başa darbe"), red flags first.
    module_items: list[StaffEntry] = []
    #: Sim review r22 C2 (data only): a RED rule the told facts would fire, pre-alerted in the story and not
    #: (yet) fired on confirmed answers: its id and the signed "Doğrulanmamış kırmızı bayrak (hikâyeden): …"
    #: text, beside the trigger.
    story_alerts: list[StaffStoryAlert] = []


class StaffAlert(BaseModel):
    item_id: str
    label_tr: str | None = None
    #: Sim review r8 F19: a neurological red flag's own story sentences with their time words, in
    #: standard written form (the patient's words, never model text). Absent when none.
    said_tr: str | None = Field(default=None, exclude_if=lambda v: v is None)
    #: Sim review r10 M4 (staff only, the patient's own words in standard written form, never model
    #: text): ``quote_tr`` the clause behind the red flag ("Hastanın kendi sözleri"), ``episode_tr`` its
    #: time, duration and course ("bu sabah · 15 dakika sürdü · geçti"), ``side_tr`` the side and body
    #: part ("sağ elim"). Absent when the story has none.
    quote_tr: str | None = Field(default=None, exclude_if=lambda v: v is None)
    episode_tr: str | None = Field(default=None, exclude_if=lambda v: v is None)
    side_tr: str | None = Field(default=None, exclude_if=lambda v: v is None)
    #: Sim review r10 M3: ``high`` for a possible stroke told in the story, shown at once, before the
    #: patient confirms it (the patient's triage still waits for the answer, P2).
    priority: Literal["high"] | None = Field(default=None, exclude_if=lambda v: v is None)


class StaffConflict(BaseModel):
    item_id: str
    label_tr: str | None = None
    said: Literal["alert", "story_yes", "story_list"]
    answer_tr: str | None = None
    text_tr: str


class StaffConcern(BaseModel):
    """A fear the patient stated in the story ("bu tümör mü?"): staff only, never patient-facing."""

    label_tr: str
    text_tr: str


class StaffPrompt(BaseModel):
    """A static prompt for staff (round-4 sign-off A14, revision 8; A13, B4, B9, S4, revision 9; F19 red_note,
    revision 10):
    Turkish, never patient-facing."""

    code: Literal[
        "orthostatic",
        "rule_note",
        "glucose",
        "pack_years",
        "bleeding_risk",
        "red_note",
        # Medicine clarification (staff only, never shown to the patient, never triage): a pick that did
        # not fit what the patient said ("doğrulayınız"), and a medicine against a drug allergy or a
        # chronic condition ("Doktor dikkatine").
        "medicine_mismatch",
        "medicine_check",
        # Pack revision 18 (sign-off item 4): a pack's signed "Doktor dikkatine" line (``staff_lines``).
        "staff_line",
        # Owner decision 148: a red flag the story told and the patient then denied, both sides.
        "told_denied",
    ]
    text_tr: str


class StaffToldLine(BaseModel):
    """Sim review r24 F4: facts a RED-core reply told beside its answer, not confirmed, with the patient's
    own words: "Hasta anlattı (doğrulanmadı): <labels>: “<words>”". Staff only; never triage."""

    item_ids: list[str]
    said_tr: str
    core: bool = True
    text_tr: str


class StaffHandoff(BaseModel):
    """Staff-only (Turkish) handoff: never part of the patient's summary or signed document."""

    level: str | None
    #: Owner decision 145 (the pod): the severity, red or non-red; ``level`` is then null. Left out of the
    #: cloud's staff-started flow, whose ``level`` says it (the handoff keeps the shape it had there).
    clinical_severity: Literal["red", "non_red"] | None = Field(default=None, exclude_if=lambda v: v is None)
    #: Sim review r11 C3: no department red flag was asked (an empty or failed intake), for staff review.
    #: Present only when true, as in the summary's ``triage``.
    red_flags_not_asked: bool = Field(default=False, exclude_if=lambda v: v is False)
    trigger: StaffTrigger | None
    complaint: StaffEntry | None
    medicines: list[StaffEntry]
    age: StaffEntry | None
    sex: StaffEntry | None
    told: list[StaffEntry]
    narrative_alert: list[StaffAlert]
    #: Sim review r8 F2: every red flag the story told as "yes" and not answered "no", one row each.
    story_red_flags: list[StaffAlert] = []
    #: Sim review r10 M3: ``high`` when a story red flag or alert row is a possible stroke.
    priority: Literal["high"] | None = None
    conflicts: list[StaffConflict]
    concerns: list[StaffConcern] = []
    lists: list[StaffList] = []
    prompts: list[StaffPrompt] = []
    #: The RED core (owner instruction 2026-12-12): each core item the pack asks, its answer or "Sorulmadı,
    #: lütfen hastaya sorun"; ``core_status``: ``asking`` (the patient is still answering), ``done``, or why
    #: it ended early. Empty and null without a core.
    core: list[StaffEntry] = []
    core_status: Literal["asking", "done", "patient_stop", "staff_arrived", "time_limit"] | None = None
    #: Pack revision 11, "shorten the core": examination-page items the booth never asks, each with its
    #: answer if one was given, else "Doktor tamamlar" (status ``doctor_completes``).
    doctor_completes: list[StaffEntry] = []
    #: Sim review r24 F4: on a RED, what the RED-core replies told beside their answers, unconfirmed, in
    #: the patient's words (one line per reply sentence). Empty otherwise.
    told_lines: list[StaffToldLine] = []


class StaffSummary(BaseModel):
    session_id: str
    language: Literal["tr"]
    sections: list[dict[str, Any]]
    triage: dict[str, Any]
    handoff: StaffHandoff
    #: The third-person story brief (onvizit_protocols.story, staff voice): told facts last, marked
    #: "doğrulanmadı". Never part of the patient's summary or signed document.
    story_text_tr: str = ""
    #: Sim review r18 m5: ``proxy`` when a parent wrote the story for the patient ("oğlum için yazıyorum").
    informant: Literal["patient", "proxy"] = "patient"
    #: Sim review r23 C5: the AI in this session, from its own log: ``intake`` ``rules_only`` (the model
    #: read no story turn and no reply) or ``ai``; the ``state`` and ``eta_s`` recorded with the last
    #: story turn (``no_consent``: the patient did not allow it; null on logs from before the record);
    #: ``notice_tr`` the staff line of a rules-only intake. Null before any story turn.
    ai: dict[str, Any] | None = None
    #: RB-47: who answers now (null: an adult visit), every change of answerer, the answers a child gave
    #: that are marked for the doctor (red-flag, medicine, allergy, dose and numeric items) and the line
    #: of them for the doctor note ("Çocuk bildirdi: …"; draft staff wording).
    answerer: Literal["parent", "child"] | None = None
    answerer_log: list[dict[str, Any]] = []
    child_reported: list[dict[str, Any]] = []
    child_reported_tr: str | None = None


class ConsentEntry(BaseModel):
    scope: str
    action: Literal["granted", "withdrawn"]
    terms_version: str | None
    language: str | None
    text_sha256: str | None
    at: str
    actor: str
    #: The ledger row matches its entry in the hash-chained data_access audit stream.
    verified: bool


class SignatureRecord(BaseModel):
    signed_document_id: str
    signed_at: str
    document_hash: str
    payload_sha256: str
    key_id: str
    signature_image_sha256: str | None
    consents_signed: list[str]
    readback_mode: str | None
    valid: bool


class RecordIntegrity(BaseModel):
    events_chain: bool
    consents_audited: bool
    signature: bool | None


class RecordRetention(BaseModel):
    record_retention_years: int | None
    due: str | None
    destruction: Literal["manual"]


class PatientRecords(BaseModel):
    """Staff: a session's acceptance and signature (GET /sessions/{id}/records). No name or protocol."""

    session_id: str
    language: str | None
    consents: list[ConsentEntry]
    signature: SignatureRecord | None
    integrity: RecordIntegrity
    retention: RecordRetention


class LocaliseBody(Strict):
    """The answer to the booth's place question: tapped region codes, the patient's words (read, never
    stored), "not sure", or yes/no/unknown to a question the place opened (``question_id``)."""

    area: str | None = Field(default=None, max_length=40)
    question_id: str | None = Field(default=None, max_length=60)
    codes: list[str] = Field(default_factory=list, max_length=40)
    text: str | None = Field(default=None, max_length=2000)
    not_sure: bool = False
    value: Literal["yes", "no", "unknown"] | None = None


class SiteAskBody(Strict):
    """The tapped options of the booth's site question (ONVIZIT_SITE_ASK)."""

    ask: str = Field(max_length=40)
    keys: list[str] = Field(min_length=1, max_length=20)


class FinishEarlyBody(Strict):
    reason: Literal["tired", "other"]


class AnswererBody(Strict):
    """``POST /sessions/{id}/answerer``: who answers from now on. ``reason``: ``start`` (the choice
    screen), ``menu`` (a switch in the middle) or ``parent_check`` (the parent takes over at the end)."""

    answerer: Literal["parent", "child"]
    reason: Literal["start", "menu", "parent_check"] = "start"


class AnswererAppointmentBody(Strict):
    """``POST /sessions/{id}/answerer/appointment``: the lookup ticket and the appointment the patient
    confirmed. The age is read from the ticket on the server; the client sends none."""

    lookup_id: uuid.UUID
    choice_id: str = Field(min_length=1, max_length=16, pattern=r"^[a-z0-9]+$")


class ModeBody(Strict):
    mode: Literal["voice", "typed"]


class SummaryEditBody(Strict):
    item_id: str = Field(min_length=1, max_length=128)
    value: Any = None
    # List items only (sim review r10 C3): the entries as the patient confirmed them, as on ``POST
    # /answers``. Without them the server keeps its own lexicon reading of the words, "unconfirmed".
    entries: list[ConfirmedEntry] | None = Field(default=None, max_length=30)


class ApproveBody(Strict):
    section_ids: list[str] | Literal["all"]
    document_hash: str = Field(pattern=r"^[0-9a-f]{64}$")


class ReadbackResult(BaseModel):
    recording_id: str
    transcript_match: float


class SignatureBody(Strict):
    document_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    attestations: list[Literal["read_aloud", "content_correct", "kvkk_ack"]] = Field(max_length=3)
    signature_png_b64: str = Field(min_length=1, max_length=1_000_000)
    signed_at_client: str = Field(max_length=64)


class SignatureResult(BaseModel):
    signed_document_id: str
    server_signature: str
    key_id: str


class ResearchBody(Strict):
    consent: bool
    terms_version: str | None = Field(default=None, max_length=64)
    text_sha256: str | None = Field(default=None, max_length=64)
    #: The research screen's own, unticked line for the read-aloud passage recording (needs ``consent``).
    passage_consent: bool = False
    passage_text_sha256: str | None = Field(default=None, max_length=64)


class IntakeRecordingResult(BaseModel):
    recording_id: str


class ResearchResult(BaseModel):
    withdrawal_code: str | None


class ResearchPassageResult(BaseModel):
    accepted: bool


class ResearchWithdrawBody(Strict):
    withdrawal_code: str = Field(min_length=4, max_length=32)


class DoneResult(BaseModel):
    visit_time: str | None
    location_tr: str | None


class ModelPut(Strict):
    provider: str = Field(min_length=1, max_length=64)
    endpoint: str = Field(min_length=1, max_length=512)
    model: str = Field(min_length=1, max_length=128)
    timeout_ms: int = Field(gt=0, le=120_000)
    enabled: bool


class PackPromotePayload(Strict):
    canary_percent: int = Field(ge=0, le=100)


class ActionBody(Strict):
    """Four-eyes request from services/metrics: pack.promote (target department@version),
    model.update (target lane), gpu.policy (target llm_gpu) or stats.reset
    (target a stats group)."""

    kind: Literal["pack.promote", "model.update", "gpu.policy", "stats.reset"]
    target: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_.@\-]+$")
    payload: dict[str, Any]


class AuditBody(Strict):
    action: str = Field(pattern=r"^[a-z_]{1,32}\.[a-z_]{1,32}$")
    target: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_.@:\-]+$")


class MedlogBody(Strict):
    run_id: str
    lane: Literal["ranker", "planner", "extraction", "summary", "stt", "triage", "voice_anonymise"]
    stage: (
        Literal["requested", "responded", "validated", "contradicted", "partial", "outcome_linked"] | None
    ) = None
    outcome: str | None = Field(default=None, pattern=r"^[a-z_]{1,32}$")
    model_id: str = Field(max_length=128)
    model_version: str = Field(max_length=128)
    input_ref: str = Field(max_length=128)
    output_ref: str | None = Field(default=None, max_length=1024)
    schema_valid: bool | None = None
    latency_ms: int | None = Field(default=None, ge=0)
    session_id: str | None = None


# ---------------------------------------------------------------- ops control (panel)

LANE = Literal["ranker", "planner", "extraction", "summary", "stt", "tts"]
DAY = Literal["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
HHMM = r"^([01][0-9]|2[0-3]):[0-5][0-9]$"
#: Host (and port) only: no scheme, path, query or user info. ``managed:lambda`` names the managed GPU.
HOST = r"^[a-z0-9][a-z0-9.\-]{0,200}(:[a-z0-9.\-]{1,32})?$"


class ModelLineIn(Strict):
    lane: LANE
    provider: str = Field(min_length=1, max_length=64, pattern=r"^[a-z0-9_\-]+$")
    endpoint_host: str = Field(min_length=1, max_length=255, pattern=HOST)
    model: str = Field(min_length=1, max_length=128, pattern=r"^[A-Za-z0-9_.:/@\-]+$")
    timeout_ms: int = Field(gt=0, le=600_000)
    enabled: bool


class ModelLinesBody(Strict):
    """The lines services/inference is configured with, sent at its startup."""

    lines: list[ModelLineIn] = Field(min_length=1, max_length=16)


# The closed sets of a model usage row. services/inference holds the same sets
# (onvizit_inference.model.base JOBS and OUTCOMES): change both together.
ModelJob = Literal[
    "ranker",
    "rank_plan",
    "planner",
    "extraction",
    "interpret",
    "list_name",
    "context_flags",
    "context_questions",
    "red_check",
    "followup",
    "side_reply",
    "translate",
    "why",
    "summary",
    "note",
    "story",
    "judge",
    "icd",
    "icd_verify",
    "probe",
    "other",
]
MODEL_OUTCOMES = frozenset(
    {
        "ok",
        "schema_invalid",
        "timeout",
        "unreachable",
        "http_4xx",
        "http_5xx",
        "bad_response",
        "queue_timeout",
        "breaker_open",
        # The model guard (services/inference model/guard.py): nothing was sent.
        "model_not_configured",
        "model_not_allowed",
        "error",
    }
)


class UsageEventIn(Strict):
    """``tts``: one synthesis (characters). ``model``: one model call (job, wait, tokens). No text."""

    line: Literal["tts", "model"]
    outcome: str = Field(pattern=r"^[a-z0-9_]{1,32}$")
    latency_ms: int | None = Field(default=None, ge=0, le=600_000)
    characters: int | None = Field(default=None, ge=0, le=100_000)
    purpose: ModelJob | None = None
    queue_ms: int | None = Field(default=None, ge=0, le=600_000)
    tokens_in: int | None = Field(default=None, ge=0, le=10_000_000)
    tokens_out: int | None = Field(default=None, ge=0, le=10_000_000)
    at: AwareDatetime

    @model_validator(mode="after")
    def _shape(self) -> UsageEventIn:
        if self.line == "model":
            if self.purpose is None or self.characters is not None or self.outcome not in MODEL_OUTCOMES:
                raise ValueError("model usage row: purpose and a known outcome code, no characters")
        elif (self.purpose, self.queue_ms, self.tokens_in, self.tokens_out) != (None, None, None, None):
            raise ValueError("only a model usage row carries purpose, queue time or tokens")
        return self


class UsageBody(Strict):
    events: list[UsageEventIn] = Field(min_length=1, max_length=500)


class GpuUsageBody(Strict):
    """A GPU runtime/cost delta from the controller; ``report_id`` makes a retried report count once."""

    report_id: uuid.UUID
    day: date
    runtime_s: float = Field(ge=0, le=2 * 86_400)
    cost_cents: float = Field(ge=0, le=1_000_000)
    instance_type: str | None = Field(default=None, max_length=64, pattern=r"^[a-z0-9_.\-]+$")


class GpuWindow(Strict):
    days: list[DAY] = Field(min_length=1, max_length=7)
    start: str = Field(pattern=HHMM)
    end: str = Field(pattern=HHMM)

    @model_validator(mode="after")
    def _ends_after_start(self) -> GpuWindow:
        if self.end <= self.start:
            raise ValueError("a window must end after it starts")
        return self


class GpuPolicyPayload(Strict):
    """Weekly keep-warm schedule (Europe/Istanbul), idle shutdown minutes and a daily cost cap.
    An empty schedule and null values mean the server defaults (on demand, no schedule)."""

    schedule: list[GpuWindow] = Field(default_factory=list, max_length=14)
    idle_minutes: int | None = Field(default=None, ge=5, le=240)
    daily_cost_cap_usd: float | None = Field(default=None, ge=0, le=1000)


class EmptyPayload(Strict):
    """No fields: stats resets carry their target only."""


class GpuCommandApplied(Strict):
    outcome: str = Field(pattern=r"^[a-z_]{1,64}$")


class SecretBody(Strict):
    """A provider key typed in the panel. Write-only: it goes to OpenBao and nowhere else."""

    value: SecretStr = Field(min_length=8, max_length=4096)


class LookupBody(Strict):
    """``POST /booth/lookup``: the TC number only. Typed as a secret so that no validation error, log
    line or repr can repeat it; shape and check digits are verified by ``onvizit_api.tc``."""

    tc: SecretStr = Field(max_length=32)


class LookupExisting(BaseModel):
    status: Literal["in_progress", "filled"]
    written_at: str | None
    revision: int
    parts: list[str]
    #: Owner rules of 24 Dec 2026: ``open`` (an unfinished pre-visit: the booth goes on with it) or
    #: ``complete`` (the booth says so kindly and offers finish or redo).
    state: Literal["open", "complete"] = "open"


class LookupAppointment(BaseModel):
    choice_id: str
    display_name: str
    sex: Literal["F", "M"] | None
    age_years: int | None
    department: str
    #: None only where ``appointments.doctor_optional`` lets the service leave the name out.
    doctor: str | None
    date: str
    time: str | None
    existing: LookupExisting | None


class LookupResponse(BaseModel):
    """Never the TC, never a row id (docs/contracts/onprem-v1.md section 5.3)."""

    lookup_id: uuid.UUID
    expires_at: str
    appointments: list[LookupAppointment]


# RB-57: what the booth measured for a line and the problem a patient reported with one. Ids only; a
# note is de-identified by the API before it is stored.
_LINE_ID = r"^[A-Za-z0-9_.:-]{1,64}$"


class LineTiming(Strict):
    route: Literal["clip", "live_tts", "stt", "silent"]
    ms: int = Field(ge=0, le=120_000)
    item_id: str | None = Field(default=None, pattern=_LINE_ID)
    wording_id: str | None = Field(default=None, pattern=_LINE_ID)
    clip_id: str | None = Field(default=None, pattern=_LINE_ID)
    speaker: Literal["viva", "vida", "vela"] | None = None
    cached: bool | None = None


class TimingsBody(Strict):
    samples: list[LineTiming] = Field(min_length=1, max_length=20)


class LineReportBody(Strict):
    # The "Sorun bildir" reasons (migration 0029); ``question`` and ``media`` are an older booth's.
    category: Literal[
        "no_sound",
        "pronunciation",
        "not_understood",
        "misheard",
        "slow",
        "display",
        "other",
        "question",
        "media",
    ]
    item_id: str | None = Field(default=None, pattern=_LINE_ID)
    wording_id: str | None = Field(default=None, pattern=_LINE_ID)
    clip_id: str | None = Field(default=None, pattern=_LINE_ID)
    live: bool = False
    speaker: Literal["viva", "vida", "vela"] | None = None
    # At most 200 characters are kept (``traces.NOTE_MAX``); an older booth may still send 280.
    note: str | None = Field(default=None, max_length=280)
    # The booth screen the report was sent from, and the booth build.
    screen: str | None = Field(default=None, pattern=r"^[a-z][a-z0-9_]{0,31}$")
    app_version: str | None = Field(default=None, pattern=r"^[0-9A-Za-z][0-9A-Za-z.+_-]{0,63}$")
