"""A pre-visit row's ``is_test`` is fixed when the row is made (test-data purge, on-site request 2026-12-23).

On the pod the api's login is the tables' owner (owner decision 67). It can set the purge's transaction
setting like the purge itself, so what keeps a real row out of a test-data purge (migration 0035) is the
row's ``is_test`` and the start event's ``test``. The start event is write-once. This makes the row's mark
write-once too: an UPDATE that changes ``is_test`` either way is refused, the purge setting on or off. The
booth sets it in the INSERT that creates the row (``previsit_store.create_or_bind``).

A one-time token checked by the triggers was considered and not added. Any token the purge could write and
check, the same login could write too, so it would guard nothing beyond what ``set_config(..., true)``
already limits to one transaction.

Revision ID: 0035a_is_test_fixed
Revises: 0035_test_data_purge
Create Date: 2026-12-23
"""

from alembic import op

revision = "0035a_is_test_fixed"
down_revision = "0035_test_data_purge"
branch_labels = None
depends_on = None

FUNCTION = """
CREATE OR REPLACE FUNCTION onvizit_is_test_fixed() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF NEW.is_test IS DISTINCT FROM OLD.is_test THEN
        RAISE EXCEPTION 'previsit_record: is_test is set when the row is made and never changes'
            USING ERRCODE = 'insufficient_privilege';
    END IF;
    RETURN NEW;
END;
$$
"""


def upgrade() -> None:
    op.execute(FUNCTION)
    op.execute("DROP TRIGGER IF EXISTS previsit_record_is_test_fixed ON previsit_record")
    op.execute(
        "CREATE TRIGGER previsit_record_is_test_fixed BEFORE UPDATE ON previsit_record "
        "FOR EACH ROW EXECUTE FUNCTION onvizit_is_test_fixed()"
    )


def downgrade() -> None:
    op.execute("DROP TRIGGER IF EXISTS previsit_record_is_test_fixed ON previsit_record")
    op.execute("DROP FUNCTION IF EXISTS onvizit_is_test_fixed()")
