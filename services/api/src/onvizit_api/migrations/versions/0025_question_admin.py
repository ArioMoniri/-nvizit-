"""Question management in the admin panel: structure revisions, rollback to the previous signed wording, and
the clip request kits.

``structure_draft``: the one draft structure revision of a department (questions and follow-ups switched off,
follow-up conditions changed; ``onvizit_protocols.revision``). Never reaches a patient.
``structure_signoff``: write-once; one row per signed revision and one per rollback. ``changes`` is the whole
change set the department runs on from that row on (an empty one: the signed pack), ``approved_sha256`` its
``revision_sha256``. The last row of a department is what it runs on.
``clip_kit``: write-once; one row per exported clip request and one per imported media delta (ids, counts and
hashes only, never wording).
``question_overlay_signoff``: a rollback row may now carry the wording it goes back to (the previous signed
wording of that text; none: the signed pack text).

Revision ID: 0025_question_admin
Revises: 0024_department_discovery
Create Date: 2026-12-22
"""

from alembic import op

revision = "0025_question_admin"
down_revision = "0024_department_discovery"
branch_labels = None
depends_on = None

DDL = (
    "ALTER TABLE question_overlay_signoff DROP CONSTRAINT ck_question_overlay_signoff_text",
    """
ALTER TABLE question_overlay_signoff ADD CONSTRAINT ck_question_overlay_signoff_text CHECK (
    (text IS NULL) = (text_sha256 IS NULL) AND (text IS NULL) = (clip_sha256 IS NULL)
    AND (action <> 'approve' OR text IS NOT NULL)
)
""",
    """
CREATE TABLE structure_draft (
    id uuid PRIMARY KEY,
    department varchar(64) NOT NULL UNIQUE,
    base_pack_hash char(64) NOT NULL,
    changes jsonb NOT NULL,
    revision_sha256 char(64) NOT NULL,
    author_sub varchar(128) NOT NULL,
    author_role varchar(64) NOT NULL,
    created_at timestamptz NOT NULL,
    updated_at timestamptz NOT NULL
)
""",
    """
CREATE TABLE structure_signoff (
    id bigserial PRIMARY KEY,
    department varchar(64) NOT NULL,
    action varchar(16) NOT NULL CHECK (action IN ('sign', 'rollback')),
    base_pack_hash char(64) NOT NULL,
    changes jsonb NOT NULL,
    approved_sha256 char(64) NOT NULL,
    pack_hash char(64) NOT NULL,
    replaced_sha256 char(64),
    author_sub varchar(128),
    author_role varchar(64),
    signer_sub varchar(128) NOT NULL,
    signer_role varchar(64) NOT NULL,
    decided_at timestamptz NOT NULL
)
""",
    "CREATE INDEX ix_structure_signoff_department ON structure_signoff (department, id)",
    "CREATE TRIGGER structure_signoff_append_only BEFORE UPDATE OR DELETE ON structure_signoff"
    " FOR EACH ROW EXECUTE FUNCTION onvizit_forbid_mutation()",
    "CREATE TRIGGER structure_signoff_no_truncate BEFORE TRUNCATE ON structure_signoff"
    " FOR EACH STATEMENT EXECUTE FUNCTION onvizit_forbid_mutation()",
    """
CREATE TABLE clip_kit (
    id uuid PRIMARY KEY,
    direction varchar(8) NOT NULL CHECK (direction IN ('export', 'import')),
    file_sha256 char(64) NOT NULL,
    request_id uuid,
    lines integer NOT NULL CHECK (lines >= 0),
    accepted integer NOT NULL CHECK (accepted >= 0),
    details jsonb NOT NULL,
    actor_sub varchar(128) NOT NULL,
    actor_role varchar(64) NOT NULL,
    created_at timestamptz NOT NULL
)
""",
    "CREATE INDEX ix_clip_kit_created ON clip_kit (direction, created_at)",
    "CREATE TRIGGER clip_kit_append_only BEFORE UPDATE OR DELETE ON clip_kit"
    " FOR EACH ROW EXECUTE FUNCTION onvizit_forbid_mutation()",
    "CREATE TRIGGER clip_kit_no_truncate BEFORE TRUNCATE ON clip_kit"
    " FOR EACH STATEMENT EXECUTE FUNCTION onvizit_forbid_mutation()",
)


def upgrade() -> None:
    for statement in DDL:
        op.execute(statement)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS clip_kit")
    op.execute("DROP TABLE IF EXISTS structure_signoff")
    op.execute("DROP TABLE IF EXISTS structure_draft")
    op.execute("ALTER TABLE question_overlay_signoff DROP CONSTRAINT ck_question_overlay_signoff_text")
    op.execute(
        "ALTER TABLE question_overlay_signoff ADD CONSTRAINT ck_question_overlay_signoff_text CHECK ("
        " (action = 'approve') = (text IS NOT NULL AND text_sha256 IS NOT NULL AND clip_sha256 IS NOT NULL))"
        " NOT VALID"
    )
