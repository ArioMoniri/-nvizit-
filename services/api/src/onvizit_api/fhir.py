"""FHIR R4 export for HIS integration: Patient, QuestionnaireResponse, DocumentReference."""

from __future__ import annotations

import base64
import hashlib
from typing import Any

from onvizit_api.canonical import canonical_json, iso
from onvizit_api.models import SignedDocument

ANSWER_SYSTEM = "urn:onvizit:answer"


def _coded(item_id: str, value: Any) -> list[dict[str, Any]]:
    if value is None:
        return []
    if isinstance(value, bool):
        return [{"valueBoolean": value}]
    if isinstance(value, int):
        return [{"valueInteger": value}]
    if isinstance(value, float):
        return [{"valueDecimal": value}]
    if isinstance(value, list):
        return [a for v in value for a in _coded(item_id, v)]
    return [{"valueCoding": {"system": f"{ANSWER_SYSTEM}:{item_id}", "code": str(value)}}]


def build_bundle(
    session_id: str,
    identity: dict[str, str],
    summary: dict[str, Any],
    coded_answers: dict[str, Any],
    department: str | None,
    pack_hash: str,
    signed: SignedDocument,
    signed_document: dict[str, Any],
) -> dict[str, Any]:
    patient_id = f"patient-{session_id}"
    items = []
    for section in summary.get("sections") or []:
        for it in section.get("items") or []:
            item_id = str(it.get("item_id"))
            answers: list[dict[str, Any]] = []
            if it.get("status") == "answered":
                if it.get("value_tr"):
                    answers.append({"valueString": str(it["value_tr"])})
                answers.extend(_coded(item_id, coded_answers.get(item_id)))
            entry: dict[str, Any] = {
                "linkId": item_id,
                "text": it.get("label_tr"),
                "extension": [
                    {"url": "urn:onvizit:item-status", "valueCode": it.get("status", "not_asked")},
                    {"url": "urn:onvizit:section", "valueString": section.get("section_id")},
                ],
            }
            if answers:
                entry["answer"] = answers
            items.append(entry)
    message = canonical_json(signed_document)
    return {
        "resourceType": "Bundle",
        "type": "collection",
        "timestamp": iso(signed.signed_at),
        "entry": [
            {
                "fullUrl": f"urn:uuid:{patient_id}",
                "resource": {
                    "resourceType": "Patient",
                    "id": patient_id,
                    "identifier": [
                        {"system": "urn:onvizit:protocol-no", "value": identity.get("protocol_no")}
                    ],
                    "name": [{"family": identity.get("last_name"), "given": [identity.get("first_name")]}],
                },
            },
            {
                "fullUrl": f"urn:uuid:{session_id}",
                "resource": {
                    "resourceType": "QuestionnaireResponse",
                    "id": session_id,
                    "status": "completed",
                    "questionnaire": f"urn:onvizit:pack:{department}:{pack_hash}",
                    "subject": {"reference": f"urn:uuid:{patient_id}"},
                    "authored": iso(signed.signed_at),
                    "extension": [
                        {
                            "url": "urn:onvizit:triage-level",
                            "valueCode": (summary.get("triage") or {}).get("level"),
                        }
                    ],
                    "item": items,
                },
            },
            {
                "fullUrl": f"urn:uuid:{signed.id}",
                "resource": {
                    "resourceType": "DocumentReference",
                    "id": str(signed.id),
                    "status": "current",
                    "docStatus": "final",
                    "subject": {"reference": f"urn:uuid:{patient_id}"},
                    "date": iso(signed.signed_at),
                    "context": {"related": [{"reference": f"urn:uuid:{session_id}"}]},
                    "content": [
                        {
                            "attachment": {
                                "contentType": "application/json",
                                "url": f"urn:onvizit:signed-document:{signed.id}",
                                "hash": base64.b64encode(
                                    hashlib.sha1(message, usedforsecurity=False).digest()
                                ).decode(),
                                "size": len(message),
                            }
                        }
                    ],
                    "extension": [
                        {"url": "urn:onvizit:payload-sha256", "valueString": signed.payload_sha256},
                        {
                            "url": "urn:onvizit:ed25519-signature",
                            "valueBase64Binary": base64.b64encode(signed.signature).decode(),
                        },
                        {"url": "urn:onvizit:key-id", "valueString": signed.key_id},
                    ],
                },
            },
        ],
    }
