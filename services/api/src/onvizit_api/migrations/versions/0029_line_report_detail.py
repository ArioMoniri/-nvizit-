"""Line reports in full (the booth's "Sorun bildir" sheet, RB-57 follow-up).

``line_report`` gains what the admin needs to act on a report:

- ``reported_at``: the full time of the report (``reported_on`` stays, for the retention cut and the filters);
- ``screen``: the booth screen the report was sent from (``question``, ``narrative``, …);
- ``app_version``: the booth build; ``kit_version``: the first 16 hex of the department pack's hash;
- ``line_key``: one key per line (item, wording, clip or live, language), so repeated reports of the same line
  are counted together; indexed;
- the reasons the new sheet offers: ``no_sound`` ("Ses yok"), ``not_understood`` ("Soruyu anlamadım"),
  ``misheard`` ("Yanıtımı yanlış anladı"), ``slow`` ("Çok yavaş") and ``display`` ("Görüntü sorunu"), beside
  ``pronunciation`` and ``other``. The older ``question`` and ``media`` stay valid for reports already kept.

Rows already kept get ``reported_at`` from their day (midnight UTC) and their ``line_key`` from their columns.
Still no session, visit or identity; the note is de-identified before it is stored, as before.

Numbering: on the ``claude/onprem-adapters`` stack, 0027 (#312) and 0028 (#311) are taken; this one chains to
the highest head this branch holds (``0026_department_services``) and is re-chained to ``0028_previsit_query``
when merged.

Revision ID: 0029_line_report_detail
Revises: 0026_department_services
Create Date: 2026-12-22
"""

from alembic import op

revision = "0029_line_report_detail"
down_revision = "0026_department_services"
branch_labels = None
depends_on = None

OLD_CATEGORIES = ("pronunciation", "question", "media", "other")
CATEGORIES = (*OLD_CATEGORIES, "no_sound", "not_understood", "misheard", "slow", "display")


def _list(values: tuple[str, ...]) -> str:
    return ", ".join(f"'{v}'" for v in values)


def upgrade() -> None:
    op.execute("ALTER TABLE line_report DROP CONSTRAINT IF EXISTS line_report_category_check")
    op.execute(
        "ALTER TABLE line_report ADD CONSTRAINT line_report_category_check"
        f" CHECK (category IN ({_list(CATEGORIES)}))"
    )
    op.execute(
        """
ALTER TABLE line_report
    ADD COLUMN reported_at timestamptz,
    ADD COLUMN screen varchar(32),
    ADD COLUMN app_version varchar(64),
    ADD COLUMN kit_version varchar(64),
    ADD COLUMN line_key varchar(32)
"""
    )
    # The same key as :func:`onvizit_api.traces.line_key`: sha256 of the line's columns, first 32 hex.
    op.execute(
        """
UPDATE line_report SET
    reported_at = reported_on::timestamp AT TIME ZONE 'UTC',
    line_key = substr(encode(sha256(convert_to(
        coalesce(item_id, '') || '|' || coalesce(wording_id, '') || '|' || coalesce(clip_id, '') || '|'
        || CASE WHEN live THEN 'live' ELSE 'clip' END || '|' || language, 'UTF8')), 'hex'), 1, 32)
"""
    )
    op.execute("ALTER TABLE line_report ALTER COLUMN reported_at SET NOT NULL")
    op.execute("ALTER TABLE line_report ALTER COLUMN line_key SET NOT NULL")
    op.execute("CREATE INDEX line_report_line_key ON line_report (line_key, reported_at DESC)")
    op.execute("CREATE INDEX line_report_reported_at ON line_report (reported_at DESC)")


def downgrade() -> None:
    op.execute("DROP INDEX IF EXISTS line_report_reported_at")
    op.execute("DROP INDEX IF EXISTS line_report_line_key")
    op.execute(
        "ALTER TABLE line_report DROP COLUMN line_key, DROP COLUMN kit_version, DROP COLUMN app_version,"
        " DROP COLUMN screen, DROP COLUMN reported_at"
    )
    # The newer reasons fold into the older four, so no row is lost.
    op.execute("UPDATE line_report SET category = 'media' WHERE category IN ('no_sound', 'display')")
    op.execute(
        "UPDATE line_report SET category = 'other' WHERE category IN ('not_understood', 'misheard', 'slow')"
    )
    op.execute("ALTER TABLE line_report DROP CONSTRAINT IF EXISTS line_report_category_check")
    op.execute(
        "ALTER TABLE line_report ADD CONSTRAINT line_report_category_check"
        f" CHECK (category IN ({_list(OLD_CATEGORIES)}))"
    )
