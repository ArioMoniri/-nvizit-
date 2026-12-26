"""One head again: the release train joins the lines of migrations (no schema change).

Migrations 0034_kiosk_errors and 0035_test_data_purge / 0035a_is_test_fixed were each written after
0026_department_services (two lines), while the stack went on with 0027 to 0033_readalong_events. The
kit-3f line that the hospital pod runs shipped them after 0027a instead (0026 -> 0027 -> 0027a -> 0034 ->
0035 -> 0035a). From such a pod alembic sees 0027, 0027a and 0034 as missing and runs them again, so they
(and 0035, 0035a) are idempotent: 0027 checks an existing column is its own and adds none, 0027a leaves the
pod's rows as its first run left them, and the tables, indexes, functions and triggers are made only if
missing (tests/test_migrations.py upgrades from that schema stamped at 0035 and at 0035a).
#419's acceptance runs (0034b, after its 0031b) join here too. A new database runs every line and this.
No line touches another's tables.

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
