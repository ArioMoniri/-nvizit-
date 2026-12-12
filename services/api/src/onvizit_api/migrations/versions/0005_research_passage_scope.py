"""Consent scope ``research_passage``: the research screen's own line for the read-aloud passage.

The patient may agree to research and, on a separate unticked line with its own text hash, to a short
fixed passage read aloud and recorded. The recording is voice-converted and stored under the research
record like the intake audio; withdrawal with the research code deletes it.

Revision ID: 0005
Revises: 0004
Create Date: 2026-12-12
"""

from alembic import op

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

SCOPES_V1 = "'health_data_processing', 'ai_processing_cross_border', 'voice_recording', 'research'"
SCOPES_V2 = f"{SCOPES_V1}, 'research_passage'"


def upgrade() -> None:
    op.execute("ALTER TABLE consent_ledger DROP CONSTRAINT consent_ledger_scope_check")
    op.execute(
        f"ALTER TABLE consent_ledger ADD CONSTRAINT consent_ledger_scope_check CHECK (scope IN ({SCOPES_V2}))"
    )


def downgrade() -> None:
    # NOT VALID: the append-only ledger keeps its research_passage rows
    op.execute("ALTER TABLE consent_ledger DROP CONSTRAINT consent_ledger_scope_check")
    op.execute(
        "ALTER TABLE consent_ledger ADD CONSTRAINT consent_ledger_scope_check "
        f"CHECK (scope IN ({SCOPES_V1})) NOT VALID"
    )
