"""Runtime settings (RB-11): the table the admin panel edits and its write-once history.

``runtime_settings`` holds one row per setting that was changed from its default (key, JSON value, the
number of the change that wrote it). ``runtime_settings_history`` holds every change, numbered without
gaps; the database refuses UPDATE, DELETE and TRUNCATE on it. Neither table holds a secret or any
patient data. Both are additive: no existing table changes, and with no rows every setting has the
default from ``onvizit_api.settings_registry``.

Revision ID: 0011_runtime_settings
Revises: 0010
Create Date: 2026-12-19
"""

from alembic import op

revision = "0011_runtime_settings"
down_revision = "0010"
branch_labels = None
depends_on = None

DDL = (
    """
CREATE TABLE runtime_settings (
    key varchar(64) PRIMARY KEY,
    value jsonb NOT NULL,
    version bigint NOT NULL CHECK (version > 0),
    updated_at timestamptz NOT NULL,
    updated_by varchar(128) NOT NULL
)
""",
    """
CREATE TABLE runtime_settings_history (
    version bigint PRIMARY KEY CHECK (version > 0),
    key varchar(64) NOT NULL,
    old_value jsonb NOT NULL,
    new_value jsonb NOT NULL,
    forced boolean NOT NULL DEFAULT false,
    changed_at timestamptz NOT NULL,
    changed_by varchar(128) NOT NULL
)
""",
    "CREATE INDEX ix_runtime_settings_history_key ON runtime_settings_history (key, version)",
    # onvizit_forbid_mutation() is the write-once guard of revision 0007.
    "CREATE TRIGGER runtime_settings_history_append_only BEFORE UPDATE OR DELETE ON runtime_settings_history"
    " FOR EACH ROW EXECUTE FUNCTION onvizit_forbid_mutation()",
    "CREATE TRIGGER runtime_settings_history_no_truncate BEFORE TRUNCATE ON runtime_settings_history"
    " FOR EACH STATEMENT EXECUTE FUNCTION onvizit_forbid_mutation()",
)
TABLES = ("runtime_settings_history", "runtime_settings")


def upgrade() -> None:
    for statement in DDL:
        op.execute(statement)


def downgrade() -> None:
    for table in TABLES:
        op.execute(f"DROP TABLE IF EXISTS {table}")
