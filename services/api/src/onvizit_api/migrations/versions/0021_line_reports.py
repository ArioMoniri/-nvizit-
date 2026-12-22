"""Booth line reports and line timings (RB-57, contract section 16.1).

``line_report``: a problem the patient (or staff at the booth) reported with the line just spoken, with the
line (item, wording, clip or live, speaker, language) and the session's trace id only: never the session,
the visit or an identity; the optional note is de-identified before it is stored. ``handled_at`` and
``handled_by`` are the admin's mark. A trace deleted by retention leaves its reports with no trace id.
``conversation_trace_event`` gains the kind ``timing``: a latency the booth measured (a clip's or a live
line's time to first audio, a speech-to-text turn).

Revision ID: 0021_line_reports
Revises: 0020_conversation_traces
Create Date: 2026-12-21
"""

from alembic import op

revision = "0021_line_reports"
down_revision = "0020_conversation_traces"
branch_labels = None
depends_on = None

OLD_KINDS = (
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
KINDS = (*OLD_KINDS, "timing")
CATEGORIES = ("pronunciation", "question", "media", "other")


def _kinds(kinds: tuple[str, ...]) -> str:
    return ", ".join(f"'{k}'" for k in kinds)


def upgrade() -> None:
    op.execute("ALTER TABLE conversation_trace_event DROP CONSTRAINT conversation_trace_event_kind_check")
    op.execute(
        "ALTER TABLE conversation_trace_event ADD CONSTRAINT conversation_trace_event_kind_check"
        f" CHECK (kind IN ({_kinds(KINDS)}))"
    )
    op.execute(
        f"""
CREATE TABLE line_report (
    id uuid PRIMARY KEY,
    trace_id uuid REFERENCES conversation_trace (id) ON DELETE SET NULL,
    reported_on date NOT NULL,
    category varchar(16) NOT NULL CHECK (category IN ({_kinds(CATEGORIES)})),
    department varchar(64),
    item_id varchar(64),
    wording_id varchar(64),
    clip_id varchar(64),
    live boolean NOT NULL DEFAULT false,
    speaker varchar(8) CHECK (speaker IN ('viva', 'vida', 'vela')),
    language varchar(8) NOT NULL,
    note text,
    handled_at timestamptz,
    handled_by varchar(128)
)
"""
    )
    op.execute("CREATE INDEX line_report_reported_on ON line_report (reported_on DESC)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS line_report")
    op.execute("DELETE FROM conversation_trace_event WHERE kind = 'timing'")
    op.execute("ALTER TABLE conversation_trace_event DROP CONSTRAINT conversation_trace_event_kind_check")
    op.execute(
        "ALTER TABLE conversation_trace_event ADD CONSTRAINT conversation_trace_event_kind_check"
        f" CHECK (kind IN ({_kinds(OLD_KINDS)}))"
    )
