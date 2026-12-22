"""Departments seen in the appointment service's answers, and where an alias came from.

``department_discovered``: one row per department (match key of its code, else of its name) that a
lookup's appointments named, with the code and name as sent, the first and last day it was seen and how
many lookups named it. No patient data: no T.C. number, appointment, time or doctor. ``suggested`` and
``suggestion`` hold the question pack its name matches (``exact``: a pack's code or Turkish name;
``alias``: a common other name of that department; ``partial``: a pack name inside it, shown only) and
``state`` what was done: ``new``, ``routed`` (a route, alias or pack already matched it), ``auto`` (an
exact or alias match applied as an alias with ``source`` ``auto``), ``mapped`` (by an admin) or
``reverted`` (an automatic alias the admin took back; never applied again).
``department_route_aliases.source``: ``admin`` (the panel or ``onvizitctl``) or ``auto``.

Revision ID: 0024_department_discovery
Revises: 0023_department_aliases
Create Date: 2026-12-22
"""

from alembic import op

revision = "0024_department_discovery"
down_revision = "0023_department_aliases"
branch_labels = None
depends_on = None

DDL = (
    """
CREATE TABLE department_discovered (
    match_key varchar(160) PRIMARY KEY,
    code varchar(64) NOT NULL,
    name varchar(160) NOT NULL,
    first_seen date NOT NULL,
    last_seen date NOT NULL,
    count integer NOT NULL CHECK (count > 0),
    suggested varchar(48),
    suggestion varchar(8) NOT NULL CHECK (suggestion IN ('exact', 'alias', 'partial', 'none')),
    state varchar(8) NOT NULL CHECK (state IN ('new', 'routed', 'auto', 'mapped', 'reverted'))
)
""",
    """
ALTER TABLE department_route_aliases
    ADD COLUMN source varchar(8) NOT NULL DEFAULT 'admin' CHECK (source IN ('admin', 'auto'))
""",
)


def upgrade() -> None:
    for statement in DDL:
        op.execute(statement)


def downgrade() -> None:
    op.execute("ALTER TABLE department_route_aliases DROP COLUMN IF EXISTS source")
    op.execute("DROP TABLE IF EXISTS department_discovered")
