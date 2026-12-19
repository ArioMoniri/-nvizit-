"""Row access with SQL, against the pre-visit table exactly as the contract defines it (onprem-v1.md, 3.1).

Needs PostgreSQL (``ONVIZIT_TEST_PG``). The test creates its own database and drops only that one.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import os
import re
import secrets
from collections.abc import Iterator
from pathlib import Path
from urllib.parse import urlsplit, urlunsplit

import pytest
from onvizit_devtools.identities import IdentityGenerator

from sim.rows import TZ, NoRows, SqlRows

CONTRACT = Path(__file__).resolve().parents[3] / "docs/contracts/onprem-v1.md"
ADMIN_DSN = os.environ.get("ONVIZIT_TEST_PG")


def contract_ddl() -> str:
    text = CONTRACT.read_text(encoding="utf-8")
    section = text[text.index("### 3.1 `previsit_record`") :]
    found = re.search(r"<!-- sql: ddl -->\s*```sql\n(.*?)```", section, re.DOTALL)
    assert found, "the contract no longer carries the DDL of previsit_record"
    return found.group(1)


async def admin(statement: str) -> None:
    import asyncpg

    connection = await asyncpg.connect(ADMIN_DSN)
    try:
        await connection.execute(statement)
    finally:
        await connection.close()


@pytest.fixture
def database() -> Iterator[str]:
    if not ADMIN_DSN:
        pytest.skip("ONVIZIT_TEST_PG is not set")
    name = f"sim_rb39_{secrets.token_hex(6)}"
    asyncio.run(admin(f'CREATE DATABASE "{name}"'))
    parts = urlsplit(ADMIN_DSN)
    dsn = urlunsplit((parts.scheme, parts.netloc, f"/{name}", parts.query, parts.fragment))
    try:
        yield dsn
    finally:
        asyncio.run(admin(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))


def test_rows_of_today_are_read_with_the_contract_columns(database: str) -> None:
    import asyncpg

    today = dt.datetime.now(TZ).date()
    generator = IdentityGenerator(seed=39)
    tc, other = generator.tc(), generator.tc()

    async def prepare() -> None:
        connection = await asyncpg.connect(database)
        try:
            await connection.execute(contract_ddl())
            insert = (
                "INSERT INTO previsit_record (tc, appointment_id, visit_date, status) VALUES ($1, $2, $3, $4)"
            )
            await connection.execute(insert, tc, "R-A", today, "in_progress")
            await connection.execute(insert, tc, "R-B", today, "empty")
            await connection.execute(insert, tc, "R-OLD", today - dt.timedelta(days=1), "empty")
            await connection.execute(insert, other, "R-C", today, "empty")
        finally:
            await connection.close()

    async def set_red() -> None:
        connection = await asyncpg.connect(database)
        try:
            await connection.execute(
                "UPDATE previsit_record SET red = true, red_at = now() WHERE appointment_id = 'R-A'"
            )
        finally:
            await connection.close()

    asyncio.run(prepare())
    reader = SqlRows(database)
    rows = reader.rows(tc)
    assert rows is not None
    assert [row["appointment_id"] for row in rows] == ["R-A", "R-B"]
    assert {row["red"] for row in rows} == {False}
    assert rows[0]["status"] == "in_progress" and rows[0]["revision"] == 0 and rows[0]["approved"] is False
    before = {row["appointment_id"]: row["fp"] for row in rows}

    asyncio.run(set_red())
    after = {row["appointment_id"]: row for row in reader.rows(tc) or []}
    assert after["R-A"]["red"] is True and after["R-A"]["fp"] != before["R-A"]
    assert after["R-B"]["fp"] == before["R-B"]
    assert reader.followups("any") is None


def test_no_database_means_not_checked_never_a_guess() -> None:
    assert SqlRows("postgresql://nobody@127.0.0.1:1/none").rows("0") is None
    assert NoRows().rows("0") is None and NoRows().followups("s") is None
