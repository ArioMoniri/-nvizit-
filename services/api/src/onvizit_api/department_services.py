"""The appointment service's department list, imported once: every department's question pack and form.

The hospital hands over its list of departments (CSV: a service code, a numeric id, a name, whether it is
in use). ``onvizitctl department-route import FILE`` reads it and, for each department in use:

- chooses its question pack: the file's own pack column when there is one (``--pack-column``), else the
  pack whose code or Turkish name the department's name is (``exact``), an admin alias or a part of a
  pack's name in brackets or after a slash (``alias``), the pack a form import would give it
  (``partial``: the children's pack for a children's service, a pack name inside the name); else none;
- finds its imported examination form (``department_form_versions``): the form of the same service code,
  else the form whose medical service id is the department's id, else the one form of the same name
  (folded as :func:`onvizit_api.department_routes.match_key` folds);
- writes its route (``department_form_routes``: the pack, the numeric id, the linked form) and an alias
  of its name, so that a department the service names but does not code still finds its pack.

The service code and the numeric id are both kept: the appointment service may send either. They are
kept apart because they overlap (code "33" and id 33 are two departments): the code is matched from
``appointments[].department.code`` and the id from ``appointments[].department.id`` only.

A department not in use is skipped. A dry run (:func:`plan` alone) changes nothing; the real run
(:func:`apply`) writes one ``admin_audit.v1`` row with counts and the file's hash, and one
``department_service_imports`` row with the lists the panel's "Bölüm formları" page shows. The file is
never kept.
"""

from __future__ import annotations

import csv
import hashlib
import io
import re
from collections import Counter
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from onvizit_protocols import ehr_forms
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api import audit
from onvizit_api.canonical import iso, utcnow
from onvizit_api.chain import lock_chain
from onvizit_api.department_routes import (
    FALLBACK,
    MAX_LABEL,
    clear_misses,
    match_key,
    name_keys,
    pack_keys,
    service_id_key,
)
from onvizit_api.models import (
    DepartmentDiscovered,
    DepartmentFormRoute,
    DepartmentFormVersion,
    DepartmentRouteAlias,
    DepartmentServiceImport,
)

__all__ = ["DEFAULT_COLUMNS", "ServiceListError", "Plan", "apply", "auto_pack", "last_import", "plan", "read"]

MAX_BYTES = 1 << 20
MAX_ROWS = 5000
LOCK = "department_forms"  # the forms import's lock: routes are written by both
DEFAULT_COLUMNS = {"code": "SERVISKODU", "id": "ID", "name": "SERVISADI", "active": "AKTIF"}
_CODE = re.compile(r"[A-Za-z0-9]{1,8}")
_ON = {"1", "true", "evet", "e", "yes", "y", "aktif", "a"}
_OFF = {"0", "false", "hayir", "hayır", "h", "no", "n", "pasif", "p"}
#: Words of the pack column that mean the general pack, and no pack at all.
_GENERAL = {"genel", "general"}
_NONE = {"", "-", "none", "yok"}


class ServiceListError(ValueError):
    """A file the importer would not read. The message names a row number or a column, never a value."""


@dataclass(frozen=True)
class Service:
    row: int
    code: str
    service_id: str
    name: str
    active: bool
    pack: str | None = None  # the pack column's decision; None: none given (auto)
    pack_given: bool = False


@dataclass
class Line:
    """One department of the file and what the import does with it."""

    service: Service
    pack: str | None
    via: str  # given | exact | alias | partial | none | inactive
    form: str | None = None
    form_by: str | None = None  # code | id | name
    action: str = "skip"  # new | update | same | skip
    notes: list[str] = field(default_factory=list)

    def view(self) -> dict[str, Any]:
        s = self.service
        return {
            "code": s.code,
            "id": s.service_id,
            "name": s.name,
            "pack": self.pack,
            "via": self.via,
            "form": self.form,
            "form_by": self.form_by,
        }


@dataclass
class Plan:
    lines: list[Line]
    forms_without_service: list[dict[str, str]]
    aliases: dict[str, tuple[str, str]]  # match key -> (label, pack)
    alias_conflicts: list[str]
    id_overlaps: int
    errors: list[str]
    sha256: str

    def summary(self) -> dict[str, Any]:
        active = [line for line in self.lines if line.service.active]
        return {
            "rows": len(self.lines),
            "inactive": len(self.lines) - len(active),
            "routes": sum(1 for line in active if line.action in ("new", "update", "same")),
            "routes_new": sum(1 for line in active if line.action == "new"),
            "routes_changed": sum(1 for line in active if line.action == "update"),
            "aliases": len(self.aliases),
            "alias_conflicts": len(self.alias_conflicts),
            "id_overlaps": self.id_overlaps,
            "by_pack": dict(sorted(Counter(line.pack or "-" for line in active).items())),
            "matched": [line.view() for line in active if line.form],
            "without_form": [line.view() for line in active if not line.form],
            "without_pack": [line.view() for line in active if not line.pack],
            "forms_without_service": self.forms_without_service,
        }


# ---------------------------------------------------------------- reading the file


def parse_columns(text: str | None) -> dict[str, str]:
    """``code=SERVISKODU,id=ID,name=SERVISADI,active=AKTIF``: which header holds what (code and name are
    needed; id and active may be left out with ``id=`` or ``active=``)."""
    columns = dict(DEFAULT_COLUMNS)
    for part in (text or "").split(","):
        if not part.strip():
            continue
        key, sep, value = part.partition("=")
        key = key.strip().lower()
        if not sep or key not in DEFAULT_COLUMNS:
            raise ServiceListError(f"--columns: use code=,id=,name=,active= (not {key!r})")
        columns[key] = value.strip()
    if not columns["code"] or not columns["name"]:
        raise ServiceListError("--columns: code and name are needed")
    return columns


def _decode(data: bytes) -> str:
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1254")  # a list saved by a Turkish spreadsheet program


def _active(value: str, row: int) -> bool:
    folded = value.strip().lower()
    if folded in _ON or not folded:
        return True
    if folded in _OFF:
        return False
    raise ServiceListError(f"row {row}: the active column is neither 1 nor 0")


def read(data: bytes, columns: Mapping[str, str], pack_column: str | None = None) -> list[Service]:
    """The departments of the file, in its order. Refused (:class:`ServiceListError`) when a needed column
    is missing, a code or an id is not one, or a code or an id is listed twice."""
    if len(data) > MAX_BYTES:
        raise ServiceListError("the file is larger than this importer reads")
    text = _decode(data)
    head = text.splitlines()[0] if text.strip() else ""
    delimiter = max(",;\t", key=head.count) if head else ","
    reader = csv.DictReader(io.StringIO(text), delimiter=delimiter)
    header = [h.strip() for h in reader.fieldnames or []]
    reader.fieldnames = header
    wanted = [columns["code"], columns["name"]]
    wanted += [c for c in (columns.get("id"), columns.get("active"), pack_column) if c]
    missing = [c for c in wanted if c not in header]
    if missing:
        raise ServiceListError(f"the file has no column {', '.join(missing)} (header: {', '.join(header)})")
    out: list[Service] = []
    codes: set[str] = set()
    ids: set[str] = set()
    for row, entry in enumerate(reader, start=2):
        if row - 1 > MAX_ROWS:
            raise ServiceListError("the file holds more rows than this importer reads")
        code = (entry.get(columns["code"]) or "").strip()
        name = " ".join((entry.get(columns["name"]) or "").split())
        if not code and not name:
            continue
        if not _CODE.fullmatch(code):
            raise ServiceListError(f"row {row}: the service code is not 1-8 letters or digits")
        if not name or len(name) > MAX_LABEL:
            raise ServiceListError(f"row {row}: no name, or a name longer than {MAX_LABEL}")
        raw_id = (entry.get(columns["id"]) or "").strip() if columns.get("id") else ""
        ident = service_id_key(raw_id)
        if raw_id and not ident:
            raise ServiceListError(f"row {row}: the id is not a number of up to 16 digits")
        if code.upper() in codes or (ident and ident in ids):
            raise ServiceListError(f"row {row}: a service code or id listed twice")
        codes.add(code.upper())
        if ident:
            ids.add(ident)
        active = _active(entry.get(columns["active"]) or "", row) if columns.get("active") else True
        pack, given = None, False
        if pack_column:
            value = (entry.get(pack_column) or "").strip()
            folded = value.lower()
            given = folded not in _NONE
            pack = FALLBACK if folded in _GENERAL else (value if given else None)
        out.append(Service(row, code, ident, name, active, pack, given))
    if not out:
        raise ServiceListError("the file holds no departments")
    return out


# ---------------------------------------------------------------- the pack of a department


def auto_pack(
    name: str, packs: Mapping[str, str], aliases: Mapping[str, str] | None = None
) -> tuple[str | None, str]:
    """``(pack, how)`` for a department's name: ``exact`` (a pack's code or Turkish name), ``alias`` (an
    admin alias, or a part of a pack's name: "İç Hastalıkları" of "Dahiliye (İç Hastalıkları)"),
    ``partial`` (what a form import would route it to), else ``(None, "none")``."""
    whole = match_key(name)
    for pack, pack_name in packs.items():
        if whole and whole in {match_key(pack), match_key(pack.replace("_", " ")), match_key(pack_name)}:
            return pack, "exact"
    for key in [whole, *sorted(name_keys(name) - {whole})]:
        if aliases and key in aliases and aliases[key] in packs:
            return aliases[key], "alias"
    keys = name_keys(name)
    for pack, pack_name in packs.items():
        if keys & (pack_keys(pack, pack_name) | name_keys(pack_name)):
            return pack, "alias"
    found = ehr_forms.default_department(name, packs, "")
    if found and found != FALLBACK:
        return found, "partial"
    return None, "none"


# ---------------------------------------------------------------- the plan (the dry run)


async def _forms(db: AsyncSession) -> dict[str, dict[str, str]]:
    """Every imported form's service code with its name and medical service id (the latest version)."""
    routes = {r.service_code: r for r in (await db.execute(select(DepartmentFormRoute))).scalars()}
    out: dict[str, dict[str, str]] = {}
    for row in (
        await db.execute(select(DepartmentFormVersion).order_by(DepartmentFormVersion.seq))
    ).scalars():
        summary = row.summary if isinstance(row.summary, dict) else {}
        route = routes.get(row.service_code)
        out[row.service_code] = {
            "code": row.service_code,
            "name": str(summary.get("service_name") or (route.service_name if route else "")),
            "id": service_id_key(str(summary.get("medical_service_id") or "")),
        }
    return out


def _link(service: Service, forms: Mapping[str, Mapping[str, str]]) -> tuple[str | None, str | None]:
    by_code = {code.upper(): code for code in forms}
    if service.code.upper() in by_code:
        return by_code[service.code.upper()], "code"
    folded = [code for code in forms if match_key(code) == match_key(service.code)]
    if len(folded) == 1:
        return folded[0], "code"
    if service.service_id:
        same = [code for code, f in forms.items() if f["id"] and f["id"] == service.service_id]
        if len(same) == 1:
            return same[0], "id"
    key = match_key(service.name)
    named = [code for code, f in forms.items() if key and match_key(f["name"]) == key]
    if len(named) == 1:
        return named[0], "name"
    return None, None


async def plan(db: AsyncSession, services: Sequence[Service], packs: Mapping[str, str], data: bytes) -> Plan:
    """What the import would do. Reads the database, writes nothing."""
    errors: list[str] = []
    alias_rows = list((await db.execute(select(DepartmentRouteAlias))).scalars())
    aliases_now = {a.match_key: a.department for a in alias_rows}
    # Aliases discovery applied by itself (``source`` auto) give way to the list: it is the admin's.
    automatic = {a.match_key for a in alias_rows if a.source == "auto"}
    routes = {r.service_code: r for r in (await db.execute(select(DepartmentFormRoute))).scalars()}
    forms = await _forms(db)
    lines: list[Line] = []
    for s in services:
        if not s.active:
            lines.append(Line(s, None, "inactive"))
            continue
        if s.pack_given:
            if s.pack not in packs:
                errors.append(f"row {s.row}: no question pack {s.pack!r}")
            line = Line(s, s.pack, "given")
        else:
            pack, how = auto_pack(s.name, packs, aliases_now)
            line = Line(s, pack, how)
        line.form, line.form_by = _link(s, forms)
        route = routes.get(s.code)
        if line.pack is None and line.form is None:
            line.action = "skip"
        elif route is None:
            line.action = "new"
        else:
            pack = line.pack if s.pack_given or line.pack else route.department
            if not s.pack_given and line.pack and line.pack != route.department:
                line.notes.append(f"kept {route.department} (the panel's choice)")
                pack = route.department
            line.pack = pack
            same = (route.department, route.service_name, route.service_id, route.form_code) == (
                pack,
                s.name,
                s.service_id or None,
                line.form,
            )
            line.action = "same" if same else "update"
        lines.append(line)
    linked = {line.form for line in lines if line.form}
    forms_without = [
        {"code": f["code"], "name": f["name"]} for code, f in forms.items() if code not in linked
    ]
    # One alias per name; a name two departments share with different packs gets none.
    wanted: dict[str, set[tuple[str, str]]] = {}
    for line in lines:
        key = match_key(line.service.name)
        if line.pack and line.action != "skip" and key and not key.isdigit():
            wanted.setdefault(key, set()).add((line.service.name, line.pack))
    aliases: dict[str, tuple[str, str]] = {}
    conflicts: list[str] = []
    for key, found in sorted(wanted.items()):
        if len({pack for _, pack in found}) > 1:
            conflicts.append(key)
            continue
        label, pack = sorted(found)[0]
        given = any(
            line.service.pack_given for line in lines if match_key(line.service.name) == key and line.pack
        )
        if key in aliases_now and not given and key not in automatic:
            continue  # an alias the admin set stays, unless the file decides
        if aliases_now.get(key) != pack or key in automatic:
            aliases[key] = (label, pack)
    codes = {match_key(s.code) for s in services if s.active}
    overlaps = sum(1 for s in services if s.active and s.service_id and s.service_id in codes)
    return Plan(lines, forms_without, aliases, conflicts, overlaps, errors, hashlib.sha256(data).hexdigest())


def table(p: Plan) -> list[str]:
    """The dry run's table and summary, one line per department."""
    out = [f"{'code':<8} {'id':<6} {'name':<44} {'pack':<28} {'how':<8} {'form':<12} action"]
    for line in p.lines:
        s = line.service
        form = f"{line.form} ({line.form_by})" if line.form else "-"
        note = f"  [{'; '.join(line.notes)}]" if line.notes else ""
        out.append(
            f"{s.code:<8} {s.service_id or '-':<6} {s.name[:44]:<44} {line.pack or '-':<28} "
            f"{line.via:<8} {form:<12} {line.action}{note}"
        )
    summary = p.summary()
    out.append("")
    out.append(
        f"{summary['rows']} rows, {summary['inactive']} not in use (skipped); "
        f"{summary['routes']} routes ({summary['routes_new']} new, {summary['routes_changed']} changed), "
        f"{summary['aliases']} aliases to write, {summary['alias_conflicts']} names left without an alias"
    )
    out.append(
        f"with a form: {len(summary['matched'])}; without a form: {len(summary['without_form'])}; "
        f"without a pack: {len(summary['without_pack'])}"
    )
    out.append("per pack: " + ", ".join(f"{k} {v}" for k, v in summary["by_pack"].items()))
    if p.forms_without_service:
        out.append(
            "forms no department of the list names: "
            + ", ".join(f"{f['code']} {f['name']}".strip() for f in p.forms_without_service)
        )
    if p.id_overlaps:
        out.append(
            f"{p.id_overlaps} ids are also service codes: map the service's id field to "
            "appointments[].department.id, never to department.code"
        )
    out += [f"refused: {e}" for e in p.errors]
    return out


# ---------------------------------------------------------------- the real run


async def apply(db: AsyncSession, p: Plan, *, actor_sub: str, actor_realm: str) -> dict[str, Any]:
    """Write the plan: routes, aliases, one audit row and the import's summary for the panel."""
    if p.errors:
        raise ServiceListError(p.errors[0])
    await lock_chain(db, LOCK)
    now = utcnow()
    for line in p.lines:
        s = line.service
        if line.action not in ("new", "update"):
            continue
        if s.service_id:  # the id moves to this department (a stale route may still hold it)
            for other in (
                await db.execute(
                    select(DepartmentFormRoute).where(
                        DepartmentFormRoute.service_id == s.service_id,
                        DepartmentFormRoute.service_code != s.code,
                    )
                )
            ).scalars():
                other.service_id = None
            await db.flush()
        route = await db.get(DepartmentFormRoute, s.code, with_for_update=True)
        if route is None:
            route = DepartmentFormRoute(service_code=s.code, updated_at=now, updated_by=actor_sub)
            db.add(route)
        route.service_name = s.name
        route.department = line.pack or FALLBACK
        route.service_id = s.service_id or None
        route.form_code = line.form
        route.updated_at, route.updated_by = now, actor_sub
        await db.flush()
    for key, (label, pack) in p.aliases.items():
        alias = await db.get(DepartmentRouteAlias, key, with_for_update=True)
        if alias is None:
            db.add(
                DepartmentRouteAlias(
                    match_key=key,
                    label=label,
                    department=pack,
                    updated_at=now,
                    updated_by=actor_sub,
                    source="admin",
                )
            )
        else:
            alias.label, alias.department, alias.updated_at, alias.updated_by = label, pack, now, actor_sub
            alias.source = "admin"
    await db.flush()
    routed = [line.service for line in p.lines if line.action != "skip" and line.service.active]
    await clear_misses(db, [t for s in routed for t in (s.code, s.service_id, s.name) if t])
    # Departments discovery saw are routed by the list now: no longer new, nor automatic.
    keys = {k for s in routed for k in (match_key(s.code), match_key(s.name)) if k}
    if keys:
        # An automatic alias of a code the list routes is superseded by the route: removed.
        await db.execute(
            delete(DepartmentRouteAlias).where(
                DepartmentRouteAlias.match_key.in_(keys), DepartmentRouteAlias.source == "auto"
            )
        )
        await db.execute(
            update(DepartmentDiscovered)
            .where(DepartmentDiscovered.match_key.in_(keys), DepartmentDiscovered.state.in_(("new", "auto")))
            .values(state="routed")
        )
    summary = p.summary()
    db.add(
        DepartmentServiceImport(created_at=now, created_by=actor_sub, source_sha256=p.sha256, summary=summary)
    )
    counts = {k: v for k, v in summary.items() if isinstance(v, int)}
    counts.update(
        matched=len(summary["matched"]),
        without_form=len(summary["without_form"]),
        without_pack=len(summary["without_pack"]),
        forms_without_service=len(summary["forms_without_service"]),
    )
    await audit.write(
        db,
        audit.ADMIN,
        actor_sub=actor_sub,
        actor_realm=actor_realm,
        action="forms.service_import",
        target_type="department_service_import",
        target_id=p.sha256,
        details=counts,
    )
    await db.flush()
    return summary


async def last_import(db: AsyncSession) -> dict[str, Any] | None:
    """The last real import, for the panel: when, by whom, and its summary."""
    row = (
        await db.execute(
            select(DepartmentServiceImport).order_by(DepartmentServiceImport.seq.desc()).limit(1)
        )
    ).scalar_one_or_none()
    if row is None:
        return None
    return {"at": iso(row.created_at), "by": row.created_by, "summary": row.summary}
