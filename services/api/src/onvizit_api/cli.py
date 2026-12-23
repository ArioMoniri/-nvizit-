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

``onvizit-admin settings get [KEY] | set KEY``: the runtime settings of the admin panel from the shell
(``onvizitctl settings``), for on-site staff who cannot use the panel yet. ``set`` reads the value from
standard input and writes it as the panel does: the same bounds and rules, one ``settings.update`` audit row
(realm ``local-cli``).

``onvizit-admin secret set NAME``: one write-only secret of the panel's store (``onvizitctl secrets set``),
read from standard input; audited as the panel's ``secret.set`` / ``secret.rotate``, the value never shown.

``onvizit-admin previsit verify | erase | retention``: the pre-visit rows (docs/contracts/previsit-sql.md).
``erase`` is the privileged erasure procedure for one person. It reads the TC number from standard input,
never from an argument, and prints counts only.

``onvizit-admin test-data purge [--before DATE] [--label PREFIX] [--dry-run]``: delete the acceptance test
rows (``is_test``) and the sessions tied to them (:mod:`onvizit_api.test_data`); refused, with nothing
changed, when a real row would be touched. ``acceptance remove`` deletes that patient's test rows too.
"""

from __future__ import annotations

import argparse
import asyncio
import datetime as dt
import json
import re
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
            if args.command == "disable-admin":
                ended = await local_auth.disable_user(db, args.username)
                return 0, [
                    f"account closed; {ended} open session(s) ended (reopen it on the panel's Hesaplar page)"
                ]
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


def _ask(prompt: str, *, hidden: bool) -> str:
    import getpass

    if hidden:
        return getpass.getpass(prompt)
    sys.stdout.write(prompt)
    sys.stdout.flush()
    return sys.stdin.readline().strip()


async def _enrol_admin(args: argparse.Namespace, settings: Any) -> int:
    """``onvizitctl admin enrol``: an account's first sign-in at the pod's terminal (root), when the panel
    cannot be used: a new password (hidden, twice), the authenticator secret shown here, one code. The
    same checks as the panel (password rules, the code at this clock plus root's clock offset, the lock
    after repeated failures); audited as ``admin.first_login`` with ``via: terminal``."""
    from onvizit_api import local_auth
    from onvizit_api.app import build_key_provider

    engine = make_engine(settings.database_url, "null")
    auth = local_auth.LocalAuth(settings, make_sessionmaker(engine), build_key_provider(settings))
    out = sys.stdout.write
    try:
        try:
            begun = await auth.begin_terminal_enrolment(args.username, fresh=args.new_code)
        except local_auth.AccountError as exc:
            sys.stderr.write(f"refused: {exc.code}\n")
            return 2
        password = _ask("New password (at least 14 characters, not the user name): ", hidden=True)
        if password != _ask("Again: ", hidden=True):
            sys.stderr.write("refused: the two passwords differ; nothing was changed\n")
            return 2
        out("Add this account to the authenticator app: enter the key by hand, or open the address\n")
        out("on the phone. It is the panel's QR code too; it stays until --new-code asks for another.\n")
        out(f"    key:     {begun['totp_secret']}\n")
        out(f"    address: {begun['otpauth_uri']}\n")
        if auth.clock_offset_s:
            out(f"    (codes are checked at this clock plus {auth.clock_offset_s} s)\n")
        for attempt in range(3):
            code = _ask("6-digit code from the app: ", hidden=False).replace(" ", "")
            try:
                await auth.complete_terminal_enrolment(args.username, password, code)
            except local_auth.AccountError as exc:
                if exc.code != "code_rejected" or attempt == 2:
                    sys.stderr.write(f"refused: {exc.code}\n")
                    return 2
                sys.stderr.write("the code was not accepted; wait for the next one and try again\n")
                continue
            out(
                f"{args.username}: enrolment complete. Sign in on the admin panel with the new password "
                "and a code.\n"
            )
            return 0
        return 2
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


def _pack_name(code: str) -> str | None:
    """The Turkish name of the pack ``code``, or None when no such pack is installed (the code itself
    where no packs can be read)."""
    names = _pack_names()
    return names.get(code) if names else code


async def _acceptance_patient(args: argparse.Namespace, database_url: str) -> tuple[int, list[str]]:
    """``acceptance add | list | remove``: the admin panel's acceptance test patients from the shell
    (owner decision 99). The T.C. number is read from standard input, never an argument, and must pass
    the checksum; it is never printed (the last two digits only)."""
    from onvizit_obs import SafeError

    from onvizit_api import acceptance_patients as ap
    from onvizit_api import local_auth

    engine = make_engine(database_url, "null")
    try:
        async with make_sessionmaker(engine)() as db, db.begin():
            if args.acceptance_command == "list":
                rows = await ap.list_all(db)
                lines = [
                    f"{r.label:<20} {ap.view(r)['tc_masked']}  {r.department_code:<16} "
                    f"{r.appointment_time.strftime('%H:%M') if r.appointment_time else '--:--'}  "
                    f"{ap.APPOINTMENT_PREFIX}{r.label}"
                    for r in rows
                ]
                return 0, lines or ["no acceptance test patients"]
            if args.acceptance_command == "remove":
                rows = [r for r in await ap.list_all(db) if r.label == args.label]
                if not rows:
                    return 2, ["refused: no acceptance test patient with that label"]
                # Its test rows go with it (on-site request): a re-run of the same appointment starts fresh.
                from onvizit_api import test_data
                from onvizit_api.app import build_storage
                from onvizit_api.config import get_settings

                try:
                    purged = await test_data.purge(
                        db, actor="acceptance-patient remove", label=args.label, exact=True,
                        storage=build_storage(get_settings()),
                    )  # fmt: skip
                except test_data.PurgeRefused as exc:
                    return 2, [f"refused: {exc} (nothing was removed)"]
                await local_auth.account_audit(
                    db, None, "acceptance_patient.deleted", "acceptance_patient", str(rows[0].id),
                    label=args.label, fields=[],
                )  # fmt: skip
                await db.delete(rows[0])
                return 0, [f"removed {args.label}", *purged.lines()]
            name = args.department_name or _pack_name(args.department)
            if name is None:
                return 2, [
                    f"refused: no question pack {args.department!r} (onvizitctl department-route list)"
                ]
            body: dict[str, Any] = {
                "label": args.label,
                "tc": _read_tc(),
                "first_name": args.first_name,
                "last_name": args.last_name,
                "department_code": args.department,
                "department_name": name,
                "doctor_name": args.doctor,
            }
            if args.time:
                body["appointment_time"] = args.time
            if args.sex:
                body["sex"] = args.sex
            try:
                if (age := _age_years(args.age, args.birth_date)) is not None:
                    body["age_years"] = age
                fields = ap.clean(body)
                row = await ap.create(db, fields, local_auth.CLI_REALM)
            except SafeError as exc:
                field = (getattr(exc, "ids", None) or {}).get("field")
                return 2, [f"refused: {exc.code}" + (f" ({field})" if field else "")]
            await local_auth.account_audit(
                db, None, "acceptance_patient.created", "acceptance_patient", str(row.id),
                label=row.label, fields=sorted(fields),
            )  # fmt: skip
            view = ap.view(row)
            return 0, [
                f"added {row.label}: {view['tc_masked']}, {row.department_code}, {view['appointment_id']}"
            ]
    finally:
        await engine.dispose()


def _since(raw: str) -> dt.timedelta | None:
    """``24h`` / ``7d`` → the span, None for anything else (1 hour to 400 days)."""
    unit = raw[-1:].lower()
    if unit not in ("h", "d") or not raw[:-1].isdigit():
        return None
    span = dt.timedelta(hours=int(raw[:-1])) if unit == "h" else dt.timedelta(days=int(raw[:-1]))
    return span if dt.timedelta(hours=1) <= span <= dt.timedelta(days=400) else None


async def _ops_red(since: str, database_url: str) -> tuple[int, list[str]]:
    """``ops red --since 24h``: the dashboard's red count (``/internal/ops/red``) without a caller token:
    the sessions whose clinical severity is red, by department, since then. Counts only, no identity."""
    from sqlalchemy import func

    from onvizit_api.canonical import utcnow
    from onvizit_api.models import SessionProjection

    span = _since(since)
    if span is None:
        return 2, ["refused: --since takes <N>h or <N>d (1h to 400d)"]
    engine = make_engine(database_url, "null")
    try:
        async with make_sessionmaker(engine)() as db:
            rows = (
                await db.execute(
                    select(SessionProjection.department, func.count())
                    .where(
                        (SessionProjection.clinical_severity == "red") | SessionProjection.red.is_(True),
                        SessionProjection.started_at >= utcnow() - span,
                    )
                    .group_by(SessionProjection.department)
                    .order_by(SessionProjection.department)
                )
            ).all()
    finally:
        await engine.dispose()
    lines = [f"{d or 'none':<28} {c}" for d, c in rows]
    return 0, [*lines, f"red sessions since {since}: {sum(c for _, c in rows)}"]


def _bad_birth_date() -> Exception:
    from onvizit_obs import SafeError

    return SafeError(
        "invalid_field", "Geçersiz alan: birth_date.", status_code=422, ids={"field": "birth_date"}
    )


def _age_years(age: int | None, birth_date: str | None) -> int | None:
    """The test patient's age in whole years: ``--age``, or ``--birth-date`` (YYYY-MM-DD) as of today in
    Turkey. A child's age makes the visit a child's (a parent answers, the child wording). Raises
    ``SafeError`` for a birth date that is not a date or lies in the future."""
    from onvizit_api import previsit_store

    if birth_date is None:
        return age
    try:
        born = dt.date.fromisoformat(birth_date)
    except ValueError:
        raise _bad_birth_date() from None
    today = dt.datetime.now(previsit_store.TZ).date()
    if born > today:
        raise _bad_birth_date()
    return today.year - born.year - ((today.month, today.day) < (born.month, born.day))


def _pack_names() -> dict[str, str]:
    from onvizit_protocols.registry import PackRegistry

    from onvizit_api.config import get_settings

    try:
        registry = PackRegistry.load(Path(get_settings().packs_dir))
    except Exception:  # noqa: BLE001 - no packs here: nothing to check the pack code against
        return {}
    return {d.code: d.name_tr for d in registry.departments()}


async def _department_import(
    args: argparse.Namespace, database_url: str, data: bytes
) -> tuple[int, list[str]]:
    """``department-route import``: the appointment service's department list (CSV on standard input)
    -> routes, aliases and the link to each department's imported form. ``--dry-run`` writes nothing."""
    from onvizit_api import department_services as ds
    from onvizit_api import local_auth

    try:
        columns = ds.parse_columns(args.columns)
        services = ds.read(data, columns, args.pack_column or None)
    except ds.ServiceListError as exc:
        return 2, [f"refused: {exc}"]
    engine = make_engine(database_url, "null")
    try:
        async with make_sessionmaker(engine)() as db, db.begin():
            planned = await ds.plan(db, services, _pack_names(), data)
            lines = ds.table(planned)
            if planned.errors:
                return 2, lines
            if args.dry_run:
                return 0, [*lines, "dry run: nothing was changed"]
            await ds.apply(db, planned, actor_sub="installer", actor_realm=local_auth.CLI_REALM)
            return 0, [*lines, "imported: the panel's Bölüm formları page shows the result"]
    finally:
        await engine.dispose()


async def _department_route(args: argparse.Namespace, database_url: str) -> tuple[int, list[str]]:
    """``department-route set | list | remove``: the admin aliases of the "Bölüm formları" routing (a code
    or a name of the appointment service and its pack), and the unmapped departments of the last 7 days."""
    from onvizit_obs import SafeError

    from onvizit_api import department_routes as dr
    from onvizit_api import local_auth
    from onvizit_api.models import DepartmentFormRoute

    engine = make_engine(database_url, "null")
    try:
        async with make_sessionmaker(engine)() as db, db.begin():
            who = {"actor_sub": "installer", "actor_realm": local_auth.CLI_REALM}
            if args.route_command == "set":
                try:
                    done = await dr.set_alias(db, args.match, args.pack, _pack_names(), **who)
                except SafeError as exc:
                    field = (getattr(exc, "ids", None) or {}).get("field")
                    return 2, [f"refused: {exc.code}" + (f" ({field})" if field else "")]
                return 0, [f"{done['label']} -> {done['department']} (match key {done['match_key']!r})"]
            if args.route_command == "remove":
                if await dr.remove_alias(db, args.match, **who):
                    return 0, [f"removed {args.match}"]
                return 2, ["refused: no alias with that code or name"]
            if args.route_command == "discovered":
                from onvizit_api import department_discovery

                found = await department_discovery.listing(db, _pack_names())
                lines = ["departments seen in the appointment service (code, name, lookups, last seen):"]
                for d in found:
                    now = f"-> {d['routed_to']} ({d['via']}{', auto' if d['state'] == 'auto' else ''})"
                    if d["routed_to"] is None:
                        hint = f"suggested {d['suggested']} ({d['suggestion']})" if d["suggested"] else ""
                        now = f"NEW, general pack {hint}".rstrip()
                    seen = f"{d['count']}x, last {d['last_seen']}"
                    lines.append(f"  {d['code'] or '-':<12} {d['name'][:40]:<40} {seen}  {now}")
                return 0, lines if found else [*lines, "  none yet (they appear after the first lookups)"]
            lines = ["aliases (code or name -> pack):"]
            lines += [
                f"  {a['label']:<32} -> {a['department']}{' (auto)' if a['source'] == 'auto' else ''}"
                for a in await dr.list_aliases(db)
            ] or ["  none"]
            routes = (
                await db.execute(select(DepartmentFormRoute).order_by(DepartmentFormRoute.service_code))
            ).scalars()
            lines.append("service-code routes (Bölüm formları):")
            lines += [
                f"  {r.service_code:<8} {r.service_name[:40]:<40} -> {r.department}"
                + (f"  id {r.service_id}" if r.service_id else "")
                + (f"  form {r.form_code}" if r.form_code else "")
                for r in routes
            ] or ["  none"]
            misses = await dr.unmapped(db)
            lines.append(f"unmapped in the last {dr.MISS_DAYS} days (interviewed with the general pack):")
            lines += [
                f"  {m['code'] or '-':<12} {m['name'][:40]:<40} {m['count']}x, last {m['last_seen']}"
                for m in misses
            ] or ["  none"]
            return 0, lines
    finally:
        await engine.dispose()


# --- onvizit-admin settings | secret -----------------------------------------------------------------


def _cli_actor() -> Any:
    from onvizit_api import local_auth
    from onvizit_api.auth import Principal

    return Principal(sub="installer", realm=local_auth.CLI_REALM, roles=frozenset({"platform_operator"}))


def parse_setting(key: str, text: str) -> Any:
    """The value ``text`` stands for under ``key``: a text setting takes the text as it is (a JSON string
    literal is read too); every other setting is JSON (``5000``, ``true``, ``null``, ``{"a": "b"}``,
    ``["%d.%m.%Y"]``). Raises ValueError for a key that does not exist or text that is not JSON."""
    from onvizit_api import settings_registry as reg

    spec = reg.REGISTRY.get(key)
    if spec is None:
        raise ValueError("unknown_key")
    text = text.removesuffix("\n").removesuffix("\r")
    options = spec.schema.get("enum")
    textual = spec.schema.get("type") == "string" or (options and all(isinstance(o, str) for o in options))
    if textual:
        if text.startswith('"'):
            try:
                decoded = json.loads(text)
            except ValueError:
                return text
            return decoded if isinstance(decoded, str) else text
        return text
    try:
        return json.loads(text)
    except ValueError:
        raise ValueError("not_json") from None


def _printable(key: str, value: Any) -> Any:
    """A value as the terminal may show it: an extra request body with its keys, tokens and secrets hidden."""
    from onvizit_api import settings_registry as reg

    return reg.redacted(value) if key == "model.extra_body" else value


def _shown(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True)


async def _voices_check(database_url: str) -> dict[str, Any]:
    """Owner decision 164: each character's voice as the settings stand, against the character's sex.
    ``ok`` is false when a voice is of the other sex; a voice of unknown sex is a warning."""
    from onvizit_api import settings_registry as reg
    from onvizit_api import settings_store

    engine = make_engine(database_url, "null")
    try:
        async with make_sessionmaker(engine)() as db, db.begin():
            snap = await settings_store.snapshot(db)
    finally:
        await engine.dispose()
    found = [
        {
            "key": key,
            "character": c.character,
            "provider": c.provider,
            "code": c.code,
            "severity": c.severity,
            "message": c.message,
        }
        for key, c in reg.voice_checks(snap.values)
    ]
    return {"ok": not any(f["severity"] == "error" for f in found), "findings": found}


async def _settings(args: argparse.Namespace, database_url: str, text: str | None) -> tuple[int, list[str]]:
    from onvizit_obs import SafeError

    from onvizit_api import settings_registry as reg
    from onvizit_api import settings_store
    from onvizit_api.config import get_settings

    engine = make_engine(database_url, "null")
    try:
        async with make_sessionmaker(engine)() as db, db.begin():
            snap = await settings_store.snapshot(db)
            if args.settings_command == "get":
                if args.key is None:
                    return 0, [
                        f"{key} = {_shown(_printable(key, snap.values[key]))}"
                        + ("  (changed)" if key in snap.changed else "")
                        for key in reg.REGISTRY
                    ]
                if args.key not in reg.REGISTRY:
                    return 2, ["refused: unknown_key"]
                return 0, [_shown(_printable(args.key, snap.values[args.key]))]
            try:
                value = parse_setting(args.key, text or "")
            except ValueError as exc:
                return 2, [f"refused: {exc}"]
            old = snap.values[args.key]
            try:
                profile = get_settings()
                done = await settings_store.put(
                    db,
                    args.key,
                    value,
                    expected_version=snap.version,
                    actor=_cli_actor(),
                    deployment=profile.deployment,
                    backups_dir=profile.backup_dir,
                )
            except SafeError as exc:
                lines = [f"refused: {exc.code}" + (f" ({args.key})" if exc.code == "out_of_bounds" else "")]
                if exc.code == "out_of_bounds":
                    lines += [
                        f"{c.message} ({key})"
                        for key, c in reg.voice_checks({**snap.values, args.key: value})
                        if c.severity == "error"
                    ]
                if exc.code == "model_not_allowed":
                    lines.append(
                        "model.allowed_names is set and does not list this name: add it there first "
                        "(`onvizitctl settings set model.allowed_names '[\"<model-name>\"]'`), "
                        "or empty that list"
                    )
                if exc.code == "out_of_bounds" and args.key in reg.SERVER_FOLDER_KEYS:
                    lines.append(
                        "a folder must be an absolute path that exists on this server now (another disk or "
                        "a mounted share), outside var/backups; never a URL or a user name"
                    )
                if exc.code == "out_of_bounds" and args.key in reg.URL_KEYS:
                    lines.append(
                        "an address must be http(s), with no user name or password, on loopback or a private "
                        "address; a host name must resolve to such addresses only (and be listed in "
                        "[network] allowed_hosts when that is set)"
                    )
                return 2, lines
            if done.version == snap.version:
                return 0, [f"{args.key} unchanged: {_shown(_printable(args.key, old))}"]
            spec = reg.REGISTRY[args.key]
            shown_new, shown_old = (_shown(_printable(args.key, v)) for v in (value, old))
            return 0, [
                f"{args.key} = {shown_new} (was {shown_old}; version {done.version})",
                "applied by the backup job at its next round (no restart)"
                if spec.applied_by == reg.BACKUP
                else f"applied by the {spec.applied_by} within 15 s"
                if spec.takes_effect == reg.LIVE
                else spec.takes_effect,
            ]
    finally:
        await engine.dispose()


async def _secret_set(name: str, value: str, settings: Any) -> tuple[int, list[str]]:
    from onvizit_obs import SafeError

    from onvizit_api import secrets_store
    from onvizit_api.app import build_key_provider

    engine = make_engine(settings.database_url, "null")
    try:
        async with make_sessionmaker(engine)() as db, db.begin():
            try:
                view = await secrets_store.put(db, build_key_provider(settings), name, value, _cli_actor())
            except SafeError as exc:
                return 2, [f"refused: {exc.code}"]
            return 0, [
                f"{name} set (version {view['version']}, fingerprint {view['fingerprint']}); "
                f"the {view['used_by']} reads it within 15 s"
            ]
    finally:
        await engine.dispose()


async def _test_data(args: argparse.Namespace, database_url: str) -> tuple[int, list[str]]:
    """``test-data purge``: delete the acceptance test rows (``is_test``) and their sessions; refuses, and
    changes nothing, when a real row would be touched. Counts only."""
    from onvizit_api import test_data
    from onvizit_api.app import build_storage
    from onvizit_api.config import get_settings

    try:
        before = dt.date.fromisoformat(args.before) if args.before else None
    except ValueError:
        return 2, ["refused: --before must be a date (YYYY-MM-DD)"]
    if args.label is not None and not re.fullmatch(r"[a-z0-9-]{1,32}", args.label):
        return 2, ["refused: --label is the start of an acceptance label (a-z, 0-9 and -)"]
    engine = make_engine(database_url, "null")
    try:
        async with make_sessionmaker(engine)() as db, db.begin():
            report = await test_data.purge(
                db,
                actor=args.actor,
                before=before,
                label=args.label,
                dry_run=args.dry_run,
                storage=None if args.dry_run else build_storage(get_settings()),
            )
    except test_data.PurgeRefused as exc:
        return 2, [f"refused: {exc} (nothing was deleted)"]
    finally:
        await engine.dispose()
    return 0, report.lines()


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


async def _acceptance_record(database_url: str, doc: Any) -> str:
    from onvizit_api import acceptance_runs

    engine = make_engine(database_url, "null")
    try:
        async with make_sessionmaker(engine)() as db, db.begin():
            run = await acceptance_runs.record(db, doc)
            verdict = "PASS" if run.passed else "FAIL"
            return f"stored {run.kind} run {str(run.id)[:8]}: {verdict} ({len(run.rows)} rows)"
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
    p = sub.add_parser("disable-admin", parents=[common], help="close an account (its sessions end)")
    p.add_argument("--username", required=True)
    p = sub.add_parser(
        "enrol-admin", parents=[common], help="finish an account's first sign-in at this terminal"
    )
    p.add_argument("--username", required=True)
    p.add_argument(
        "--new-code", action="store_true", help="a new authenticator secret instead of the pending one"
    )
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
    asub.add_parser(
        "record", parents=[common], help="store one acceptance or drill run read from standard input (JSON)"
    )
    p = asub.add_parser("add", parents=[common], help="a test patient; the T.C. number on standard input")
    p.add_argument(
        "--label", required=True, help="a-z, 0-9 and -, up to 32 (the appointment is TEST-<label>)"
    )
    p.add_argument("--department", required=True, help="the question pack's code")
    p.add_argument("--department-name", default="", help="default: the pack's Turkish name")
    p.add_argument("--time", default="", help="HH:MM of the appointment (default: none)")
    # Not words a note uses ("Hasta" is how the note names the patient; the record masks a name as written).
    p.add_argument("--first-name", default="Deneme")
    p.add_argument("--last-name", default="Kabuloğlu")
    p.add_argument("--doctor", default="Test Hekim")
    p.add_argument("--sex", choices=["F", "M"], help="the patient's sex (default: none, the booth asks)")
    when = p.add_mutually_exclusive_group()
    when.add_argument("--age", type=int, help="age in years (a child under 18 runs a child's visit)")
    when.add_argument("--birth-date", help="YYYY-MM-DD; the age in years is taken as of today")
    asub.add_parser("list", parents=[common], help="the test patients (T.C. masked)")
    p = asub.add_parser("remove", parents=[common], help="remove one test patient")
    p.add_argument("--label", required=True)
    ops = sub.add_parser("ops", help="the dashboard's counts, read from the database (onvizitctl ops)")
    osub = ops.add_subparsers(dest="ops_command", required=True)
    p = osub.add_parser("red", parents=[common], help="the red sessions by department (clinical severity)")
    p.add_argument("--since", default="24h", help="how far back: <N>h or <N>d (default 24h)")
    testdata = sub.add_parser("test-data", help="acceptance test rows (is_test) left by simulation rounds")
    tsub = testdata.add_subparsers(dest="test_data_command", required=True)
    p = tsub.add_parser(
        "purge",
        parents=[common],
        help="delete the is_test pre-visit rows and their sessions; never a real row",
    )
    p.add_argument("--before", default="", help="only rows whose visit date is before this day (YYYY-MM-DD)")
    p.add_argument("--label", default=None, help="only appointments TEST-<label...> (the start of a label)")
    p.add_argument("--dry-run", action="store_true", help="count what would be deleted, change nothing")
    p.add_argument("--actor", default="onvizitctl", help="work alias of the operator, for the audit row")
    routes = sub.add_parser("department-route", help="department routing: aliases and unmapped codes")
    rsub = routes.add_subparsers(dest="route_command", required=True)
    p = rsub.add_parser("set", parents=[common], help="a code or name of the appointment service -> a pack")
    p.add_argument("--match", required=True, help="the department code or name as the service sends it")
    p.add_argument("--pack", required=True, help="the question pack's code")
    rsub.add_parser("list", parents=[common], help="aliases, service-code routes and unmapped departments")
    rsub.add_parser(
        "discovered", parents=[common], help="departments seen in the appointment service, with suggestions"
    )
    p = rsub.add_parser("remove", parents=[common], help="remove an alias")
    p.add_argument("--match", required=True)
    p = rsub.add_parser(
        "import", parents=[common], help="the appointment service's department list (CSV on standard input)"
    )
    p.add_argument("--dry-run", action="store_true", help="print the table, change nothing")
    p.add_argument(
        "--columns",
        default="",
        help="which header holds what (default code=SERVISKODU,id=ID,name=SERVISADI,active=AKTIF)",
    )
    p.add_argument("--pack-column", default="", help="a column with each department's pack (optional)")
    evals = sub.add_parser("eval", help="model evaluation runs (onvizitctl eval)")
    esub = evals.add_subparsers(dest="eval_command", required=True)
    esub.add_parser("record", parents=[common], help="store a lane_eval document read from standard input")
    settings_p = sub.add_parser("settings", help="runtime settings, as the admin panel sets them")
    ssub = settings_p.add_subparsers(dest="settings_command", required=True)
    p = ssub.add_parser("get", parents=[common], help="one setting's value as JSON, or every setting")
    p.add_argument("key", nargs="?")
    p = ssub.add_parser("set", parents=[common], help="one setting; the value is read from standard input")
    p.add_argument("key")
    voices_p = sub.add_parser(
        "voices", help="each character's voice against the character's sex (decision 164)"
    )
    vsub = voices_p.add_subparsers(dest="voices_command", required=True)
    vsub.add_parser(
        "check", parents=[common], help="the voice settings as JSON; exit 1 on a voice of the other sex"
    )
    secret_p = sub.add_parser("secret", help="the panel's write-only secrets store")
    xsub = secret_p.add_subparsers(dest="secret_command", required=True)
    p = xsub.add_parser("set", parents=[common], help="one secret; the value is read from standard input")
    p.add_argument("name")
    p = sub.add_parser("slo", parents=[common], help="service-level burn of the lanes over 1 h and 6 h")
    p.add_argument("--json", action="store_true")
    p.add_argument("--min-calls", type=int, default=10, help="fewer calls in a window: no_data")
    args = parser.parse_args(argv)
    if getattr(args, "valid_hours", 1) < 1:
        parser.error("--valid-hours must be at least 1")
    url = args.database_url or get_settings().database_url
    if args.command == "enrol-admin":
        settings = get_settings()
        if args.database_url:
            settings = settings.model_copy(update={"database_url": url})
        return asyncio.run(_enrol_admin(args, settings))
    if args.command == "eval":
        try:
            n = asyncio.run(_eval_record(url, json.loads(sys.stdin.read())))
        except ValueError as exc:
            sys.stderr.write(f"refused: {exc}\n")
            return 2
        sys.stdout.write(f"stored {n} lane run(s)\n")
        return 0
    if args.command == "settings":
        from onvizit_obs import onnet

        # The panel's rule for endpoint host names, with this pod's ``[network] allowed_hosts``.
        onnet.GUARD.configure(allowed_hosts=get_settings().network_allowed_hosts.split(","))
        text = sys.stdin.read() if args.settings_command == "set" else None
        code, lines = asyncio.run(_settings(args, url, text))
        (sys.stdout if code == 0 else sys.stderr).write("\n".join(lines) + "\n")
        return code
    if args.command == "voices":
        doc = asyncio.run(_voices_check(url))
        sys.stdout.write(json.dumps(doc, sort_keys=True) + "\n")
        return 0 if doc["ok"] else 1
    if args.command == "secret":
        settings = get_settings()
        if args.database_url:
            settings = settings.model_copy(update={"database_url": url})
        value = sys.stdin.readline().strip()
        code, lines = asyncio.run(_secret_set(args.name, value, settings))
        (sys.stdout if code == 0 else sys.stderr).write("\n".join(lines) + "\n")
        return code
    if args.command == "ops":
        code, lines = asyncio.run(_ops_red(args.since, url))
        (sys.stdout if code == 0 else sys.stderr).write("\n".join(lines) + "\n")
        return code
    if args.command == "department-route" and args.route_command == "import":
        code, lines = asyncio.run(_department_import(args, url, sys.stdin.buffer.read()))
        (sys.stdout if code == 0 else sys.stderr).write("\n".join(lines) + "\n")
        return code
    if args.command == "department-route":
        code, lines = asyncio.run(_department_route(args, url))
        (sys.stdout if code == 0 else sys.stderr).write("\n".join(lines) + "\n")
        return code
    if args.command == "test-data":
        code, lines = asyncio.run(_test_data(args, url))
        (sys.stdout if code == 0 else sys.stderr).write("\n".join(lines) + "\n")
        return code
    if args.command == "acceptance" and args.acceptance_command == "record":
        try:
            line = asyncio.run(_acceptance_record(url, json.loads(sys.stdin.read())))
        except ValueError as exc:
            sys.stderr.write(f"refused: {exc}\n")
            return 2
        sys.stdout.write(line + "\n")
        return 0
    if args.command == "acceptance" and args.acceptance_command != "identities":
        code, lines = asyncio.run(_acceptance_patient(args, url))
        (sys.stdout if code == 0 else sys.stderr).write("\n".join(lines) + "\n")
        return code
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
