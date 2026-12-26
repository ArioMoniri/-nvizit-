"""Patient-view summary models shared by the protocols engine and the API."""

from __future__ import annotations

import hashlib
import json
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

__all__ = [
    "NOT_ASKED",
    "NOT_ASKED_TR",
    "Evidence",
    "ItemStatus",
    "PatientSummary",
    "SummaryItem",
    "SummarySection",
    "SummaryTriage",
    "TriageLevel",
    "canonical_json",
]

#: ``told_unconfirmed``: a fact the patient told (story or reply) that is still awaiting their
#: confirmation; shown marked unverified ("Hasta anlattı (doğrulanmadı)" for staff, "Anlattınız, kontrol
#: edilmedi" on the patient's summary, sim review r8 F2), never in the read-back, never an answer.
ItemStatus = Literal["answered", "not_asked", "unknown", "skipped", "told_unconfirmed"]
TriageLevel = Literal["GREEN", "YELLOW", "RED"]


#: The only value text an unasked item may show: "not asked", never a negative.
NOT_ASKED_TR = "Sorulmadı"
#: The same "not asked" text in every patient language (draft translations: see content/packs/README.md).
NOT_ASKED = {"tr": NOT_ASKED_TR, "en": "Not asked", "ar": "لم يُطرح هذا السؤال", "ru": "Не спрашивали"}
#: Owner decision 221: on the doctor's and staff side an item without an answer is empty ("").
_NOT_ASKED_TEXTS = frozenset({*NOT_ASKED.values(), ""})


def canonical_json(obj: Any) -> str:
    """Sorted-key, compact, UTF-8 JSON used for every document hash."""
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Evidence(_Model):
    """Link from a documented value to its source: an answer event, a narrative span, a reply span (sim
    review r19 m10: words of a reply to another question the patient confirmed) or audio, a
    ``note`` (vaulted words of an end-check edit the deterministic reader did not map), or ``implied``
    (sim review r10 m3: the answer that stated it through an implication, the patient confirmed it)."""

    kind: Literal["answer", "narrative_span", "reply_span", "audio_segment", "note", "implied"]
    ref: str


class SummaryItem(_Model):
    item_id: str
    label_tr: str
    value_tr: str
    status: ItemStatus
    evidence: list[Evidence] = Field(default_factory=list)

    @model_validator(mode="after")
    def _not_asked_is_not_negative(self) -> Self:
        if self.status == "not_asked" and (self.evidence or self.value_tr not in _NOT_ASKED_TEXTS):
            raise ValueError(
                "a not_asked item is empty or shows the 'not asked' text, and carries no evidence"
            )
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
