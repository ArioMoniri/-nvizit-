"""The JSON Schema of ``content_json`` for one field map.

docs/contracts/schemas/previsit-content.schema.json is this schema for the general form, written out
for the owner's service. A department map adds parts, so its schema is made here from the map itself:
the same envelope (``schema``, ``form_map_version``, the diagnosis block and ``_onvizit``) and one
object per part of the map. A test keeps the two in step.
"""

from __future__ import annotations

from typing import Any

from .form_map import EXTRAS_KEY, SCHEMA_ID, SOURCE_STATUSES, Field, FieldMap, text_limit

__all__ = ["EXTRAS_SCHEMA", "content_schema"]

_BASE = "https://onvizit.invalid/contracts/onprem-v1/"
_DATE = r"^(|(0[1-9]|[12][0-9]|3[01])\.(0[1-9]|1[0-2])\.(19|20)[0-9]{2})$"
_ID = "^[A-Za-z0-9_]+$"
_TIME = {"type": "string", "format": "date-time"}
_CSS = r"^[A-Za-z0-9_#.\[\]=\"' :()-]*$"
_CODE = {"type": "string", "minLength": 1}
#: One row of a department form's diagnosis list: an ICD suggestion (``form_map.diagnosis_entry_ok``).
_ENTRY = {
    "type": "object",
    "required": ["icd10", "icd11", "mapping", "side", "status"],
    "additionalProperties": False,
    "properties": {
        "status": {"const": "suggestion"},
        "icd10": {
            "oneOf": [
                {"type": "null"},
                {
                    "type": "object",
                    "required": ["code", "title"],
                    "additionalProperties": False,
                    "properties": {"code": _CODE, "title": _CODE},
                },
            ]
        },
        "icd11": {
            "oneOf": [
                {"type": "null"},
                {
                    "type": "object",
                    "required": ["code", "foundationUri", "title"],
                    "additionalProperties": False,
                    "properties": {
                        "code": _CODE,
                        "title": _CODE,
                        "foundationUri": {"type": "string", "pattern": "^https?://id\\.who\\.int/icd/"},
                    },
                },
            ]
        },
        "mapping": {
            "oneOf": [
                {"type": "null"},
                {
                    "type": "object",
                    "required": ["equivalence", "sourceCode", "sourceSystem", "targetCode", "targetSystem"],
                    "additionalProperties": False,
                    "properties": {
                        "sourceSystem": {"const": "ICD-10"},
                        "sourceCode": _CODE,
                        "targetSystem": {"const": "ICD-11"},
                        "targetCode": _CODE,
                        "equivalence": _CODE,
                    },
                },
            ]
        },
        "side": {"enum": ["", "Sağ", "Sol", "Bilateral"]},
    },
}


def _row(extra: str, schema: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "object",
        "required": ["item_id", "label_tr", extra],
        "additionalProperties": False,
        "properties": {
            "item_id": {"type": "string", "minLength": 1},
            "label_tr": {"type": "string", "minLength": 1},
            extra: schema,
        },
    }


#: ``_onvizit``: the keys that are ours. The same for every map.
EXTRAS_SCHEMA: dict[str, Any] = {
    "type": "object",
    "required": [
        "red",
        "icd_suggestions",
        "unfilled_required",
        "followups",
        "respondent",
        "approval",
        "used_previous_context",
        "written_at",
        "pack",
        "language",
        "important",
        "filler",
    ],
    "additionalProperties": False,
    "properties": {
        "important": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["item_id", "kind", "label_tr", "value_tr"],
                "additionalProperties": False,
                "properties": {
                    "kind": {
                        "enum": [
                            "red_flag",
                            "blood_thinner",
                            "allergy",
                            "medicine",
                            "pregnancy",
                            "child_reported",
                        ]
                    },
                    "item_id": {"type": "string", "minLength": 1},
                    "label_tr": {"type": "string"},
                    "value_tr": {"type": "string"},
                },
            },
        },
        # The owner's filler: field key -> where it is written on the EHR page (CSS paths only).
        "filler": {
            "type": "object",
            "propertyNames": {"type": "string", "pattern": _ID},
            "additionalProperties": {
                "type": "object",
                "required": ["css", "id", "name", "type"],
                "additionalProperties": False,
                "properties": {
                    "type": {"type": "string", "minLength": 1},
                    "css": {"type": "string", "pattern": _CSS},
                    "id": {"type": "string"},
                    "name": {"type": "string"},
                    "options": {
                        "type": "object",
                        "additionalProperties": {"type": "string", "pattern": _CSS},
                    },
                    "dateFormat": {"enum": ["dd.mm.yyyy"]},
                    "systems": {"type": "array", "items": {"enum": ["ICD-10", "ICD-11"]}},
                },
            },
        },
        "red": {
            "type": "object",
            "required": ["at", "sources", "value"],
            "additionalProperties": False,
            "properties": {
                "value": {"type": "boolean"},
                "at": {"type": ["string", "null"], "format": "date-time"},
                "sources": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "required": ["kind", "at"],
                        "additionalProperties": False,
                        "properties": {
                            "kind": {
                                "enum": ["rule", "model_unconfirmed", "unknown_red_flag", "told_denied"]
                            },
                            "rule_id": {"type": "string", "minLength": 1},
                            "item_id": {"type": "string", "minLength": 1},
                            "label_tr": {"type": "string", "minLength": 1},
                            # Site retest 2026-12-22: the reason in signed words, and the answer given.
                            "label": {"type": "string", "minLength": 1},
                            "answer": {"type": "string", "minLength": 1},
                            "at": _TIME,
                        },
                    },
                },
            },
            "if": {"properties": {"value": {"const": True}}},
            "then": {"properties": {"sources": {"minItems": 1}, "at": {"type": "string"}}},
            "else": {"properties": {"sources": {"maxItems": 0}, "at": {"type": "null"}}},
        },
        "icd_suggestions": {"$ref": f"{_BASE}icd-suggestions.schema.json"},
        "unfilled_required": {
            "type": "array",
            "uniqueItems": True,
            "items": {"type": "string", "pattern": _ID},
        },
        "sources": {
            "type": "object",
            "propertyNames": {"type": "string", "pattern": _ID},
            "additionalProperties": {
                "type": "object",
                "properties": {
                    "item": {"type": "string", "minLength": 1},
                    "status": {"enum": sorted(SOURCE_STATUSES)},
                },
                "required": ["item", "status"],
                "additionalProperties": False,
            },
        },
        "note": {
            "type": "object",
            "required": ["mode", "prompt", "run_id"],
            "additionalProperties": False,
            "properties": {
                "mode": {"enum": ["model", "mixed", "template"]},
                "prompt": {"type": "string", "minLength": 1},
                "run_id": {"type": "string", "format": "uuid"},
            },
        },
        # Owner decision 207: the model's note added for staff after the patient approved the template
        # texts; present only when there is one. It never replaces a text of the row.
        "model_note": {
            "type": "object",
            "required": ["complaint", "label_tr", "oyku", "origin", "prompt", "run_id"],
            "additionalProperties": False,
            "properties": {
                "origin": {"const": "model"},
                "label_tr": {"type": "string", "minLength": 1},
                "complaint": {"type": "string"},
                "oyku": {"type": "string"},
                "prompt": {"type": "string", "minLength": 1},
                "run_id": {"type": "string", "format": "uuid"},
            },
        },
        "followups": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["answer", "asked_at", "fact_ids", "id", "text", "text_sha256", "validator"],
                "additionalProperties": False,
                "properties": {
                    "id": {"type": "string", "minLength": 1},
                    "text": {"type": "string", "minLength": 1},
                    "text_sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
                    "fact_ids": {"type": "array", "minItems": 1, "items": {"type": "string", "minLength": 1}},
                    "answer": {"type": ["string", "null"]},
                    "asked_at": _TIME,
                    "validator": {"type": "string", "minLength": 1},
                },
            },
        },
        # Owner decision 106: the patient's questions for the doctor, first in the block; present only when
        # the patient asked any (a side question during the interview, or the closing question's answer).
        # Owner decision 118: in a session not in Turkish each also says whether the model translated it
        # (``machine_translated``) and, when it did, carries the Turkish (``text_tr``) beside the patient's
        # own words (``text``); a translation is never there without its mark, nor the mark without one.
        "patient_questions": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "required": ["at", "source", "text"],
                "additionalProperties": False,
                "properties": {
                    "source": {"enum": ["side", "closing"]},
                    "text": {"type": "string", "minLength": 1},
                    "text_tr": {"type": "string", "minLength": 1},
                    "machine_translated": {"type": "boolean"},
                    "at": _TIME,
                },
                "dependentSchemas": {
                    "text_tr": {
                        "required": ["machine_translated"],
                        "properties": {"machine_translated": {"const": True}},
                    }
                },
                "if": {
                    "required": ["machine_translated"],
                    "properties": {"machine_translated": {"const": True}},
                },
                "then": {"required": ["text_tr"]},
            },
        },
        # Owner decisions 98, 99: present only when the patient asked a side question or went off topic.
        "side_replies": {
            "type": "array",
            "items": {
                "type": "object",
                "required": ["at", "item_id", "question", "reply", "source", "topic", "validator"],
                "additionalProperties": False,
                "properties": {
                    "item_id": {"type": "string"},
                    "topic": {"enum": ["doctor", "medicine", "wait", "off_topic"]},
                    "question": {"type": "string"},
                    "reply": {"type": "string", "minLength": 1},
                    "source": {"enum": ["signed", "model"]},
                    "at": _TIME,
                    "validator": {"type": "string", "minLength": 1},
                },
            },
        },
        "unanswered": {
            "type": "array",
            "items": _row("status", {"enum": ["skipped", "not_asked", "unknown"]}),
        },
        # Owner (site retest 2026-12-22): the visit's clinical severity, two values; ``red`` with ``red``.
        "clinicalSeverity": {"enum": ["red", "non_red"]},
        # Clinical sign-off revision 29 S2: the signed "Yanıtlanmadı: …" staff lines; the told-denied lines
        # (owner decision 148); the pack's signed "Doktor dikkatine" ``d_*`` lines (K3E-STAFFLINES); the
        # signed medicine checks (``medcheck_*``, kit 3e.1). Present only when there is a line.
        "staff_lines": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "required": ["item_ids", "text_tr"],
                "additionalProperties": False,
                "properties": {
                    # A line's own id where it has one (``told_denied_<item_id>``, ``retold_<item_id>``,
                    # ``model_story_<item_id>``, a signed ``d_*`` staff line, a ``medcheck_*`` medicine
                    # check); never a level.
                    "rule_id": {
                        "type": "string",
                        "pattern": "^(told_denied|retold|model_story|d|medcheck)_[a-z0-9_]+$",
                    },
                    "item_ids": {"type": "array", "minItems": 1, "items": {"type": "string", "minLength": 1}},
                    "text_tr": {"type": "string", "minLength": 1},
                },
            },
        },
        # Site retest 2026-12-22 (owner): each red flag the story told and the patient then denied.
        "told_denied": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "required": ["kind", "item_id", "label", "answer", "at"],
                "additionalProperties": False,
                "properties": {
                    "kind": {"const": "told_denied"},
                    "item_id": {"type": "string", "minLength": 1},
                    "label": {"type": "string", "minLength": 1},
                    "answer": {"type": "string", "minLength": 1},
                    "at": _TIME,
                },
            },
        },
        # Owner decision 161: each red-flag gate (the chest pain) the story told and the patient then
        # denied, for audit only (no staff line, no change to severity; the öykü carries the note).
        "told_denied_gate": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "required": ["kind", "item_id", "at"],
                "additionalProperties": False,
                "properties": {
                    "kind": {"const": "told_denied_gate"},
                    "item_id": {"type": "string", "minLength": 1},
                    "at": _TIME,
                },
            },
        },
        # C-MED re-ask ruling (owner-approved for v1.0.1): each red flag or red-flag gate answered «Hayır»
        # that the patient's own words later described, with ``status`` and ``reason``; each entry carries its
        # owner-approved staff line (``retold_<item_id>``, ``previsit.retold_lines``; ``words`` null: the
        # words-unreadable form), except the history items' words (``reason`` ``history``): data only.
        "retold": {
            "type": "array",
            "minItems": 1,
            "items": {
                "type": "object",
                "required": [
                    "kind",
                    "item_id",
                    "label",
                    "gate",
                    "denied",
                    "words",
                    "status",
                    "reason",
                    "answer",
                ],
                "additionalProperties": False,
                "properties": {
                    "kind": {"const": "retold"},
                    "item_id": {"type": "string", "minLength": 1},
                    "label": {"type": "string", "minLength": 1},
                    "gate": {"type": "boolean"},
                    "denied": {"type": "string", "minLength": 1},
                    "words": {"type": ["string", "null"]},
                    "status": {"enum": ["reasked", "answered", "unanswered", "not_reasked"]},
                    "reason": {"type": ["string", "null"]},
                    "answer": {"type": ["string", "null"]},
                },
            },
        },
        "unconfirmed_told": {"type": "array", "items": _row("value_tr", {"type": "string"})},
        "notable_findings": {"type": "array", "items": {"type": "object"}},
        "context_discrepancies": {"type": "array", "items": {"type": "object"}},
        "narrative_verbatim": {"type": "array", "items": {"type": "string"}},
        "respondent": {
            "type": "object",
            "required": ["kind"],
            "additionalProperties": True,
            "properties": {"kind": {"type": "string", "minLength": 1}},
        },
        "approval": {
            "type": "object",
            "required": ["approved_at", "story_approved", "story_sha256"],
            "additionalProperties": False,
            "properties": {
                "story_approved": {"type": "boolean"},
                "approved_at": {"type": ["string", "null"], "format": "date-time"},
                "story_sha256": {
                    "oneOf": [{"type": "null"}, {"type": "string", "pattern": "^[0-9a-f]{64}$"}]
                },
                # The language of the story the patient read and approved (the session's), the hash of
                # the Turkish text written for the doctor from the same facts (the note's "Öykü"), and
                # the facts the story states (each one the note states too, with the same polarity).
                "language": {"enum": ["tr", "en", "ar", "ru"]},
                "note_sha256": {"oneOf": [{"type": "null"}, {"type": "string", "pattern": "^[0-9a-f]{64}$"}]},
                "fact_ids": {"type": "array", "items": {"type": "string", "minLength": 1}},
            },
        },
        "used_previous_context": {"type": "boolean"},
        "written_at": _TIME,
        "pack": {
            "type": "object",
            "required": ["department", "hash"],
            "additionalProperties": False,
            "properties": {
                "department": {"type": "string", "minLength": 1},
                "hash": {"type": "string", "minLength": 1},
                "requested": {"type": "string", "minLength": 1},
            },
        },
        "language": {"enum": ["tr", "en", "ar", "ru"]},
        # Site N7: present only when the visit ran without the model (the note and story are templates).
        "degraded": {
            "type": "object",
            "properties": {"model": {"type": "boolean"}},
            "required": ["model"],
            "additionalProperties": False,
        },
        # RB-63: present only when the pre-visit stopped before its end (``previsit.save_incomplete``).
        "completion": {
            "type": "object",
            "properties": {
                "status": {"const": "incomplete"},
                "reason": {"enum": ["finish_early", "abandoned", "timeout"]},
                "screen": {"type": ["string", "null"]},
                "item_id": {"type": ["string", "null"]},
                "minute": {"type": ["number", "null"], "minimum": 0},
                "asked": {"type": "integer", "minimum": 0},
                "answered": {"type": "integer", "minimum": 0},
            },
            "required": ["reason", "status"],
            "additionalProperties": False,
        },
        # muayene-2 (decision 140): the history topics, each one line of the story's sentences of its items.
        # Required by a map that has history topics; absent from a row of an earlier map.
        "history": {
            "type": "object",
            "required": ["allergies", "medicines", "surgeries", "smoking", "alcohol"],
            "additionalProperties": False,
            "properties": {
                topic: {"type": "string", "pattern": "^[^\\n]*$"}
                for topic in ("allergies", "medicines", "surgeries", "smoking", "alcohol")
            },
        },
        # Previous-visit context questions (RB-46, section 13): present only when the row had a context.
        "context_followups": {
            "type": "object",
            "properties": {
                "version": {"type": "string", "minLength": 1},
                "mode": {"enum": ["off", "medicines_only", "all"]},
                "disclosure": {"enum": ["named", "open"]},
                "context_sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
                "medicines": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "name": {"type": "string", "minLength": 1},
                            "status": {"enum": ["still_used", "stopped", "changed", "unknown", "not_asked"]},
                            "said": {"type": "string"},
                            "question_id": {"type": ["string", "null"]},
                            "source": {
                                "type": "object",
                                "properties": {
                                    "start": {"type": "integer", "minimum": 0},
                                    "end": {"type": "integer", "minimum": 1},
                                    "sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
                                },
                                "required": ["end", "sha256", "start"],
                                "additionalProperties": False,
                            },
                        },
                        "required": ["name", "question_id", "said", "source", "status"],
                        "additionalProperties": False,
                    },
                },
                "conditions": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "mention": {"type": "string", "minLength": 1},
                            "status": {"enum": ["ongoing", "resolved", "unknown", "said"]},
                            "said": {"type": "string"},
                            "question_id": {"type": ["string", "null"]},
                            "source": {
                                "type": "object",
                                "properties": {
                                    "start": {"type": "integer", "minimum": 0},
                                    "end": {"type": "integer", "minimum": 1},
                                    "sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
                                },
                                "required": ["end", "sha256", "start"],
                                "additionalProperties": False,
                            },
                            "relation_said": {"type": "string"},
                        },
                        "required": ["mention", "question_id", "relation_said", "said", "source", "status"],
                        "additionalProperties": False,
                    },
                },
                "mentions": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "mention": {"type": "string", "minLength": 1},
                            "status": {"enum": ["change_reported", "no_change", "unknown", "said"]},
                            "said": {"type": "string"},
                            "question_id": {"type": ["string", "null"]},
                            "source": {
                                "type": "object",
                                "properties": {
                                    "start": {"type": "integer", "minimum": 0},
                                    "end": {"type": "integer", "minimum": 1},
                                    "sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
                                },
                                "required": ["end", "sha256", "start"],
                                "additionalProperties": False,
                            },
                        },
                        "required": ["mention", "question_id", "said", "source", "status"],
                        "additionalProperties": False,
                    },
                },
                "open": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "group": {"enum": ["medicines", "conditions"]},
                            "status": {"enum": ["change_reported", "no_change", "unknown", "said"]},
                            "said": {"type": "string"},
                            "question_id": {"type": "string"},
                        },
                        "required": ["group", "question_id", "said", "status"],
                        "additionalProperties": False,
                    },
                },
                "audit": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "question_id": {"type": "string"},
                            "kind": {
                                "enum": [
                                    "medicine_still_used",
                                    "followup_on_mention",
                                    "past_condition_relation",
                                ]
                            },
                            "step": {"enum": ["status", "relation"]},
                            "wording": {"enum": ["template", "frame", "model", "open"]},
                            "source": {
                                "type": "object",
                                "properties": {
                                    "start": {"type": "integer", "minimum": 0},
                                    "end": {"type": "integer", "minimum": 1},
                                    "sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
                                },
                                "required": ["end", "sha256", "start"],
                                "additionalProperties": False,
                            },
                            "sources": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "start": {"type": "integer", "minimum": 0},
                                        "end": {"type": "integer", "minimum": 1},
                                        "sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
                                    },
                                    "required": ["end", "sha256", "start"],
                                    "additionalProperties": False,
                                },
                            },
                            "text_sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
                            "state": {
                                "enum": [
                                    "planned",
                                    "asked",
                                    "heard",
                                    "confirmed",
                                    "skipped",
                                    "declined",
                                    "expired",
                                ]
                            },
                            "status": {"type": ["string", "null"]},
                            "asked_at": {"type": ["string", "null"]},
                        },
                        "required": [
                            "asked_at",
                            "kind",
                            "question_id",
                            "source",
                            "sources",
                            "state",
                            "status",
                            "step",
                            "text_sha256",
                            "wording",
                        ],
                        "additionalProperties": False,
                    },
                },
            },
            "required": [
                "audit",
                "conditions",
                "context_sha256",
                "disclosure",
                "medicines",
                "mentions",
                "mode",
                "open",
                "version",
            ],
            "additionalProperties": False,
        },
    },
}


def _field_schema(field: Field, field_map: FieldMap) -> dict[str, Any]:
    values = [option.value for option in field.options]
    if field.kind == "multi":
        if field.fill == "never":
            return {"type": "array", "maxItems": 0}
        return {"type": "array", "uniqueItems": True, "items": {"enum": values}}
    if field.fill == "never":
        return {"const": ""}
    if field.kind == "single":
        return {"enum": ["", *(field.writable or values)]}
    if field.kind == "date":
        return {"type": "string", "pattern": _DATE}
    out: dict[str, Any] = {"type": "string"}
    limit = text_limit(field, field_map)
    if limit is not None:
        out["maxLength"] = limit
    if field.source is not None and field.source.rule in ("number", "onset"):
        out["pattern"] = "^[0-9]*$"
    return out


def _extras(field_map: FieldMap) -> dict[str, Any]:
    """``_onvizit``; with a map that has history topics (``muayene-2`` on), ``history`` is required."""
    if field_map.history is None:
        return EXTRAS_SCHEMA
    return {**EXTRAS_SCHEMA, "required": [*EXTRAS_SCHEMA["required"], "history"]}


def content_schema(field_map: FieldMap) -> dict[str, Any]:
    """The schema a ``content_json`` built with ``field_map`` satisfies: every part and field of the
    map is present, a never-fill field is empty, a choice is one of the options the booth may write."""
    diagnosis = field_map.diagnosis
    parts: dict[str, Any] = {
        part.id: {
            "type": "object",
            "required": [field.id for field in part.fields],
            "additionalProperties": False,
            "properties": {field.id: _field_schema(field, field_map) for field in part.fields},
        }
        for part in field_map.parts
    }
    if diagnosis.kind == "list":
        parts[diagnosis.part] = {
            "type": "object",
            "required": [diagnosis.version_field, diagnosis.rows_field],
            "additionalProperties": False,
            "properties": {
                diagnosis.version_field: {"enum": list(diagnosis.versions)},
                diagnosis.rows_field: {"type": "array", "items": _ENTRY},
            },
        }
    else:
        parts[diagnosis.part] = {
            "type": "object",
            "required": [diagnosis.code_field, diagnosis.version_field, diagnosis.rows_field],
            "additionalProperties": False,
            "properties": {
                diagnosis.version_field: {"enum": list(diagnosis.versions)},
                diagnosis.rows_field: {"type": "array", "maxItems": 0},
                diagnosis.code_field: {"const": ""},
            },
        }
    properties = {
        "schema": {"const": SCHEMA_ID},
        "form_map_version": {"const": field_map.version},
        **parts,
        EXTRAS_KEY: _extras(field_map),
    }
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "$id": f"{_BASE}previsit-content.{field_map.version}.schema.json",
        "title": f"previsit_record.content_json for the form map {field_map.version}",
        "type": "object",
        "required": list(properties),
        "additionalProperties": False,
        "properties": properties,
    }
