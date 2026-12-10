"""Initial schema: event store, projections, PII vault, consent ledger, MEDLOG, audit, signatures.

Revision ID: 0001
Revises:
Create Date: 2026-12-10
"""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None

APPEND_ONLY = (
    "events",
    "consent_ledger",
    "medlog",
    "audit_log",
    "pii_vault",
    "signed_documents",
    "export_grants",
    "pack_promotions",
    "recordings",
)

DDL = """
CREATE TABLE events (
    id bigserial PRIMARY KEY,
    session_id uuid NOT NULL,
    seq integer NOT NULL CHECK (seq >= 1),
    type varchar(64) NOT NULL,
    payload jsonb NOT NULL,
    at timestamptz NOT NULL,
    prev_hash char(64) NOT NULL,
    hash char(64) NOT NULL,
    CONSTRAINT uq_events_session_seq UNIQUE (session_id, seq)
);
CREATE UNIQUE INDEX uq_events_answer_idempotency
    ON events (session_id, (payload->>'item_id'), (payload->>'client_ts'))
    WHERE type = 'answer_recorded';
CREATE INDEX ix_events_type_at ON events (type, at);

CREATE TABLE session_projection (
    session_id uuid PRIMARY KEY,
    status varchar(16) NOT NULL,
    screen varchar(32) NOT NULL,
    department varchar(64),
    booked_department varchar(64),
    mode varchar(16),
    triage_level varchar(16),
    red boolean NOT NULL DEFAULT false,
    answered integer NOT NULL DEFAULT 0,
    estimated_total integer NOT NULL DEFAULT 0,
    progress_fraction double precision NOT NULL DEFAULT 0,
    finish_early boolean NOT NULL DEFAULT false,
    furthest_screen varchar(32) NOT NULL,
    identity_ref uuid,
    started_at timestamptz NOT NULL,
    last_event_at timestamptz NOT NULL,
    completed_at timestamptz,
    signed_at timestamptz,
    closed_at timestamptz,
    resume_until timestamptz NOT NULL,
    last_seq integer NOT NULL
);
CREATE INDEX ix_projection_department_started ON session_projection (department, started_at);

CREATE TABLE pii_vault (
    id uuid PRIMARY KEY,
    session_id uuid,
    kind varchar(32) NOT NULL,
    ciphertext bytea NOT NULL,
    nonce bytea NOT NULL,
    wrapped_key text NOT NULL,
    key_id varchar(128) NOT NULL,
    created_at timestamptz NOT NULL
);
CREATE INDEX ix_vault_session ON pii_vault (session_id);

CREATE TABLE consent_ledger (
    id bigserial PRIMARY KEY,
    session_id uuid NOT NULL,
    scope varchar(40) NOT NULL CHECK (scope IN
        ('health_data_processing', 'ai_processing_cross_border', 'voice_recording', 'research')),
    action varchar(16) NOT NULL CHECK (action IN ('granted', 'withdrawn')),
    terms_version varchar(64),
    text_sha256 char(64),
    actor varchar(128) NOT NULL,
    withdrawal_code_hash char(64),
    at timestamptz NOT NULL
);
CREATE INDEX ix_consent_session ON consent_ledger (session_id, scope, id);
CREATE INDEX ix_consent_code ON consent_ledger (withdrawal_code_hash) WHERE withdrawal_code_hash IS NOT NULL;

CREATE TABLE medlog (
    id bigserial PRIMARY KEY,
    run_id uuid NOT NULL,
    session_id uuid,
    stage varchar(32) NOT NULL CHECK (stage IN
        ('requested', 'responded', 'validated', 'contradicted', 'partial', 'outcome_linked')),
    lane varchar(32) NOT NULL CHECK (lane IN
        ('ranker', 'planner', 'extraction', 'summary', 'stt', 'triage')),
    model_id varchar(128) NOT NULL,
    model_version varchar(128) NOT NULL,
    input_ref varchar(128) NOT NULL,
    output_ref text,
    schema_valid boolean,
    latency_ms integer,
    created_at timestamptz NOT NULL,
    prev_hash char(64) NOT NULL,
    hash char(64) NOT NULL,
    CONSTRAINT uq_medlog_run_stage UNIQUE (run_id, stage)
);
CREATE UNIQUE INDEX uq_medlog_one_judgement ON medlog (run_id)
    WHERE stage IN ('contradicted', 'partial');
CREATE INDEX ix_medlog_lane_created ON medlog (lane, created_at);

CREATE TABLE audit_log (
    id bigserial PRIMARY KEY,
    stream varchar(32) NOT NULL CHECK (stream IN ('admin_audit.v1', 'data_access.v1')),
    actor_sub varchar(128) NOT NULL,
    actor_realm varchar(32) NOT NULL,
    action varchar(64) NOT NULL,
    target_type varchar(64) NOT NULL,
    target_id varchar(128) NOT NULL,
    details jsonb NOT NULL,
    at timestamptz NOT NULL,
    prev_hash char(64) NOT NULL,
    hash char(64) NOT NULL
);
CREATE INDEX ix_audit_stream_id ON audit_log (stream, id);

CREATE TABLE booth_cookies (
    token_hash char(64) PRIMARY KEY,
    session_id uuid NOT NULL,
    created_at timestamptz NOT NULL,
    last_seen_at timestamptz NOT NULL,
    destroyed_at timestamptz
);
CREATE INDEX ix_booth_cookies_session ON booth_cookies (session_id);

CREATE TABLE recordings (
    id uuid PRIMARY KEY,
    session_id uuid NOT NULL,
    object_key text NOT NULL,
    sha256 char(64) NOT NULL,
    document_hash char(64) NOT NULL,
    duration_ms integer NOT NULL,
    transcript_match double precision NOT NULL,
    created_at timestamptz NOT NULL
);

CREATE TABLE signed_documents (
    id uuid PRIMARY KEY,
    session_id uuid NOT NULL UNIQUE,
    document_hash char(64) NOT NULL,
    payload_sha256 char(64) NOT NULL,
    document_ref uuid NOT NULL,
    signature bytea NOT NULL,
    key_id varchar(128) NOT NULL,
    signature_image_key text NOT NULL,
    signed_at timestamptz NOT NULL
);

CREATE TABLE readback_texts (
    session_id uuid NOT NULL,
    summary_hash char(64) NOT NULL,
    text_ref uuid NOT NULL,
    run_id uuid,
    PRIMARY KEY (session_id, summary_hash)
);

CREATE TABLE export_grants (
    id uuid PRIMARY KEY,
    session_id uuid NOT NULL,
    grantee_sub varchar(128) NOT NULL,
    basis varchar(16) NOT NULL CHECK (basis IN ('four_eyes', 'break_glass')),
    action_id uuid,
    granted_at timestamptz NOT NULL,
    expires_at timestamptz NOT NULL
);
CREATE INDEX ix_export_grants_lookup ON export_grants (session_id, grantee_sub, expires_at);

CREATE TABLE model_registry (
    lane varchar(32) PRIMARY KEY,
    provider varchar(64) NOT NULL,
    endpoint text NOT NULL,
    model varchar(128) NOT NULL,
    timeout_ms integer NOT NULL CHECK (timeout_ms > 0),
    enabled boolean NOT NULL,
    updated_at timestamptz NOT NULL,
    updated_by varchar(128) NOT NULL
);

CREATE TABLE pending_actions (
    id uuid PRIMARY KEY,
    kind varchar(32) NOT NULL,
    target varchar(128) NOT NULL,
    payload jsonb NOT NULL,
    requested_by jsonb NOT NULL,
    approved_by jsonb,
    status varchar(16) NOT NULL CHECK (status IN ('pending', 'executed', 'expired')),
    created_at timestamptz NOT NULL,
    expires_at timestamptz NOT NULL,
    decided_at timestamptz
);

CREATE TABLE pack_promotions (
    id bigserial PRIMARY KEY,
    department varchar(64) NOT NULL,
    pack_hash varchar(128) NOT NULL,
    action_id uuid NOT NULL,
    promoted_at timestamptz NOT NULL
);
"""

FORBID_FUNCTION = """
CREATE FUNCTION onvizit_forbid_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'append-only table %: % is forbidden', TG_TABLE_NAME, TG_OP
        USING ERRCODE = 'insufficient_privilege';
END;
$$;
"""


def upgrade() -> None:
    for statement in DDL.split(";\n"):
        if statement.strip():
            op.execute(statement)
    op.execute(FORBID_FUNCTION)
    for table in APPEND_ONLY:
        op.execute(
            f"CREATE TRIGGER {table}_append_only BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION onvizit_forbid_mutation()"
        )
        op.execute(
            f"CREATE TRIGGER {table}_no_truncate BEFORE TRUNCATE ON {table} "
            "FOR EACH STATEMENT EXECUTE FUNCTION onvizit_forbid_mutation()"
        )


def downgrade() -> None:
    tables = (
        "pack_promotions",
        "pending_actions",
        "model_registry",
        "export_grants",
        "readback_texts",
        "signed_documents",
        "recordings",
        "booth_cookies",
        "audit_log",
        "medlog",
        "consent_ledger",
        "pii_vault",
        "session_projection",
        "events",
    )
    for table in tables:
        op.execute(f"DROP TABLE IF EXISTS {table} CASCADE")
    op.execute("DROP FUNCTION IF EXISTS onvizit_forbid_mutation()")
