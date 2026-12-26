"""Booth errors for the admin panel's "Kiosk hataları" page (owner request: booth errors go to admin).

``kiosk_error``: one row per error a booth met, with its short reference code (``B-`` and four Crockford
base32 characters, unique per kiosk and day), the kiosk (its rate-limit key and label), the time, the
error class, the endpoint (the route template, never a filled-in path), the error code and HTTP status,
and the correlation id. Never a T.C. number, an answer or any patient text. ``source`` says who saw the
error: the server answered it (``server``), or the booth reported it afterwards (``booth``: no answer
reached the server, or the answer could not be read).

Rows are kept as audit rows are: nothing deletes them automatically (the audit retention decision is
still open, compliance review A18). The table holds no patient data, so no erasure touches it.

Revision ID: 0034_kiosk_errors
Revises: 0026_department_services
Create Date: 2026-12-23
"""

from alembic import op

revision = "0034_kiosk_errors"
down_revision = "0026_department_services"
branch_labels = None
depends_on = None

CLASSES = ("rate_limited", "lookup_failed", "start_failed", "network", "server", "client")


def upgrade() -> None:
    classes = ", ".join(f"'{c}'" for c in CLASSES)
    op.execute(
        f"""
CREATE TABLE IF NOT EXISTS kiosk_error (
    id bigserial PRIMARY KEY,
    reference varchar(8) NOT NULL CHECK (reference ~ '^B-[0-9A-HJKMNP-TV-Z]{{4}}$'),
    day date NOT NULL,
    at timestamptz NOT NULL,
    kiosk varchar(128) NOT NULL,
    kiosk_label varchar(64) NOT NULL,
    error_class varchar(16) NOT NULL CHECK (error_class IN ({classes})),
    endpoint varchar(160) NOT NULL,
    method varchar(8) NOT NULL,
    code varchar(64) NOT NULL,
    status smallint NOT NULL,
    correlation_id varchar(64) NOT NULL,
    source varchar(8) NOT NULL CHECK (source IN ('server', 'booth')),
    CONSTRAINT kiosk_error_reference_per_day UNIQUE (kiosk, day, reference)
)
"""
    )
    op.execute("CREATE INDEX IF NOT EXISTS kiosk_error_at ON kiosk_error (at DESC)")
    op.execute("CREATE INDEX IF NOT EXISTS kiosk_error_reference ON kiosk_error (reference)")


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS kiosk_error")
