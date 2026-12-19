"""The pre-visit row, its revision history and the lookup ticket (docs/contracts/onprem-v1.md section 3).

previsit_record: one row per person per appointment, with plain readable columns (owner decision: the
owner's own service reads it with SQL). The TC number, the appointment id, everything the appointment
service returned, the form JSON, the HTML page, the previous-visit context, the red boolean and the
dates are ordinary TEXT / JSONB / DATE columns. Nothing is sealed per record; protection is database
roles (scripts/sql/previsit_roles.sql, optional, run separately) and disk encryption on the pod.

The row is kept. Nothing in this revision deletes or expires it.

Triggers:
- red is latched: an UPDATE that takes ``red`` from true to anything else is refused, and ``red_at`` keeps
  the first time it was given;
- ``updated_at`` is the time of every UPDATE;
- previsit_revision is append-only: UPDATE, DELETE and TRUNCATE are refused (the same function as the
  audit tables). Erasure for one person is a privileged, documented procedure, not an application path.

lookup_ticket: one appointment lookup result, short-lived. ``onvizit_sweep_lookup_tickets()`` deletes the
expired tickets and returns how many; it touches no other table.

Additive: no existing table, function, trigger or privilege changes, and nothing reads these tables until
the on-prem profile is on. The downgrade drops the three tables WITH their rows: export first.

Revision ID: 0008
Revises: 0007
Create Date: 2026-12-19
"""

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None

RECORD_DDL = """
CREATE TABLE previsit_record (
  id                        uuid        PRIMARY KEY DEFAULT gen_random_uuid(),
  tc                        text        NOT NULL CHECK (tc ~ '^[0-9]{11}$'),
  appointment_id            text        NOT NULL CHECK (appointment_id <> ''),
  identifiers               jsonb       NOT NULL DEFAULT '{}'::jsonb,
  visit_date                date        NOT NULL,
  appointment_time          time,
  department                text,
  department_code           text,
  doctor                    text,
  previous_context          jsonb,
  previous_context_at       timestamptz,
  status                    text        NOT NULL DEFAULT 'empty'
                            CHECK (status IN ('empty', 'in_progress', 'filled')),
  revision                  integer     NOT NULL DEFAULT 0,
  session_id                uuid,
  content_json              jsonb,
  html                      text,
  patient_story             text,
  patient_story_approved_at timestamptz,
  red                       boolean     NOT NULL DEFAULT false,
  red_at                    timestamptz,
  research_refs             jsonb,
  created_at                timestamptz NOT NULL DEFAULT now(),
  updated_at                timestamptz NOT NULL DEFAULT now(),
  written_on                date,
  written_at                timestamptz,
  CONSTRAINT previsit_one_per_appointment UNIQUE (tc, appointment_id),
  CONSTRAINT previsit_filled_has_content CHECK (
    status <> 'filled'
    OR (content_json IS NOT NULL AND html IS NOT NULL AND revision >= 1
        AND written_on IS NOT NULL AND written_at IS NOT NULL)
  ),
  CONSTRAINT previsit_red_has_time CHECK (NOT red OR red_at IS NOT NULL)
)
"""

REVISION_DDL = """
CREATE TABLE previsit_revision (
  previsit_id    uuid        NOT NULL REFERENCES previsit_record (id),
  revision       integer     NOT NULL CHECK (revision >= 1),
  session_id     uuid        NOT NULL,
  change_kind    text        NOT NULL CHECK (change_kind IN ('initial', 'part', 'restart')),
  changed_parts  text[]      NOT NULL DEFAULT '{}',
  content_json   jsonb       NOT NULL,
  html           text        NOT NULL,
  patient_story  text,
  red            boolean     NOT NULL,
  content_sha256 char(64)    NOT NULL,
  written_on     date        NOT NULL,
  written_at     timestamptz NOT NULL,
  PRIMARY KEY (previsit_id, revision)
)
"""

TICKET_DDL = """
CREATE TABLE lookup_ticket (
  id         uuid        PRIMARY KEY,
  kiosk_id   text        NOT NULL,
  tc         text        NOT NULL,
  result     jsonb       NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now(),
  expires_at timestamptz NOT NULL
)
"""

# The message names the rule and nothing of the row: it ends up in the caller's error and the server log.
RECORD_GUARD = """
CREATE FUNCTION onvizit_previsit_record_guard() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF OLD.red AND NEW.red IS DISTINCT FROM true THEN
        RAISE EXCEPTION 'previsit_record: red is latched and cannot return to false'
            USING ERRCODE = 'check_violation',
                  HINT = 'An edit, a reopening or a restart keeps red = true.';
    END IF;
    IF OLD.red_at IS NOT NULL THEN
        NEW.red_at := OLD.red_at;
    END IF;
    NEW.updated_at := now();
    RETURN NEW;
END;
$$
"""

SWEEP = """
CREATE FUNCTION onvizit_sweep_lookup_tickets() RETURNS integer LANGUAGE plpgsql AS $$
DECLARE
    removed integer;
BEGIN
    DELETE FROM lookup_ticket WHERE expires_at <= now();
    GET DIAGNOSTICS removed = ROW_COUNT;
    RETURN removed;
END;
$$
"""


def upgrade() -> None:
    op.execute(RECORD_DDL)
    op.execute("CREATE INDEX previsit_by_person_day ON previsit_record (tc, visit_date)")
    op.execute("CREATE INDEX previsit_by_day ON previsit_record (visit_date, department_code)")
    op.execute(REVISION_DDL)
    op.execute(TICKET_DDL)
    op.execute("CREATE INDEX lookup_ticket_expiry ON lookup_ticket (expires_at)")

    op.execute(RECORD_GUARD)
    op.execute(
        "CREATE TRIGGER previsit_record_guard BEFORE UPDATE ON previsit_record "
        "FOR EACH ROW EXECUTE FUNCTION onvizit_previsit_record_guard()"
    )
    # onvizit_forbid_mutation() exists since 0001 and is used as it is.
    op.execute(
        "CREATE TRIGGER previsit_revision_append_only BEFORE UPDATE OR DELETE ON previsit_revision "
        "FOR EACH ROW EXECUTE FUNCTION onvizit_forbid_mutation()"
    )
    op.execute(
        "CREATE TRIGGER previsit_revision_no_truncate BEFORE TRUNCATE ON previsit_revision "
        "FOR EACH STATEMENT EXECUTE FUNCTION onvizit_forbid_mutation()"
    )
    op.execute(SWEEP)
    # Functions are executable by everyone by default; the sweep is for the booth's own role only.
    op.execute("REVOKE ALL ON FUNCTION onvizit_sweep_lookup_tickets() FROM PUBLIC")


def downgrade() -> None:
    # Drops the rows with the tables. The optional roles are cluster-wide and are not touched here;
    # their grants go with the tables.
    op.execute("DROP FUNCTION onvizit_sweep_lookup_tickets()")
    op.execute("DROP TABLE lookup_ticket")
    op.execute("DROP TABLE previsit_revision")
    op.execute("DROP TABLE previsit_record")
    op.execute("DROP FUNCTION onvizit_previsit_record_guard()")
