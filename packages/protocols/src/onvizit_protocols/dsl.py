"""DSL v2: the pydantic schema of a department or common protocol pack.

Packs are authored in YAML under ``content/packs``. Every numeric cap, weight and threshold is a
:class:`Signed` value carrying either the unsigned marker or a physician sign-off record.
"""

from __future__ import annotations

import datetime as dt
from typing import Annotated, Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

__all__ = [
    "UNSIGNED_MARKER",
    "Budget",
    "ClarifyTemplate",
    "Department",
    "Group",
    "Item",
    "ItemKind",
    "Module",
    "Option",
    "OrderLast",
    "PackSpec",
    "Precedence",
    "Predicate",
    "Protection",
    "RedCompletion",
    "RedRule",
    "RedScript",
    "Section",
    "SignOff",
    "Signed",
    "StaffLine",
    "StaffQualifier",
    "TextVariant",
    "Tier",
    "TierOverride",
    "TriageTexts",
    "Trigger",
    "Unit",
    "YellowRule",
]

#: Literal tail every unsigned ``signoff`` string carries. The full authored form is checked by
#: ``scripts/ci/no_placeholders.sh``; the schema only accepts strings that contain this tail.
UNSIGNED_MARKER = "requires clinical sign-off"

Tier = Literal["T0", "T1", "T2"]
ItemKind = Literal["yes_no", "single_choice", "multi_choice", "free_text", "number", "scale"]
Ident = Annotated[str, Field(pattern=r"^[a-z][a-z0-9_]{0,63}$")]
TextTr = Annotated[str, Field(min_length=1, max_length=600)]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, strict=True, populate_by_name=True)


class SignOff(_Strict):
    """A physician's sign-off of one numeric value."""

    by: Annotated[str, Field(min_length=1)]
    role: Annotated[str, Field(min_length=1)]
    at: dt.date

    @field_validator("at", mode="before")
    @classmethod
    def _parse_date(cls, v: Any) -> Any:
        return dt.date.fromisoformat(v) if isinstance(v, str) else v


class Signed(_Strict):
    """A numeric cap, weight or threshold and its clinical sign-off state."""

    value: int | float
    signoff: str | SignOff

    @field_validator("signoff")
    @classmethod
    def _marker_or_record(cls, v: str | SignOff) -> str | SignOff:
        if isinstance(v, str) and UNSIGNED_MARKER not in v:
            raise ValueError(f"signoff string must be the unsigned marker ending in '{UNSIGNED_MARKER}'")
        return v

    @property
    def signed(self) -> bool:
        return isinstance(self.signoff, SignOff)


class Predicate(_Strict):
    """Declarative predicate over confirmed answers.

    Exactly one form: ``all``/``any`` (lists), ``not`` (one predicate), or ``item`` plus exactly
    one operator (``eq``, ``ne``, ``in``, ``contains``, ``answered``, ``gte``, ``gt``, ``lte``, ``lt``).
    """

    all_: list[Predicate] | None = Field(default=None, alias="all")
    any_: list[Predicate] | None = Field(default=None, alias="any")
    not_: Predicate | None = Field(default=None, alias="not")
    item: str | None = None
    eq: str | None = None
    ne: str | None = None
    in_: list[str] | None = Field(default=None, alias="in")
    contains: str | None = None
    answered: bool | None = None
    gte: Signed | None = None
    gt: Signed | None = None
    lte: Signed | None = None
    lt: Signed | None = None

    @model_validator(mode="after")
    def _one_form(self) -> Self:
        composite = [f for f in ("all_", "any_", "not_") if getattr(self, f) is not None]
        operators = self.operators()
        if self.all_ == [] or self.any_ == []:
            raise ValueError("all/any must not be empty")
        if self.item is None:
            if operators:
                raise ValueError("comparison operators need an 'item'")
            if len(composite) != 1:
                raise ValueError("a predicate needs exactly one form: all, any, not, or item+operator")
        elif composite or len(operators) != 1:
            raise ValueError("an item predicate needs exactly one operator and no all/any/not")
        return self

    def operators(self) -> list[str]:
        names = ("eq", "ne", "in_", "contains", "answered", "gte", "gt", "lte", "lt")
        return [n for n in names if getattr(self, n) is not None]


class Option(_Strict):
    code: Ident
    text_tr: TextTr
    #: Other words a patient uses for the option (pack revision 9, round-4 C3): read by the
    #: deterministic readers like the option text, never shown or spoken, part of the pack hash and so
    #: under sign-off. Turkish only (the readers fold them like every term). Absent (None) when there
    #: are none, so a pack without aliases keeps its hash.
    aliases_tr: list[TextTr] | None = None


class Unit(_Strict):
    code: Annotated[str, Field(min_length=1, max_length=16)]
    text_tr: TextTr


class TextVariant(_Strict):
    """Pack revision 15 (sign-off item 16): another signed wording of the same question, shown (and
    spoken) instead of ``text_tr`` while ``when`` holds over confirmed answers. Same meaning, same
    answers, same rules: only the words change (the first variant that holds wins)."""

    when: Predicate
    text_tr: TextTr


class Item(_Strict):
    id: Ident
    kind: ItemKind
    tier: Tier
    section: Ident
    label_tr: TextTr
    text_tr: TextTr
    help_tr: TextTr | None = None
    #: Why the item is asked, shown (and spoken) when the patient asks "neden soruyorsunuz?" (pack
    #: revision 7, C1). Without it the booth says its generic catalogue line.
    why_tr: TextTr | None = None
    options: list[Option] = Field(default_factory=list)
    unit: Unit | None = None
    min: int | float | None = None
    max: int | float | None = None
    module: Ident | None = None
    group_id: Ident | None = None
    red_flag: bool = False
    allow_skip: bool = False
    allow_unknown: bool = True
    cost_s: Signed | None = None
    #: Derived only, never asked: the item is filled solely from the values an answer to this
    #: (source) item states in the patient's own words ("6 gündür" on ``onset`` → ``onset_amount`` 6).
    #: It is never active, eligible or planned; it shows in the summary only once filled.
    derived_from: Ident | None = None
    #: Pack revision 15: a derived item read from the answers to more than one source item (the
    #: allergy-group check reads the medicine list and the allergy list). Recorded with an answer to any
    #: of them (``derived_from`` or one of these), never asked. Absent (None) when there is none.
    derived_also_from: list[Ident] | None = None
    #: Pack revision 15: a derived context item the booth records for the staff and the rules only. Never
    #: shown, read back or spoken to the patient (a patient-facing warning would be advice). Derived only.
    staff_only: bool | None = None
    #: Pack revision 15 (sign-off item 15): a plain-language wording of the same question, shown (and
    #: spoken) the first time the patient says they did not understand it ("dışkı" → "büyük tuvalet").
    text_simple_tr: TextTr | None = None
    #: Pack revision 15 (sign-off item 16): conditional wordings of the question (:class:`TextVariant`).
    text_variants: list[TextVariant] | None = None
    #: Pack revision 19 (sign-off item 7, sim review r21 C10 and r22 C12): the third-person wording of the
    #: same question for a relative who types for the patient ("Hastanın yaşı kaç?"). Same meaning, same
    #: answers, same rules: only the words change. Pack revision 20 (sign-off item 7): shown and spoken in a
    #: relative's session: the API marks the story turn (``narrative_submitted.informant``, from its
    #: ``proxy_story``) and the engine then asks the item with this wording.
    text_proxy_tr: TextTr | None = None
    #: Pack revision 33 (owner decision 152, signed in decision 160): a yes/no item the story told "yes" is
    #: put as a confirmation of what was told ("Göğsünüzde ağrı, baskı ya da sıkışma olduğunu söylediniz.
    #: Doğru anladım mı?"), in place of the generic told check (``told_confirm``). Same item, same answers,
    #: same rules: "Evet" is the told "yes", "Hayır" asks the signed question as before. Absent (None): the
    #: generic check.
    text_told_tr: TextTr | None = None
    #: Pack revision 33: the same confirmation for a relative who types for the patient (``text_proxy_tr``).
    text_told_proxy_tr: TextTr | None = None
    #: C-SIM verify-5 finding 13 (C-MED ruling (a)): the check of a told "yes" when the story told only the
    #: duration part of a two-part red flag (``Fact.told_part`` "duration"): it states that part and asks
    #: the other ("Göğüs ağrınızın 20 dakikadan uzun sürdüğünü söylediniz. Dinlenirken mi başladı?").
    #: "Evet" is the told "yes", as with ``text_told_tr``. Absent: such a fact is asked with the signed
    #: question (never the whole-item check).
    text_told_duration_tr: TextTr | None = None
    #: The same for a relative who types for the patient.
    text_told_duration_proxy_tr: TextTr | None = None
    #: Finding 12 (C-MED ruling (c)): the check put once when a later reply states what the patient answered
    #: "no" to («Hamile olduğunuzu söylediniz. …», ``Fact.told_part`` "restated"). "Evet" is the stated value.
    text_told_restated_tr: TextTr | None = None
    #: The same for a relative who types for the patient.
    text_told_restated_proxy_tr: TextTr | None = None
    #: Pack revision 11, "shorten the core" (owner decision 2026-12-12): an examination-page field the
    #: doctor or nurse fills at the visit (measured, held by the hospital system or low-value for the
    #: booth). Never asked, active or planned; the staff handoff lists it as "Doktor tamamlar". Never a
    #: red flag and never read by a triage rule (the compiler refuses both).
    doctor_completes: bool | None = None


class TierOverride(_Strict):
    """A department's own tier for an included common item (pack revision 11, ddx-depth C4/C5): the
    same question, required (T1) in this department and optional elsewhere. A red flag keeps T0/T1.

    ``ask_always``: the item leaves its module here, so it is asked in this department whatever opens
    the module elsewhere (the complaint openers of the ddx sets: asked in their home department, only
    recorded from the story in every other one; owner decision 2026-12-12, "follow the complaint")."""

    item: Ident
    tier: Tier
    ask_always: bool = False
    #: ``doctor_completes`` for this department only (``None``: as the item says). Pack revision 11,
    #: "shorten the core": smoking is asked only where the department needs it.
    doctor_completes: bool | None = None


class Section(_Strict):
    id: Ident
    title_tr: TextTr


class Module(_Strict):
    id: Ident
    title_tr: TextTr


class Group(_Strict):
    id: Ident
    title_tr: TextTr
    multi_select: bool = False


class Page(_Strict):
    """Pack revision 41 (owner decision 214; #445, decision 210): a yes/no gate and the number items it
    opens, shown on one screen. ``text_tr`` is the line over the numbers ("Kaç kız, kaç erkek?"),
    ``labels_tr`` each number's short label ("Kız", "Erkek"), ``help_tr`` the line under them. The items keep
    their ids, rules and records: the booth answers the gate, then each number on the same screen; a "Hayır"
    to the gate leaves the numbers unasked, as before."""

    id: Ident
    gate: Ident
    items: list[Ident] = Field(min_length=1)
    text_tr: TextTr
    labels_tr: dict[Ident, TextTr]
    help_tr: TextTr | None = None


class Trigger(_Strict):
    """``told_opens_only`` (pack revision 36, owner decision 167): a told value of an input of this trigger is
    checked at once only when it makes the trigger hold ("Bel" for a back-pain screen); any other told value
    ("Baş") waits for the end check like any told fact. Absent (None): every told input of a trigger that
    opens a red flag is checked at once (sim review r13 follow-up), and the pack keeps its hash."""

    id: Ident
    when: Predicate
    activate_modules: list[Ident] = Field(default_factory=list)
    activate_items: list[Ident] = Field(default_factory=list)
    told_opens_only: bool | None = None


class Precedence(_Strict):
    """``after`` may only be asked once ``before`` is covered or can no longer be asked.

    ``unless_told`` (pack revision 10, round-8 F18): the row does not hold while any listed yes/no
    item has a "yes", answered or told in the patient's words and still waiting for the check (the
    universal bleeding screen comes after the department's red flags unless the story spoke of
    bleeding or an injury). Absent (None) when there is none, so a pack without it keeps its hash."""

    before: Ident
    after: Ident
    unless_told: list[Ident] | None = None


class Protection(_Strict):
    """Pack revision 12 (owner decision 2026-12-13): optional (T2) items that are asked like required
    (T1) ones while ``when`` holds over confirmed answers: never cut by the question budget, the time
    cap, fatigue or an adaptive stop (P8 for them, as for T0/T1). A told value that is not yet confirmed
    never protects (P2). Rows of every pack of a department add up (any row that holds protects)."""

    id: Ident
    items: Annotated[list[Ident], Field(min_length=1)]
    when: Predicate


class RedCompletion(_Strict):
    """Pack revision 15 (sign-off item 2): an unanswered item of one of ``tiers`` whose answer would make
    a RED rule fire (every other condition of the rule already holds on confirmed answers) is asked
    first, with the red flags (the urgent pool). Ordering only: triage still reads confirmed answers."""

    id: Ident
    tiers: Annotated[list[Tier], Field(min_length=1)]


class OrderLast(_Strict):
    """Pack revision 15 (sign-off item 5): while ``when`` holds over confirmed answers, the listed items
    are asked after every other question of the department (ordering only, never cut: a required item
    is still asked). ``except_departments``: departments where the row does not apply."""

    id: Ident
    items: Annotated[list[Ident], Field(min_length=1)]
    when: Predicate
    except_departments: list[Ident] | None = None


class ClarifyTemplate(_Strict):
    """Simpler verbatim rephrasing shown after the patient taps "Anlamadım"."""

    item_id: Ident
    text_tr: TextTr


class RedRule(_Strict):
    id: Ident
    when: Predicate
    script_id: Ident
    #: Staff-only prompt shown with the rule in the staff handoff when it fires (pack revision 10,
    #: round-8 F19). Turkish only, never shown or spoken to the patient, never translated. Absent
    #: (None) when there is none, so a pack without one keeps its hash.
    staff_note_tr: TextTr | None = None


class YellowRule(_Strict):
    id: Ident
    when: Predicate
    #: Staff-only note shown with the rule in the staff handoff when it fires (pack revision 9,
    #: round-4 A13). Turkish only, never shown or spoken to the patient, never translated.
    staff_note_tr: TextTr | None = None


class StaffQualifier(_Strict):
    """Pack revision 18 (sign-off item 4): a word added to a :class:`StaffLine` while ``when`` holds over
    confirmed answers ("diyabet", "sigara" after "risk etkenleri:")."""

    when: Predicate
    word_tr: TextTr


class StaffLine(_Strict):
    """Pack revision 18 (sign-off item 4, sim review r21 C12): a staff-only "Doktor dikkatine" line shown
    in the staff handoff while ``when`` holds over confirmed answers ("Kalp yetmezliği bulguları: ödem +
    ortopne/PND"). Turkish only, never shown or spoken to the patient, never translated, never triage.
    ``qualifiers``: the words that hold, listed after ``qualifier_label_tr`` ("…, risk etkenleri: diyabet,
    sigara"); nothing is added when none holds."""

    id: Ident
    when: Predicate
    #: Not ``text_tr``: a staff line is never spoken, so it has no clip.
    line_tr: TextTr
    qualifier_label_tr: TextTr | None = None
    qualifiers: list[StaffQualifier] | None = None
    #: Pack revision 22 (sign-off item SC6): in a RED session the line may also hold with the told, not
    #: yet confirmed "yes"/value facts of items that have no confirmed answer; it then names them,
    #: "(doğrulanmadı: <labels>)". A told value can only add the line, never remove one: the compiler
    #: refuses ``not``, ``ne``, ``answered: false`` and ``eq: "no"`` / ``"unknown"`` in its ``when``.
    told_in_red: bool | None = None


class RedScript(_Strict):
    id: Ident
    text_tr: TextTr


class Department(_Strict):
    code: Ident
    name_tr: TextTr


class Budget(_Strict):
    time_cap_s: Signed
    t2_coverage_target: Signed
    fatigue_max_questions: Signed
    tier_costs: dict[Tier, Signed]
    #: Pack revision 11, "shorten the core" (owner decision 2026-12-12): the question budget with no
    #: complaint module open (default 20) and with one (default 25). Optional (T2) questions stop once
    #: the questions asked plus the required ones still open reach it, whoever chooses (the DDx scorer,
    #: the decision model, the planner, the ranker or static order). Red flags, RED-rule inputs and the
    #: told-fact check are never cut, and T0/T1 never are (P8).
    max_questions_plain: Signed | None = None
    max_questions_complaint: Signed | None = None

    @field_validator("tier_costs")
    @classmethod
    def _all_tiers(cls, v: dict[str, Signed]) -> dict[str, Signed]:
        if set(v) != {"T0", "T1", "T2"}:
            raise ValueError("tier_costs needs T0, T1 and T2")
        return v


class TriageTexts(_Strict):
    GREEN: TextTr
    YELLOW: TextTr
    RED: TextTr


class PackSpec(_Strict):
    dsl_version: Literal[2]
    kind: Literal["department", "common"]
    pack_id: Ident
    version: Annotated[str, Field(pattern=r"^\d+\.\d+\.\d+$")]
    department: Department | None = None
    includes: list[Ident] = Field(default_factory=list)
    budget: Budget | None = None
    triage_texts: TriageTexts | None = None
    sections: list[Section] = Field(default_factory=list)
    groups: list[Group] = Field(default_factory=list)
    modules: list[Module] = Field(default_factory=list)
    items: list[Item] = Field(default_factory=list)
    triggers: list[Trigger] = Field(default_factory=list)
    precedence: list[Precedence] = Field(default_factory=list)
    clarify_templates: list[ClarifyTemplate] = Field(default_factory=list)
    red_rules: list[RedRule] = Field(default_factory=list)
    yellow_rules: list[YellowRule] = Field(default_factory=list)
    red_scripts: list[RedScript] = Field(default_factory=list)
    #: Department packs only (pack revision 11): the tier of an included item in this department.
    #: Absent (None) when there is none, so a pack without it keeps its hash.
    tier_overrides: list[TierOverride] | None = None
    #: Pack revision 12: conditionally required items (:class:`Protection`). Absent (None) when there
    #: is none, so a pack without it keeps its hash.
    protected: list[Protection] | None = None
    #: Pack revision 15: :class:`RedCompletion` and :class:`OrderLast` rows. Absent (None) when there is
    #: none, so a pack without them keeps its hash.
    red_completion: list[RedCompletion] | None = None
    order_last: list[OrderLast] | None = None
    #: Pack revision 18 (sign-off item 4): :class:`StaffLine` rows. Absent (None) when there is none, so a
    #: pack without them keeps its hash.
    staff_lines: list[StaffLine] | None = None
    #: Pack revision 41 (owner decision 214): :class:`Page` rows. Absent (None) when there is none, so a
    #: pack without them keeps its hash.
    pages: list[Page] | None = None

    @model_validator(mode="after")
    def _department_fields(self) -> Self:
        if self.kind == "department":
            missing = [f for f in ("department", "budget", "triage_texts") if getattr(self, f) is None]
            if missing:
                raise ValueError(f"department pack is missing: {', '.join(missing)}")
        elif self.tier_overrides is not None:
            raise ValueError("tier_overrides belong to a department pack")
        return self
