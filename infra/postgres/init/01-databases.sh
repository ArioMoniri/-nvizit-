#!/bin/sh
# Runs once, on an empty data directory. One database and one login role per consumer;
# no consumer shares a role or can reach another consumer's database.
set -eu

create() {
  db="$1"; role="$2"; pw="$3"
  psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
    -v role="$role" -v pw="$pw" -v db="$db" <<'SQL'
CREATE ROLE :"role" LOGIN PASSWORD :'pw';
CREATE DATABASE :"db" OWNER :"role" ENCODING 'UTF8' TEMPLATE template0;
REVOKE ALL ON DATABASE :"db" FROM PUBLIC;
SQL
}

create onvizit   onvizit   "$ONVIZIT_DB_PASSWORD"
create keycloak  keycloak  "$KEYCLOAK_DB_PASSWORD"
create unleash   unleash   "$UNLEASH_DB_PASSWORD"
create glitchtip glitchtip "$GLITCHTIP_DB_PASSWORD"

# The application schema is owned by onvizit; the public schema is locked down. onvizit_readonly is the
# reader role of the admin panel's SQL explorer (migration 0027): NOLOGIN, granted to the app login, which
# switches to it for each explorer query; the migration grants it SELECT on the masked views only.
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname onvizit <<'SQL'
CREATE ROLE onvizit_readonly NOLOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOREPLICATION;
GRANT onvizit_readonly TO onvizit;
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT ALL ON SCHEMA public TO onvizit;
CREATE EXTENSION IF NOT EXISTS pgcrypto;
SQL
