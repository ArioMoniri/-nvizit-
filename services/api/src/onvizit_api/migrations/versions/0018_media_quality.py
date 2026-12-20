"""Media quality (owner decision 110): what each regenerated clip or video was made at, and its master.

``media_asset`` gains ``quality`` (voice: standard, high, studio; video: 720, 1080, original), ``master``
(``{object_key, sha256, format, ...}``: the master kept next to the playback copy) and ``audio_sha256``
(voice: the hash of the playback copy; video: the hash of the clip it was lip-synced to, so a video made
from a voice since regenerated is known not to match). Rows from before have nulls. ``media_quote`` and
``media_job`` record the quality asked for and whether the job is a higher-quality regeneration.

Revision ID: 0018_media_quality
Revises: 0017_acceptance_patients
Create Date: 2026-12-20
"""

from alembic import op

revision = "0018_media_quality"
down_revision = "0017_acceptance_patients"
branch_labels = None
depends_on = None

DDL = (
    "ALTER TABLE media_asset ADD COLUMN quality varchar(16)",
    "ALTER TABLE media_asset ADD COLUMN master jsonb",
    "ALTER TABLE media_asset ADD COLUMN audio_sha256 char(64)",
    "ALTER TABLE media_quote ADD COLUMN quality varchar(16)",
    "ALTER TABLE media_quote ADD COLUMN upgrade boolean NOT NULL DEFAULT false",
    "ALTER TABLE media_job ADD COLUMN quality varchar(16)",
    "ALTER TABLE media_job ADD COLUMN upgrade boolean NOT NULL DEFAULT false",
)


def upgrade() -> None:
    for statement in DDL:
        op.execute(statement)


def downgrade() -> None:
    for table, columns in (
        ("media_job", ("upgrade", "quality")),
        ("media_quote", ("upgrade", "quality")),
        ("media_asset", ("audio_sha256", "master", "quality")),
    ):
        for column in columns:
            op.execute(f"ALTER TABLE {table} DROP COLUMN {column}")
