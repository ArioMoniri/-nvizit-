"""The admin panel's monitoring: per-minute rollups and the recent calls of every endpoint.

``metric_rollup``: one row per minute, metric and series (a lane, a route template, an endpoint name or
an outcome), written by the api from its own counters, its outbound calls and a few tables
(:mod:`onvizit_api.metric_rollup`). Counts and durations only: ``n`` (a count, the calls of a rate, the
samples of a gauge), ``total`` (the errors of a rate, the sum of a gauge or of the milliseconds of a
latency) and ``hist`` (a latency's bucket counts). Kept ``metrics_retention_days`` (default 90).

``endpoint_call``: the recent calls of each endpoint, both services' outbound calls and the api's own
routes: method, route label, parameter names, status, length, size, retry number, the lane or step that
called, an error code and the shape (field names, value kinds) of the request and error bodies. Never a
value: no identity number, name or text. Kept 7 days and at most ``endpoint_calls_max_rows`` rows.

Revision ID: 0027_monitoring
Revises: 0026_department_services
Create Date: 2026-12-22
"""

from alembic import op

revision = "0027_monitoring"
down_revision = "0026_department_services"
branch_labels = None
depends_on = None

DDL = (
    """
CREATE TABLE metric_rollup (
    bucket timestamptz NOT NULL,
    metric varchar(32) NOT NULL,
    series varchar(96) NOT NULL,
    n bigint NOT NULL DEFAULT 0,
    total double precision NOT NULL DEFAULT 0,
    hist integer[],
    PRIMARY KEY (metric, bucket, series)
)
""",
    "CREATE INDEX metric_rollup_bucket ON metric_rollup (bucket)",
    """
CREATE TABLE endpoint_call (
    id bigserial PRIMARY KEY,
    at timestamptz NOT NULL,
    service varchar(16) NOT NULL,
    endpoint varchar(32) NOT NULL,
    method varchar(8),
    route varchar(96) NOT NULL,
    query varchar(256),
    status varchar(16) NOT NULL,
    ok boolean NOT NULL,
    ms integer NOT NULL,
    bytes integer,
    retries smallint NOT NULL DEFAULT 0,
    caller varchar(48),
    error_code varchar(48),
    error_shape jsonb,
    request_shape jsonb
)
""",
    "CREATE INDEX endpoint_call_endpoint_at ON endpoint_call (endpoint, at DESC)",
    "CREATE INDEX endpoint_call_at ON endpoint_call (at)",
)


def upgrade() -> None:
    for statement in DDL:
        op.execute(statement)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS endpoint_call")
    op.execute("DROP TABLE IF EXISTS metric_rollup")
