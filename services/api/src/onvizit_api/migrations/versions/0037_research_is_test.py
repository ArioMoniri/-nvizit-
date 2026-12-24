"""Research records made in an acceptance test patient's session are marked (owner choice B, 2026-12-24).

With ``research.allow_test_patients`` on, a test patient's session may be offered research for the owner's
own walk of the recording. Its record carries ``is_test`` so the test-data purge deletes it with its files.
The record is still not linked to the session. Existing records are real ones: ``false``.

Revision ID: 0037_research_is_test
Revises: 0036_train_merge
Create Date: 2026-12-24
"""

import sqlalchemy as sa
from alembic import op

revision = "0037_research_is_test"
down_revision = "0036_train_merge"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "research_records",
        sa.Column("is_test", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )


def downgrade() -> None:
    op.drop_column("research_records", "is_test")
