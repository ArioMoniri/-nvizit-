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


def upgrade() -> None:
    op.execute(f"ALTER TABLE previsit_record {_COLUMN}")
    op.execute(f"ALTER TABLE session_projection {_COLUMN}")
    op.execute("UPDATE previsit_record SET clinical_severity = 'red' WHERE red")
    op.execute("UPDATE session_projection SET clinical_severity = 'red' WHERE red")
    op.execute(GUARD)


def downgrade() -> None:
    op.execute(OLD_GUARD)
    op.execute("ALTER TABLE session_projection DROP COLUMN IF EXISTS clinical_severity")
    op.execute("ALTER TABLE previsit_record DROP COLUMN IF EXISTS clinical_severity")
