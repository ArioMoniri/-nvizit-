"""Read-along reading data for research (``readalong_events``): how a research participant listened to and
read each spoken line, keyed by the research id alone.

One row per reading of one line on one screen: which wording was shown (its id and the sha256 of the shown
text; for the patient's own read-back and story no text hash, only counts), where its letter timing came
from (``provider``, ``forced``, ``estimated``, or ``none`` when no clock lit it), when the playback started
and ended (milliseconds since the visit's first reading: no clock time), how much was heard, the pauses, the
replays, the "read again from here" taps (sentence indexes), whether the patient scrolled ahead of the voice,
the voice speed, and up to 200 compact events. No free text, no session id. Written only for a visit with an
active ``research`` consent; the consent's terms version and text hash are kept on each row, so the wording
that allowed it is known. The rows go with their record: a withdrawal or the record's retention
(``research.retention_days``) deletes them (ON DELETE CASCADE).

Revision ID: 0033_readalong_events
Revises: 0026_department_services
Create Date: 2026-12-22

``down_revision`` names this branch's head; it is set to main's head when the PR is merged.
"""

from alembic import op

revision = "0033_readalong_events"
down_revision = "0026_department_services"
branch_labels = None
depends_on = None

SCREENS = "'question', 'readback', 'story', 'consent', 'research', 'passage', 'intro', 'summary', 'other'"
SOURCES = "'provider', 'forced', 'estimated', 'none'"

DDL = (
    f"""
CREATE TABLE readalong_events (
    seq bigserial PRIMARY KEY,
    research_id uuid NOT NULL REFERENCES research_records (research_id) ON DELETE CASCADE,
    recorded_on date NOT NULL,
    language varchar(8) NOT NULL,
    consent_terms_version varchar(64),
    consent_text_sha256 varchar(64),
    screen varchar(16) NOT NULL CHECK (screen IN ({SCREENS})),
    wording_id varchar(64) CHECK (wording_id ~ '^[a-z]+(:[a-z0-9_.-]{{1,56}})?$'),
    text_sha256 varchar(64) CHECK (text_sha256 ~ '^[0-9a-f]{{64}}$'),
    alignment_source varchar(12) NOT NULL CHECK (alignment_source IN ({SOURCES})),
    text_chars integer NOT NULL CHECK (text_chars BETWEEN 0 AND 20000),
    sentences integer NOT NULL CHECK (sentences BETWEEN 0 AND 500),
    duration_ms integer CHECK (duration_ms BETWEEN 0 AND 600000),
    started_ms integer NOT NULL CHECK (started_ms BETWEEN 0 AND 86400000),
    ended_ms integer NOT NULL CHECK (ended_ms BETWEEN 0 AND 86400000),
    played_ms integer NOT NULL CHECK (played_ms BETWEEN 0 AND 3600000),
    completed boolean NOT NULL,
    pauses integer NOT NULL CHECK (pauses BETWEEN 0 AND 1000),
    pause_ms integer NOT NULL CHECK (pause_ms BETWEEN 0 AND 3600000),
    replays integer NOT NULL CHECK (replays BETWEEN 0 AND 1000),
    from_here jsonb NOT NULL DEFAULT '[]'::jsonb,
    scrolled_ahead boolean NOT NULL,
    rate real CHECK (rate BETWEEN 0.25 AND 4),
    events jsonb NOT NULL DEFAULT '[]'::jsonb
)
""",
    "CREATE INDEX readalong_events_research ON readalong_events (research_id)",
    "CREATE INDEX readalong_events_line ON readalong_events (screen, wording_id, text_sha256)",
)


def upgrade() -> None:
    for statement in DDL:
        op.execute(statement)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS readalong_events")
