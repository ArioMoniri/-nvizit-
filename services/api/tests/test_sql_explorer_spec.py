"""The SQL explorer's view spec classifies every column of every model table, checked without a database.

``test_sql_explorer.py::test_every_table_and_column_is_classified`` checks the same against a migrated
Postgres (integration only). This one runs everywhere, so a model column added without saying what the
explorer shows (as 0037 added ``research_records.is_test``) fails in the unit tests too. Tables made by raw
SQL and not by a model (``search_doc``, ``step_spans``, ...) stay the integration test's to check.
"""

from __future__ import annotations

from onvizit_api.models import Base
from onvizit_api.sql_explorer_views import EXCLUDED, TREATMENTS, VIEWS


def test_every_model_table_and_column_is_classified() -> None:
    tables = {t.name: {c.name for c in t.columns} for t in Base.metadata.tables.values()}
    assert set(tables) <= set(VIEWS) | set(EXCLUDED), sorted(set(tables) - set(VIEWS) - set(EXCLUDED))
    for table, columns in tables.items():
        if table in EXCLUDED:
            continue
        spec = VIEWS[table]
        assert set(spec) == columns, (table, sorted(columns - set(spec)), sorted(set(spec) - columns))
        assert set(spec.values()) <= set(TREATMENTS), table


def test_a_research_record_shows_whether_it_is_a_test_patients() -> None:
    """0037: the flag the test-data purge deletes by is shown as is (no patient data in it)."""
    assert VIEWS["research_records"]["is_test"] == "show"
