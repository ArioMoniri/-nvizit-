"""MEDLOG pending judgements; pack promotion canary percent.

Judgements (contradicted | partial) waiting for a remote MEDLOG run's validated stage.

The inference service writes requested/responded/validated for its own runs after it has answered,
so a judgement the API makes in the same request can arrive first. It waits here and is written to
the hash-chained MEDLOG as soon as the validated stage lands. Rows are deleted once applied.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-10
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
        CREATE TABLE medlog_pending_judgements (
            run_id uuid PRIMARY KEY,
            lane varchar(32) NOT NULL,
            stage varchar(32) NOT NULL CHECK (stage IN ('contradicted', 'partial')),
            output_ref text NOT NULL,
            session_id uuid,
            created_at timestamptz NOT NULL
        )
        """
    )
    # pack_promotions records pack ids (department@version) promoted with a canary share.
    op.execute("ALTER TABLE pack_promotions ADD COLUMN canary_percent integer")


def downgrade() -> None:
    op.execute("ALTER TABLE pack_promotions DROP COLUMN canary_percent")
    op.execute("DROP TABLE medlog_pending_judgements")
