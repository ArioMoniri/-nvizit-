-- The reader role of the admin panel's SQL explorer (migration 0027_sql_explorer), for a pod whose database
-- login may not create roles. Without it the explorer answers "unavailable"; nothing else depends on it.
--
--   onvizit_readonly   NOLOGIN. USAGE on the schema `explorer`, SELECT on its masked views, EXECUTE on
--                      explorer.ref (the pseudonym of the views). No other privilege. The api switches to it
--                      (SET LOCAL ROLE) for each explorer query, inside a READ ONLY transaction.
--
-- Run it once, after migration 0027, in the pod's database, as a database administrator (a superuser or a
-- role with CREATEROLE that may grant the role):
--   psql "postgresql://<administrator>@<host>/<pod database>" -f scripts/sql/explorer_role.sql
-- It grants the role to the login that owns the `explorer` schema (the pod's own login). Plain SQL, safe to
-- run again; it changes nothing else.
DO $explorer$
DECLARE
    pod_login text;
BEGIN
    SELECT pg_get_userbyid(nspowner) INTO pod_login FROM pg_namespace WHERE nspname = 'explorer';
    IF pod_login IS NULL THEN
        RAISE NOTICE 'explorer role skipped: the schema explorer is not here. Run the migrations first (onvizitctl migrate), in this database.';
        RETURN;
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'onvizit_readonly') THEN
        CREATE ROLE onvizit_readonly NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION;
    END IF;
    GRANT USAGE ON SCHEMA explorer TO onvizit_readonly;
    GRANT EXECUTE ON FUNCTION explorer.ref(text) TO onvizit_readonly;
    GRANT SELECT ON ALL TABLES IN SCHEMA explorer TO onvizit_readonly;
    EXECUTE format('GRANT onvizit_readonly TO %I', pod_login);
    RAISE NOTICE 'explorer role ready: onvizit_readonly (SELECT on the explorer views only), granted to %.', pod_login;
END
$explorer$;
