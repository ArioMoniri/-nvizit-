"""``onvizit-audit-verify``: verify the audit, MEDLOG and event hash chains; rebuild projections."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import uuid

from sqlalchemy import select

from onvizit_api import audit, eventstore, medlog
from onvizit_api.db import make_engine, make_sessionmaker
from onvizit_api.models import Event


async def verify_all(database_url: str, session_id: str | None = None) -> dict[str, dict[str, object]]:
    engine = make_engine(database_url)
    try:
        async with make_sessionmaker(engine)() as db:
            report: dict[str, dict[str, object]] = {
                audit.ADMIN: (await audit.verify(db, audit.ADMIN)).as_dict(),
                audit.DATA_ACCESS: (await audit.verify(db, audit.DATA_ACCESS)).as_dict(),
                "medlog": (await medlog.verify(db)).as_dict(),
            }
            ids = (
                [uuid.UUID(session_id)]
                if session_id
                else (await db.execute(select(Event.session_id).distinct())).scalars().all()
            )
            bad: list[str] = []
            checked = 0
            for sid in ids:
                r = eventstore.verify_events(await eventstore.load(db, sid))
                checked += r.checked
                if not r.ok and r.first_bad:
                    bad.append(r.first_bad)
            report["events"] = {"ok": not bad, "checked": checked, "first_bad": bad[0] if bad else None}
            return report
    finally:
        await engine.dispose()


def main(argv: list[str] | None = None) -> int:
    from onvizit_api.config import get_settings

    parser = argparse.ArgumentParser(prog="onvizit-audit-verify")
    parser.add_argument("--database-url", default=None)
    parser.add_argument("--session-id", default=None)
    args = parser.parse_args(argv)
    url = args.database_url or get_settings().database_url
    report = asyncio.run(verify_all(url, args.session_id))
    sys.stdout.write(json.dumps(report, indent=2, sort_keys=True) + "\n")
    return 0 if all(v["ok"] for v in report.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
