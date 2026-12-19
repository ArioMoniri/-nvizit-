"""usage_event: one row per model call from the inference model pool (numbers and closed-set words).

A model row has ``line = 'model'`` and names its job in ``purpose`` (a closed set, checked by the API
schema); ``latency_ms`` is the time the endpoint took, ``queue_ms`` the wait for a slot, ``tokens_in``
and ``tokens_out`` what the endpoint reported (NULL when it reported nothing: never estimated). No
prompt or response text, no ids. Text-to-speech rows are unchanged (``purpose`` stays NULL).

Additive and safe to run twice (the on-prem runtime revision of the same number names these columns
too; whichever runs first adds them).

Revision ID: 0009_usage_event_model
Revises: 0007
Create Date: 2026-12-19
"""

from alembic import op

revision = "0009_usage_event_model"
down_revision = "0007"
branch_labels = None
depends_on = None

COLUMNS = ("purpose", "queue_ms", "tokens_in", "tokens_out")

ADD_COLUMNS = """
ALTER TABLE usage_event
    ADD COLUMN IF NOT EXISTS purpose varchar(32),
    ADD COLUMN IF NOT EXISTS queue_ms integer CHECK (queue_ms >= 0),
    ADD COLUMN IF NOT EXISTS tokens_in integer CHECK (tokens_in >= 0),
    ADD COLUMN IF NOT EXISTS tokens_out integer CHECK (tokens_out >= 0)
"""
ADD_INDEX = (
    "CREATE INDEX IF NOT EXISTS ix_usage_event_purpose_at ON usage_event (purpose, at)"
    " WHERE purpose IS NOT NULL"
)


def upgrade() -> None:
    op.execute(ADD_COLUMNS)
    op.execute(ADD_INDEX)


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS ix_usage_event_purpose_at")
    for column in COLUMNS:
        op.execute(f"ALTER TABLE usage_event DROP COLUMN IF EXISTS {column}")
