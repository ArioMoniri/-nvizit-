"""Signed-document integrity check for the ops realm (auditor, platform_operator)."""

from __future__ import annotations

import base64
import uuid
from typing import Any

from fastapi import APIRouter, Request

from onvizit_api import audit
from onvizit_api.booth_service import not_found
from onvizit_api.canonical import canonical_json, iso, sha256_hex
from onvizit_api.deps import principal, services, tx
from onvizit_api.models import SignedDocument
from onvizit_api.signing import verify_ed25519

router = APIRouter(prefix="/api/v1", tags=["documents"])
VERIFY_ROLES = ("platform_operator", "auditor")


@router.get("/signed-documents/{document_id}/verify")
async def verify_signed_document(document_id: uuid.UUID, request: Request) -> dict[str, Any]:
    who = await principal(request, "ops", *VERIFY_ROLES)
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
