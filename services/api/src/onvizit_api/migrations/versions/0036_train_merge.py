"""One head again: the release train joins the lines of migrations (no schema change).

Migrations 0034_kiosk_errors and 0035_test_data_purge / 0035a_is_test_fixed were each written after
0026_department_services (two lines) and shipped that way on the hotfix kits, while the stack went on
with 0027 to 0033_readalong_events. Their ``down_revision`` stays as shipped: a pod that already has
them keeps a valid history, and its upgrade to this head runs only what it lacks (0027 to 0033 and
this). #419's acceptance runs (0034b, after its 0031b) join here too. A new database runs every line
and this. No line touches another's tables.

Revision ID: 0036_train_merge
Revises: 0033_readalong_events, 0034_kiosk_errors, 0034b_acceptance_runs, 0035a_is_test_fixed
Create Date: 2026-12-23
"""

revision = "0036_train_merge"
down_revision = ("0033_readalong_events", "0034_kiosk_errors", "0034b_acceptance_runs", "0035a_is_test_fixed")
branch_labels = None
depends_on = None


def upgrade() -> None:
    """No schema change: the merge point only."""


def downgrade() -> None:
    """No schema change: the merge point only."""
