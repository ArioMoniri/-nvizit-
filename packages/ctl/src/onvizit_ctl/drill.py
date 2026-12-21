"""``onvizitctl db drill --yes``: the restore drill (issue 15), on a test pod, as one pass/fail table.

1. canary A, an acceptance test patient row (``restore-drill-a``, a made-up T.C. number with valid check
   digits, prefix 990, role words for names), is written while the pod runs;
2. ``db backup`` into ``var/backups/restore-drill-<time>.dump``, and the row count of every table;
3. canary B (``restore-drill-b``) is written after the backup;
4. the services stop, ``db restore`` replaces every table with the dump's, the services start again;
5. checked: the API is ready, canary A is back, canary B is gone, every table has the count it had at the
   backup, the schema revision is the same, and the audit, MEDLOG and event hash chains verify
   (``onvizit-audit-verify``);
6. canary A is deleted again; the dump is kept (``--keep-dump``) or removed.

Rows written between the backup and the restore are lost: that is what a restore does, so the drill is
refused in the production phase unless ``--force``. The canaries are test rows written straight to the
table, outside the admin panel, so they leave no audit row. Standard library and asyncpg only.
"""

from __future__ import annotations

import asyncio
import secrets
import sys
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

LABELS = ("restore-drill-a", "restore-drill-b")
_COUNT_TABLES = """
SELECT tablename FROM pg_tables WHERE schemaname = 'public' AND tablename <> 'alembic_version'
ORDER BY tablename
"""
_INSERT = """
INSERT INTO acceptance_patient (label, tc, first_name, last_name, department_code, department_name,
                                doctor_name, updated_by)
VALUES ($1, $2, 'Test', 'Hasta', 'drill', 'Drill', 'Hekim', 'onvizitctl-drill')
"""


def synthetic_tc(rng: Callable[[int], int] = secrets.randbelow) -> str:
    """A made-up T.C. number: prefix 990 (the devtools convention), random middle, valid check digits."""
    d = [9, 9, 0] + [rng(10) for _ in range(6)]
    d10 = ((d[0] + d[2] + d[4] + d[6] + d[8]) * 7 - (d[1] + d[3] + d[5] + d[7])) % 10
    d11 = (sum(d) + d10) % 10
    return "".join(map(str, [*d, d10, d11]))


@dataclass
class Row:
    name: str
    ok: bool
    code: str


class Db:
    """The few statements the drill needs, over one asyncpg connection per call (the pod stops between)."""

    def __init__(self, connect: Callable[[], Awaitable[Any]]) -> None:
        self.connect = connect

    async def _with(self, work: Callable[[Any], Awaitable[Any]]) -> Any:
        conn = await self.connect()
        try:
            return await work(conn)
        finally:
            await conn.close()

    def run(self, work: Callable[[Any], Awaitable[Any]]) -> Any:
        return asyncio.run(self._with(work))

    def add_canary(self, label: str) -> None:
        async def work(conn: Any) -> None:
            await conn.execute("DELETE FROM acceptance_patient WHERE label = $1", label)
            await conn.execute(_INSERT, label, synthetic_tc())

        self.run(work)

    def canaries(self) -> set[str]:
        async def work(conn: Any) -> set[str]:
            rows = await conn.fetch(
                "SELECT label FROM acceptance_patient WHERE label = ANY($1::text[])", list(LABELS)
            )
            return {r["label"] for r in rows}

        return set(self.run(work))

    def drop_canaries(self) -> None:
        self.run(
            lambda conn: conn.execute(
                "DELETE FROM acceptance_patient WHERE label = ANY($1::text[])", list(LABELS)
            )
        )

    def counts(self) -> dict[str, int]:
        async def work(conn: Any) -> dict[str, int]:
            out = {}
            for row in await conn.fetch(_COUNT_TABLES):
                name = row["tablename"]
                out[name] = int(await conn.fetchval(f'SELECT count(*) FROM "{name}"'))  # noqa: S608 - catalogue names
            return out

        return dict(self.run(work))

    def revision(self) -> str:
        return str(self.run(lambda conn: conn.fetchval("SELECT version_num FROM alembic_version")))


@dataclass
class Steps:
    """The pod's own operations, given by the command (and by tests)."""

    backup: Callable[[Path], Path]
    stop: Callable[[], bool]
    restore: Callable[[Path], None]
    boot: Callable[[], bool]
    chains_ok: Callable[[], tuple[bool, str]]
    say: Callable[[str], None]


def run(db: Db, steps: Steps, dump: Path, keep_dump: bool = False) -> list[Row]:
    rows: list[Row] = []
    started = time.monotonic()

    def step(name: str, ok: bool, code: str) -> bool:
        rows.append(Row(name, ok, code))
        steps.say(f"  {'ok  ' if ok else 'FAIL'} {name}: {code}")
        return ok

    db.add_canary(LABELS[0])
    before = db.counts()
    revision = db.revision()
    t0 = time.monotonic()
    steps.backup(dump)
    step(
        "backup",
        dump.is_file(),
        f"{dump.stat().st_size if dump.is_file() else 0} bytes, {time.monotonic() - t0:.1f} s",
    )
    if db.counts() != before:
        step("idle", False, "rows changed during the backup: run the drill on an idle test pod")
        return rows
    db.add_canary(LABELS[1])
    if not step("stop", steps.stop(), "services stopped"):
        return rows
    t0 = time.monotonic()
    try:
        steps.restore(dump)
        restored = (True, f"{time.monotonic() - t0:.1f} s")
    except Exception as exc:  # noqa: BLE001 - reported in the table; the pod is started again below
        restored = (False, type(exc).__name__)
    step("restore", *restored)
    t0 = time.monotonic()
    step("start", steps.boot(), f"API ready after {time.monotonic() - t0:.1f} s")
    if not restored[0]:
        return rows
    found = db.canaries()
    step(
        "canary written before the backup", LABELS[0] in found, "present" if LABELS[0] in found else "missing"
    )
    step(
        "canary written after the backup",
        LABELS[1] not in found,
        "gone" if LABELS[1] not in found else "still there",
    )
    after = db.counts()
    differ = sorted(t for t in before.keys() | after.keys() if before.get(t) != after.get(t))
    step(
        "row counts",
        not differ,
        f"{len(before)} tables as at the backup" if not differ else "differ: " + ",".join(differ),
    )
    step("schema revision", db.revision() == revision, revision)
    step("hash chains", *steps.chains_ok())
    db.drop_canaries()
    if not keep_dump:
        dump.unlink(missing_ok=True)
    rows.append(Row("total", all(r.ok for r in rows), f"{time.monotonic() - started:.0f} s"))
    return rows


def table(rows: list[Row]) -> str:
    width = max(len(r.name) for r in rows)
    lines = [f"{'PASS' if r.ok else 'FAIL'}  {r.name:<{width}}  {r.code}" for r in rows]
    ok = all(r.ok for r in rows)
    lines.append(f"restore drill: {'PASS' if ok else 'FAIL'}")
    return "\n".join(lines) + "\n"


def main_output(rows: list[Row]) -> int:
    sys.stdout.write(table(rows))
    return 0 if all(r.ok for r in rows) else 1
