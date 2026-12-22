"""Appointment identity on the pre-visit row, for the hospital's query API (contract sections 3.1, 17).

``previsit_record`` gains ``patient_number`` (the hospital's patient number as the appointment service
sends it), ``doctor_code`` (the doctor's staff code), ``branch_code`` (the şube code; NULL when the
service sends none) and ``link_cancelled_at`` (when a query found the appointment no longer in the
service's answer; cleared when it is back). All four are new nullable columns: no existing row is
updated. ``previsit_by_patient_day`` is the query's index.

Revision ID: 0025_previsit_query
Revises: 0024_department_discovery
Create Date: 2026-12-22
"""

from alembic import op

revision = "0025_previsit_query"
down_revision = "0024_department_discovery"
branch_labels = None
depends_on = None

DDL = (
    "ALTER TABLE previsit_record ADD COLUMN patient_number text",
    "ALTER TABLE previsit_record ADD COLUMN doctor_code text",
    "ALTER TABLE previsit_record ADD COLUMN branch_code text",
    "ALTER TABLE previsit_record ADD COLUMN link_cancelled_at timestamptz",
    "CREATE INDEX previsit_by_patient_day ON previsit_record (patient_number, visit_date)",
)


def upgrade() -> None:
    for statement in DDL:
        op.execute(statement)


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS previsit_by_patient_day")
    op.execute(
        "ALTER TABLE previsit_record DROP COLUMN IF EXISTS link_cancelled_at,"
        " DROP COLUMN IF EXISTS branch_code, DROP COLUMN IF EXISTS doctor_code,"
        " DROP COLUMN IF EXISTS patient_number"
    )
