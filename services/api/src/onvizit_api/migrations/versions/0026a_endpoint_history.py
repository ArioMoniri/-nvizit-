"""The connection page's persisted history (Bağlantılar redesign): per-endpoint hourly call counts, each
endpoint's last success and outage start, and the outages themselves ("Olay kaydı").

``endpoint_hourly``: one row per endpoint, clock hour and process run (``boot``): the calls that succeeded,
failed (of which ``client_error`` were refused as a bad request, a 4xx other than a refused key or the
quota) and were refused on purpose. A restart starts a new run, so the hour's counts add up across runs
instead of starting at zero; kept 7 days. Counts only: no route, status text or content.
``endpoint_state``: per endpoint, the last success, the last error (time and closed code) and since when
it has failed with no success in between; read back after a restart.
``endpoint_incident``: an endpoint failing for longer than five minutes, from its start to the first
success after it. Endpoint names and closed codes only.

Revision ID: 0026a_endpoint_history
Revises: 0026_department_services
Create Date: 2026-12-23
"""

from alembic import op

revision = "0026a_endpoint_history"
down_revision = "0026_department_services"
branch_labels = None
depends_on = None

DDL = (
    """
CREATE TABLE endpoint_hourly (
    endpoint varchar(48) NOT NULL,
    hour timestamptz NOT NULL,
    boot varchar(32) NOT NULL,
    ok integer NOT NULL DEFAULT 0,
    bad integer NOT NULL DEFAULT 0,
    client_error integer NOT NULL DEFAULT 0,
    disabled integer NOT NULL DEFAULT 0,
    PRIMARY KEY (endpoint, hour, boot)
)
""",
    "CREATE INDEX endpoint_hourly_hour ON endpoint_hourly (hour)",
    """
CREATE TABLE endpoint_state (
    endpoint varchar(48) PRIMARY KEY,
    last_success_at timestamptz,
    last_error_at timestamptz,
    last_error_code varchar(16),
    down_since timestamptz,
    down_code varchar(16),
    first_seen_at timestamptz NOT NULL,
    updated_at timestamptz NOT NULL
)
""",
    """
CREATE TABLE endpoint_incident (
    id bigserial PRIMARY KEY,
    endpoint varchar(48) NOT NULL,
    started_at timestamptz NOT NULL,
    ended_at timestamptz,
    code varchar(16)
)
""",
    "CREATE INDEX endpoint_incident_started ON endpoint_incident (started_at DESC)",
    "CREATE UNIQUE INDEX endpoint_incident_open ON endpoint_incident (endpoint) WHERE ended_at IS NULL",
)


def upgrade() -> None:
    for statement in DDL:
        op.execute(statement)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS endpoint_incident")
    op.execute("DROP TABLE IF EXISTS endpoint_state")
    op.execute("DROP TABLE IF EXISTS endpoint_hourly")
