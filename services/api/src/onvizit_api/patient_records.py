"""A session's legal record for staff: the patient's acceptance and signature, with integrity checks.

- acceptance: every consent ledger entry (scope, grant or withdrawal, terms version, text hash, time,
  language of the text), each checked against its entry in the hash-chained ``data_access.v1`` audit
  stream (consent.verify_against_audit);
- signature: the signed document's metadata, its Ed25519 signature and payload hash verified again,
  and the consent scopes it records;
- the session's event chain verified;
- retention: the due date from ONVIZIT_RECORD_RETENTION_YEARS (unset: none). Signed documents and the
  ledger are append-only, so destruction is a manual, recorded procedure.

No name or protocol number is returned: staff hold those from registration. Reading is audited.
"""

from __future__ import annotations

import uuid
from datetime import date
from typing import TYPE_CHECKING, Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api import audit, consent, eventstore
from onvizit_api.canonical import canonical_json, iso, sha256_hex
from onvizit_api.models import SessionProjection, SignedDocument
from onvizit_api.signing import verify_ed25519

if TYPE_CHECKING:
    from onvizit_api.container import Services


def _add_years(d: date, years: int) -> date:
    try:
        return d.replace(year=d.year + years)
    except ValueError:  # 29 February
        return d.replace(year=d.year + years, day=28)


async def signature_check(
    svc: Services, db: AsyncSession, signed: SignedDocument
) -> tuple[bool, dict[str, Any]]:
    """(signature and payload hash valid, the signed document)."""
    document = await svc.vault.get(db, signed.document_ref)
    message = canonical_json(document)
    payload_ok = sha256_hex(message) == signed.payload_sha256
    try:
        sig_ok = verify_ed25519(await svc.signer.public_key(signed.key_id), message, signed.signature)
    except KeyError:
        sig_ok = False
    return payload_ok and sig_ok, document


async def records(
    svc: Services, db: AsyncSession, session_id: uuid.UUID, staff_sub: str
) -> dict[str, Any] | None:
    events = await eventstore.load(db, session_id)
    if not events:
        return None
    projection = await db.get(SessionProjection, session_id)
    ledger = await consent.history(db, session_id)
    audited = await consent.verify_against_audit(db, ledger)
    consents = [
        {
            "scope": r.scope,
            "action": r.action,
            "terms_version": r.terms_version,
            "language": consent.terms_language(r.terms_version),
            "text_sha256": r.text_sha256,
            "at": iso(r.at),
            "actor": r.actor,
            "verified": audited[r.id],
        }
        for r in ledger
    ]
    signed = (
        await db.execute(select(SignedDocument).where(SignedDocument.session_id == session_id))
    ).scalar_one_or_none()
    signature: dict[str, Any] | None = None
    years = svc.settings.record_retention_years
    due: str | None = None
    if signed is not None:
        valid, document = await signature_check(svc, db, signed)
        signature = {
            "signed_document_id": str(signed.id),
            "signed_at": iso(signed.signed_at),
            "document_hash": signed.document_hash,
            "payload_sha256": signed.payload_sha256,
            "key_id": signed.key_id,
            "signature_image_sha256": document.get("signature_image_sha256"),
            "consents_signed": sorted(c["scope"] for c in document.get("consents") or []),
            "readback_mode": document.get("readback_mode"),
            "valid": valid,
        }
        if years:
            due = _add_years(signed.signed_at.date(), years).isoformat()
    await audit.write(
        db,
        audit.DATA_ACCESS,
        actor_sub=staff_sub,
        actor_realm="staff",
        action="session.records_viewed",
        target_type="session",
        target_id=str(session_id),
    )
    return {
        "session_id": str(session_id),
        "language": projection.language if projection is not None else None,
        "consents": consents,
        "signature": signature,
        "integrity": {
            "events_chain": eventstore.verify_events(events).ok,
            "consents_audited": all(audited.values()),
            "signature": None if signature is None else signature["valid"],
        },
        "retention": {"record_retention_years": years, "due": due, "destruction": "manual"},
    }
