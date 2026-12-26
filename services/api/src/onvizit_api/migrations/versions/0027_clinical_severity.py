"""Clinical severity: two values only, ``red`` or ``non_red`` (owner, site retest 2026-12-22).

The owner's systems store a visit's severity as red / non-red under "clinical severity"; green and yellow are
no levels. ``previsit_record.clinical_severity`` and ``session_projection.clinical_severity`` hold it:
``red`` when a signed RED rule held (the latched ``red``) or, with the runtime setting
``triage.unknown_red_flag = red``, when a red flag was left unknown; ``non_red`` otherwise. Latched like
``red``: an UPDATE that takes it from ``red`` to anything else is refused; ``red = true`` makes it ``red``.
Existing rows take ``red`` where ``red`` is true.

Revision ID: 0027_clinical_severity
Revises: 0026_department_services
Create Date: 2026-12-22
"""

from alembic import op
from sqlalchemy import text

revision = "0027_clinical_severity"
down_revision = "0026_department_services"
branch_labels = None
depends_on = None

_COLUMN = (
    "ADD COLUMN clinical_severity text NOT NULL DEFAULT 'non_red'"
    " CHECK (clinical_severity IN ('red', 'non_red'))"
)

GUARD = """
CREATE OR REPLACE FUNCTION onvizit_previsit_record_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.red AND NEW.red IS DISTINCT FROM true THEN
        RAISE EXCEPTION 'previsit_record: red is latched and cannot return to false'
            USING ERRCODE = 'check_violation',
                  HINT = 'An edit, a reopening or a restart keeps red = true.';
    END IF;
    IF OLD.clinical_severity = 'red' AND NEW.clinical_severity IS DISTINCT FROM 'red' THEN
        RAISE EXCEPTION 'previsit_record: clinical_severity is latched and cannot return to non_red'
            USING ERRCODE = 'check_violation',
                  HINT = 'An edit, a reopening or a restart keeps clinical_severity = red.';
    END IF;
    IF NEW.red THEN
        NEW.clinical_severity := 'red';
    END IF;
    IF OLD.red_at IS NOT NULL THEN
        NEW.red_at := OLD.red_at;
    END IF;
    NEW.updated_at := now();
    RETURN NEW;
END;
$$
"""

OLD_GUARD = """
CREATE OR REPLACE FUNCTION onvizit_previsit_record_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.red AND NEW.red IS DISTINCT FROM true THEN
        RAISE EXCEPTION 'previsit_record: red is latched and cannot return to false'
            USING ERRCODE = 'check_violation',
                  HINT = 'An edit, a reopening or a restart keeps red = true.';
    END IF;
    IF OLD.red_at IS NOT NULL THEN
        NEW.red_at := OLD.red_at;
    END IF;
    NEW.updated_at := now();
    RETURN NEW;
END;
$$
"""


#: Set for this upgrade's transaction when both columns were already there: the pod's kit line ran 0027 and
#: 0027a before its 0034 and 0035 (0026 -> 0027 -> 0027a -> 0034 -> 0035 -> 0035a), while the train has
#: 0034 and 0035 after 0026. From such a database alembic runs 0027 and 0027a again; 0027a then leaves the
#: rows as the kit's 0027a left them.
PREEXISTING = "onvizit.severity_preexisting"
TABLES = ("previsit_record", "session_projection")


def _existing(table: str) -> tuple[str, str, str | None] | None:
    row = (
        op.get_bind()
        .execute(
            text(
                "SELECT data_type, is_nullable, column_default FROM information_schema.columns"
                " WHERE table_schema = current_schema() AND table_name = :t"
                " AND column_name = 'clinical_severity'"
            ),
            {"t": table},
        )
        .first()
    )
    return None if row is None else (row[0], row[1], row[2])


def _check_matches(table: str, found: tuple[str, str, str | None]) -> None:
    """An existing column must be this migration's: text, NOT NULL, DEFAULT 'non_red', CHECK red / non_red."""
    data_type, nullable, default = found
    checks = (
        op.get_bind()
        .execute(
            text(
                "SELECT pg_get_constraintdef(c.oid) FROM pg_constraint c"
                " WHERE c.conrelid = CAST(:t AS regclass) AND c.contype = 'c'"
                " AND pg_get_constraintdef(c.oid) LIKE '%clinical_severity%'"
            ),
            {"t": table},
        )
        .scalars()
        .all()
    )
    same = (
        data_type == "text"
        and nullable == "NO"
        and "'non_red'" in (default or "")
        and any("'red'" in c and "'non_red'" in c for c in checks)
    )
    if not same:
        raise RuntimeError(
            f"{table}.clinical_severity exists but is not 0027's column (text NOT NULL DEFAULT 'non_red',"
            " CHECK red / non_red); the upgrade stops here and changes nothing"
        )


def upgrade() -> None:
    found = {table: _existing(table) for table in TABLES}
    for table, column in found.items():
        if column is None:
            op.execute(f"ALTER TABLE {table} {_COLUMN}")
        else:
            _check_matches(table, column)
    # The red latch runs on every database, the kit line's too: it can only raise a row to red (C-MED).
    for table in TABLES:
        op.execute(f"UPDATE {table} SET clinical_severity = 'red' WHERE red AND clinical_severity <> 'red'")  # noqa: S608
    if all(column is not None for column in found.values()):
        op.execute(f"SELECT set_config('{PREEXISTING}', 'on', true)")
    op.execute(GUARD)


def downgrade() -> None:
    op.execute(OLD_GUARD)
    op.execute("ALTER TABLE session_projection DROP COLUMN IF EXISTS clinical_severity")
    op.execute("ALTER TABLE previsit_record DROP COLUMN IF EXISTS clinical_severity")
