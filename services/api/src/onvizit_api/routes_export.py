"""FHIR export for HIS integration and signed-document verification (ops realm)."""

from __future__ import annotations

import base64
import uuid
from datetime import timedelta
from typing import Any

from fastapi import APIRouter, Request
from onvizit_obs import SafeError
from sqlalchemy import select

from onvizit_api import audit, consent
from onvizit_api.booth_service import BoothService, conflict, consent_required, not_found
from onvizit_api.canonical import canonical_json, iso, sha256_hex, utcnow
from onvizit_api.deps import principal, services, tx
from onvizit_api.engine_adapter import department_code
from onvizit_api.fhir import build_bundle
from onvizit_api.ids import uuid7
from onvizit_api.metrics import FHIR_EXPORTS
from onvizit_api.models import ExportGrant, SignedDocument
from onvizit_api.ops_service import active_export_grant
from onvizit_api.signing import verify_ed25519
from onvizit_api.vault import parse_text_ref

router = APIRouter(prefix="/api/v1", tags=["export"])
INTEGRATION_ROLE = "his_integration"
BREAK_GLASS_ROLE = "ops_break_glass"
BREAK_GLASS_REASONS = frozenset({"emergency_care", "patient_safety", "legal_request"})


@router.get("/sessions/{session_id}/export/fhir")
async def export_fhir(session_id: uuid.UUID, request: Request) -> dict[str, Any]:
    who = await principal(request, "ops", INTEGRATION_ROLE, "platform_operator", BREAK_GLASS_ROLE)
    svc = services(request)
    booth = BoothService(svc)
    reason = request.headers.get("x-break-glass-reason")
    async with tx(request) as db:
        if INTEGRATION_ROLE in who.roles:
            basis = "service_account"
        elif reason and BREAK_GLASS_ROLE in who.roles:
            if reason not in BREAK_GLASS_REASONS:
                raise SafeError("break_glass_reason_invalid", "Gerekçe geçersiz.", status_code=422)
            basis = "break_glass"
            now = utcnow()
            db.add(
                ExportGrant(
                    id=uuid7(),
                    session_id=session_id,
                    grantee_sub=who.sub,
                    basis="break_glass",
                    action_id=None,
                    granted_at=now,
                    expires_at=now + timedelta(minutes=svc.settings.export_grant_minutes),
                )
            )
            await audit.write(
                db,
                audit.ADMIN,
                actor_sub=who.sub,
                actor_realm=who.realm,
                action="break_glass",
                target_type="session",
                target_id=str(session_id),
                details={"reason": reason, "assertion": who.assertion()},
            )
        elif await active_export_grant(db, session_id, who.sub) is not None:
            basis = "four_eyes"
        else:
            raise SafeError(
                "four_eyes_required", "Bu dışa aktarma için ikinci bir onay gerekiyor.", status_code=403
            )
        loaded = await booth.load(db, session_id)
        if consent.HEALTH_DATA not in await consent.current_scopes(db, session_id):
            raise consent_required(consent.HEALTH_DATA)
        signed = (
            await db.execute(select(SignedDocument).where(SignedDocument.session_id == session_id))
        ).scalar_one_or_none()
        if signed is None:
            raise conflict("not_signed")
        document = await svc.vault.get(db, signed.document_ref)
        identity = await svc.vault.get(db, uuid.UUID(loaded.events[0].payload["identity_ref"]))
        coded: dict[str, Any] = {}
        for e in loaded.events:
            if e.type == "answer_recorded" and parse_text_ref(e.payload.get("value")) is None:
                coded[e.payload["item_id"]] = e.payload.get("value")
        bundle = build_bundle(
            str(session_id),
            identity,
            document["summary"],
            coded,
            department_code(loaded.state),
            document.get("pack_hash", "unknown"),
            signed,
            document,
        )
        await audit.write(
            db,
            audit.DATA_ACCESS,
            actor_sub=who.sub,
            actor_realm=who.realm,
            action="export.fhir",
            target_type="session",
            target_id=str(session_id),
            details={"basis": basis},
        )
    FHIR_EXPORTS.labels(basis=basis).inc()
    return bundle


@router.get("/signed-documents/{document_id}/verify")
async def verify_signed_document(document_id: uuid.UUID, request: Request) -> dict[str, Any]:
    who = await principal(request, "ops", INTEGRATION_ROLE, "platform_operator", "auditor")
    svc = services(request)
    async with tx(request) as db:
        signed = await db.get(SignedDocument, document_id)
        if signed is None:
            raise not_found()
        document = await svc.vault.get(db, signed.document_ref)
        message = canonical_json(document)
        payload_ok = sha256_hex(message) == signed.payload_sha256
        try:
            key = await svc.signer.public_key(signed.key_id)
            sig_ok = verify_ed25519(key, message, signed.signature)
        except KeyError:
            sig_ok = False
        await audit.write(
            db,
            audit.DATA_ACCESS,
            actor_sub=who.sub,
            actor_realm=who.realm,
            action="signed_document.verify",
            target_type="signed_document",
            target_id=str(document_id),
        )
    return {
        "signed_document_id": str(document_id),
        "valid": payload_ok and sig_ok,
        "payload_sha256": signed.payload_sha256,
        "document_hash": signed.document_hash,
        "key_id": signed.key_id,
        "server_signature": base64.b64encode(signed.signature).decode(),
        "signed_at": iso(signed.signed_at),
    }
