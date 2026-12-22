"""Department routing from the appointment service: admin aliases and the unmapped codes seen.

``department_route_aliases``: a code or a name the appointment service sends (as the admin typed it, and
its match key: Turkish-aware lower case, "Polikliniği"/"Kliniği"/"Bölümü" and the like left out, a numeric
code without its leading zeros) and the question pack its patients are interviewed with. Edited in the
admin panel (*Bölüm formları*) and with ``onvizitctl department-route``.
``department_route_misses``: per match key and day, how often a department that matched no route, alias
or pack reached the general pack, with the code and name as sent (no patient data); the health report
and the panel list the last 7 days. Mapping the code or name clears its rows.

Revision ID: 0023_department_aliases
Revises: 0022_partial_saves
Create Date: 2026-12-22
"""

from alembic import op

revision = "0023_department_aliases"
down_revision = "0022_partial_saves"
branch_labels = None
depends_on = None

DDL = (
    """
CREATE TABLE department_route_aliases (
    match_key varchar(160) PRIMARY KEY,
    label varchar(160) NOT NULL,
    department varchar(48) NOT NULL,
    updated_at timestamptz NOT NULL,
    updated_by varchar(128) NOT NULL
)
""",
    """
CREATE TABLE department_route_misses (
    match_key varchar(160) NOT NULL,
    seen_on date NOT NULL,
    code varchar(64) NOT NULL,
    name varchar(160) NOT NULL,
    count integer NOT NULL CHECK (count > 0),
    PRIMARY KEY (match_key, seen_on)
)
""",
)


def upgrade() -> None:
    for statement in DDL:
        op.execute(statement)


def downgrade() -> None:
    op.execute("DROP TABLE IF EXISTS department_route_misses")
    op.execute("DROP TABLE IF EXISTS department_route_aliases")
