"""The appointment service's department list, imported once (``onvizitctl department-route import``).

``department_form_routes.service_id``: the service's numeric department id beside its service code (the
appointment service may send either; the id arrives in ``appointments[].department.id``), without leading
zeros. ``department_form_routes.form_code``: the service code of the imported examination form the
department uses, when the form was found under another code or by its name.
``department_service_imports``: one row per real import run with its counts and lists (the services that
found a form, those without a form or without a pack, the forms no service names). Department codes and
names only, no patient data. The CSV file itself is never kept.

Revision ID: 0025_department_services
Revises: 0024_department_discovery
Create Date: 2026-12-22
"""

from alembic import op

revision = "0025_department_services"
down_revision = "0024_department_discovery"
branch_labels = None
depends_on = None

DDL = (
    "ALTER TABLE department_form_routes ADD COLUMN service_id varchar(16)",
    "ALTER TABLE department_form_routes ADD COLUMN form_code varchar(8)",
    "CREATE UNIQUE INDEX department_form_routes_service_id ON department_form_routes (service_id)"
    " WHERE service_id IS NOT NULL",
    """
CREATE TABLE department_service_imports (
    seq bigserial PRIMARY KEY,
    created_at timestamptz NOT NULL,
    created_by varchar(128) NOT NULL,
    source_sha256 varchar(64) NOT NULL,
    summary jsonb NOT NULL
)
""",
)


def upgrade() -> None:
    for statement in DDL:
        op.execute(statement)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS department_service_imports")
    op.execute("DROP INDEX IF EXISTS department_form_routes_service_id")
    op.execute("ALTER TABLE department_form_routes DROP COLUMN IF EXISTS form_code")
    op.execute("ALTER TABLE department_form_routes DROP COLUMN IF EXISTS service_id")
