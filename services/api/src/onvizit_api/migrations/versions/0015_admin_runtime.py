"""Admin panel runtime (RB-38): the write-only secrets store and the versioned prompts.

``runtime_secret`` holds one row per secret set from the admin panel (contract section 9): the value
sealed with the key file, a short fingerprint and who changed it when. A value is never returned to the
panel, logged or audited. ``prompt_version`` holds the prompt versions made in the panel (drafts, the
active one, the retired ones) for the model lanes and the video provider; at most one version of a
prompt is active, and with none active the prompt shipped with the release is used. Neither table holds
patient data. Both are additive: no existing table changes.

Revision ID: 0015_admin_runtime
Revises: 0014_question_catalogue
Create Date: 2026-12-19
"""

from alembic import op

revision = "0015_admin_runtime"
down_revision = "0014_question_catalogue"
branch_labels = None
depends_on = None

DDL = (
    """
CREATE TABLE runtime_secret (
    name varchar(64) PRIMARY KEY,
    sealed jsonb NOT NULL,
    fingerprint varchar(16) NOT NULL,
    version integer NOT NULL CHECK (version > 0),
    updated_at timestamptz NOT NULL,
    updated_by varchar(128) NOT NULL
)
""",
    """
CREATE TABLE prompt_version (
    id uuid PRIMARY KEY,
    prompt_id varchar(64) NOT NULL,
    version integer NOT NULL CHECK (version > 0),
    body text NOT NULL,
    body_sha256 char(64) NOT NULL,
    note varchar(200) NOT NULL DEFAULT '',
    status varchar(8) NOT NULL CHECK (status IN ('draft', 'active', 'retired')),
    created_at timestamptz NOT NULL,
    created_by varchar(128) NOT NULL,
    activated_at timestamptz,
    activated_by varchar(128),
    UNIQUE (prompt_id, version)
)
""",
    "CREATE UNIQUE INDEX ux_prompt_version_active ON prompt_version (prompt_id) WHERE status = 'active'",
)
TABLES = ("prompt_version", "runtime_secret")


def upgrade() -> None:
    for statement in DDL:
        op.execute(statement)


def downgrade() -> None:
    for table in TABLES:
        op.execute(f"DROP TABLE IF EXISTS {table}")
