"""ICD table versions imported from the admin panel (owner decision 65).

``icd_table_versions`` holds one row per imported table set (what was replaced, on which version it was
built, the manifest hash and a summary: row counts, map coverage, the source statements);
``icd_table_files`` holds the files of each (the tables, the manifest and what travels with them), so a
backup of the database carries them; ``icd_table_activations`` is the write-once list of which version
was made active when and by whom: the last row names the active one, and with no row the built-in WHO
ICD-11 list is in use. None of the three holds patient data or a secret. Additive: no existing table
changes.

Revision ID: 0012_icd_tables
Revises: 0011_runtime_settings
Create Date: 2026-12-19
"""

from alembic import op

revision = "0012_icd_tables"
down_revision = "0011_runtime_settings"
branch_labels = None
depends_on = None

DDL = (
    """
CREATE TABLE icd_table_versions (
    seq bigserial PRIMARY KEY,
    created_at timestamptz NOT NULL,
    created_by varchar(128) NOT NULL,
    base varchar(40),
    changed varchar(8) NOT NULL CHECK (changed IN ('icd10', 'icd11', 'map')),
    manifest_sha256 char(64) NOT NULL,
    summary jsonb NOT NULL
)
""",
    """
CREATE TABLE icd_table_files (
    version_seq bigint NOT NULL REFERENCES icd_table_versions (seq) ON DELETE CASCADE,
    name varchar(64) NOT NULL,
    sha256 char(64) NOT NULL,
    content bytea NOT NULL,
    PRIMARY KEY (version_seq, name)
)
""",
    """
CREATE TABLE icd_table_activations (
    seq bigserial PRIMARY KEY,
    version varchar(40) NOT NULL,
    reason varchar(16) NOT NULL CHECK (reason IN ('activate', 'rollback')),
    activated_at timestamptz NOT NULL,
    activated_by varchar(128) NOT NULL
)
""",
    # onvizit_forbid_mutation() is the write-once guard of revision 0007.
    "CREATE TRIGGER icd_table_activations_append_only BEFORE UPDATE OR DELETE ON icd_table_activations"
    " FOR EACH ROW EXECUTE FUNCTION onvizit_forbid_mutation()",
    "CREATE TRIGGER icd_table_activations_no_truncate BEFORE TRUNCATE ON icd_table_activations"
    " FOR EACH STATEMENT EXECUTE FUNCTION onvizit_forbid_mutation()",
)
TABLES = ("icd_table_activations", "icd_table_files", "icd_table_versions")


def upgrade() -> None:
    for statement in DDL:
        op.execute(statement)


def downgrade() -> None:
    for table in TABLES:
        op.execute(f"DROP TABLE IF EXISTS {table}")
