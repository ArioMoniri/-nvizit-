"""Acceptance test patients (owner decision 99) and the test mark of a pre-visit row.

``acceptance_patient`` holds the go-live test identities the owner creates in the admin panel at move time:
a label, a T.C. number with a valid checksum, the person's display fields and one same-day appointment
(department, doctor, time). The booth's lookup answers such a number from this table, never from the
appointment service, and every pre-visit row it leads to carries ``is_test = true``: left out of the
records list, its counts and research. ``onvizitctl acceptance`` reads the identities from here.

Revision ID: 0017_acceptance_patients
Revises: 0016_department_forms
Create Date: 2026-12-20
"""

from alembic import op

revision = "0017_acceptance_patients"
down_revision = "0016_department_forms"
branch_labels = None
depends_on = None

DDL = (
    """
CREATE TABLE acceptance_patient (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    label varchar(32) NOT NULL UNIQUE,
    tc char(11) NOT NULL UNIQUE,
    first_name varchar(64) NOT NULL,
    last_name varchar(64) NOT NULL,
    sex varchar(1) CHECK (sex IN ('F', 'M')),
    age_years integer CHECK (age_years BETWEEN 0 AND 120),
    department_code varchar(64) NOT NULL,
    department_name varchar(128) NOT NULL,
    doctor_name varchar(128) NOT NULL,
    appointment_time time,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    updated_by varchar(128) NOT NULL
)
""",
    "ALTER TABLE previsit_record ADD COLUMN is_test boolean NOT NULL DEFAULT false",
)


def upgrade() -> None:
    for statement in DDL:
        op.execute(statement)


def downgrade() -> None:
    op.execute("ALTER TABLE previsit_record DROP COLUMN is_test")
    op.execute("DROP TABLE acceptance_patient")
