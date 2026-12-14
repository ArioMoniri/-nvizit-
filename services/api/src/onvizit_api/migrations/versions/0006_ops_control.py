"""Ops control: configured model lines, usage records, GPU usage ledger and policy, stats baselines.

model_line: the lines services/inference is configured with (provider, endpoint host, model, timeout),
registered by inference at startup from its real configuration. Hosts only, never a URL with
credentials or a path. ``model_registry`` keeps the operator overrides (four-eyes).

usage_event: per-call usage of lines that MEDLOG does not record (text-to-speech): outcome, latency
and synthesised character count. No text, no clip content.

gpu_usage: GPU runtime and cost reported by the GPU controller as idempotent deltas (report_id), so
the totals survive a GPU shutdown, a container restart and the host stopping.

gpu_policy / gpu_command: the weekly keep-warm schedule, idle minutes and daily cost cap set from the
ops panel (approved four-eyes actions), and one-shot start/stop commands (one ops admin, audited;
action_id is NULL for those).

stats_reset: append-only baselines per stats group. A reset never deletes raw events or audit rows;
the panel counts from the latest baseline.

Revision ID: 0006
Revises: 0005
Create Date: 2026-12-14
"""

from alembic import op

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None

DDL = """
CREATE TABLE model_line (
    lane varchar(32) PRIMARY KEY,
    provider varchar(64) NOT NULL,
    endpoint_host varchar(255) NOT NULL,
    model varchar(128) NOT NULL,
    timeout_ms integer NOT NULL CHECK (timeout_ms > 0),
    enabled boolean NOT NULL,
    reported_at timestamptz NOT NULL
);
CREATE TABLE usage_event (
    id bigserial PRIMARY KEY,
    line varchar(32) NOT NULL,
    outcome varchar(32) NOT NULL,
    latency_ms integer CHECK (latency_ms >= 0),
    characters integer CHECK (characters >= 0),
    at timestamptz NOT NULL
);
CREATE INDEX ix_usage_event_line_at ON usage_event (line, at);
CREATE TABLE gpu_usage (
    report_id uuid PRIMARY KEY,
    day date NOT NULL,
    runtime_s double precision NOT NULL CHECK (runtime_s >= 0),
    cost_cents double precision NOT NULL CHECK (cost_cents >= 0),
    instance_type varchar(64),
    reported_at timestamptz NOT NULL
);
CREATE INDEX ix_gpu_usage_reported ON gpu_usage (reported_at);
CREATE TABLE gpu_policy (
    id smallint PRIMARY KEY CHECK (id = 1),
    schedule jsonb NOT NULL,
    idle_minutes integer CHECK (idle_minutes BETWEEN 5 AND 240),
    daily_cost_cap_cents integer CHECK (daily_cost_cap_cents BETWEEN 0 AND 100000),
    action_id uuid NOT NULL,
    updated_by varchar(128) NOT NULL,
    updated_at timestamptz NOT NULL
);
CREATE TABLE gpu_command (
    id uuid PRIMARY KEY,
    kind varchar(16) NOT NULL CHECK (kind IN ('start', 'stop')),
    action_id uuid,
    requested_by varchar(128) NOT NULL,
    created_at timestamptz NOT NULL,
    applied_at timestamptz,
    outcome varchar(64)
);
CREATE TABLE stats_reset (
    id bigserial PRIMARY KEY,
    stats_group varchar(32) NOT NULL,
    reset_at timestamptz NOT NULL,
    requested_by varchar(128) NOT NULL,
    approved_by varchar(128) NOT NULL,
    action_id uuid NOT NULL
);
CREATE INDEX ix_stats_reset_group ON stats_reset (stats_group, reset_at);
CREATE TRIGGER stats_reset_append_only BEFORE UPDATE OR DELETE ON stats_reset
    FOR EACH ROW EXECUTE FUNCTION onvizit_forbid_mutation();
CREATE TRIGGER stats_reset_no_truncate BEFORE TRUNCATE ON stats_reset
    FOR EACH STATEMENT EXECUTE FUNCTION onvizit_forbid_mutation()
"""


def upgrade() -> None:
    for statement in DDL.split(";\n"):
        if statement.strip():
            op.execute(statement)


def downgrade() -> None:
    for table in ("stats_reset", "gpu_command", "gpu_policy", "gpu_usage", "usage_event", "model_line"):
        op.execute(f"DROP TABLE {table}")
