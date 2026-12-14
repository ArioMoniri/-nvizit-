"""Write-once (WORM) audit and ledger tables, daily chain-head checkpoints, keyed withdrawal-code hashes.

WORM: the audit, ledger and hash-chain tables already refuse UPDATE, DELETE and TRUNCATE by trigger
(0001, 0006). This adds the second layer: the table owner (the role the migrations and the api run as;
there is one role per database, infra/postgres/init) and PUBLIC lose the UPDATE, DELETE and TRUNCATE
privileges on them, and the trigger message names the rule. Only a deliberate, visible DDL step (GRANT,
DISABLE TRIGGER) by the owner, or a superuser, could change a row; the daily checkpoints with qualified
timestamps (below) make even a consistent rewrite of a whole chain detectable.

audit_checkpoints: one row per day with the head (last id, row count, head hash) of every chain:
``admin_audit.v1``, ``data_access.v1``, ``medlog`` and ``events`` (a digest over every session's head) and
the sha256 of that document. audit_checkpoint_timestamps: the RFC 3161 time-stamp token over that digest
from the configured qualified time-stamp authority (ONVIZIT_TSA_URL). Both write-once.

research_records.code_hash_scheme: ``sha256`` for rows written before this change (unkeyed), ``hmac`` for
keyed rows (the default from now on), ``hmac_wrapped`` for old rows re-keyed without the code
(onvizit_api.codehash). The consent ledger keeps its old unkeyed rows (write-once) and is read both ways.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-14
"""

from alembic import op

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None

#: Every write-once table: audit streams, hash chains, ledgers and their checkpoints.
WORM_TABLES = (
    "events",
    "consent_ledger",
    "medlog",
    "audit_log",
    "pii_vault",
    "signed_documents",
    "pack_promotions",
    "recordings",
    "stats_reset",
    "gpu_usage",
    "audit_checkpoints",
    "audit_checkpoint_timestamps",
)
#: Of these, the ones that had no trigger before this revision.
NEW_TRIGGERS = ("gpu_usage", "audit_checkpoints", "audit_checkpoint_timestamps")

FORBID_V1 = """
CREATE OR REPLACE FUNCTION onvizit_forbid_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'append-only table %: % is forbidden', TG_TABLE_NAME, TG_OP
        USING ERRCODE = 'insufficient_privilege';
END;
$$
"""

FORBID_V2 = """
CREATE OR REPLACE FUNCTION onvizit_forbid_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'append-only table %: % is forbidden', TG_TABLE_NAME, TG_OP
        USING ERRCODE = 'insufficient_privilege',
              DETAIL = 'Audit, ledger and hash-chain rows are write-once (WORM).',
              HINT = 'Record a correction as a new row; rows are never changed or removed.';
END;
$$
"""

CHECKPOINT_DDL = (
    """
CREATE TABLE audit_checkpoints (
    id bigserial PRIMARY KEY,
    day date NOT NULL UNIQUE,
    heads jsonb NOT NULL,
    digest char(64) NOT NULL,
    created_at timestamptz NOT NULL
)
""",
    """
CREATE TABLE audit_checkpoint_timestamps (
    id bigserial PRIMARY KEY,
    checkpoint_id bigint NOT NULL UNIQUE REFERENCES audit_checkpoints (id),
    tsa_host varchar(255) NOT NULL,
    token bytea NOT NULL,
    gen_time timestamptz NOT NULL,
    serial varchar(64) NOT NULL,
    created_at timestamptz NOT NULL
)
""",
)

# The owner of each table, by name, so the revoke works whichever role runs the migration.
OWNER_PRIVILEGES = """
DO $$
DECLARE
    t text;
    owner_name text;
BEGIN
    FOREACH t IN ARRAY ARRAY[{tables}] LOOP
        SELECT pg_get_userbyid(c.relowner) INTO owner_name FROM pg_class c WHERE c.oid = t::regclass;
        EXECUTE format('{verb} UPDATE, DELETE, TRUNCATE ON TABLE %I {direction} %I', t, owner_name);
    END LOOP;
END
$$
"""


def _owner_privileges(verb: str, direction: str) -> str:
    tables = ", ".join(f"'{t}'" for t in WORM_TABLES)
    return OWNER_PRIVILEGES.format(tables=tables, verb=verb, direction=direction)


def upgrade() -> None:
    op.execute(FORBID_V2)
    for ddl in CHECKPOINT_DDL:
        op.execute(ddl)
    for table in NEW_TRIGGERS:
        op.execute(
            f"CREATE TRIGGER {table}_append_only BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION onvizit_forbid_mutation()"
        )
        op.execute(
            f"CREATE TRIGGER {table}_no_truncate BEFORE TRUNCATE ON {table} "
            "FOR EACH STATEMENT EXECUTE FUNCTION onvizit_forbid_mutation()"
        )
    op.execute(f"REVOKE UPDATE, DELETE, TRUNCATE ON TABLE {', '.join(WORM_TABLES)} FROM PUBLIC")
    op.execute(_owner_privileges("REVOKE", "FROM"))

    # Existing rows hold the unkeyed hash; every new row is keyed.
    op.execute(
        "ALTER TABLE research_records ADD COLUMN code_hash_scheme varchar(16) NOT NULL DEFAULT 'sha256' "
        "CHECK (code_hash_scheme IN ('sha256', 'hmac', 'hmac_wrapped'))"
    )
    op.execute("ALTER TABLE research_records ALTER COLUMN code_hash_scheme SET DEFAULT 'hmac'")


def downgrade() -> None:
    # Keyed hashes cannot be turned back into unkeyed ones: a downgrade keeps them in the column, and the
    # previous code no longer finds those codes. Withdrawal then needs the record id (manual procedure).
    op.execute("ALTER TABLE research_records DROP COLUMN code_hash_scheme")
    op.execute(_owner_privileges("GRANT", "TO"))
    for table in ("audit_checkpoint_timestamps", "audit_checkpoints"):
        op.execute(f"DROP TABLE {table}")
    for suffix in ("append_only", "no_truncate"):
        op.execute(f"DROP TRIGGER gpu_usage_{suffix} ON gpu_usage")
    op.execute(FORBID_V1)
