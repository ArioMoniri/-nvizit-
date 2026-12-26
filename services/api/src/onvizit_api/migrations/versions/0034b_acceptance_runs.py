"""Acceptance runs and test devices for "Test ve kabul" (issue 396).

``acceptance_run``: one row per ``onvizitctl acceptance`` or ``onvizitctl drill`` run: its kind, the kit
(release version) it ran on, the phase, when it started and ended, whether every row passed, and the rows
(a check's name, pass/fail and a closed code). Names, codes and times only: never a T.C. number, a person or
what an interview said. ``booth_devices.is_test``: an enrolled kiosk marked as a test device (the simulations'
own kiosk, a commissioning tablet), shown apart on the panel.

Revision ID: 0034b_acceptance_runs
Revises: 0031b_merge_admin_heads
Create Date: 2026-12-23
"""

from alembic import op

revision = "0034b_acceptance_runs"
down_revision = "0031b_merge_admin_heads"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute(
        """
CREATE TABLE acceptance_run (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    kind varchar(16) NOT NULL CHECK (kind IN ('acceptance', 'drill')),
    kit varchar(64) NOT NULL DEFAULT '',
    phase varchar(16) NOT NULL DEFAULT '',
    passed boolean NOT NULL,
    rows jsonb NOT NULL,
    started_at timestamptz,
    finished_at timestamptz NOT NULL DEFAULT now()
)
"""
    )
    op.execute("CREATE INDEX acceptance_run_finished ON acceptance_run (finished_at DESC)")
    op.execute("ALTER TABLE booth_devices ADD COLUMN is_test boolean NOT NULL DEFAULT false")


def downgrade() -> None:
    op.execute("ALTER TABLE booth_devices DROP COLUMN is_test")
    op.execute("DROP TABLE acceptance_run")
