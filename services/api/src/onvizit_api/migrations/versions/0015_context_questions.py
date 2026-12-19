"""Previous-visit context questions (RB-46): what was planned, asked and answered in one session.

``context_question`` holds one row per question the booth planned from a pre-visit row's previous-visit
context: where the question is grounded in that context (offsets and a hash), its text, where it stands
and, once the patient confirmed it, the answer. It belongs to the pre-visit row and is deleted with it by
the erasure procedure. Additive: no existing table changes, and with no rows nothing is asked.

Revision ID: 0015_context_questions
Revises: 0011_runtime_settings
Create Date: 2026-12-19
"""

from alembic import op

revision = "0015_context_questions"
down_revision = "0011_runtime_settings"
branch_labels = None
depends_on = None

DDL = (
    """
CREATE TABLE context_question (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    session_id uuid NOT NULL,
    previsit_id uuid NOT NULL REFERENCES previsit_record (id),
    seq integer NOT NULL CHECK (seq >= 0),
    question_id varchar(16) NOT NULL,
    parent_id varchar(16),
    kind varchar(32) NOT NULL
        CHECK (kind IN ('medicine_still_used', 'followup_on_mention', 'past_condition_relation')),
    step varchar(16) NOT NULL CHECK (step IN ('status', 'relation')),
    wording varchar(16) NOT NULL CHECK (wording IN ('template', 'frame', 'model', 'open')),
    answer_type varchar(16) NOT NULL CHECK (answer_type IN ('yes_no', 'short_text')),
    span_start integer NOT NULL CHECK (span_start >= 0),
    span_end integer NOT NULL CHECK (span_end > span_start),
    spans jsonb NOT NULL DEFAULT '[]'::jsonb,
    span_sha256 char(64) NOT NULL,
    context_sha256 char(64) NOT NULL,
    question_text text NOT NULL,
    text_sha256 char(64) NOT NULL,
    state varchar(16) NOT NULL DEFAULT 'planned'
        CHECK (state IN ('planned', 'asked', 'heard', 'confirmed', 'skipped', 'declined', 'expired')),
    status varchar(24),
    answer_text text,
    why_count integer NOT NULL DEFAULT 0,
    run_id varchar(64),
    validator varchar(64) NOT NULL,
    frames_version varchar(64) NOT NULL,
    planned_at timestamptz NOT NULL,
    asked_at timestamptz,
    answered_at timestamptz,
    CONSTRAINT context_question_one_per_session UNIQUE (session_id, question_id),
    CONSTRAINT context_question_confirmed_has_status CHECK (state <> 'confirmed' OR status IS NOT NULL)
)
""",
    "CREATE INDEX ix_context_question_session ON context_question (session_id, seq)",
    "CREATE INDEX ix_context_question_previsit ON context_question (previsit_id)",
)


def upgrade() -> None:
    for statement in DDL:
        op.execute(statement)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS context_question")
