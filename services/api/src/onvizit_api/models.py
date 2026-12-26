"""SQLAlchemy 2.0 ORM mapping. DDL lives in Alembic migrations (``onvizit_api/migrations``)."""

from __future__ import annotations

import uuid
from datetime import date, datetime, time
from typing import Any

from sqlalchemy import (
    CHAR,
    BigInteger,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    SmallInteger,
    String,
    Text,
    Time,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Declarative base for every Önvizit API table."""


class Event(Base):
    __tablename__ = "events"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    type: Mapped[str] = mapped_column(String(64), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    prev_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    hash: Mapped[str] = mapped_column(String(64), nullable=False)


class SessionProjection(Base):
    __tablename__ = "session_projection"
    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    screen: Mapped[str] = mapped_column(String(32), nullable=False)
    department: Mapped[str | None] = mapped_column(String(64))
    booked_department: Mapped[str | None] = mapped_column(String(64))
    mode: Mapped[str | None] = mapped_column(String(16))
    triage_level: Mapped[str | None] = mapped_column(String(16))
    red: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    #: Migration 0027: ``red`` or ``non_red``, the two values of the owner's clinical severity.
    clinical_severity: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'non_red'"))
    answered: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    estimated_total: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    progress_fraction: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    finish_early: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    furthest_screen: Mapped[str] = mapped_column(String(32), nullable=False)
    identity_ref: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_event_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    signed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    resume_until: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seq: Mapped[int] = mapped_column(Integer, nullable=False)
    language: Mapped[str] = mapped_column(String(2), nullable=False, default="tr")


class VaultRecord(Base):
    __tablename__ = "pii_vault"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    session_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    ciphertext: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    nonce: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    wrapped_key: Mapped[str] = mapped_column(Text, nullable=False)
    key_id: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ConsentRecord(Base):
    __tablename__ = "consent_ledger"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    scope: Mapped[str] = mapped_column(String(40), nullable=False)
    action: Mapped[str] = mapped_column(String(16), nullable=False)
    terms_version: Mapped[str | None] = mapped_column(String(64))
    text_sha256: Mapped[str | None] = mapped_column(String(64))
    actor: Mapped[str] = mapped_column(String(128), nullable=False)
    withdrawal_code_hash: Mapped[str | None] = mapped_column(String(64))
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class MedlogRecord(Base):
    __tablename__ = "medlog"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    run_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    session_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    stage: Mapped[str] = mapped_column(String(32), nullable=False)
    lane: Mapped[str] = mapped_column(String(32), nullable=False)
    model_id: Mapped[str] = mapped_column(String(128), nullable=False)
    model_version: Mapped[str] = mapped_column(String(128), nullable=False)
    input_ref: Mapped[str] = mapped_column(String(128), nullable=False)
    output_ref: Mapped[str | None] = mapped_column(Text)
    schema_valid: Mapped[bool | None] = mapped_column(Boolean)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    prev_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    hash: Mapped[str] = mapped_column(String(64), nullable=False)


class MedlogPendingJudgement(Base):
    __tablename__ = "medlog_pending_judgements"
    run_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    lane: Mapped[str] = mapped_column(String(32), nullable=False)
    stage: Mapped[str] = mapped_column(String(32), nullable=False)
    output_ref: Mapped[str] = mapped_column(Text, nullable=False)
    session_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AuditRecord(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    stream: Mapped[str] = mapped_column(String(32), nullable=False)
    actor_sub: Mapped[str] = mapped_column(String(128), nullable=False)
    actor_realm: Mapped[str] = mapped_column(String(32), nullable=False)
    action: Mapped[str] = mapped_column(String(64), nullable=False)
    target_type: Mapped[str] = mapped_column(String(64), nullable=False)
    target_id: Mapped[str] = mapped_column(String(128), nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    prev_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    hash: Mapped[str] = mapped_column(String(64), nullable=False)


class BoothCookie(Base):
    __tablename__ = "booth_cookies"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    destroyed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Recording(Base):
    __tablename__ = "recordings"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    object_key: Mapped[str] = mapped_column(Text, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    document_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    transcript_match: Mapped[float] = mapped_column(Float, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class IntakeRecording(Base):
    """Raw voice from the conversation; temporary (deleted at the research answer or after 24 h)."""

    __tablename__ = "intake_recordings"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    object_key: Mapped[str] = mapped_column(Text, nullable=False)
    content_type: Mapped[str] = mapped_column(String(16), nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    language: Mapped[str] = mapped_column(String(2), nullable=False, default="tr")


class ResearchRecord(Base):
    """Anonymised research record; deliberately not linked to a session."""

    __tablename__ = "research_records"
    research_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    #: Keyed hash of the withdrawal code (column name kept from the unkeyed sha256 it held before G6).
    withdrawal_code_sha256: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    #: ``hmac`` (keyed), ``sha256`` (written before G6) or ``hmac_wrapped`` (old hash re-keyed): codehash.
    code_hash_scheme: Mapped[str] = mapped_column(String(16), nullable=False, default="hmac")
    object_keys: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[date] = mapped_column(Date, nullable=False)
    language: Mapped[str] = mapped_column(String(2), nullable=False, default="tr")
    #: Made in an acceptance test patient's session (``research.allow_test_patients``): the test-data
    #: purge deletes it with its files. Still no link to the session.
    is_test: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="false")


class SignedDocument(Base):
    __tablename__ = "signed_documents"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False, unique=True)
    document_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    payload_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    document_ref: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    signature: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    key_id: Mapped[str] = mapped_column(String(128), nullable=False)
    signature_image_key: Mapped[str] = mapped_column(Text, nullable=False)
    signed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ReadbackText(Base):
    __tablename__ = "readback_texts"
    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    summary_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    text_ref: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    run_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class ModelRegistryEntry(Base):
    __tablename__ = "model_registry"
    lane: Mapped[str] = mapped_column(String(32), primary_key=True)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    endpoint: Mapped[str] = mapped_column(Text, nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    timeout_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_by: Mapped[str] = mapped_column(String(128), nullable=False)


class PendingAction(Base):
    __tablename__ = "pending_actions"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    target: Mapped[str] = mapped_column(String(128), nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    requested_by: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    approved_by: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PackPromotion(Base):
    __tablename__ = "pack_promotions"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    department: Mapped[str] = mapped_column(String(64), nullable=False)
    pack_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    canary_percent: Mapped[int | None] = mapped_column(Integer)
    action_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    promoted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ModelLine(Base):
    """A line services/inference is configured with, registered at its startup (host only)."""

    __tablename__ = "model_line"
    lane: Mapped[str] = mapped_column(String(32), primary_key=True)
    provider: Mapped[str] = mapped_column(String(64), nullable=False)
    endpoint_host: Mapped[str] = mapped_column(String(255), nullable=False)
    model: Mapped[str] = mapped_column(String(128), nullable=False)
    timeout_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    enabled: Mapped[bool] = mapped_column(Boolean, nullable=False)
    reported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class UsageEvent(Base):
    """Per-call usage: text-to-speech (``line = 'tts'``) and, from the inference model pool, one row
    per model call (``line = 'model'``, the job in ``purpose``). Counts only, no content."""

    __tablename__ = "usage_event"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    line: Mapped[str] = mapped_column(String(32), nullable=False)
    outcome: Mapped[str] = mapped_column(String(32), nullable=False)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    characters: Mapped[int | None] = mapped_column(Integer)
    purpose: Mapped[str | None] = mapped_column(String(32))
    queue_ms: Mapped[int | None] = mapped_column(Integer)
    tokens_in: Mapped[int | None] = mapped_column(Integer)
    tokens_out: Mapped[int | None] = mapped_column(Integer)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class GpuUsage(Base):
    __tablename__ = "gpu_usage"
    report_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    day: Mapped[date] = mapped_column(Date, nullable=False)
    runtime_s: Mapped[float] = mapped_column(Float, nullable=False)
    cost_cents: Mapped[float] = mapped_column(Float, nullable=False)
    instance_type: Mapped[str | None] = mapped_column(String(64))
    reported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class GpuPolicy(Base):
    __tablename__ = "gpu_policy"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    schedule: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    idle_minutes: Mapped[int | None] = mapped_column(Integer)
    daily_cost_cap_cents: Mapped[int | None] = mapped_column(Integer)
    action_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    updated_by: Mapped[str] = mapped_column(String(128), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class GpuCommand(Base):
    __tablename__ = "gpu_command"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    action_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    requested_by: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    applied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    outcome: Mapped[str | None] = mapped_column(String(64))


class StatsReset(Base):
    """Append-only baseline of a panel stats group (raw events and audit rows are never deleted)."""

    __tablename__ = "stats_reset"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    stats_group: Mapped[str] = mapped_column(String(32), nullable=False)
    reset_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    requested_by: Mapped[str] = mapped_column(String(128), nullable=False)
    approved_by: Mapped[str] = mapped_column(String(128), nullable=False)
    action_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)


class AuditCheckpoint(Base):
    """Daily head of every hash chain (write-once); ``digest`` is what the time-stamp authority stamps."""

    __tablename__ = "audit_checkpoints"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    day: Mapped[date] = mapped_column(Date, nullable=False, unique=True)
    heads: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    digest: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AuditCheckpointTimestamp(Base):
    """RFC 3161 time-stamp token over a checkpoint's digest (write-once)."""

    __tablename__ = "audit_checkpoint_timestamps"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    checkpoint_id: Mapped[int] = mapped_column(BigInteger, nullable=False, unique=True)
    tsa_host: Mapped[str] = mapped_column(String(255), nullable=False)
    token: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    gen_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    serial: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AdminUser(Base):
    """A local admin account (on-prem profile). ``username`` is a work alias, never a person's name."""

    __tablename__ = "admin_users"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    username: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    roles: Mapped[list[str]] = mapped_column(JSONB, nullable=False)
    # ``scrypt$n$r$p$salt$hash``; never the password.
    password_hash: Mapped[str] = mapped_column(Text, nullable=False)
    must_change_password: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # End of life of a one-time password; NULL once the account holder has set their own.
    password_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # One-time-code secrets, sealed with the key file: the confirmed one, and the one offered during
    # first login until a code from it has been entered.
    totp_secret: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    totp_pending: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    totp_version: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    totp_last_step: Mapped[int | None] = mapped_column(BigInteger)
    failed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    disabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class AdminSession(Base):
    """Server-side admin session; only the SHA-256 of the cookie value is stored."""

    __tablename__ = "admin_sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    # ``full``, or ``enrol``: opened with a one-time password, good only for the first-login steps.
    scope: Mapped[str] = mapped_column(String(16), nullable=False)
    totp_version: Mapped[int] = mapped_column(Integer, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    destroyed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class BoothDevice(Base):
    """An enrolled kiosk (only used with ``booth_require_device_token``); the token is stored hashed."""

    __tablename__ = "booth_devices"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    label: Mapped[str] = mapped_column(String(64), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    enrolled_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    enrolled_by: Mapped[str] = mapped_column(String(128), nullable=False)
    last_seen_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    #: A test device (migration 0034): the simulations' own kiosk, a commissioning tablet.
    is_test: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))


class PrevisitRecord(Base):
    """The pre-visit row: one per person per appointment, plain readable columns (migration 0008;
    docs/contracts/onprem-v1.md section 3.1). The owner's service reads it with SQL. Kept, never
    cleaned automatically. ``red`` is latched by a trigger; ``updated_at`` is set by the same trigger."""

    __tablename__ = "previsit_record"
    __table_args__ = (
        UniqueConstraint("tc", "appointment_id", name="previsit_one_per_appointment"),
        Index("previsit_by_person_day", "tc", "visit_date"),
        Index("previsit_by_day", "visit_date", "department_code"),
        Index("previsit_by_patient_day", "patient_number", "visit_date"),
        # Migration 0031: the admin search finds a row by its session id or appointment id.
        Index("search_record_session", "session_id"),
        Index("search_record_appointment", "appointment_id"),
    )
    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    tc: Mapped[str] = mapped_column(Text, nullable=False)
    appointment_id: Mapped[str] = mapped_column(Text, nullable=False)
    identifiers: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, server_default=text("'{}'::jsonb")
    )
    visit_date: Mapped[date] = mapped_column(Date, nullable=False)
    appointment_time: Mapped[time | None] = mapped_column(Time)
    department: Mapped[str | None] = mapped_column(Text)
    department_code: Mapped[str | None] = mapped_column(Text)
    doctor: Mapped[str | None] = mapped_column(Text)
    previous_context: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    previous_context_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'empty'"))
    revision: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    session_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    content_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    html: Mapped[str | None] = mapped_column(Text)
    patient_story: Mapped[str | None] = mapped_column(Text)
    patient_story_approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    red: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    red_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    #: Migration 0027: ``red`` or ``non_red``; a trigger makes it ``red`` with ``red`` and latches it.
    clinical_severity: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'non_red'"))
    research_refs: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    #: An acceptance test patient's row (migration 0017): never real data, statistics or research.
    is_test: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default=text("false"))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    written_on: Mapped[date | None] = mapped_column(Date)
    written_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    #: Migration 0022 (RB-63): ``complete`` or ``incomplete`` (NULL: written before the flag existed), and
    #: where a stopped pre-visit ended (reason, screen, item, minute, questions asked and answered).
    completion: Mapped[str | None] = mapped_column(Text)
    stopped_at: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    #: Migration 0028 (the query API, contract section 17): the hospital's patient number, the doctor's
    #: staff code and the branch (şube) code as the appointment service sent them, and when a query found
    #: the appointment gone from the service's answer (cancelled; cleared when it is back).
    patient_number: Mapped[str | None] = mapped_column(Text)
    doctor_code: Mapped[str | None] = mapped_column(Text)
    branch_code: Mapped[str | None] = mapped_column(Text)
    link_cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class PrevisitRevision(Base):
    """Append-only full snapshot of the pre-visit content, one per write (section 3.2)."""

    __tablename__ = "previsit_revision"
    previsit_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("previsit_record.id"), primary_key=True
    )
    revision: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    change_kind: Mapped[str] = mapped_column(Text, nullable=False)
    changed_parts: Mapped[list[str]] = mapped_column(ARRAY(Text), nullable=False, server_default=text("'{}'"))
    content_json: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    html: Mapped[str] = mapped_column(Text, nullable=False)
    patient_story: Mapped[str | None] = mapped_column(Text)
    red: Mapped[bool] = mapped_column(Boolean, nullable=False)
    content_sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    written_on: Mapped[date] = mapped_column(Date, nullable=False)
    written_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    #: Migration 0022 (RB-63): the completion of the content this revision holds.
    completion: Mapped[str | None] = mapped_column(Text)


class PurgedEvent(Base):
    """The hash skeleton of an event a test-data purge deleted (migration 0035): what a checkpoint digest
    over the events still needs. No payload."""

    __tablename__ = "purged_event"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    hash: Mapped[str] = mapped_column(String(64), nullable=False)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class PurgedRevision(Base):
    """The digest skeleton of a pre-visit revision a test-data purge deleted (migration 0035)."""

    __tablename__ = "purged_revision"
    previsit_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, primary_key=True)
    content_sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    written_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class LookupTicket(Base):
    """One appointment lookup result, short-lived (section 3.3). ``onvizit_sweep_lookup_tickets()`` removes
    the expired ones."""

    __tablename__ = "lookup_ticket"
    __table_args__ = (Index("lookup_ticket_expiry", "expires_at"),)
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    kiosk_id: Mapped[str] = mapped_column(Text, nullable=False)
    tc: Mapped[str] = mapped_column(Text, nullable=False)
    result: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ContextQuestion(Base):
    """One question planned from a pre-visit row's previous-visit context (RB-46): where it is grounded
    (offsets and a hash), its text, where it stands and the confirmed answer. Deleted with its row by the
    erasure procedure."""

    __tablename__ = "context_question"
    __table_args__ = (
        UniqueConstraint("session_id", "question_id", name="context_question_one_per_session"),
        Index("ix_context_question_session", "session_id", "seq"),
        Index("ix_context_question_previsit", "previsit_id"),
    )
    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    previsit_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("previsit_record.id"), nullable=False
    )
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    question_id: Mapped[str] = mapped_column(String(16), nullable=False)
    parent_id: Mapped[str | None] = mapped_column(String(16))
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    step: Mapped[str] = mapped_column(String(16), nullable=False)
    wording: Mapped[str] = mapped_column(String(16), nullable=False)
    answer_type: Mapped[str] = mapped_column(String(16), nullable=False)
    span_start: Mapped[int] = mapped_column(Integer, nullable=False)
    span_end: Mapped[int] = mapped_column(Integer, nullable=False)
    spans: Mapped[list[Any]] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    span_sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    context_sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    question_text: Mapped[str] = mapped_column(Text, nullable=False)
    text_sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    state: Mapped[str] = mapped_column(String(16), nullable=False, server_default=text("'planned'"))
    status: Mapped[str | None] = mapped_column(String(24))
    answer_text: Mapped[str | None] = mapped_column(Text)
    why_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    run_id: Mapped[str | None] = mapped_column(String(64))
    validator: Mapped[str] = mapped_column(String(64), nullable=False)
    frames_version: Mapped[str] = mapped_column(String(64), nullable=False)
    planned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    asked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class RuntimeSetting(Base):
    """One changed runtime setting (``settings_registry``). A key with no row has its default. No secrets."""

    __tablename__ = "runtime_settings"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[Any] = mapped_column(JSONB, nullable=False)
    # The number of the change that wrote this value; one counter for the whole table.
    version: Mapped[int] = mapped_column(BigInteger, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_by: Mapped[str] = mapped_column(String(128), nullable=False)


class RuntimeSettingChange(Base):
    """Write-once history of ``runtime_settings``: one row per change, numbered without gaps."""

    __tablename__ = "runtime_settings_history"
    version: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=False)
    key: Mapped[str] = mapped_column(String(64), nullable=False)
    old_value: Mapped[Any] = mapped_column(JSONB, nullable=False)
    new_value: Mapped[Any] = mapped_column(JSONB, nullable=False)
    forced: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    changed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    changed_by: Mapped[str] = mapped_column(String(128), nullable=False)


class IcdTableVersion(Base):
    """One ICD table set imported from the admin panel (``icd_admin``). No patient data."""

    __tablename__ = "icd_table_versions"
    seq: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_by: Mapped[str] = mapped_column(String(128), nullable=False)
    # The version this one was built on ("builtin" or "v<seq>"); None for a first ICD-11 list.
    base: Mapped[str | None] = mapped_column(String(40), nullable=True)
    changed: Mapped[str] = mapped_column(String(8), nullable=False)  # icd10 | icd11 | map
    manifest_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    # Row counts, editions, map coverage and the source statement of every part; never a title.
    summary: Mapped[Any] = mapped_column(JSONB, nullable=False)


class IcdTableFile(Base):
    """One file of an imported table set: a table, the manifest, or what travels with them."""

    __tablename__ = "icd_table_files"
    version_seq: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("icd_table_versions.seq", ondelete="CASCADE"), primary_key=True
    )
    name: Mapped[str] = mapped_column(String(64), primary_key=True)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    content: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)


class IcdTableActivation(Base):
    """Write-once: which table version was made active, when and by whom. The last row is in use."""

    __tablename__ = "icd_table_activations"
    seq: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    version: Mapped[str] = mapped_column(String(40), nullable=False)
    reason: Mapped[str] = mapped_column(String(16), nullable=False)  # activate | rollback
    activated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    activated_by: Mapped[str] = mapped_column(String(128), nullable=False)


class DepartmentFormImport(Base):
    """One department-forms export uploaded in the admin panel (``forms_admin``): never the file."""

    __tablename__ = "department_form_imports"
    seq: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_by: Mapped[str] = mapped_column(String(128), nullable=False)
    source_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    # The general form's field key -> selector map (the same on every department's page).
    general_selectors: Mapped[Any] = mapped_column(JSONB, nullable=False)
    summary: Mapped[Any] = mapped_column(JSONB, nullable=False)


class DepartmentFormVersion(Base):
    """One department's neutral field map and its filler's selector map. No patient data."""

    __tablename__ = "department_form_versions"
    seq: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    import_seq: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("department_form_imports.seq"), nullable=False
    )
    service_code: Mapped[str] = mapped_column(String(8), nullable=False)
    version: Mapped[str] = mapped_column(String(48), nullable=False, unique=True)
    form_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    field_map: Mapped[Any] = mapped_column(JSONB, nullable=False)
    selectors: Mapped[Any] = mapped_column(JSONB, nullable=False)
    summary: Mapped[Any] = mapped_column(JSONB, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_by: Mapped[str] = mapped_column(String(128), nullable=False)


class DepartmentFormActivation(Base):
    """Write-once: which form version a service code uses (the last row per code; None: the general)."""

    __tablename__ = "department_form_activations"
    seq: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    service_code: Mapped[str] = mapped_column(String(8), nullable=False)
    version: Mapped[str | None] = mapped_column(
        String(48), ForeignKey("department_form_versions.version"), nullable=True
    )
    reason: Mapped[str] = mapped_column(String(16), nullable=False)  # activate | rollback | deactivate
    activated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    activated_by: Mapped[str] = mapped_column(String(128), nullable=False)


class DepartmentFormRoute(Base):
    """A service code and the question pack its patients are interviewed with (editable)."""

    __tablename__ = "department_form_routes"
    service_code: Mapped[str] = mapped_column(String(8), primary_key=True)
    service_name: Mapped[str] = mapped_column(String(160), nullable=False)
    department: Mapped[str] = mapped_column(String(48), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_by: Mapped[str] = mapped_column(String(128), nullable=False)
    # The appointment service's numeric id of the department (no leading zeros), from its department list.
    service_id: Mapped[str | None] = mapped_column(String(16), nullable=True)
    # The service code of the imported form this department uses, when it is not its own code.
    form_code: Mapped[str | None] = mapped_column(String(8), nullable=True)


class DepartmentServiceImport(Base):
    """One import of the appointment service's department list (``onvizitctl department-route import``):
    counts and department codes and names, never the file."""

    __tablename__ = "department_service_imports"
    seq: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_by: Mapped[str] = mapped_column(String(128), nullable=False)
    source_sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    summary: Mapped[Any] = mapped_column(JSONB, nullable=False)


class DepartmentRouteAlias(Base):
    """A code or name the appointment service sends, and the question pack it is routed to (editable)."""

    __tablename__ = "department_route_aliases"
    match_key: Mapped[str] = mapped_column(String(160), primary_key=True)
    label: Mapped[str] = mapped_column(String(160), nullable=False)
    department: Mapped[str] = mapped_column(String(48), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_by: Mapped[str] = mapped_column(String(128), nullable=False)
    #: ``admin`` (the panel or onvizitctl) or ``auto`` (department discovery, reversible in the panel).
    source: Mapped[str] = mapped_column(String(8), nullable=False, default="admin")


class DepartmentDiscovered(Base):
    """A department the appointment service named in a lookup's answer: its code and name only, never a
    patient's data (department_discovery)."""

    __tablename__ = "department_discovered"
    match_key: Mapped[str] = mapped_column(String(160), primary_key=True)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    first_seen: Mapped[date] = mapped_column(Date, nullable=False)
    last_seen: Mapped[date] = mapped_column(Date, nullable=False)
    count: Mapped[int] = mapped_column(Integer, nullable=False)
    suggested: Mapped[str | None] = mapped_column(String(48))
    suggestion: Mapped[str] = mapped_column(String(8), nullable=False)
    state: Mapped[str] = mapped_column(String(8), nullable=False)


class DepartmentRouteMiss(Base):
    """How often, per day, a department that matched nothing reached the general pack (no patient data)."""

    __tablename__ = "department_route_misses"
    match_key: Mapped[str] = mapped_column(String(160), primary_key=True)
    seen_on: Mapped[date] = mapped_column(Date, primary_key=True)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    count: Mapped[int] = mapped_column(Integer, nullable=False)


class QuestionOverlayDraft(Base):
    """A wording typed in the admin panel for one text of one department in one language. Never shown or
    spoken to a patient; it becomes active only through a ``question_overlay_signoff`` approval."""

    __tablename__ = "question_overlay_draft"
    __table_args__ = (
        UniqueConstraint("department", "language", "item_key", name="uq_question_overlay_draft"),
    )
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    department: Mapped[str] = mapped_column(String(64), nullable=False)
    language: Mapped[str] = mapped_column(String(8), nullable=False)
    item_key: Mapped[str] = mapped_column(String(160), nullable=False)
    # Hash of the signed pack text the draft replaces: a re-signed pack makes the draft stale.
    signed_text_sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    text_sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    author_sub: Mapped[str] = mapped_column(String(128), nullable=False)
    author_role: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class QuestionOverlaySignoff(Base):
    """Write-once: one row per approval of a wording (the exact text and hashes, by role) and one per
    rollback to the previous signed wording (its text; none: the signed pack text). The active wording of a
    text is the text of its last row, when it has one."""

    __tablename__ = "question_overlay_signoff"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    department: Mapped[str] = mapped_column(String(64), nullable=False)
    language: Mapped[str] = mapped_column(String(8), nullable=False)
    item_key: Mapped[str] = mapped_column(String(160), nullable=False)
    action: Mapped[str] = mapped_column(String(16), nullable=False)
    signed_text_sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    text: Mapped[str | None] = mapped_column(Text)
    text_sha256: Mapped[str | None] = mapped_column(CHAR(64))
    # The clip key of the approved wording (hash of its spoken form).
    clip_sha256: Mapped[str | None] = mapped_column(CHAR(64))
    author_sub: Mapped[str | None] = mapped_column(String(128))
    author_role: Mapped[str | None] = mapped_column(String(64))
    approver_sub: Mapped[str] = mapped_column(String(128), nullable=False)
    approver_role: Mapped[str] = mapped_column(String(64), nullable=False)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class StructureDraft(Base):
    """The one draft structure revision of a department (``onvizit_protocols.revision``): questions and
    follow-ups switched off, follow-up conditions changed. Never reaches a patient until signed."""

    __tablename__ = "structure_draft"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    department: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    base_pack_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    changes: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    revision_sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    author_sub: Mapped[str] = mapped_column(String(128), nullable=False)
    author_role: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class StructureSignoff(Base):
    """Write-once: a signed structure revision of a department, or a rollback to the previous one. The last
    row of a department is the change set it runs on (``changes``; empty: the signed pack)."""

    __tablename__ = "structure_signoff"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    department: Mapped[str] = mapped_column(String(64), nullable=False)
    action: Mapped[str] = mapped_column(String(16), nullable=False)
    base_pack_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    changes: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    approved_sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    #: The hash of the department pack as compiled with ``changes`` (what sessions record from then on).
    pack_hash: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    replaced_sha256: Mapped[str | None] = mapped_column(CHAR(64))
    author_sub: Mapped[str | None] = mapped_column(String(128))
    author_role: Mapped[str | None] = mapped_column(String(64))
    signer_sub: Mapped[str] = mapped_column(String(128), nullable=False)
    signer_role: Mapped[str] = mapped_column(String(64), nullable=False)
    decided_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class ClipKit(Base):
    """Write-once: an exported clip request or an imported media delta. Ids, counts and hashes only."""

    __tablename__ = "clip_kit"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    direction: Mapped[str] = mapped_column(String(8), nullable=False)
    file_sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    request_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    lines: Mapped[int] = mapped_column(Integer, nullable=False)
    accepted: Mapped[int] = mapped_column(Integer, nullable=False)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    actor_sub: Mapped[str] = mapped_column(String(128), nullable=False)
    actor_role: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class MediaQuote(Base):
    """A quoted regeneration waiting for the admin's confirmation. Ids and hashes only, no wording."""

    __tablename__ = "media_quote"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    token_sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False, unique=True)
    kind: Mapped[str] = mapped_column(String(8), nullable=False)
    provider: Mapped[str] = mapped_column(String(16), nullable=False)
    paid: Mapped[bool] = mapped_column(Boolean, nullable=False)
    items: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    item_count: Mapped[int] = mapped_column(Integer, nullable=False)
    characters: Mapped[int] = mapped_column(Integer, nullable=False)
    requested_by: Mapped[str] = mapped_column(String(128), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Owner decision 110: the quality quoted, and whether it re-renders existing media higher.
    quality: Mapped[str | None] = mapped_column(String(16))
    upgrade: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class MediaJob(Base):
    """One background regeneration. ``items`` lists what to render by key and hash, with each item's
    outcome; never wording."""

    __tablename__ = "media_job"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    kind: Mapped[str] = mapped_column(String(8), nullable=False)
    provider: Mapped[str] = mapped_column(String(16), nullable=False)
    paid: Mapped[bool] = mapped_column(Boolean, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    failure_reason: Mapped[str | None] = mapped_column(String(32))
    items: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    item_count: Mapped[int] = mapped_column(Integer, nullable=False)
    done_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    failed_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    characters: Mapped[int] = mapped_column(Integer, nullable=False)
    requested_by: Mapped[str] = mapped_column(String(128), nullable=False)
    requested_role: Mapped[str] = mapped_column(String(64), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    quality: Mapped[str | None] = mapped_column(String(16))
    upgrade: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class MediaAsset(Base):
    """What a regeneration rendered on this pod, keyed by the clip key of the text it was rendered from."""

    __tablename__ = "media_asset"
    kind: Mapped[str] = mapped_column(String(8), primary_key=True)
    clip_sha256: Mapped[str] = mapped_column(CHAR(64), primary_key=True)
    language: Mapped[str] = mapped_column(String(8), nullable=False)
    provider: Mapped[str] = mapped_column(String(16), nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
    bytes: Mapped[int] = mapped_column(Integer, nullable=False)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    job_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("media_job.id"), nullable=False)
    rendered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # Owner decision 110 (migration 0018): the quality it was made at, its master (``{object_key,
    # sha256, format, ...}``) and the audio hash (voice: of the playback copy; video: of the clip it was
    # lip-synced to). Null for rows from before.
    quality: Mapped[str | None] = mapped_column(String(16))
    master: Mapped[dict[str, Any] | None] = mapped_column(JSONB)
    audio_sha256: Mapped[str | None] = mapped_column(CHAR(64))


class RuntimeSecret(Base):
    """A secret set from the admin panel (contract section 9). Only sealed; never returned or logged."""

    __tablename__ = "runtime_secret"
    name: Mapped[str] = mapped_column(String(64), primary_key=True)
    sealed: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(16), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_by: Mapped[str] = mapped_column(String(128), nullable=False)


class PromptVersion(Base):
    """A prompt version made in the admin panel: a draft, the active one or a retired one."""

    __tablename__ = "prompt_version"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    prompt_id: Mapped[str] = mapped_column(String(64), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    body: Mapped[str] = mapped_column(Text, nullable=False)
    body_sha256: Mapped[str] = mapped_column(CHAR(64), nullable=False)
    note: Mapped[str] = mapped_column(String(200), nullable=False, default="")
    status: Mapped[str] = mapped_column(String(8), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    created_by: Mapped[str] = mapped_column(String(128), nullable=False)
    activated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    activated_by: Mapped[str | None] = mapped_column(String(128))


class AcceptancePatient(Base):
    """A go-live test identity with one same-day appointment (migration 0017, owner decision 99)."""

    __tablename__ = "acceptance_patient"
    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    label: Mapped[str] = mapped_column(String(32), nullable=False, unique=True)
    tc: Mapped[str] = mapped_column(String(11), nullable=False, unique=True)
    first_name: Mapped[str] = mapped_column(String(64), nullable=False)
    last_name: Mapped[str] = mapped_column(String(64), nullable=False)
    sex: Mapped[str | None] = mapped_column(String(1))
    age_years: Mapped[int | None] = mapped_column(Integer)
    department_code: Mapped[str] = mapped_column(String(64), nullable=False)
    department_name: Mapped[str] = mapped_column(String(128), nullable=False)
    doctor_name: Mapped[str] = mapped_column(String(128), nullable=False)
    appointment_time: Mapped[time | None] = mapped_column(Time)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    updated_by: Mapped[str] = mapped_column(String(128), nullable=False)


class EvalRun(Base):
    """One lane of one ``onvizitctl eval`` run (migration 0018, RB-40): names and numbers only."""

    __tablename__ = "eval_run"
    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    lane: Mapped[str] = mapped_column(String(32), nullable=False)
    passed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    metrics: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    telemetry: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False)
    ran_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class ConversationTrace(Base):
    """One booth session's anonymised trace (migration 0020, RB-50): a random id and no link to the visit.
    ``group_hash`` and ``opened_at`` find it again while the session is live and are cleared after."""

    __tablename__ = "conversation_trace"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    group_hash: Mapped[str | None] = mapped_column(CHAR(64), unique=True)
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    cursor: Mapped[dict[str, Any] | None] = mapped_column(JSONB(none_as_null=True))
    started_on: Mapped[date] = mapped_column(Date, nullable=False)
    department: Mapped[str | None] = mapped_column(String(64))
    language: Mapped[str] = mapped_column(String(8), nullable=False, default="tr")
    red: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    closed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    end_reason: Mapped[str | None] = mapped_column(String(32))
    questions: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    replies: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    unread: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    reasks: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    premise_denials: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    side_questions: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    model_calls: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    model_errors: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class ConversationTraceEvent(Base):
    """One event of a trace (append-only): de-identified text only, times relative to the trace's start."""

    __tablename__ = "conversation_trace_event"
    trace_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("conversation_trace.id", ondelete="CASCADE"), primary_key=True
    )
    seq: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    t_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    item_id: Mapped[str | None] = mapped_column(String(64))
    wording_id: Mapped[str | None] = mapped_column(String(64))
    speaker: Mapped[str | None] = mapped_column(String(8))
    data: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)


class LineReport(Base):
    """A problem reported with a line at the booth (migrations 0021, 0029, RB-57): the line, never who."""

    __tablename__ = "line_report"
    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True)
    trace_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("conversation_trace.id", ondelete="SET NULL")
    )
    reported_on: Mapped[date] = mapped_column(Date, nullable=False)
    category: Mapped[str] = mapped_column(String(16), nullable=False)
    department: Mapped[str | None] = mapped_column(String(64))
    item_id: Mapped[str | None] = mapped_column(String(64))
    wording_id: Mapped[str | None] = mapped_column(String(64))
    clip_id: Mapped[str | None] = mapped_column(String(64))
    live: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    speaker: Mapped[str | None] = mapped_column(String(8))
    language: Mapped[str] = mapped_column(String(8), nullable=False)
    note: Mapped[str | None] = mapped_column(Text)
    handled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    handled_by: Mapped[str | None] = mapped_column(String(128))
    # Migration 0029: the full time, the booth screen and build, the pack's hash and the line's key.
    reported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    screen: Mapped[str | None] = mapped_column(String(32))
    app_version: Mapped[str | None] = mapped_column(String(64))
    kit_version: Mapped[str | None] = mapped_column(String(64))
    line_key: Mapped[str] = mapped_column(String(32), nullable=False)


class ResearchReading(Base):
    """How far a research record's story was read aloud (migration 0022, RB-63/RB-65): the research id
    only, no session and no visit; deleted with its record."""

    __tablename__ = "research_reading"
    research_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("research_records.research_id", ondelete="CASCADE"), primary_key=True
    )
    read_on: Mapped[date] = mapped_column(Date, nullable=False)
    department: Mapped[str | None] = mapped_column(String(64))
    language: Mapped[str] = mapped_column(String(8), nullable=False, server_default=text("'tr'"))
    sentences_total: Mapped[int] = mapped_column(Integer, nullable=False)
    words_total: Mapped[int] = mapped_column(Integer, nullable=False)
    sentences_read: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    words_read: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    completion: Mapped[str] = mapped_column(Text, nullable=False, server_default=text("'incomplete'"))
    stopped_at_word: Mapped[int | None] = mapped_column(Integer)


class ReadalongEvent(Base):
    """One reading of one spoken line by a research participant (migration 0033): the research id only,
    no session; deleted with its record (withdrawal, retention)."""

    __tablename__ = "readalong_events"
    seq: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    research_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("research_records.research_id", ondelete="CASCADE"), nullable=False
    )
    recorded_on: Mapped[date] = mapped_column(Date, nullable=False)
    language: Mapped[str] = mapped_column(String(8), nullable=False)
    consent_terms_version: Mapped[str | None] = mapped_column(String(64))
    consent_text_sha256: Mapped[str | None] = mapped_column(String(64))
    screen: Mapped[str] = mapped_column(String(16), nullable=False)
    wording_id: Mapped[str | None] = mapped_column(String(64))
    text_sha256: Mapped[str | None] = mapped_column(String(64))
    alignment_source: Mapped[str] = mapped_column(String(12), nullable=False)
    text_chars: Mapped[int] = mapped_column(Integer, nullable=False)
    sentences: Mapped[int] = mapped_column(Integer, nullable=False)
    duration_ms: Mapped[int | None] = mapped_column(Integer)
    started_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    ended_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    played_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    completed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    pauses: Mapped[int] = mapped_column(Integer, nullable=False)
    pause_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    replays: Mapped[int] = mapped_column(Integer, nullable=False)
    #: Sentence indexes the patient tapped to hear again from there, in order.
    from_here: Mapped[list[int]] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))
    scrolled_ahead: Mapped[bool] = mapped_column(Boolean, nullable=False)
    rate: Mapped[float | None] = mapped_column(Float)
    #: ``[[kind, t_ms, sentence|null], …]``: play, pause, resume, replay, from_here, scroll_ahead, end.
    events: Mapped[list[list[Any]]] = mapped_column(JSONB, nullable=False, server_default=text("'[]'::jsonb"))


class ResearchWordTiming(Base):
    """Word times of one recorded sentence of a research record (migration 0022, RB-64)."""

    __tablename__ = "research_word_timing"
    research_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("research_records.research_id", ondelete="CASCADE"), primary_key=True
    )
    n: Mapped[int] = mapped_column(Integer, primary_key=True)
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    duration_ms: Mapped[int] = mapped_column(Integer, nullable=False)
    words_total: Mapped[int] = mapped_column(Integer, nullable=False)
    words_read: Mapped[int] = mapped_column(Integer, nullable=False)
    #: ``[{"word_index", "start_ms", "end_ms"}]``, the word index within the sentence.
    words: Mapped[list[dict[str, int]]] = mapped_column(
        JSONB, nullable=False, server_default=text("'[]'::jsonb")
    )


class ExplorerSavedQuery(Base):
    """An admin's saved query of the SQL explorer (migration 0030): a name and the text, by account."""

    __tablename__ = "explorer_saved_query"
    __table_args__ = (UniqueConstraint("owner_sub", "name", name="explorer_saved_query_one_name"),)
    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    owner_sub: Mapped[str] = mapped_column(String(128), nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    sql: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class MetricRollup(Base):
    """One minute of one monitoring series (migration 0027): counts and durations only."""

    __tablename__ = "metric_rollup"
    metric: Mapped[str] = mapped_column(String(32), primary_key=True)
    bucket: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    series: Mapped[str] = mapped_column(String(96), primary_key=True)
    n: Mapped[int] = mapped_column(BigInteger, nullable=False, server_default=text("0"))
    total: Mapped[float] = mapped_column(Float, nullable=False, server_default=text("0"))
    hist: Mapped[list[int] | None] = mapped_column(ARRAY(Integer))


class EndpointCall(Base):
    """One recent call of an endpoint (migration 0027): names, numbers and shapes, never a value."""

    __tablename__ = "endpoint_call"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    service: Mapped[str] = mapped_column(String(16), nullable=False)
    endpoint: Mapped[str] = mapped_column(String(32), nullable=False)
    method: Mapped[str | None] = mapped_column(String(8))
    route: Mapped[str] = mapped_column(String(96), nullable=False)
    query: Mapped[str | None] = mapped_column(String(256))
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    ok: Mapped[bool] = mapped_column(Boolean, nullable=False)
    ms: Mapped[int] = mapped_column(Integer, nullable=False)
    bytes: Mapped[int | None] = mapped_column(Integer)
    retries: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default=text("0"))
    caller: Mapped[str | None] = mapped_column(String(48))
    error_code: Mapped[str | None] = mapped_column(String(48))
    error_shape: Mapped[Any] = mapped_column(JSONB)
    request_shape: Mapped[Any] = mapped_column(JSONB)


class KioskError(Base):
    """An error a booth met (migration 0034): the reference code, the kiosk, the time, the class, the
    endpoint template and the correlation id. No T.C. number, no answer, no patient text."""

    __tablename__ = "kiosk_error"
    __table_args__ = (UniqueConstraint("kiosk", "day", "reference", name="kiosk_error_reference_per_day"),)
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    reference: Mapped[str] = mapped_column(String(8), nullable=False)
    day: Mapped[date] = mapped_column(Date, nullable=False)
    at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    kiosk: Mapped[str] = mapped_column(String(128), nullable=False)
    kiosk_label: Mapped[str] = mapped_column(String(64), nullable=False)
    error_class: Mapped[str] = mapped_column(String(16), nullable=False)
    endpoint: Mapped[str] = mapped_column(String(160), nullable=False)
    method: Mapped[str] = mapped_column(String(8), nullable=False)
    code: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[int] = mapped_column(Integer, nullable=False)
    correlation_id: Mapped[str] = mapped_column(String(64), nullable=False)
    source: Mapped[str] = mapped_column(String(8), nullable=False)


class EndpointHourly(Base):
    """Calls of one endpoint in one clock hour by one process run (migration 0026a): counts only."""

    __tablename__ = "endpoint_hourly"
    endpoint: Mapped[str] = mapped_column(String(48), primary_key=True)
    hour: Mapped[datetime] = mapped_column(DateTime(timezone=True), primary_key=True)
    boot: Mapped[str] = mapped_column(String(32), primary_key=True)
    ok: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    bad: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    client_error: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))
    disabled: Mapped[int] = mapped_column(Integer, nullable=False, server_default=text("0"))


class EndpointState(Base):
    """An endpoint's last success, last error and outage start, kept across restarts (migration 0026a)."""

    __tablename__ = "endpoint_state"
    endpoint: Mapped[str] = mapped_column(String(48), primary_key=True)
    last_success_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error_code: Mapped[str | None] = mapped_column(String(16))
    down_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    down_code: Mapped[str | None] = mapped_column(String(16))
    first_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class EndpointIncident(Base):
    """An endpoint failing for more than five minutes, from its start to the next success (0026a)."""

    __tablename__ = "endpoint_incident"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    endpoint: Mapped[str] = mapped_column(String(48), nullable=False)
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    code: Mapped[str | None] = mapped_column(String(16))


class AcceptanceRun(Base):
    """One ``onvizitctl acceptance`` or ``drill`` run (migration 0034): names, codes and times only."""

    __tablename__ = "acceptance_run"
    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, server_default=text("gen_random_uuid()")
    )
    kind: Mapped[str] = mapped_column(String(16), nullable=False)
    kit: Mapped[str] = mapped_column(String(64), nullable=False, server_default=text("''"))
    phase: Mapped[str] = mapped_column(String(16), nullable=False, server_default=text("''"))
    passed: Mapped[bool] = mapped_column(Boolean, nullable=False)
    rows: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
