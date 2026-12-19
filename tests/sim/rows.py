"""Reading the pre-visit rows from outside the booth, the way the owner's service does.

The patient payload carries no ``red`` (safety property N7), so the red checks read the row instead:

- :class:`FixtureRows` asks the fixture booth's test-only control routes;
- :class:`SqlRows` runs the SQL of docs/contracts/onprem-v1.md section 3 against the instance's database
  (``ONVIZIT_SIM_PG``, a DSN given in the environment and never written down).

The identity number travels in a request body or as a bound SQL parameter, never in a URL or a log.
"""

from __future__ import annotations

import asyncio
import datetime as dt
from typing import Any, Protocol

import httpx

TZ = dt.timezone(dt.timedelta(hours=3))  # Türkiye, no daylight saving

ROWS_SQL = """
SELECT appointment_id, session_id::text AS session_id, status, revision, red,
       patient_story_approved_at IS NOT NULL AS approved,
       md5(coalesce(content_json::text, '') || coalesce(html, '') || coalesce(patient_story, '')
           || status || revision::text || red::text) AS fp
  FROM previsit_record
 WHERE tc = $1 AND visit_date = $2
 ORDER BY appointment_id
"""


class RowReader(Protocol):
    def rows(self, tc: str) -> list[dict[str, Any]] | None:
        """Today's rows of that number, or None when they cannot be read."""

    def followups(self, session_id: str) -> dict[str, Any] | None:
        """Follow-up records of a session (budget, rejected, items), or None when there is no store."""


class Planter(Protocol):
    def plant(self, session_id: str, text: str) -> bool:
        """Put one wrong sentence into the story the patient is about to see."""


class NoRows:
    """No row access: the red checks report ``not_checked``."""

    def rows(self, tc: str) -> list[dict[str, Any]] | None:
        return None

    def followups(self, session_id: str) -> dict[str, Any] | None:
        return None


class FixtureRows:
    def __init__(self, booth_url: str, *, timeout_s: float = 10.0) -> None:
        self._client = httpx.Client(base_url=booth_url, timeout=timeout_s)

    def rows(self, tc: str) -> list[dict[str, Any]] | None:
        answer = self._client.post("/_fixture/rows", json={"tc": tc})
        return list(answer.json()["rows"]) if answer.status_code == 200 else None

    def followups(self, session_id: str) -> dict[str, Any] | None:
        answer = self._client.post("/_fixture/followups", json={"session_id": session_id})
        return dict(answer.json()) if answer.status_code == 200 else None

    def plant(self, session_id: str, text: str) -> bool:
        answer = self._client.post("/_fixture/plant", json={"session_id": session_id, "text": text})
        return answer.status_code == 200


class SqlRows:
    """Rows from PostgreSQL. Follow-up records are not read here: their store is defined by RB-41."""

    def __init__(self, dsn: str) -> None:
        self._dsn = dsn

    def rows(self, tc: str) -> list[dict[str, Any]] | None:
        return asyncio.run(self._rows(tc))

    async def _rows(self, tc: str) -> list[dict[str, Any]] | None:
        import asyncpg  # the API's own driver; imported here so the scripted mode needs no database

        try:
            connection = await asyncpg.connect(self._dsn, timeout=10)
        except (OSError, asyncpg.PostgresError):
            return None
        try:
            found = await connection.fetch(ROWS_SQL, tc, dt.datetime.now(TZ).date())
        except asyncpg.PostgresError:
            return None
        finally:
            await connection.close()
        return [dict(record) for record in found]

    def followups(self, session_id: str) -> dict[str, Any] | None:
        return None
