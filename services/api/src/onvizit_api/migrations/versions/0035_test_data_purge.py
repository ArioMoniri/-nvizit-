"""Test-data purge (on-site request 2026-12-23, ``onvizitctl test-data purge``): test rows only, guards on.

The acceptance rounds leave ``is_test`` pre-visit rows, their revisions and their sessions' events behind.
A purge deletes them, and nothing else can:

- The append-only triggers of ``events``, ``consent_ledger``, ``pii_vault`` and ``previsit_revision`` stay
  enabled. Their functions now let one thing through: a DELETE inside a transaction that set
  ``onvizit.purge_test_data = on`` (``set_config(..., true)``, so it ends with the transaction), of a row
  that belongs to a test visit as the database itself says: a revision of an ``is_test`` row; an event,
  consent or vault row of a session whose start event says ``test`` and names an ``is_test`` row, and to
  which no real row is bound or was written by. Every UPDATE, every other DELETE and every TRUNCATE is
  refused as before. ``previsit_record`` refuses, under that setting, to delete a row that is not
  ``is_test``.
- The owner's DELETE privilege on those three write-once tables is given back here, once, as a visible
  step of this migration (0007 took it); the triggers above are what decide.
- Before a purge deletes an event or a revision it copies its hash skeleton to ``purged_event`` /
  ``purged_revision`` (ids, sequence, hash or content digest, time; no content, no identity), so a daily
  checkpoint written before the purge still verifies. Both tables are write-once.

No DDL runs at purge time.

Revision ID: 0035_test_data_purge
Revises: 0026_department_services
Create Date: 2026-12-23
"""

from alembic import op

revision = "0035_test_data_purge"
down_revision = "0026_department_services"
branch_labels = None
depends_on = None

TABLES = ("purged_event", "purged_revision")
#: The write-once tables a test purge may delete from, and the trigger that guards each.
GUARDED = {
    "events": "onvizit_guard_events",
    "consent_ledger": "onvizit_guard_session_rows",
    "pii_vault": "onvizit_guard_session_rows",
    "previsit_revision": "onvizit_guard_revisions",
}
#: The tables whose owner lost DELETE in 0007 and gets it back (the triggers decide).
REGRANT = ("events", "consent_ledger", "pii_vault")

DDL = (
    """
CREATE TABLE IF NOT EXISTS purged_event (
    id bigint PRIMARY KEY,
    session_id uuid NOT NULL,
    seq integer NOT NULL,
    hash varchar(64) NOT NULL,
    at timestamptz NOT NULL
)
""",
    """
CREATE TABLE IF NOT EXISTS purged_revision (
    previsit_id uuid NOT NULL,
    revision integer NOT NULL,
    content_sha256 char(64) NOT NULL,
    written_at timestamptz NOT NULL,
    PRIMARY KEY (previsit_id, revision)
)
""",
    # Whether a purge of test data runs in this transaction (set_config(..., true) only).
    """
CREATE OR REPLACE FUNCTION onvizit_purging_test_data() RETURNS boolean LANGUAGE sql STABLE AS $$
    SELECT coalesce(current_setting('onvizit.purge_test_data', true), '') = 'on'
$$
""",
    # A session of a test visit only: its start event says test and names an is_test row, and no real
    # row is bound to it or was written by it. ``start`` is the start event's payload.
    """
CREATE OR REPLACE FUNCTION onvizit_test_session(sid uuid, start jsonb)
RETURNS boolean LANGUAGE sql STABLE AS $$
    SELECT sid IS NOT NULL
       AND start IS NOT NULL
       AND start->>'test' = 'true'
       AND EXISTS (SELECT 1 FROM previsit_record p WHERE p.is_test AND p.id::text = start->>'previsit_id')
       AND NOT EXISTS (SELECT 1 FROM previsit_record q WHERE NOT q.is_test AND q.session_id = sid)
       AND NOT EXISTS (
           SELECT 1 FROM previsit_revision r JOIN previsit_record q ON q.id = r.previsit_id
           WHERE NOT q.is_test AND r.session_id = sid
       )
$$
""",
    """
CREATE OR REPLACE FUNCTION onvizit_guard_events() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    start jsonb;
BEGIN
    IF TG_OP = 'DELETE' AND onvizit_purging_test_data() THEN
        IF OLD.seq = 1 THEN
            start := OLD.payload;
        ELSE
            SELECT e.payload INTO start FROM events e WHERE e.session_id = OLD.session_id AND e.seq = 1;
        END IF;
        IF onvizit_test_session(OLD.session_id, start) THEN
            RETURN OLD;
        END IF;
    END IF;
    RAISE EXCEPTION 'append-only table %: % is forbidden', TG_TABLE_NAME, TG_OP
        USING ERRCODE = 'insufficient_privilege',
              DETAIL = 'Audit, ledger and hash-chain rows are write-once (WORM).',
              HINT = 'Record a correction as a new row; rows are never changed or removed.';
END;
$$
""",
    """
CREATE OR REPLACE FUNCTION onvizit_guard_session_rows() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE
    start jsonb;
BEGIN
    IF TG_OP = 'DELETE' AND onvizit_purging_test_data() AND OLD.session_id IS NOT NULL THEN
        SELECT e.payload INTO start FROM events e WHERE e.session_id = OLD.session_id AND e.seq = 1;
        IF onvizit_test_session(OLD.session_id, start) THEN
            RETURN OLD;
        END IF;
    END IF;
    RAISE EXCEPTION 'append-only table %: % is forbidden', TG_TABLE_NAME, TG_OP
        USING ERRCODE = 'insufficient_privilege',
              DETAIL = 'Audit, ledger and hash-chain rows are write-once (WORM).',
              HINT = 'Record a correction as a new row; rows are never changed or removed.';
END;
$$
""",
    """
CREATE OR REPLACE FUNCTION onvizit_guard_revisions() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' AND onvizit_purging_test_data()
       AND EXISTS (SELECT 1 FROM previsit_record p WHERE p.id = OLD.previsit_id AND p.is_test) THEN
        RETURN OLD;
    END IF;
    RAISE EXCEPTION 'append-only table %: % is forbidden', TG_TABLE_NAME, TG_OP
        USING ERRCODE = 'insufficient_privilege',
              DETAIL = 'Audit, ledger and hash-chain rows are write-once (WORM).',
              HINT = 'Record a correction as a new row; rows are never changed or removed.';
END;
$$
""",
    # Under the purge setting a real pre-visit row is never deleted (its history protects it otherwise).
    """
CREATE OR REPLACE FUNCTION onvizit_guard_record_delete() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF onvizit_purging_test_data() AND NOT OLD.is_test THEN
        RAISE EXCEPTION 'previsit_record: only test rows are deleted by a test-data purge'
            USING ERRCODE = 'insufficient_privilege';
    END IF;
    RETURN OLD;
END;
$$
""",
    "DROP TRIGGER IF EXISTS previsit_record_purge_guard ON previsit_record",
    "CREATE TRIGGER previsit_record_purge_guard BEFORE DELETE ON previsit_record "
    "FOR EACH ROW EXECUTE FUNCTION onvizit_guard_record_delete()",
)

# The owner of each table, by name, so the grant works whichever role runs the migration (as in 0007).
OWNER_PRIVILEGES = """
DO $$
DECLARE
    t text;
    owner_name text;
BEGIN
    FOREACH t IN ARRAY ARRAY[{tables}] LOOP
        SELECT pg_get_userbyid(c.relowner) INTO owner_name FROM pg_class c WHERE c.oid = t::regclass;
        EXECUTE format('{verb} DELETE ON TABLE %I {direction} %I', t, owner_name);
    END LOOP;
END
$$
"""


def _owner_delete(verb: str, direction: str) -> str:
    tables = ", ".join(f"'{t}'" for t in REGRANT)
    return OWNER_PRIVILEGES.format(tables=tables, verb=verb, direction=direction)


def upgrade() -> None:
    for statement in DDL:
        op.execute(statement)
    # onvizit_forbid_mutation() exists since 0001 and guards the skeleton tables as it is.
    for table in TABLES:
        op.execute(f"DROP TRIGGER IF EXISTS {table}_append_only ON {table}")
        op.execute(f"DROP TRIGGER IF EXISTS {table}_no_truncate ON {table}")
        op.execute(
            f"CREATE TRIGGER {table}_append_only BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION onvizit_forbid_mutation()"
        )
        op.execute(
            f"CREATE TRIGGER {table}_no_truncate BEFORE TRUNCATE ON {table} "
            "FOR EACH STATEMENT EXECUTE FUNCTION onvizit_forbid_mutation()"
        )
    # The same trigger names (an erasure switches ``previsit_revision_append_only`` by name), new functions.
    for table, function in GUARDED.items():
        op.execute(f"DROP TRIGGER IF EXISTS {table}_append_only ON {table}")
        op.execute(
            f"CREATE TRIGGER {table}_append_only BEFORE UPDATE OR DELETE ON {table} "
            f"FOR EACH ROW EXECUTE FUNCTION {function}()"
        )
    op.execute(_owner_delete("GRANT", "TO"))


def downgrade() -> None:
    op.execute(_owner_delete("REVOKE", "FROM"))
    for table in GUARDED:
        op.execute(f"DROP TRIGGER {table}_append_only ON {table}")
        op.execute(
            f"CREATE TRIGGER {table}_append_only BEFORE UPDATE OR DELETE ON {table} "
            "FOR EACH ROW EXECUTE FUNCTION onvizit_forbid_mutation()"
        )
    op.execute("DROP TRIGGER IF EXISTS previsit_record_purge_guard ON previsit_record")
    for function in (
        "onvizit_guard_record_delete()",
        "onvizit_guard_revisions()",
        "onvizit_guard_session_rows()",
        "onvizit_guard_events()",
        "onvizit_test_session(uuid, jsonb)",
        "onvizit_purging_test_data()",
    ):
        op.execute(f"DROP FUNCTION IF EXISTS {function}")
    for table in reversed(TABLES):
        op.execute(f"DROP TABLE IF EXISTS {table}")
