"""Consent ledger: append-only grants and withdrawals per scope."""

from __future__ import annotations

import secrets
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api.canonical import sha256_hex, utcnow
from onvizit_api.metrics import CONSENT_CHANGES
from onvizit_api.models import ConsentRecord

HEALTH_DATA = "health_data_processing"
AI_CROSS_BORDER = "ai_processing_cross_border"
VOICE = "voice_recording"
RESEARCH = "research"
#: The research screen's own line for the read-aloud passage recording; only granted with RESEARCH.
RESEARCH_PASSAGE = "research_passage"
SCOPES = (HEALTH_DATA, AI_CROSS_BORDER, VOICE, RESEARCH, RESEARCH_PASSAGE)
BOOTH_SCOPES = (HEALTH_DATA, AI_CROSS_BORDER, VOICE)
REQUIRED_SCOPES = (HEALTH_DATA,)
_CODE_ALPHABET = "ABCDEFGHJKLMNPRSTUVYZ23456789"


def new_withdrawal_code() -> str:
    raw = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(12))
    return f"{raw[:4]}-{raw[4:8]}-{raw[8:]}"


def code_hash(code: str) -> str:
    return sha256_hex(code.strip().upper().encode())


async def record(
    db: AsyncSession,
    session_id: uuid.UUID,
    scope: str,
    action: str,
    actor: str,
    terms_version: str | None = None,
    text_sha256: str | None = None,
    withdrawal_code: str | None = None,
) -> None:
    if scope not in SCOPES:
        raise ValueError(f"unknown consent scope {scope}")
    db.add(
        ConsentRecord(
            session_id=session_id,
            scope=scope,
            action=action,
            actor=actor,
            terms_version=terms_version,
            text_sha256=text_sha256,
            withdrawal_code_hash=code_hash(withdrawal_code) if withdrawal_code else None,
            at=utcnow(),
        )
    )
    await db.flush()
    CONSENT_CHANGES.labels(scope=scope, action=action).inc()


async def current_scopes(db: AsyncSession, session_id: uuid.UUID) -> set[str]:
    rows = (
        await db.execute(
            select(ConsentRecord).where(ConsentRecord.session_id == session_id).order_by(ConsentRecord.id)
        )
    ).scalars()
    state: dict[str, str] = {}
    for r in rows:
        state[r.scope] = r.action
    return {scope for scope, action in state.items() if action == "granted"}


async def latest(db: AsyncSession, session_id: uuid.UUID, scope: str) -> ConsentRecord | None:
    """The scope's last ledger entry for the session (grant or withdrawal), or None."""
    return (
        await db.execute(
            select(ConsentRecord)
            .where(ConsentRecord.session_id == session_id, ConsentRecord.scope == scope)
            .order_by(ConsentRecord.id.desc())
            .limit(1)
        )
    ).scalar_one_or_none()


async def session_for_withdrawal_code(db: AsyncSession, code: str) -> uuid.UUID | None:
    row = (
        await db.execute(
            select(ConsentRecord.session_id)
            .where(ConsentRecord.withdrawal_code_hash == code_hash(code))
            .limit(1)
        )
    ).scalar_one_or_none()
    return row


async def ledger_summary(db: AsyncSession, session_id: uuid.UUID) -> list[dict[str, str | None]]:
    """Current grant per scope with its text version and hash (included in the signed document)."""
    rows = (
        await db.execute(
            select(ConsentRecord).where(ConsentRecord.session_id == session_id).order_by(ConsentRecord.id)
        )
    ).scalars()
    latest: dict[str, ConsentRecord] = {}
    for r in rows:
        latest[r.scope] = r
    return [
        {"scope": s, "terms_version": r.terms_version, "text_sha256": r.text_sha256}
        for s, r in sorted(latest.items())
        if r.action == "granted"
    ]
