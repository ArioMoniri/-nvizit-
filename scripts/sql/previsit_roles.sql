-- Optional roles for the owner's own service (docs/contracts/onprem-v1.md section 3.4).
--
--   onvizit_previsit_reader   SELECT on previsit_record and previsit_revision. Cannot write.
--   onvizit_context_writer    may create an 'empty' row (tc, appointment_id, visit_date) and write
--                             previous_context / previous_context_at. Cannot read or change the form JSON,
--                             the HTML page, red, status or any other column the booth writes.
--
-- Both are NOLOGIN group roles with no password. After this script, grant them to the login the service
-- uses, for example:   GRANT onvizit_previsit_reader, onvizit_context_writer TO <service_login>;
--
-- Run it once, after migration 0008, in the booth's database, as the user that owns the tables:
--   psql "$DATABASE_URL" -f scripts/sql/previsit_roles.sql
-- It is plain SQL (no psql commands), safe to run again, and changes nothing else.
--
-- If the database user handed over with the pod may not create roles, the script changes nothing and says
-- so in a NOTICE. Then a database administrator runs it instead, or creates the two roles and re-runs it.
DO $roles$
DECLARE
    may_create boolean;
    missing    text[] := '{}';
    wanted     text;
BEGIN
    IF to_regclass('previsit_record') IS NULL OR to_regclass('previsit_revision') IS NULL THEN
        RAISE NOTICE 'previsit roles skipped: the pre-visit tables are not here. Run migration 0008 first, in this database.';
        RETURN;
    END IF;

    SELECT rolsuper OR rolcreaterole INTO may_create FROM pg_roles WHERE rolname = current_user;
    FOREACH wanted IN ARRAY ARRAY['onvizit_previsit_reader', 'onvizit_context_writer'] LOOP
        IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = wanted) THEN
            missing := missing || wanted;
        END IF;
    END LOOP;

    IF cardinality(missing) > 0 AND NOT coalesce(may_create, false) THEN
        RAISE NOTICE 'previsit roles skipped: user "%" may not create roles (no CREATEROLE). Nothing was changed. Ask a database administrator to run this script, or to create the roles % and then run it again.',
            current_user, array_to_string(missing, ', ');
        RETURN;
    END IF;

    FOREACH wanted IN ARRAY missing LOOP
        EXECUTE format('CREATE ROLE %I NOLOGIN', wanted);
    END LOOP;

    GRANT SELECT ON previsit_record, previsit_revision TO onvizit_previsit_reader;

    GRANT SELECT (id, tc, appointment_id, visit_date, status, previous_context, previous_context_at)
        ON previsit_record TO onvizit_context_writer;
    GRANT INSERT (tc, appointment_id, visit_date, previous_context, previous_context_at)
        ON previsit_record TO onvizit_context_writer;
    GRANT UPDATE (previous_context, previous_context_at)
        ON previsit_record TO onvizit_context_writer;

    RAISE NOTICE 'previsit roles ready: onvizit_previsit_reader (read only), onvizit_context_writer (previous-visit context only). Grant them to the login of the service.';
END
$roles$;
