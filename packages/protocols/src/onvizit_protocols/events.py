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
    """A story fact. ``related``: values of the item's derived items that the same words state
    ("2 aydır" on ``onset`` → ``onset_unit`` ay, ``onset_amount`` 2), recorded only when the patient
    confirms this fact. Older logs have none."""

    model_config = ConfigDict(extra="ignore", frozen=True)
    fact_id: StrictStr
    item_id: StrictStr
    value: Any
    spans: list[Span] = Field(default_factory=list)
    related: list[RelatedValue] = Field(default_factory=list)


class SessionStarted(_Base):
    type: Literal["session_started"]
    department_booked: StrictStr | None = None
    language: StrictStr = "tr"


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


class NarrativeSubmitted(_Base):
    """One patient turn of the opening narrative. The first turn may carry the signed narrative
    limits in force (``max_turns``, ``time_cap_s``); without them the narrative is a single turn."""

    type: Literal["narrative_submitted"]
    text_ref: StrictStr
    source: StrictStr
    max_turns: StrictInt | None = Field(default=None, ge=1)
    time_cap_s: StrictInt | None = Field(default=None, ge=1)


class NarrativeFinished(_Base):
    """The patient said they are done talking (or the API closed the narrative)."""

    type: Literal["narrative_finished"]
    reason: StrictStr = "patient_done"


class FactsExtracted(_Base):
    """Facts from a narrative turn (``origin="narrative"``) or from a free-text/voice reply in the
    question phase that mentioned other items (``origin="reply"``). Either way they stay pending
    until the patient confirms them."""

    type: Literal["facts_extracted"]
    facts: list[Fact]
    yellow_review: list[Any] = Field(default_factory=list)
    origin: Literal["narrative", "reply"] = "narrative"
    text_ref: StrictStr | None = None
    source: StrictStr | None = None


class FactDecided(_Base):
    """The patient's decision on one story fact in the end check. ``related`` (edits only): values
    of the item's derived items that the edit's own words state, as for an answer. Older logs have
    none."""

    type: Literal["fact_decided"]
    fact_id: StrictStr
    decision: Literal["confirm", "reject", "edit"]
    value: Any = None
    related: list[RelatedValue] = Field(default_factory=list)


class QuestionPresented(_Base):
    type: Literal["question_presented"]
    item_id: StrictStr
    chosen_by: StrictStr = "static"


class AnswerRecorded(_Base):
    """The patient's confirmed answer. ``related``: values of the item's derived items that the same
    answer's own words state (``"6 gündür"`` on ``onset`` → ``onset_unit`` and ``onset_amount``),
    read by the API from the text sent with this answer. Older logs have none."""

    type: Literal["answer_recorded"]
    item_id: StrictStr
    value: Any = None
    skipped: StrictBool = False
    related: list[RelatedValue] = Field(default_factory=list)


class PlanMerged(_Base):
    type: Literal["plan_merged"]
    added: list[StrictStr]


class FinishEarlyRequested(_Base):
    type: Literal["finish_early_requested"]
    reason: StrictStr | None = None


class SummaryEdited(_Base):
    type: Literal["summary_edited"]
    item_id: StrictStr
    value: Any


class SummaryApproved(_Base):
    type: Literal["summary_approved"]
    section_ids: list[StrictStr] | Literal["all"]
    document_hash: StrictStr | None = None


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


class AiWaitStarted(_Base):
    """The booth started waiting for the AI (GPU cold start) at the opening narrative. The engine
    pauses the signed narrative time cap and the pack's time budget until :class:`AiWaitEnded`."""

    type: Literal["ai_wait_started"]
    reason: StrictStr | None = None


class AiWaitEnded(_Base):
    """The wait ended: AI ready, maximum wait, AI unavailable, staff override or a red-flag mention."""

    type: Literal["ai_wait_ended"]
    reason: StrictStr | None = None


Event = Annotated[
    SessionStarted
    | ConsentGiven
    | DepartmentSet
    | ModeSet
    | NarrativeSubmitted
    | NarrativeFinished
    | FactsExtracted
    | FactDecided
    | QuestionPresented
    | AnswerRecorded
    | PlanMerged
    | FinishEarlyRequested
    | SummaryEdited
    | SummaryApproved
    | ReadbackRecorded
    | Signed
    | ResearchConsented
    | SessionClosed
    | AiWaitStarted
    | AiWaitEnded,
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
