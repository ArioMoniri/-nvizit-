"""Question catalogue (RB-45): wording overlays edited in the admin panel and media regeneration.

``question_overlay_draft`` holds a wording somebody typed in the panel for one text of one department in
one language. A draft is never shown or spoken to a patient. ``question_overlay_signoff`` is write-once:
one row per approval (the exact text and its hashes, by role) and one per rollback to the signed pack
text; the active wording of a text is its last row, when that row is an approval. ``media_quote`` holds
the confirm token of a quoted regeneration, ``media_job`` the background job and ``media_asset`` what a
job rendered (hashes and sizes). No table holds a secret or any patient data; a quote, a job and an asset
hold ids and hashes, never wording. All additive and self-contained: no existing table changes.

Revision ID: 0014_question_catalogue
Revises: 0013_context_questions
Create Date: 2026-12-19
"""

from alembic import op

revision = "0014_question_catalogue"
down_revision = "0013_context_questions"
branch_labels = None
depends_on = None

DDL = (
    """
CREATE TABLE question_overlay_draft (
    id uuid PRIMARY KEY,
    department varchar(64) NOT NULL,
    language varchar(8) NOT NULL,
    item_key varchar(160) NOT NULL,
    signed_text_sha256 char(64) NOT NULL,
    text text NOT NULL CHECK (char_length(text) BETWEEN 1 AND 600),
    text_sha256 char(64) NOT NULL,
    author_sub varchar(128) NOT NULL,
    author_role varchar(64) NOT NULL,
    created_at timestamptz NOT NULL,
    updated_at timestamptz NOT NULL,
    CONSTRAINT uq_question_overlay_draft UNIQUE (department, language, item_key)
)
""",
    """
CREATE TABLE question_overlay_signoff (
    id bigserial PRIMARY KEY,
    department varchar(64) NOT NULL,
    language varchar(8) NOT NULL,
    item_key varchar(160) NOT NULL,
    action varchar(16) NOT NULL CHECK (action IN ('approve', 'rollback')),
    signed_text_sha256 char(64) NOT NULL,
    text text CHECK (text IS NULL OR char_length(text) BETWEEN 1 AND 600),
    text_sha256 char(64),
    clip_sha256 char(64),
    author_sub varchar(128),
    author_role varchar(64),
    approver_sub varchar(128) NOT NULL,
    approver_role varchar(64) NOT NULL,
    decided_at timestamptz NOT NULL,
    CONSTRAINT ck_question_overlay_signoff_text CHECK (
        (action = 'approve') = (text IS NOT NULL AND text_sha256 IS NOT NULL AND clip_sha256 IS NOT NULL)
    )
)
""",
    "CREATE INDEX ix_question_overlay_signoff_key"
    " ON question_overlay_signoff (department, language, item_key, id)",
    # onvizit_forbid_mutation() is the write-once guard of revision 0007.
    "CREATE TRIGGER question_overlay_signoff_append_only BEFORE UPDATE OR DELETE ON question_overlay_signoff"
    " FOR EACH ROW EXECUTE FUNCTION onvizit_forbid_mutation()",
    "CREATE TRIGGER question_overlay_signoff_no_truncate BEFORE TRUNCATE ON question_overlay_signoff"
    " FOR EACH STATEMENT EXECUTE FUNCTION onvizit_forbid_mutation()",
    """
CREATE TABLE media_quote (
    id uuid PRIMARY KEY,
    token_sha256 char(64) NOT NULL UNIQUE,
    kind varchar(8) NOT NULL CHECK (kind IN ('voice', 'video')),
    provider varchar(16) NOT NULL CHECK (provider IN ('cloud', 'on_prem')),
    paid boolean NOT NULL,
    items jsonb NOT NULL,
    item_count integer NOT NULL CHECK (item_count > 0),
    characters integer NOT NULL CHECK (characters >= 0),
    requested_by varchar(128) NOT NULL,
    created_at timestamptz NOT NULL,
    expires_at timestamptz NOT NULL,
    used_at timestamptz
)
""",
    """
CREATE TABLE media_job (
    id uuid PRIMARY KEY,
    kind varchar(8) NOT NULL CHECK (kind IN ('voice', 'video')),
    provider varchar(16) NOT NULL CHECK (provider IN ('cloud', 'on_prem')),
    paid boolean NOT NULL,
    status varchar(16) NOT NULL CHECK (status IN ('queued', 'running', 'done', 'failed')),
    failure_reason varchar(32),
    items jsonb NOT NULL,
    item_count integer NOT NULL CHECK (item_count > 0),
    done_count integer NOT NULL DEFAULT 0,
    failed_count integer NOT NULL DEFAULT 0,
    characters integer NOT NULL CHECK (characters >= 0),
    requested_by varchar(128) NOT NULL,
    requested_role varchar(64) NOT NULL,
    created_at timestamptz NOT NULL,
    started_at timestamptz,
    finished_at timestamptz,
    CONSTRAINT ck_media_job_failure CHECK ((status = 'failed') = (failure_reason IS NOT NULL))
)
""",
    "CREATE INDEX ix_media_job_created ON media_job (created_at DESC)",
    """
CREATE TABLE media_asset (
    kind varchar(8) NOT NULL CHECK (kind IN ('voice', 'video')),
    clip_sha256 char(64) NOT NULL,
    language varchar(8) NOT NULL,
    provider varchar(16) NOT NULL CHECK (provider IN ('cloud', 'on_prem')),
    fingerprint varchar(64) NOT NULL,
    bytes integer NOT NULL CHECK (bytes > 0),
    duration_ms integer CHECK (duration_ms IS NULL OR duration_ms > 0),
    job_id uuid NOT NULL REFERENCES media_job (id),
    rendered_at timestamptz NOT NULL,
    PRIMARY KEY (kind, clip_sha256)
)
""",
)
TABLES = ("media_asset", "media_job", "media_quote", "question_overlay_signoff", "question_overlay_draft")


def upgrade() -> None:
    for statement in DDL:
        op.execute(statement)


def downgrade() -> None:
    for table in TABLES:
        op.execute(f"DROP TABLE IF EXISTS {table}")
