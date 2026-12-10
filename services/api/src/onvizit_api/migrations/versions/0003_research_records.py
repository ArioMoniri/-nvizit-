"""Drop FHIR export grants; add temporary intake recordings and anonymised research records.

The pre-visit summary is shown to the patient only: there is no HIS/FHIR export, so export grants
and pending ``export.fhir`` four-eyes actions go away.

intake_recordings: raw voice captured during the conversation. Temporary: deleted when the patient
answers the research question, and purged after 24 h.

research_records: one row per anonymised research record. No session id by design; the withdrawal
code hash is the only link back to the patient.

MEDLOG gains the ``voice_anonymise`` lane (voice conversion of research audio in services/inference).

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-10
"""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


LANES_V2 = "'ranker', 'planner', 'extraction', 'summary', 'stt', 'triage'"
LANES_V3 = f"{LANES_V2}, 'voice_anonymise'"


def upgrade() -> None:
    op.execute("ALTER TABLE medlog DROP CONSTRAINT medlog_lane_check")
    op.execute(f"ALTER TABLE medlog ADD CONSTRAINT medlog_lane_check CHECK (lane IN ({LANES_V3}))")
    op.execute("DROP TABLE export_grants")
    op.execute(
        "UPDATE pending_actions SET status = 'expired', decided_at = now() "
        "WHERE kind = 'export.fhir' AND status = 'pending'"
    )
    op.execute(
        """
        CREATE TABLE intake_recordings (
            id uuid PRIMARY KEY,
            session_id uuid NOT NULL,
            object_key text NOT NULL,
            content_type varchar(16) NOT NULL CHECK (content_type IN ('audio/webm', 'audio/ogg')),
            sha256 char(64) NOT NULL,
            bytes integer NOT NULL CHECK (bytes > 0),
            created_at timestamptz NOT NULL
        )
        """
    )
    op.execute("CREATE INDEX ix_intake_recordings_session ON intake_recordings (session_id, created_at)")
    op.execute("CREATE INDEX ix_intake_recordings_created ON intake_recordings (created_at)")
    op.execute(
        """
        CREATE TABLE research_records (
            research_id uuid PRIMARY KEY,
            withdrawal_code_sha256 char(64) NOT NULL UNIQUE,
            object_keys jsonb NOT NULL,
            created_at date NOT NULL
        )
        """
    )


def downgrade() -> None:
    # NOT VALID: write-once MEDLOG rows of the voice_anonymise lane stay
    op.execute("ALTER TABLE medlog DROP CONSTRAINT medlog_lane_check")
    op.execute(f"ALTER TABLE medlog ADD CONSTRAINT medlog_lane_check CHECK (lane IN ({LANES_V2})) NOT VALID")
    op.execute("DROP TABLE research_records")
    op.execute("DROP TABLE intake_recordings")
    op.execute(
        """
        CREATE TABLE export_grants (
            id uuid PRIMARY KEY,
            session_id uuid NOT NULL,
            grantee_sub varchar(128) NOT NULL,
            basis varchar(16) NOT NULL CHECK (basis IN ('four_eyes', 'break_glass')),
            action_id uuid,
            granted_at timestamptz NOT NULL,
            expires_at timestamptz NOT NULL
        )
        """
    )
    op.execute("CREATE INDEX ix_export_grants_lookup ON export_grants (session_id, grantee_sub, expires_at)")
    op.execute(
        "CREATE TRIGGER export_grants_append_only BEFORE UPDATE OR DELETE ON export_grants "
        "FOR EACH ROW EXECUTE FUNCTION onvizit_forbid_mutation()"
    )
    op.execute(
        "CREATE TRIGGER export_grants_no_truncate BEFORE TRUNCATE ON export_grants "
        "FOR EACH STATEMENT EXECUTE FUNCTION onvizit_forbid_mutation()"
    )
