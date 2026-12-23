"""Test-data purge (on-site request 2026-12-23, ``onvizitctl test-data purge``): what a purge keeps.

The acceptance rounds leave ``is_test`` pre-visit rows, their revisions and their sessions' events behind;
a purge deletes them. The daily checkpoints already hold digests over those events and revisions, so a
purge first copies the hash skeleton of every row it deletes: ``purged_event`` (event id, session id,
sequence number, hash, time) and ``purged_revision`` (row id, revision, content digest, time). No content,
no identity, no payload. The checkpoint digests are computed over the live rows and these, so a checkpoint
written before a purge still verifies. Both tables are write-once, like the chains they stand in for.

Revision ID: 0034_test_data_purge
Revises: 0026_department_services
Create Date: 2026-12-23
"""

from alembic import op

revision = "0034_test_data_purge"
down_revision = "0026_department_services"
branch_labels = None
depends_on = None

TABLES = ("purged_event", "purged_revision")

DDL = (
    """
CREATE TABLE purged_event (
    id bigint PRIMARY KEY,
    session_id uuid NOT NULL,
    seq integer NOT NULL,
    hash varchar(64) NOT NULL,
    at timestamptz NOT NULL
)
""",
    """
CREATE TABLE purged_revision (
    previsit_id uuid NOT NULL,
    revision integer NOT NULL,
    content_sha256 char(64) NOT NULL,
    written_at timestamptz NOT NULL,
    PRIMARY KEY (previsit_id, revision)
)
""",
)


def upgrade() -> None:
    for statement in DDL:
        op.execute(statement)
    # onvizit_forbid_mutation() exists since 0001 and is used as it is.
    for table in TABLES:
        op.execute(
            f"CREATE TRIGGER {table}_append_only BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION onvizit_forbid_mutation()"
        )
        op.execute(
            f"CREATE TRIGGER {table}_no_truncate BEFORE TRUNCATE ON {table} "
            "FOR EACH STATEMENT EXECUTE FUNCTION onvizit_forbid_mutation()"
        )


def downgrade() -> None:
    for table in reversed(TABLES):
        op.execute(f"DROP TABLE IF EXISTS {table}")
