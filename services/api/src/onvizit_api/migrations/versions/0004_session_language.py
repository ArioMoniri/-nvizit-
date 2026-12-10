"""Store the patient language of each session (tr, en, ar, ru).

session_projections.language: the language the booth speaks to the patient (worklist, error texts,
STT). intake_recordings.language and research_records.language: research metadata, so anonymised
audio and transcripts can be analysed per language. Existing rows were all Turkish.

Revision ID: 0004
Revises: 0003
Create Date: 2026-12-10
"""

from alembic import op

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None

TABLES = ("session_projections", "intake_recordings", "research_records")


def upgrade() -> None:
    for table in TABLES:
        op.execute(
            f"ALTER TABLE {table} ADD COLUMN language varchar(2) NOT NULL DEFAULT 'tr' "
            f"CONSTRAINT {table}_language_check CHECK (language IN ('tr', 'en', 'ar', 'ru'))"
        )


def downgrade() -> None:
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} DROP COLUMN language")
