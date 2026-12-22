-- Manual fallback for the admin panel's SQL explorer (migration 0030_sql_explorer). The installer and
-- `onvizitctl db init-local` / `onvizitctl db explorer-login` do all of this by themselves on the bundled
-- database and on a database created with an administrator login; this script is for a database handed
-- over with a login that may not create roles. Without it the explorer answers "unavailable"; nothing
-- else depends on it.
--
--   onvizit_readonly         NOLOGIN. USAGE on the schema `explorer`, SELECT on its masked views, EXECUTE on
--                            explorer.ref (the pseudonym of the views). No other privilege.
--   onvizit_explorer_login   the explorer's own login: NOINHERIT, a member of onvizit_readonly and of nothing
--                            else, read-only by default. The api connects as it on a pool of its own.
--
-- As a database administrator, in the pod's database, after the migrations (onvizitctl migrate):
--   1. make the login with a password of your choice (it never goes into a file of the repository):
--        CREATE ROLE onvizit_explorer_login LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE
--          NOREPLICATION NOBYPASSRLS CONNECTION LIMIT 8 PASSWORD '<password>';
--   2. psql "postgresql://<administrator>@<host>/<pod database>" -f scripts/sql/explorer_role.sql
--   3. on the pod: onvizitctl secrets set ONVIZIT_SQL_EXPLORER_DATABASE_PASSWORD, then restart the api.
-- Plain SQL, safe to run again; it changes nothing else.
DO $explorer$
BEGIN
    IF to_regnamespace('explorer') IS NULL THEN
        RAISE NOTICE 'explorer roles skipped: the schema explorer is not here. Run the migrations first (onvizitctl migrate), in this database.';
        RETURN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'onvizit_readonly') THEN
        CREATE ROLE onvizit_readonly NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION;
    END IF;
    GRANT USAGE ON SCHEMA explorer TO onvizit_readonly;
    GRANT EXECUTE ON FUNCTION explorer.ref(text) TO onvizit_readonly;
    GRANT SELECT ON ALL TABLES IN SCHEMA explorer TO onvizit_readonly;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'onvizit_explorer_login') THEN
        RAISE NOTICE 'explorer reader role ready; the login onvizit_explorer_login is missing: make it (step 1) and run this script again.';
        RETURN;
    END IF;
    ALTER ROLE onvizit_explorer_login NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION NOBYPASSRLS;
    ALTER ROLE onvizit_explorer_login SET default_transaction_read_only = on;
    GRANT onvizit_readonly TO onvizit_explorer_login;
    EXECUTE format('GRANT CONNECT ON DATABASE %I TO onvizit_explorer_login', current_database());
    RAISE NOTICE 'explorer ready: onvizit_explorer_login may switch to onvizit_readonly (SELECT on the explorer views only).';
END
$explorer$;
