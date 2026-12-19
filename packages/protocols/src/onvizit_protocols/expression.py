"""Mascot expression for a spoken line: a pure rule over existing pack and phrase metadata.

Five values. ``concerned`` means attentive and soft, never alarmed. The rules are ordered and the first
match wins, with the careful ones first, so a warning-sign question can never be asked with a smile and no
pack text is ever ``celebrating``. Nothing here reads the wording of a line: only where it comes from
(``LineSource``), so signed content is not touched and the tagging is the same on every machine.

Text written at run time (a follow-up question phrased by the on-prem model, the patient story) is always
``neutral``: it has not been reviewed line by line, so it gets no emotive variant.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

EXPRESSIONS = ("neutral", "warm", "concerned", "encouraging", "celebrating")

# Where a spoken line comes from.
ORIGINS = (
    "question",  # a pack item's text (and its text variants)
    "option",  # an option label of a pack item
    "clarify_template",  # a pack's fixed re-ask of one item
    "red_script",  # a pack's RED script
    "phrase",  # a fixed booth phrase (content/phrases)
    "model_followup",  # a follow-up question phrased at run time
    "patient_story",  # the story the patient approves, if read aloud
    "other",  # scripted text in a place these rules do not know yet
)
_RUNTIME = frozenset({"model_followup", "patient_story"})
_PACK = frozenset({"question", "option", "clarify_template"})

# Modules whose questions are asked with care whatever their kind. Module ids, not wording.
SENSITIVE_MODULES = frozenset(
    {
        "abuse",
        "after_chemo",
        "bleeding_screen",
        "cancer_history",
        "gyn_bleeding",
        "obstetric_warning",
        "pregnancy_loss",
        "self_harm",
    }
)
_CELEBRATING_PHRASES = frozenset({"closing", "done"})  # phrase ids: the visit is finished
_ENCOURAGING_KINDS = frozenset({"clarify", "reask", "not_heard", "help_offer", "progress"})
_ENCOURAGING_PHRASES = frozenset({"not_heard", "fatigue", "fatigue_ok", "dont_know", "type_instead"})
_WARM_KINDS = frozenset(
    {"greeting", "onboarding", "transition", "acknowledgement", "confirm", "consent", "closing"}
)
# One text used in several places takes the first of these that any use asks for; ``celebrating`` is
# last, so it is kept only when every use agrees.
_CARE_ORDER = ("concerned", "encouraging", "warm", "neutral", "celebrating")


@dataclass(frozen=True)
class LineSource:
    """Where a spoken line comes from. Metadata only, never the wording."""

    origin: str
    kind: str = ""  # item kind (yes_no, scale, ...) or phrase kind (greeting, clarify, ...)
    section: str = ""
    module: str = ""
    red_flag: bool = False
    ref: str = ""  # item id or phrase id
    template: bool = False  # has slots filled per session

    def __post_init__(self) -> None:
        if self.origin not in ORIGINS:
            raise ValueError(f"unknown origin: {self.origin!r}")


def expression_for(source: LineSource) -> str:
    if source.origin in _RUNTIME:
        return "neutral"
    if source.origin == "red_script" or (source.origin == "phrase" and source.kind == "staff"):
        return "concerned"
    if source.origin in _PACK:
        if source.red_flag or source.section == "warning_signs":
            return "concerned"
        if source.section == "pain" or source.kind == "scale" or source.module in SENSITIVE_MODULES:
            return "concerned"
        if source.origin == "clarify_template":
            return "encouraging"
        if source.origin == "question" and source.kind == "free_text":
            return "warm"
        return "neutral"
    if source.origin == "phrase":
        if source.kind == "closing" and source.ref in _CELEBRATING_PHRASES:
            return "celebrating"
        if source.kind in _ENCOURAGING_KINDS or source.ref in _ENCOURAGING_PHRASES:
            return "encouraging"
        if source.kind in _WARM_KINDS:
            return "warm"
    return "neutral"


def combine_expressions(expressions: Iterable[str]) -> str:
    """The one value for a text that is spoken in several places: the most careful one."""
    seen = set(expressions)
    if not seen or not seen <= set(EXPRESSIONS):
        raise ValueError("expected at least one known expression")
    return next(e for e in _CARE_ORDER if e in seen)


def guard_expression(expression: str, *, red: bool) -> str:
    """Run-time guard: a session whose red column is set never shows ``celebrating``."""
    if expression not in EXPRESSIONS:
        raise ValueError(f"unknown expression: {expression!r}")
    return "warm" if red and expression == "celebrating" else expression
