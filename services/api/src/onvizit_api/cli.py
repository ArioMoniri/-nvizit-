"""Command-line tools of the api.

``onvizit-audit-verify``: verify the audit, MEDLOG and event hash chains; rebuild projections.

``onvizit-admin``: local admin accounts and booth devices of the on-prem profile, run on the pod by the
installer or an operator with shell access. It writes to the database only; a one-time password or a
device token is printed once on standard output and is never logged or stored in the clear.
"""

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


# --- onvizit-admin ------------------------------------------------------------------------------------


async def _admin(args: argparse.Namespace, database_url: str) -> tuple[int, list[str]]:
    from onvizit_api import local_auth

    engine = make_engine(database_url, "null")
    try:
        async with make_sessionmaker(engine)() as db, db.begin():
            if args.command in ("create-first-admin", "create-admin"):
                if args.command == "create-first-admin" and await local_auth.count_users(db):
                    return 2, ["refused: an admin account already exists (use create-admin or reset-admin)"]
                user, password = await local_auth.create_user(
                    db, args.username, args.role or ["platform_operator"], valid_hours=args.valid_hours
                )
                return 0, _password_lines(user.username, password, args.valid_hours)
            if args.command == "reset-admin":
                user, password = await local_auth.reset_user(db, args.username, valid_hours=args.valid_hours)
                return 0, _password_lines(user.username, password, args.valid_hours)
            if args.command == "device-add":
                device, token = await local_auth.add_device(db, args.label)
                return 0, [
                    f"device id: {device.id}",
                    f"device token: {token}",
                    "Shown once. Enter it on the kiosk's enrolment page; it is needed only while",
                    "booth_require_device_token is on.",
                ]
            if await local_auth.revoke_device(db, args.id):
                return 0, ["device revoked"]
            return 2, ["refused: no such active device"]
    except local_auth.AccountError as exc:
        return 2, [f"refused: {exc.code}"]
    finally:
        await engine.dispose()


def _password_lines(username: str, password: str, valid_hours: int) -> list[str]:
    return [
        f"username: {username}",
        f"one-time password: {password}",
        f"Shown once, valid for {valid_hours} hours. At first login the panel asks for a new password",
        "and sets up the one-time code; until then the account opens nothing else.",
    ]


def admin_main(argv: list[str] | None = None) -> int:
    from onvizit_api import local_auth
    from onvizit_api.config import get_settings

    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--database-url", default=None)
    hours = argparse.ArgumentParser(add_help=False)
    hours.add_argument("--valid-hours", type=int, default=local_auth.ONE_TIME_PASSWORD_HOURS)
    parser = argparse.ArgumentParser(prog="onvizit-admin", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for name, text in (
        ("create-first-admin", "the first account, at install; refused once any account exists"),
        ("create-admin", "a further account"),
    ):
        p = sub.add_parser(name, parents=[common, hours], help=text)
        p.add_argument("--username", required=True, help="a work alias, not a person's name")
        p.add_argument("--role", action="append", help="repeatable; default platform_operator")
    p = sub.add_parser("reset-admin", parents=[common, hours], help="lost password or authenticator")
    p.add_argument("--username", required=True)
    p = sub.add_parser("device-add", parents=[common], help="a kiosk token (optional device tokens)")
    p.add_argument("--label", required=True)
    p = sub.add_parser("device-revoke", parents=[common], help="close a kiosk token")
    p.add_argument("--id", required=True)
    args = parser.parse_args(argv)
    if getattr(args, "valid_hours", 1) < 1:
        parser.error("--valid-hours must be at least 1")
    url = args.database_url or get_settings().database_url
    code, lines = asyncio.run(_admin(args, url))
    (sys.stdout if code == 0 else sys.stderr).write("\n".join(lines) + "\n")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
