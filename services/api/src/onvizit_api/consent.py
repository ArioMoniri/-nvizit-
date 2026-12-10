"""Consent ledger: append-only grants and withdrawals per scope."""

from __future__ import annotations

import secrets
import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api.canonical import sha256_hex, utcnow
from onvizit_api.metrics import CONSENT_CHANGES
from onvizit_api.models import ConsentRecord

SCOPES = ("care", "voice_recording", "research")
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
    withdrawal_code: str | None = None,
) -> None:
    if scope not in SCOPES:
        raise ValueError(f"unknown consent scope {scope}")
    db.add(
        ConsentRecord(
            session_id=session_id, scope=scope, action=action, actor=actor, terms_version=terms_version,
            withdrawal_code_hash=code_hash(withdrawal_code) if withdrawal_code else None, at=utcnow(),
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


async def has_scope(db: AsyncSession, session_id: uuid.UUID, scope: str) -> bool:
    return scope in await current_scopes(db, session_id)


async def session_for_withdrawal_code(db: AsyncSession, code: str) -> uuid.UUID | None:
    row = (
        await db.execute(
            select(ConsentRecord.session_id).where(ConsentRecord.withdrawal_code_hash == code_hash(code)).limit(1)
        )
    ).scalar_one_or_none()
    return row
