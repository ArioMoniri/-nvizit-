"""Step spans: the steps of each trace in which something failed (onvizit_api.step_spans).

``step_spans``: one row per step of a failed trace (booth screen, api route, engine stage, inference lane,
adapter, database write): its trace and parent ids, step, status, length, error class and code, the first
gatekeeper check that failed in it, the step it blames, whether it is the trace's origin, its fingerprint,
its span links and a few closed attributes. Closed tokens and numbers only: no session id, no patient
text. Bounded by the api's retention job (14 days, 200 000 rows).

Revision ID: 0032_step_spans
Revises: 0026_department_services
Create Date: 2026-12-22
"""

from alembic import op

revision = "0032_step_spans"
down_revision = "0026_department_services"
branch_labels = None
depends_on = None

DDL = (
    """
CREATE TABLE step_spans (
    seq bigserial PRIMARY KEY,
    trace_id varchar(32) NOT NULL,
    span_id varchar(16) NOT NULL,
    parent_id varchar(16),
    service varchar(32) NOT NULL,
    step varchar(64) NOT NULL,
    started_at timestamptz NOT NULL,
    duration_ms double precision NOT NULL,
    status varchar(8) NOT NULL,
    error_class varchar(96),
    error_code varchar(96),
    check_id varchar(64),
    check_at timestamptz,
    origin_step varchar(64),
    origin boolean NOT NULL,
    fingerprint varchar(16),
    links jsonb NOT NULL,
    attrs jsonb NOT NULL
)
""",
    "CREATE INDEX ix_step_spans_trace_id ON step_spans (trace_id)",
    "CREATE INDEX ix_step_spans_started_at ON step_spans (started_at)",
    "CREATE INDEX ix_step_spans_fingerprint ON step_spans (fingerprint)",
)


def upgrade() -> None:
    for statement in DDL:
        op.execute(statement)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS step_spans")
