"""Command-line tools of the api.

``onvizit-audit-verify``: verify the audit, MEDLOG and event hash chains; rebuild projections.

``onvizit-admin``: local admin accounts and booth devices of the on-prem profile, run on the pod by the
installer or an operator with shell access. It writes to the database only; a one-time password or a
device token is printed once on standard output and is never logged or stored in the clear.

``onvizit-admin acceptance identities``: the acceptance test patients of the admin panel (owner decision 99)
as
``{"<label>": {"tc": "..."}}`` on standard output, for ``onvizitctl acceptance`` only; never logged.

``onvizit-admin eval record``: store one ``onvizitctl eval`` document (JSON on standard input; names and
numbers only, anything else is refused) for the admin panel's "Model değerlendirmesi" table (RB-40).

``onvizit-admin slo [--json] [--min-calls N]``: the model and speech lanes' service-level burn over 1 h and
6 h from the MEDLOG table (:mod:`onvizit_api.slo_burn`), for ``onvizitctl slo``; exit 1 when one burns.

``onvizit-admin previsit verify | erase | retention``: the pre-visit rows (docs/contracts/previsit-sql.md).
``erase`` is the privileged erasure procedure for one person. It reads the TC number from standard input,
never from an argument, and prints counts only.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import uuid
from pathlib import Path
from typing import Any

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


# --- onvizit-admin previsit ---------------------------------------------------------------------------


def _read_tc() -> str:
    """The TC number from standard input: typed without echo at a terminal, one line from a pipe. It is
    never a command-line argument, which would stay in the shell history and the process list."""
    if sys.stdin.isatty():
        import getpass

        return getpass.getpass("TC: ").strip()
    return sys.stdin.readline().strip()


async def _previsit(args: argparse.Namespace, database_url: str) -> tuple[int, list[str]]:
    from onvizit_api import previsit_store

    engine = make_engine(database_url, "null")
    try:
        if args.previsit_command == "check":
            return await _previsit_check(engine, args.session_id)
        if args.previsit_command == "verify":
            async with make_sessionmaker(engine)() as db:
                report = await previsit_store.verify(db)
            return (0 if report.ok else 1), [json.dumps(report.as_dict(), indent=2, sort_keys=True)]

        from onvizit_api.app import build_storage
        from onvizit_api.config import get_settings

        settings = get_settings()
        if args.previsit_command == "retention":
            days = settings.previsit_retention_days
            if days is None:
                return 0, ["retention is not set: pre-visit rows are kept"]
            async with make_sessionmaker(engine)() as db, db.begin():
                rows = await previsit_store.apply_retention(db, build_storage(settings), days)
            return 0, [f"retention: {days} days", f"pre-visits erased: {rows}"]

        try:
            tc = previsit_store.tc_number.validate(_read_tc())
        except previsit_store.InvalidTc:
            return 2, ["refused: not a valid TC number"]
        async with make_sessionmaker(engine)() as db, db.begin():
            done = await previsit_store.erase_person(db, build_storage(settings), tc, actor=args.actor)
        return 0, [
            f"pre-visits erased: {done.rows}",
            f"revisions blanked: {done.revisions}",
            f"research files deleted: {done.research_objects}",
            f"lookup tickets deleted: {done.lookup_tickets}",
            *(f"record: {previsit_id}" for previsit_id in done.previsit_ids),
        ]
    except PermissionError as exc:
        return 2, [f"refused: {exc}"]
    finally:
        await engine.dispose()


async def _previsit_check(engine: Any, session_id: uuid.UUID) -> tuple[int, list[str]]:
    """``onvizit-admin previsit check``: what the admin panel checks on a row, for the row one session wrote
    (``onvizitctl acceptance``). Codes and check names only, never a value."""
    from onvizit_protocols.form_maps import FormMapRegistry

    from onvizit_api import admin_previsit, previsit_store
    from onvizit_api.config import get_settings
    from onvizit_api.models import PrevisitRecord

    settings = get_settings()
    forms = Path(settings.forms_dir) if settings.forms_dir else Path(settings.packs_dir).parent / "forms"
    maps = FormMapRegistry.load(forms)
    async with make_sessionmaker(engine)() as db:
        row = (
            await db.execute(select(PrevisitRecord).where(PrevisitRecord.session_id == session_id))
        ).scalar_one_or_none()
        if row is None:
            return 1, [json.dumps({"status": "not_found", "checks": []})]
        chain = await previsit_store.check(db, row.id)
        found = admin_previsit.checks(row, chain, maps.by_version)
    ok = row.status == "filled" and all(c["ok"] for c in found)
    return (0 if ok else 1), [json.dumps({"status": row.status, "checks": found}, sort_keys=True)]


async def _acceptance_identities(database_url: str) -> dict[str, dict[str, str]]:
    from onvizit_api import acceptance_patients

    engine = make_engine(database_url, "null")
    try:
        async with make_sessionmaker(engine)() as db:
            return await acceptance_patients.identities(db)
    finally:
        await engine.dispose()


async def _eval_record(database_url: str, doc: Any) -> int:
    from onvizit_api import eval_runs

    engine = make_engine(database_url, "null")
    try:
        async with make_sessionmaker(engine)() as db, db.begin():
            return await eval_runs.record(db, doc)
    finally:
        await engine.dispose()


async def _slo(database_url: str, min_calls: int) -> dict[str, Any]:
    from onvizit_api import slo_burn

    engine = make_engine(database_url, "null")
    try:
        async with make_sessionmaker(engine)() as db:
            return await slo_burn.report(db, min_calls)
    finally:
        await engine.dispose()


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
    previsit = sub.add_parser("previsit", help="pre-visit rows: verify, erase one person, retention")
    psub = previsit.add_subparsers(dest="previsit_command", required=True)
    psub.add_parser("verify", parents=[common], help="check every row against its revision history")
    p = psub.add_parser(
        "erase", parents=[common], help="erase one person; the TC number is read from standard input"
    )
    p.add_argument("--actor", required=True, help="work alias of the operator, for the audit row")
    psub.add_parser("retention", parents=[common], help="apply previsit retention; does nothing when unset")
    p = psub.add_parser(
        "check", parents=[common], help="the admin panel's checks of the row one session wrote (JSON)"
    )
    p.add_argument("--session-id", required=True, type=uuid.UUID)
    acceptance = sub.add_parser("acceptance", help="acceptance test patients (onvizitctl acceptance)")
    asub = acceptance.add_subparsers(dest="acceptance_command", required=True)
    asub.add_parser("identities", parents=[common], help="the test identities as JSON on standard output")
    evals = sub.add_parser("eval", help="model evaluation runs (onvizitctl eval)")
    esub = evals.add_subparsers(dest="eval_command", required=True)
    esub.add_parser("record", parents=[common], help="store a lane_eval document read from standard input")
    p = sub.add_parser("slo", parents=[common], help="service-level burn of the lanes over 1 h and 6 h")
    p.add_argument("--json", action="store_true")
    p.add_argument("--min-calls", type=int, default=10, help="fewer calls in a window: no_data")
    args = parser.parse_args(argv)
    if getattr(args, "valid_hours", 1) < 1:
        parser.error("--valid-hours must be at least 1")
    url = args.database_url or get_settings().database_url
    if args.command == "eval":
        try:
            n = asyncio.run(_eval_record(url, json.loads(sys.stdin.read())))
        except ValueError as exc:
            sys.stderr.write(f"refused: {exc}\n")
            return 2
        sys.stdout.write(f"stored {n} lane run(s)\n")
        return 0
    if args.command == "acceptance":
        sys.stdout.write(json.dumps(asyncio.run(_acceptance_identities(url)), sort_keys=True) + "\n")
        return 0
    if args.command == "slo":
        from onvizit_api import slo_burn

        doc = asyncio.run(_slo(url, max(1, args.min_calls)))
        sys.stdout.write(json.dumps(doc, indent=1) + "\n" if args.json else slo_burn.table(doc))
        return 1 if doc["status"] == "fail" else 0
    if args.command == "previsit":
        code, lines = asyncio.run(_previsit(args, url))
        (sys.stderr if code == 2 else sys.stdout).write("\n".join(lines) + "\n")
        return code
    code, lines = asyncio.run(_admin(args, url))
    (sys.stdout if code == 0 else sys.stderr).write("\n".join(lines) + "\n")
    return code


if __name__ == "__main__":
    raise SystemExit(main())
