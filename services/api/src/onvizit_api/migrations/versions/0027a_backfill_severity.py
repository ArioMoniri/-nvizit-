"""Backfill the clinical severity of the pod's earlier sessions and clear their triage level.

Owner decision 145 (2026-12-22): severity is red or non-red only. Sessions of the pod's flow
(``session_started`` with ``flow`` 2) projected before ``0027_clinical_severity`` still hold ``triage_level``:
their ``clinical_severity`` becomes ``red`` for RED (or ``red``) and ``non_red`` otherwise, and their
``triage_level`` is cleared. Sessions of the staff-started cloud flow keep theirs. Downgrade leaves the
values as they are (a level once cleared is not invented again).

Revision ID: 0027a_backfill_severity
Revises: 0027_clinical_severity
Create Date: 2026-12-22
"""

from alembic import op

revision = "0027a_backfill_severity"
down_revision = "0027_clinical_severity"
branch_labels = None
depends_on = None

BACKFILL = """
UPDATE session_projection SET clinical_severity = 'red'
WHERE (triage_level = 'RED' OR red)
  AND session_id IN (
      SELECT session_id FROM events WHERE type = 'session_started' AND (payload ->> 'flow') = '2'
  )
"""

CLEAR = """
UPDATE session_projection SET triage_level = NULL
WHERE triage_level IS NOT NULL
  AND session_id IN (
      SELECT session_id FROM events WHERE type = 'session_started' AND (payload ->> 'flow') = '2'
  )
"""


def upgrade() -> None:
    op.execute(BACKFILL)
    op.execute(CLEAR)


def downgrade() -> None:
    """Nothing to undo: the cleared levels are not restored."""
