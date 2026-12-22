"""The admin panel's global search (owner request 13): Turkish folding, the search index and its indexes.

``onvizit_fold(text)``: an immutable, pure SQL folding function (lower case, ``ı/İ/I`` -> ``i``,
``ş`` -> ``s``, ``ğ`` -> ``g``, ``ç`` -> ``c``, ``ö`` -> ``o``, ``ü`` -> ``u`` and the circumflex vowels).
It needs no extension, so the folding is the same on every PostgreSQL 16 the pod may run on; ``unaccent``
is not used (its dictionary is a setting of the server, so the same text could fold differently on two pods).

``pg_trgm`` (a trusted extension of the stock PostgreSQL 16 contrib package) is created when the server has
it; the infix (trigram) indexes are made only then. Without it the search still works on the full-text
indexes (whole words and word prefixes) and on the stored folded column of ``search_doc``.

``search_doc``: what the panel searches that is not a table row of its own: the question catalogue (the
signed packs and approved wording) and the active ICD tables. One row per question or code; ``folded`` is
generated from ``body``. ``search_source_state``: the fingerprint of what each source was indexed from.
Neither holds patient data. The other searched tables get expression indexes over the same folded text the
search queries; pre-visit rows are found only by id, appointment id, day, department, red and completion
(never by T.C. number or name), so they get plain b-tree indexes on ``session_id`` and ``appointment_id``.

Revision ID: 0031_admin_search
Revises: 0026_department_services
Create Date: 2026-12-22
"""

from alembic import op

revision = "0031_admin_search"
# The adapters stack (0027-0029) and the SQL explorer (0030) are on their own branches; the merge chains this
# after the highest head.
down_revision = "0026_department_services"
branch_labels = None
depends_on = None

FOLD = """
CREATE OR REPLACE FUNCTION onvizit_fold(value text) RETURNS text
LANGUAGE sql IMMUTABLE STRICT PARALLEL SAFE
AS $$ SELECT lower(translate(value, 'İIıŞşĞğÇçÖöÜüÂâÎîÛûÊêÉéÈèÀàÄäËëÏïÔô',
                                    'iiissggccoouuaaiiuueeeeeeaaaaeeiioo')) $$
"""

# The extension is optional: a server without the contrib package (or a role that may not create it) keeps
# going without the trigram indexes. A plpgsql block catches the error in its own sub-transaction.
TRGM = """
DO $$
BEGIN
    CREATE EXTENSION IF NOT EXISTS pg_trgm;
EXCEPTION WHEN OTHERS THEN
    RAISE NOTICE 'pg_trgm is not available (%); the search uses full-text indexes only', SQLERRM;
END
$$
"""

TABLES = (
    """
CREATE TABLE search_doc (
    id bigserial PRIMARY KEY,
    source varchar(16) NOT NULL,
    ref varchar(200) NOT NULL,
    code varchar(64) NOT NULL,
    title text NOT NULL,
    detail text NOT NULL DEFAULT '',
    department varchar(64),
    href text NOT NULL,
    body text NOT NULL,
    folded text GENERATED ALWAYS AS (onvizit_fold(body)) STORED,
    CONSTRAINT search_doc_one_ref UNIQUE (source, ref)
)
""",
    """
CREATE TABLE search_source_state (
    source varchar(16) PRIMARY KEY,
    fingerprint varchar(128) NOT NULL,
    rows integer NOT NULL,
    refreshed_at timestamptz NOT NULL
)
""",
)

#: (index name, table, folded expression). The same expressions are in ``onvizit_api.search_sources``; the
#: search tests check, with EXPLAIN, that each query of a source uses its index.
TEXT_INDEXES = (
    ("search_doc", "search_doc", "folded"),
    (
        "search_form",
        "department_form_routes",
        "onvizit_fold(service_code || ' ' || service_name || ' ' || coalesce(service_id, '') || ' '"
        " || department || ' ' || coalesce(form_code, ''))",
    ),
    ("search_prompt", "prompt_version", "onvizit_fold(prompt_id || ' ' || note || ' ' || status)"),
    (
        "search_line_report",
        "line_report",
        "onvizit_fold(category || ' ' || coalesce(item_id, '') || ' ' || coalesce(wording_id, '') || ' '"
        " || coalesce(clip_id, '') || ' ' || coalesce(department, ''))",
    ),
    (
        "search_media_job",
        "media_job",
        "onvizit_fold(kind || ' ' || provider || ' ' || status || ' ' || coalesce(failure_reason, ''))",
    ),
    ("search_audit", "audit_log", "onvizit_fold(action || ' ' || target_type || ' ' || target_id)"),
    ("search_account", "admin_users", "onvizit_fold(username || ' ' || (roles::text))"),
)

PLAIN_INDEXES = (
    "CREATE INDEX search_doc_source ON search_doc (source, code)",
    "CREATE INDEX search_record_session ON previsit_record (session_id)",
    "CREATE INDEX search_record_appointment ON previsit_record (appointment_id)",
    "CREATE INDEX search_line_report_trace ON line_report (trace_id)",
    "CREATE INDEX search_media_job_created ON media_job (created_at DESC)",
    "CREATE INDEX search_audit_at ON audit_log (at DESC)",
)

TRGM_INDEXES = """
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM pg_extension WHERE extname = 'pg_trgm') THEN
{statements}
    END IF;
END
$$
"""


def upgrade() -> None:
    op.execute(FOLD)
    op.execute(TRGM)
    for statement in TABLES:
        op.execute(statement)
    for name, table, expr in TEXT_INDEXES:
        op.execute(f"CREATE INDEX {name}_fts ON {table} USING gin (to_tsvector('simple', {expr}))")
    for statement in PLAIN_INDEXES:
        op.execute(statement)
    trgm = "\n".join(
        f"        EXECUTE $i$CREATE INDEX {name}_trgm ON {table} USING gin (({expr}) gin_trgm_ops)$i$;"
        for name, table, expr in TEXT_INDEXES
    )
    op.execute(TRGM_INDEXES.format(statements=trgm))


def downgrade() -> None:
    for name, _, _ in TEXT_INDEXES:
        op.execute(f"DROP INDEX IF EXISTS {name}_trgm")
        op.execute(f"DROP INDEX IF EXISTS {name}_fts")
    for statement in PLAIN_INDEXES:
        op.execute(f"DROP INDEX IF EXISTS {statement.split()[2]}")
    op.execute("DROP TABLE IF EXISTS search_source_state")
    op.execute("DROP TABLE IF EXISTS search_doc")
    op.execute("DROP FUNCTION IF EXISTS onvizit_fold(text)")
    # pg_trgm stays: other objects of the database may use it, and it holds no data.
