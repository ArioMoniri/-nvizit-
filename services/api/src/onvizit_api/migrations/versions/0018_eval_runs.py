"""Per-lane model evaluation runs (RB-40, ``onvizitctl eval --lane``).

One row per lane per run: whether every metric was within its bound, the metrics (name, value, bound,
pass/fail) and the run's telemetry (cases, errors, latency, duration, endpoint host). Names and numbers
only: never dataset text, model output or a model name. The admin panel shows the latest row per lane.

Revision ID: 0018_eval_runs
Revises: 0017_acceptance_patients
Create Date: 2026-12-20
"""

from alembic import op

revision = "0018_eval_runs"
down_revision = "0017_acceptance_patients"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
CREATE TABLE eval_run (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    lane varchar(32) NOT NULL CHECK (lane IN ('extraction', 'interpret', 'side_reply', 'followup')),
    passed boolean NOT NULL,
    metrics jsonb NOT NULL,
    telemetry jsonb NOT NULL,
    ran_at timestamptz NOT NULL DEFAULT now()
)
"""
    )
    op.execute("CREATE INDEX eval_run_lane_ran_at ON eval_run (lane, ran_at DESC)")


def downgrade() -> None:
    op.execute("DROP TABLE eval_run")
