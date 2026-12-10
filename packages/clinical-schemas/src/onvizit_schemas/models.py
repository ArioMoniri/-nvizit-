"""Clinical document models shared by the API, the clinician app and the protocols engine."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

__all__ = [
    "NOT_ASKED_TR",
    "Evidence",
    "ItemStatus",
    "NoteItem",
    "NoteSection",
    "NoteTiming",
    "NoteTriage",
    "PatientSummary",
    "PreVisitNote",
    "SummaryItem",
    "SummarySection",
    "SummaryTriage",
    "TriageLevel",
    "canonical_json",
]

ItemStatus = Literal["answered", "not_asked", "unknown", "skipped"]
TriageLevel = Literal["GREEN", "YELLOW", "RED"]
Tier = Literal["T0", "T1", "T2"]
ItemKind = Literal["yes_no", "single_choice", "multi_choice", "free_text", "number", "scale"]


#: The only value text an unasked item may show: "not asked", never a negative.
NOT_ASKED_TR = "Sorulmadı"


def canonical_json(obj: Any) -> str:
    """Sorted-key, compact, UTF-8 JSON used for every document hash."""
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Evidence(_Model):
    """Link from a documented value to its source: an answer event, a narrative span or audio."""

    kind: Literal["answer", "narrative_span", "audio_segment"]
    ref: str


class SummaryItem(_Model):
    item_id: str
    label_tr: str
    value_tr: str
    status: ItemStatus
    evidence: list[Evidence] = Field(default_factory=list)

    @model_validator(mode="after")
    def _not_asked_is_not_negative(self) -> Self:
        if self.status == "not_asked" and (self.evidence or self.value_tr != NOT_ASKED_TR):
            raise ValueError(f"a not_asked item shows '{NOT_ASKED_TR}' and carries no evidence")
        return self


class SummarySection(_Model):
    section_id: str
    title_tr: str
    items: list[SummaryItem]
    approved: bool = False
    clip_url: str | None = None


class SummaryTriage(_Model):
    level: TriageLevel
    patient_text_tr: str


class PatientSummary(_Model):
    """Patient-view summary (``GET /sessions/{id}/summary``)."""

    sections: list[SummarySection]
    readback_text_tr: str
    triage: SummaryTriage
    document_hash: str | None = None

    def compute_document_hash(self) -> str:
        """sha256 over the content the patient approves; clip URLs and the hash itself excluded."""
        body = self.model_dump(
            mode="json", exclude={"document_hash": True, "sections": {"__all__": {"clip_url"}}}
        )
        return hashlib.sha256(canonical_json(body).encode("utf-8")).hexdigest()


class NoteItem(_Model):
    item_id: str
    label_tr: str
    kind: ItemKind
    tier: Tier
    red_flag: bool
    status: ItemStatus
    value: Any = None
    value_tr: str
    evidence: list[Evidence] = Field(default_factory=list)

    @model_validator(mode="after")
    def _not_asked_is_not_negative(self) -> Self:
        if self.status == "not_asked" and (
            self.value is not None or self.evidence or self.value_tr != NOT_ASKED_TR
        ):
            raise ValueError(f"a not_asked item shows '{NOT_ASKED_TR}' and carries no value and no evidence")
        return self


class NoteSection(_Model):
    section_id: str
    title_tr: str
    items: list[NoteItem]


class NoteTriage(_Model):
    level: TriageLevel
    rules_fired: list[str]
    yellow_review: list[str]
    red_script_id: str | None = None


class NoteTiming(_Model):
    started_at: str | None
    completed_at: str | None
    duration_s: float | None
    questions_presented: int
    questions_answered: int


class PreVisitNote(_Model):
    """Clinician-facing pre-visit note (``GET /clinician/notes/{session_id}``)."""

    schema_version: Literal["1"] = "1"
    session_id: str | None = None
    department: str
    pack_id: str
    pack_version: str
    pack_hash: str
    language: str
    sections: list[NoteSection]
    triage: NoteTriage
    not_asked: list[str]
    timings: NoteTiming
    generated_from_seq: int

    @model_validator(mode="after")
    def _not_asked_matches_items(self) -> Self:
        listed = [i.item_id for s in self.sections for i in s.items if i.status == "not_asked"]
        if sorted(listed) != sorted(self.not_asked):
            raise ValueError("not_asked must list exactly the items whose status is not_asked")
        return self
