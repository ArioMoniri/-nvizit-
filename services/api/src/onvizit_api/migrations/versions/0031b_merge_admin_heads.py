"""Merge the admin branches' heads: endpoint history (0026a), monitoring (0027) and admin search (0031).

Revision ID: 0031b_merge_admin_heads
Revises: 0026a_endpoint_history, 0027_monitoring, 0031_admin_search
"""

from __future__ import annotations

revision = "0031b_merge_admin_heads"
# On the train 0027_monitoring is already an ancestor of 0031_admin_search: it is not named again.
down_revision = ("0026a_endpoint_history", "0031_admin_search")
branch_labels = None
depends_on = None


def upgrade() -> None:
    """Nothing to change: the three branches touch different tables."""


def downgrade() -> None:
    """Nothing to change."""
