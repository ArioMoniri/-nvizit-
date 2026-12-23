"""Consent ledger: append-only grants and withdrawals per scope.

Every ledger row is also written to the hash-chained ``data_access.v1`` audit stream (scope, terms
version, text hash, language, ledger row id), so a changed or removed ledger row is detectable
(:func:`verify_against_audit`)."""

from __future__ import annotations

import secrets
import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api import audit, codehash, languages
from onvizit_api.canonical import iso, utcnow
from onvizit_api.codehash import CodeHasher
from onvizit_api.metrics import CONSENT_CHANGES
from onvizit_api.models import AuditRecord, ConsentRecord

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
#: The scopes read in this transaction (``db.info``), per session: a booth turn asks three times (issue 15).
#: Cleared by every ledger write and by a step rolled back to its savepoint (``forget_scopes``).
_SCOPES_READ = "onvizit.consent_scopes"


def forget_scopes(db: AsyncSession) -> None:
    db.info.pop(_SCOPES_READ, None)


def speech_needs_ai(settings: Any) -> bool:
    """Whether the booth's speech (text to speech of session text, speech to text) needs the AI consent.

    In the cloud it does: the voice service is abroad and the consent text says so. On the pod the speech
    endpoints are the hospital's own (on the hospital network only), and the on-prem consent texts tie speech
    to nothing but the voice consent for speech to text (apps/patient-web/src/i18n/legal.ts,
    ``LEGAL_FACTS.onprem.speechNeedsAi``). The model lanes keep the AI consent in every profile."""
    return getattr(settings, "deployment", "cloud") != "onprem"


def new_withdrawal_code() -> str:
    raw = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(12))
    return f"{raw[:4]}-{raw[4:8]}-{raw[8:]}"


async def record(
    db: AsyncSession,
    session_id: uuid.UUID,
    scope: str,
    action: str,
    actor: str,
    terms_version: str | None = None,
    text_sha256: str | None = None,
    withdrawal_code: str | None = None,
    *,
    hasher: CodeHasher | None = None,
) -> None:
    """Append a ledger row. A withdrawal code is stored only as its keyed hash (``hasher``, G6)."""
    if scope not in SCOPES:
        raise ValueError(f"unknown consent scope {scope}")
    code_hash: str | None = None
    if withdrawal_code:
        if hasher is None:
            raise ValueError("a withdrawal code needs the keyed code hasher")
        code_hash = await codehash.consent_hash(hasher, withdrawal_code)
    row = ConsentRecord(
        session_id=session_id,
        scope=scope,
        action=action,
        actor=actor,
        terms_version=terms_version,
        text_sha256=text_sha256,
        withdrawal_code_hash=code_hash,
        at=utcnow(),
    )
    forget_scopes(db)
    db.add(row)
    await db.flush()
    await audit.write(
        db,
        audit.DATA_ACCESS,
        actor_sub=actor,
        actor_realm="booth",
        action=f"consent.{action}",
        target_type="session",
        target_id=str(session_id),
        details=_audit_details(row),
    )
    CONSENT_CHANGES.labels(scope=scope, action=action).inc()


def terms_language(terms_version: str | None) -> str | None:
    """The language of the consent text: ``<base>:<lang>`` for non-Turkish texts, Turkish otherwise."""
    if not terms_version:
        return None
    suffix = terms_version.rpartition(":")[2] if ":" in terms_version else "tr"
    return suffix if suffix in languages.ORDER else "tr"


def _audit_details(r: ConsentRecord) -> dict[str, str | int | None]:
    return {
        "ledger_id": r.id,
        "scope": r.scope,
        "terms_version": r.terms_version,
        "text_sha256": r.text_sha256,
        "language": terms_language(r.terms_version),
        "at": iso(r.at),
    }


async def history(db: AsyncSession, session_id: uuid.UUID) -> list[ConsentRecord]:
    rows = await db.execute(
        select(ConsentRecord).where(ConsentRecord.session_id == session_id).order_by(ConsentRecord.id)
    )
    return list(rows.scalars())


async def verify_against_audit(db: AsyncSession, rows: list[ConsentRecord]) -> dict[int, bool]:
    """Ledger row id → whether the row matches its audit-chain entry (the chain itself is verified by
    :func:`onvizit_api.audit.verify`)."""
    if not rows:
        return {}

    audited = (
        await db.execute(
            select(AuditRecord).where(
                AuditRecord.stream == audit.DATA_ACCESS,
                AuditRecord.target_type == "session",
                AuditRecord.target_id.in_({str(r.session_id) for r in rows}),
                AuditRecord.action.in_(("consent.granted", "consent.withdrawn")),
            )
        )
    ).scalars()
    by_id = {a.details.get("ledger_id"): a for a in audited}
    out: dict[int, bool] = {}
    for r in rows:
        a = by_id.get(r.id)
        out[r.id] = (
            a is not None
            and a.action == f"consent.{r.action}"
            and a.actor_sub == r.actor
            and a.target_id == str(r.session_id)
            and a.details == _audit_details(r)
        )
    return out


async def current_scopes(db: AsyncSession, session_id: uuid.UUID) -> set[str]:
    read: dict[uuid.UUID, frozenset[str]] = db.info.setdefault(_SCOPES_READ, {})
    if session_id in read:
        return set(read[session_id])
    rows = (
        await db.execute(
            select(ConsentRecord).where(ConsentRecord.session_id == session_id).order_by(ConsentRecord.id)
        )
    ).scalars()
    state: dict[str, str] = {}
    for r in rows:
        state[r.scope] = r.action
    granted = {scope for scope, action in state.items() if action == "granted"}
    read[session_id] = frozenset(granted)
    return granted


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


async def session_for_withdrawal_code(db: AsyncSession, code: str, hasher: CodeHasher) -> uuid.UUID | None:
    """The session whose ledger holds ``code``: the keyed hash, or the unkeyed hash of a row written before
    G6 was fixed (the ledger is append-only, so old rows keep it; see :mod:`onvizit_api.codehash`)."""
    candidates = (await codehash.consent_hash(hasher, code), codehash.legacy_consent_hash(code))
    row = (
        await db.execute(
            select(ConsentRecord.session_id)
            .where(ConsentRecord.withdrawal_code_hash.in_(candidates))
            .order_by(ConsentRecord.id)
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
