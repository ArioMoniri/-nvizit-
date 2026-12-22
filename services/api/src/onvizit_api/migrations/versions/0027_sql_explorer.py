"""The admin panel's read-only SQL explorer: the ``explorer`` schema, its reader role, the pseudonym key and
the saved queries.

``explorer``: a schema of masked views, one per table (``onvizit_api.sql_explorer_views``; made again after
every migration run by ``migrations/env.py``, so this revision only makes the empty schema).
``onvizit_readonly``: a NOLOGIN role with USAGE on ``explorer`` and SELECT on its views, nothing else. The api
switches to it (``SET LOCAL ROLE``) for each explorer query, inside a READ ONLY transaction. The role is made
here when the login running the migration may make roles (the bundled database, a database created by the
installer, the development stack); otherwise this revision makes everything else, says so in a NOTICE, and
the explorer answers "unavailable" until a database administrator runs ``scripts/sql/explorer_role.sql``.
A role belongs to the whole server: a downgrade leaves it in place.
``explorer.ref(text)``: a 16-hex keyed pseudonym (sha-256 over a random key and the value) for the TC number
and the appointment id in the views. SECURITY DEFINER, so the key in ``explorer_key`` stays unreadable to the
role. ``explorer_saved_query``: an admin's saved queries (name and text), by account. No patient data.

Revision ID: 0027_sql_explorer
Revises: 0026_department_services
Create Date: 2026-12-22
"""

from alembic import op

revision = "0027_sql_explorer"
down_revision = "0026_department_services"
branch_labels = None
depends_on = None

DDL = (
    "CREATE SCHEMA IF NOT EXISTS explorer",
    "REVOKE ALL ON SCHEMA explorer FROM PUBLIC",
    """
CREATE TABLE explorer_key (
    id smallint PRIMARY KEY CHECK (id = 1),
    secret char(64) NOT NULL
)
""",
    # gen_random_uuid() draws from the server's strong random source (PostgreSQL 13 and later).
    "INSERT INTO explorer_key (id, secret) SELECT 1, encode(sha256(convert_to("
    "gen_random_uuid()::text || gen_random_uuid()::text || gen_random_uuid()::text, 'UTF8')), 'hex')",
    "REVOKE ALL ON explorer_key FROM PUBLIC",
    """
CREATE FUNCTION explorer.ref(value text) RETURNS text
LANGUAGE sql STABLE SECURITY DEFINER SET search_path = pg_catalog AS $$
    SELECT CASE WHEN value IS NULL THEN NULL
                ELSE left(encode(sha256(convert_to(k.secret || ':' || value, 'UTF8')), 'hex'), 16) END
    FROM public.explorer_key k WHERE k.id = 1
$$
""",
    "REVOKE ALL ON FUNCTION explorer.ref(text) FROM PUBLIC",
    """
CREATE TABLE explorer_saved_query (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_sub varchar(128) NOT NULL,
    name varchar(120) NOT NULL,
    sql text NOT NULL,
    created_at timestamptz NOT NULL,
    updated_at timestamptz NOT NULL,
    CONSTRAINT explorer_saved_query_one_name UNIQUE (owner_sub, name)
)
""",
)

ROLE_BLOCK = """
DO $role$
DECLARE
    may_create boolean;
    may_grant boolean;
BEGIN
    SELECT rolsuper OR rolcreaterole INTO may_create FROM pg_roles WHERE rolname = current_user;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'onvizit_readonly') THEN
        IF NOT coalesce(may_create, false) THEN
            RAISE NOTICE 'sql explorer: user "%" may not create roles; the role onvizit_readonly is '
                'missing and the explorer stays unavailable. Ask a database administrator to run '
                'scripts/sql/explorer_role.sql.', current_user;
            RETURN;
        END IF;
        BEGIN
            CREATE ROLE onvizit_readonly NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION;
        EXCEPTION WHEN duplicate_object THEN
            NULL;  -- made at the same moment by a migration of another database on this server
        END;
    END IF;
    GRANT USAGE ON SCHEMA explorer TO onvizit_readonly;
    GRANT EXECUTE ON FUNCTION explorer.ref(text) TO onvizit_readonly;
    SELECT rolsuper INTO may_grant FROM pg_roles WHERE rolname = current_user;
    IF NOT coalesce(may_grant, false) THEN
        may_grant := pg_has_role(current_user, 'onvizit_readonly', 'MEMBER WITH ADMIN OPTION');
    END IF;
    IF coalesce(may_grant, false) THEN
        EXECUTE format('GRANT onvizit_readonly TO %I', current_user);
    ELSIF NOT pg_has_role(current_user, 'onvizit_readonly', 'MEMBER') THEN
        RAISE NOTICE 'sql explorer: user "%" is not a member of onvizit_readonly; the explorer stays '
            'unavailable. Ask a database administrator to run scripts/sql/explorer_role.sql.', current_user;
    END IF;
END
$role$
"""


def upgrade() -> None:
    for statement in DDL:
        op.execute(statement)
    op.execute(ROLE_BLOCK)


def downgrade() -> None:
    op.execute("DROP SCHEMA IF EXISTS explorer CASCADE")
    op.execute("DROP TABLE IF EXISTS explorer_saved_query")
    op.execute("DROP TABLE IF EXISTS explorer_key")
