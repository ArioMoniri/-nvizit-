"""Department examination forms imported from the admin panel (owner decisions 89 and 91).

``department_form_imports`` holds one row per uploaded export: who and when, the hash of the file and
the selectors of the general form's fields (the same on every department's page), never the file;
``department_form_versions`` one neutral field map per department and change, with the filler's
selector map; ``department_form_activations`` is the write-once list of which version a service code
uses (the last row per code; ``version`` NULL: none, the general map); ``department_form_routes`` maps a
service code to the question pack it is interviewed with, editable in the panel. None of the four holds
patient data, an address of the source system or a secret. Additive: no existing table changes.

Revision ID: 0017_department_forms
Revises: 0014_question_catalogue
Create Date: 2026-12-19
"""

from alembic import op

revision = "0017_department_forms"
down_revision = "0014_question_catalogue"
branch_labels = None
depends_on = None

DDL = (
    """
CREATE TABLE department_form_imports (
    seq bigserial PRIMARY KEY,
    created_at timestamptz NOT NULL,
    created_by varchar(128) NOT NULL,
    source_sha256 char(64) NOT NULL,
    general_selectors jsonb NOT NULL,
    summary jsonb NOT NULL
)
""",
    """
CREATE TABLE department_form_versions (
    seq bigserial PRIMARY KEY,
    import_seq bigint NOT NULL REFERENCES department_form_imports (seq),
    service_code varchar(8) NOT NULL,
    version varchar(48) NOT NULL UNIQUE,
    form_sha256 char(64) NOT NULL,
    field_map jsonb NOT NULL,
    selectors jsonb NOT NULL,
    summary jsonb NOT NULL,
    created_at timestamptz NOT NULL,
    created_by varchar(128) NOT NULL
)
""",
    "CREATE INDEX department_form_versions_code ON department_form_versions (service_code, seq)",
    """
CREATE TABLE department_form_activations (
    seq bigserial PRIMARY KEY,
    service_code varchar(8) NOT NULL,
    version varchar(48) REFERENCES department_form_versions (version),
    reason varchar(16) NOT NULL CHECK (reason IN ('activate', 'rollback', 'deactivate')),
    activated_at timestamptz NOT NULL,
    activated_by varchar(128) NOT NULL
)
""",
    "CREATE INDEX department_form_activations_code ON department_form_activations (service_code, seq)",
    """
CREATE TABLE department_form_routes (
    service_code varchar(8) PRIMARY KEY,
    service_name varchar(160) NOT NULL,
    department varchar(48) NOT NULL,
    updated_at timestamptz NOT NULL,
    updated_by varchar(128) NOT NULL
)
""",
    # onvizit_forbid_mutation() is the write-once guard of revision 0007.
    "CREATE TRIGGER department_form_activations_append_only BEFORE UPDATE OR DELETE"
    " ON department_form_activations FOR EACH ROW EXECUTE FUNCTION onvizit_forbid_mutation()",
    "CREATE TRIGGER department_form_activations_no_truncate BEFORE TRUNCATE ON department_form_activations"
    " FOR EACH STATEMENT EXECUTE FUNCTION onvizit_forbid_mutation()",
)
TABLES = (
    "department_form_routes",
    "department_form_activations",
    "department_form_versions",
    "department_form_imports",
)


def upgrade() -> None:
    for statement in DDL:
        op.execute(statement)


def downgrade() -> None:
    for table in TABLES:
        op.execute(f"DROP TABLE IF EXISTS {table}")
