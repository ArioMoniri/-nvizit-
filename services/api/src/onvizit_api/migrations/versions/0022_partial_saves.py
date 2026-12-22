"""Partial saves with a complete / incomplete flag, research word timings and reading stats (RB-63, RB-64).

``previsit_record`` gains ``completion`` (``complete`` or ``incomplete``; NULL on a row written before this
migration) and ``stopped_at`` (where a stopped pre-visit ended: the reason, the last screen and item, the
minute, the questions asked and answered until then); ``previsit_revision`` gains ``completion`` (a new
nullable column: the append-only trigger is not touched, no existing revision changes).

``research_reading``: one row per research record that read its story aloud, keyed by the research id
alone (no session, no visit): how many sentences and words the story has, the pack code it was read in,
whether the reading reached the end (``completion``) and the story word at which it stopped.
``research_word_timing``: per recorded sentence, the start and end of each word in the take (ms), from the
speech-to-text word times when the booth had them, else a proportional alignment. Both go with their
record: a withdrawal or the record's retention deletes them (ON DELETE CASCADE).

Revision ID: 0022_partial_saves
Revises: 0021_line_reports
Create Date: 2026-12-21
"""

from alembic import op

revision = "0022_partial_saves"
down_revision = "0021_line_reports"
branch_labels = None
depends_on = None

COMPLETION = "IN ('complete', 'incomplete')"

DDL = (
    f"ALTER TABLE previsit_record ADD COLUMN completion text CHECK (completion {COMPLETION})",
    "ALTER TABLE previsit_record ADD COLUMN stopped_at jsonb",
    f"ALTER TABLE previsit_revision ADD COLUMN completion text CHECK (completion {COMPLETION})",
    f"""
CREATE TABLE research_reading (
    research_id uuid PRIMARY KEY REFERENCES research_records (research_id) ON DELETE CASCADE,
    read_on date NOT NULL,
    department varchar(64),
    language varchar(8) NOT NULL DEFAULT 'tr',
    sentences_total integer NOT NULL CHECK (sentences_total >= 0),
    words_total integer NOT NULL CHECK (words_total >= 0),
    sentences_read integer NOT NULL DEFAULT 0 CHECK (sentences_read >= 0),
    words_read integer NOT NULL DEFAULT 0 CHECK (words_read >= 0),
    duration_ms integer NOT NULL DEFAULT 0 CHECK (duration_ms >= 0),
    completion text NOT NULL DEFAULT 'incomplete' CHECK (completion {COMPLETION}),
    stopped_at_word integer CHECK (stopped_at_word >= 0)
)
""",
    "CREATE INDEX research_reading_read_on ON research_reading (read_on DESC)",
    """
CREATE TABLE research_word_timing (
    research_id uuid NOT NULL REFERENCES research_records (research_id) ON DELETE CASCADE,
    n integer NOT NULL CHECK (n >= 1),
    source varchar(16) NOT NULL CHECK (source IN ('stt', 'proportional')),
    duration_ms integer NOT NULL CHECK (duration_ms >= 0),
    words_total integer NOT NULL CHECK (words_total >= 0),
    words_read integer NOT NULL CHECK (words_read >= 0),
    words jsonb NOT NULL DEFAULT '[]'::jsonb,
    PRIMARY KEY (research_id, n)
)
""",
)


def upgrade() -> None:
    for statement in DDL:
        op.execute(statement)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS research_word_timing")
    op.execute("DROP TABLE IF EXISTS research_reading")
    op.execute("ALTER TABLE previsit_revision DROP COLUMN IF EXISTS completion")
    op.execute("ALTER TABLE previsit_record DROP COLUMN IF EXISTS stopped_at")
    op.execute("ALTER TABLE previsit_record DROP COLUMN IF EXISTS completion")
