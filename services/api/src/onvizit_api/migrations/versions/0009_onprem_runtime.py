"""On-prem runtime tables. First part (RB-10): local admin accounts, their sessions, booth devices.

The on-prem profile has no identity server. ``admin_users`` holds the accounts of the admin panel (a
work alias, a scrypt password hash, a one-time-code secret sealed with the key file, lock state),
``admin_sessions`` the server-side sessions (only the SHA-256 of the cookie value) and ``booth_devices``
the kiosks enrolled when ``booth_require_device_token`` is on (only the SHA-256 of the device token).
No patient data is in any of them. All three are additive: no existing table changes, and the cloud
profile never reads them.

The other parts of this revision (runtime settings and secrets, usage columns) belong to RB-11 and RB-15
and are added to the DDL lists below.

Revision ID: 0009
Revises: 0008 (0007 while the pre-visit revision is not in the tree)
Create Date: 2026-12-19
"""

from pathlib import Path

from alembic import op

revision = "0009"
# 0008 (pre-visit tables, RB-17) is written in parallel with this revision. It is the parent as soon as
# its file is in this folder; until then the chain continues from 0007 so each branch tests on its own.
down_revision = "0008" if any(Path(__file__).parent.glob("0008_*.py")) else "0007"
branch_labels = None
depends_on = None

AUTH_DDL = (
    """
CREATE TABLE admin_users (
    id uuid PRIMARY KEY,
    username varchar(64) NOT NULL UNIQUE,
    roles jsonb NOT NULL,
    password_hash text NOT NULL,
    must_change_password boolean NOT NULL DEFAULT true,
    password_expires_at timestamptz,
    totp_secret jsonb,
    totp_pending jsonb,
    totp_version integer NOT NULL DEFAULT 0,
    totp_last_step bigint,
    failed_count integer NOT NULL DEFAULT 0,
    locked_until timestamptz,
    disabled_at timestamptz,
    last_login_at timestamptz,
    created_at timestamptz NOT NULL
)
""",
    """
CREATE TABLE admin_sessions (
    token_hash char(64) PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES admin_users (id) ON DELETE CASCADE,
    scope varchar(16) NOT NULL CHECK (scope IN ('full', 'enrol')),
    totp_version integer NOT NULL,
    created_at timestamptz NOT NULL,
    last_seen_at timestamptz NOT NULL,
    destroyed_at timestamptz
)
""",
    "CREATE INDEX ix_admin_sessions_user ON admin_sessions (user_id)",
    """
CREATE TABLE booth_devices (
    id uuid PRIMARY KEY,
    label varchar(64) NOT NULL,
    token_hash char(64) NOT NULL UNIQUE,
    enrolled_at timestamptz NOT NULL,
    enrolled_by varchar(128) NOT NULL,
    last_seen_at timestamptz,
    revoked_at timestamptz
)
""",
)
AUTH_TABLES = ("admin_sessions", "admin_users", "booth_devices")


def upgrade() -> None:
    for statement in AUTH_DDL:
        op.execute(statement)


def downgrade() -> None:
    for table in AUTH_TABLES:
        op.execute(f"DROP TABLE IF EXISTS {table}")
