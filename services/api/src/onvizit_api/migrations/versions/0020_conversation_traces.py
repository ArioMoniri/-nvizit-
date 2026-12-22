"""Anonymised conversation traces for the admin panel (RB-50, contract section 16).

``conversation_trace``: one row per booth session under a random id, with no link to the visit: no session
id, no pre-visit row, no TC number and no name. While the session is live, ``group_hash`` (a keyed one-way
hash of the session id) and ``opened_at`` find the trace again for the next turn; both are cleared when the
session ends or at the latest 24 hours after it opened, after which nothing leads back to the session.
``conversation_trace_event``: the trace's events (screens, questions, de-identified replies and their
readings, model calls), append-only: an update is refused; the retention job deletes whole traces.

Revision ID: 0020_conversation_traces
Revises: 0019_eval_runs
Create Date: 2026-12-21
"""

from alembic import op

revision = "0020_conversation_traces"
down_revision = "0019_eval_runs"
branch_labels = None
depends_on = None

KINDS = (
    "screen",
    "prompt",
    "question",
    "reply",
    "answer",
    "side_question",
    "premise_check",
    "red",
    "model_call",
    "end",
)

DDL = (
    """
CREATE TABLE conversation_trace (
    id uuid PRIMARY KEY,
    group_hash char(64) UNIQUE,
    opened_at timestamptz,
    cursor jsonb,
    started_on date NOT NULL,
    department varchar(64),
    language varchar(8) NOT NULL DEFAULT 'tr',
    red boolean NOT NULL DEFAULT false,
    closed boolean NOT NULL DEFAULT false,
    end_reason varchar(32),
    questions integer NOT NULL DEFAULT 0,
    replies integer NOT NULL DEFAULT 0,
    unread integer NOT NULL DEFAULT 0,
    reasks integer NOT NULL DEFAULT 0,
    premise_denials integer NOT NULL DEFAULT 0,
    side_questions integer NOT NULL DEFAULT 0,
    model_calls integer NOT NULL DEFAULT 0,
    model_errors integer NOT NULL DEFAULT 0,
    CHECK ((group_hash IS NULL) = (opened_at IS NULL))
)
""",
    "CREATE INDEX conversation_trace_started_on ON conversation_trace (started_on DESC)",
    f"""
CREATE TABLE conversation_trace_event (
    trace_id uuid NOT NULL REFERENCES conversation_trace (id) ON DELETE CASCADE,
    seq integer NOT NULL CHECK (seq > 0),
    kind varchar(16) NOT NULL CHECK (kind IN ({", ".join(f"'{k}'" for k in KINDS)})),
    t_ms integer NOT NULL CHECK (t_ms >= 0),
    item_id varchar(64),
    wording_id varchar(64),
    speaker varchar(8) CHECK (speaker IN ('viva', 'vida', 'vela')),
    data jsonb NOT NULL DEFAULT '{{}}'::jsonb,
    PRIMARY KEY (trace_id, seq)
)
""",
    # Append-only: the events of a trace are never changed (onvizit_forbid_mutation, migration 0007);
    # the retention job deletes a whole trace, its events with it.
    "CREATE TRIGGER conversation_trace_event_append_only BEFORE UPDATE ON conversation_trace_event "
    "FOR EACH ROW EXECUTE FUNCTION onvizit_forbid_mutation()",
)


def upgrade() -> None:
    for statement in DDL:
        op.execute(statement)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS conversation_trace_event")
    op.execute("DROP TABLE IF EXISTS conversation_trace")
