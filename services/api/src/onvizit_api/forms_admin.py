"""Department examination forms: imported from the admin panel, kept in PostgreSQL, one active per
service code (owner decisions 88, 89 and 91).

An upload is the owner's department-forms export (``ehr_forms.SCHEMA_VERSION``). It is read in memory
and never kept: each department becomes a neutral field map (``ehr_forms.field_map``) and the filler's
selector map (``ehr_forms.selector_map``), stored as a new version when it changed. The source system's
address and endpoints are dropped by the parser. A new version is in use only once it is activated;
roll-back returns a service code to the version it used before (or to the general map). Each service
code is routed to a question pack (:func:`set_route`): a default from the service's name, editable.

At run time :class:`Forms` chooses what a session writes with: the active map of the appointment's
service code, else the department's signed file map (``content/forms``) or the general map, with the
selectors of the general form's fields. Every import, activation, roll-back and route change is one
``admin_audit.v1`` row with codes, counts and hashes: never a label of the form.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field
from typing import Any

from onvizit_obs import SafeError
from onvizit_protocols import ehr_forms, form_schema
from onvizit_protocols.form_map import FieldMap, check
from onvizit_protocols.form_maps import FormMapRegistry
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api import audit
from onvizit_api.auth import Principal
from onvizit_api.canonical import iso, utcnow
from onvizit_api.chain import lock_chain
from onvizit_api.models import (
    DepartmentFormActivation,
    DepartmentFormImport,
    DepartmentFormRoute,
    DepartmentFormVersion,
)

__all__ = ["Choice", "Forms", "activate", "import_export", "rollback", "set_route", "view"]

LOCK = "department_forms"
TARGET = "department_form"
WRITERS = ("platform_operator",)
MAX_BYTES = 32 << 20


def refused(reason: str) -> SafeError:
    """An export the importer would not take. ``reason`` names a service code or a rule, never a label."""
    return SafeError(
        "forms_refused",
        "Form dosyası içe aktarılamadı. Ayrıntı aşağıda; dosyayı düzeltip yeniden deneyin.",
        status_code=422,
        ids={"reason": reason[:500]},
    )


def not_found() -> SafeError:
    return SafeError("form_not_found", "Böyle bir bölüm formu ya da sürümü yok.", status_code=404)


@dataclass(frozen=True)
class Choice:
    """What a session writes with: the map and the selectors of the form's fields (may be empty)."""

    field_map: FieldMap
    selectors: Mapping[str, Any]
    service_code: str = ""


@dataclass
class Forms:
    """The imported maps, loaded once per version, beside the signed file maps."""

    files: Callable[[], FormMapRegistry]
    _maps: dict[str, FieldMap] = field(default_factory=dict)
    _selectors: dict[str, dict[str, Any]] = field(default_factory=dict)
    _seen: int = 0

    async def refresh(self, db: AsyncSession) -> None:
        """Load the versions stored since the last call (a version never changes once stored)."""
        rows = (
            await db.execute(
                select(DepartmentFormVersion)
                .where(DepartmentFormVersion.seq > self._seen)
                .order_by(DepartmentFormVersion.seq)
            )
        ).scalars()
        for row in rows:
            self._maps[row.version] = check(FieldMap.model_validate(row.field_map))
            self._selectors[row.version] = dict(row.selectors)
            self._seen = max(self._seen, row.seq)

    def by_version(self, version: str) -> FieldMap:
        """The map a stored ``form_map_version`` names: imported, else a file map (KeyError: none)."""
        found = self._maps.get(version)
        return found if found is not None else self.files().by_version(version)

    async def choose(self, db: AsyncSession, service_code: str, department: str | None) -> Choice:
        """The active form of ``service_code`` (of the form its route is linked to, when the department
        list linked one: ``department_services``); without one, the department's file map or the
        general map, with the general form's selectors for the fields it has."""
        route = await db.get(DepartmentFormRoute, service_code) if 0 < len(service_code) <= 8 else None
        form_code = route.form_code if route is not None and route.form_code else service_code
        active = await _active(db, form_code) if form_code else None
        if active is not None:
            await self.refresh(db)
            if active in self._maps:
                return Choice(self._maps[active], self._selectors[active], form_code)
        chosen = self.files().select(department)
        latest = (
            await db.execute(
                select(DepartmentFormImport.general_selectors)
                .order_by(DepartmentFormImport.seq.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        ids = {f.id for f in chosen.fields()}
        selectors = {key: value for key, value in (latest or {}).items() if key in ids}
        return Choice(chosen, selectors)


# ---- reading


async def _active(db: AsyncSession, service_code: str) -> str | None:
    return (
        await db.execute(
            select(DepartmentFormActivation.version)
            .where(DepartmentFormActivation.service_code == service_code)
            .order_by(DepartmentFormActivation.seq.desc())
            .limit(1)
        )
    ).scalar_one_or_none()


async def route_of(db: AsyncSession, service_code: str) -> str | None:
    """The pack a service code is routed to in the panel; None when it has no route."""
    route = await db.get(DepartmentFormRoute, service_code)
    return route.department if route is not None else None


async def view(db: AsyncSession, packs: Mapping[str, str]) -> dict[str, Any]:
    """The panel's page: every service code with its route, its versions and the active one."""
    routes = {r.service_code: r for r in (await db.execute(select(DepartmentFormRoute))).scalars()}
    versions: dict[str, list[DepartmentFormVersion]] = {}
    for row in (
        await db.execute(select(DepartmentFormVersion).order_by(DepartmentFormVersion.seq))
    ).scalars():
        versions.setdefault(row.service_code, []).append(row)
    out = []
    for code in sorted(set(routes) | set(versions)):
        route = routes.get(code)
        out.append(
            {
                "service_code": code,
                "service_name": route.service_name if route else "",
                "department": route.department if route else None,
                "service_id": route.service_id if route else None,
                "form_code": route.form_code if route else None,
                "active": await _active(db, code),
                "versions": [
                    {
                        "version": v.version,
                        "created_at": iso(v.created_at),
                        "created_by": v.created_by,
                        "form_sha256": v.form_sha256,
                        "summary": v.summary,
                    }
                    for v in versions.get(code, [])
                ],
            }
        )
    last = (
        await db.execute(select(DepartmentFormImport).order_by(DepartmentFormImport.seq.desc()).limit(1))
    ).scalar_one_or_none()
    return {
        "services": out,
        "packs": [{"code": code, "name": name} for code, name in sorted(packs.items())],
        "last_import": None
        if last is None
        else {"at": iso(last.created_at), "by": last.created_by, "summary": last.summary},
    }


async def schema(db: AsyncSession, forms: Forms, service_code: str) -> dict[str, Any]:
    """The JSON Schema of ``content_json`` for the service code's active form."""
    active = await _active(db, service_code)
    if active is None:
        raise not_found()
    await forms.refresh(db)
    return form_schema.content_schema(forms.by_version(active))


# ---- writing


async def _audit(
    db: AsyncSession, actor: Principal, action: str, target: str, details: dict[str, Any]
) -> None:
    await audit.write(
        db,
        audit.ADMIN,
        actor_sub=actor.sub,
        actor_realm=actor.realm,
        action=action,
        target_type=TARGET,
        target_id=target,
        details={**details, "assertion": actor.assertion()},
    )


def _digest(data: Any) -> str:
    return hashlib.sha256(json.dumps(data, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


async def import_export(
    db: AsyncSession,
    actor: Principal,
    data: bytes,
    *,
    base: FieldMap,
    packs: Mapping[str, str],
    fallback: str,
    activate_all: bool = False,
) -> dict[str, Any]:
    """Store every department of an export whose map changed as a new version, give each new service
    code its default route, and with ``activate_all`` activate the new versions. Returns what changed:
    ``activated`` lists the service codes (with their pack) whose form is now in use."""
    if len(data) > MAX_BYTES:
        raise refused("larger than this importer reads")
    try:
        raw = json.loads(data.decode("utf-8-sig"))
        forms = ehr_forms.parse(raw)
    except (UnicodeDecodeError, ValueError) as exc:
        reason = str(exc) if isinstance(exc, ehr_forms.FormsError) else "not a JSON file"
        raise refused(reason) from None
    built = []
    for form in forms:
        try:
            mapped = ehr_forms.field_map(form, base, version=ehr_forms.map_version(form.service_code, 0))
        except ehr_forms.FormsError as exc:
            raise refused(str(exc)) from None
        built.append((form, mapped, ehr_forms.selector_map(form, mapped)))
    await lock_chain(db, LOCK)
    now = utcnow()
    summary = {"departments": len(forms), "fields": sum(len(f.fields) for f in forms)}
    batch = DepartmentFormImport(
        created_at=now,
        created_by=actor.sub,
        source_sha256=hashlib.sha256(data).hexdigest(),
        general_selectors=ehr_forms.general_selectors(forms, base),
        summary=summary,
    )
    db.add(batch)
    await db.flush()
    created, unchanged, activated = [], 0, []
    for form, mapped, selectors in built:
        code = form.service_code
        previous = (
            await db.execute(
                select(DepartmentFormVersion)
                .where(DepartmentFormVersion.service_code == code)
                .order_by(DepartmentFormVersion.seq.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        content = mapped.model_dump(exclude={"version"})
        if (
            previous is not None
            and _digest({k: v for k, v in previous.field_map.items() if k != "version"}) == _digest(content)
            and previous.selectors == selectors
        ):
            unchanged += 1
            version = previous.version
        else:
            n = (
                1
                + (
                    await db.execute(
                        select(func.count())
                        .select_from(DepartmentFormVersion)
                        .where(DepartmentFormVersion.service_code == code)
                    )
                ).scalar_one()
            )
            version = ehr_forms.map_version(code, n)
            stored = check(mapped.model_copy(update={"version": version}))
            fields = list(stored.fields())
            db.add(
                DepartmentFormVersion(
                    import_seq=batch.seq,
                    service_code=code,
                    version=version,
                    form_sha256=form.sha256(),
                    field_map=stored.model_dump(mode="json"),
                    selectors=selectors,
                    summary={
                        "fields": len(fields),
                        "own_fields": sum(1 for f in fields if f.id not in {g.id for g in base.fields()}),
                        "history_fields": sum(
                            1 for f in fields if f.source is not None and f.source.rule == "section"
                        ),
                        "diagnosis": stored.diagnosis.kind,
                        # For linking the appointment service's department list to its form.
                        "service_name": form.service_name,
                        "medical_service_id": form.medical_service_id,
                        "skipped": dict(form.skipped),
                    },
                    created_at=now,
                    created_by=actor.sub,
                )
            )
            created.append(version)
        if await db.get(DepartmentFormRoute, code) is None:
            db.add(
                DepartmentFormRoute(
                    service_code=code,
                    service_name=form.service_name,
                    department=ehr_forms.default_department(form.service_name, packs, fallback),
                    updated_at=now,
                    updated_by=actor.sub,
                )
            )
        await db.flush()
        if activate_all and await _active(db, code) != version:
            db.add(
                DepartmentFormActivation(
                    service_code=code,
                    version=version,
                    reason="activate",
                    activated_at=now,
                    activated_by=actor.sub,
                )
            )
            activated.append({"service_code": code, "version": version})
    await db.flush()
    for entry in activated:
        entry["department"] = (await db.get(DepartmentFormRoute, entry["service_code"])).department  # type: ignore[union-attr]
    result = {**summary, "created": created, "unchanged": unchanged, "activated": activated}
    await _audit(
        db,
        actor,
        "forms.import",
        batch.source_sha256,
        {"created": len(created), "unchanged": unchanged, "activated": len(activated), **summary},
    )
    return result


async def activate(
    db: AsyncSession, actor: Principal, service_code: str, version: str | None, *, reason: str = "activate"
) -> dict[str, Any]:
    """Make ``version`` the form of ``service_code`` (None: back to the general map)."""
    await lock_chain(db, LOCK)
    if version is not None:
        row = (
            await db.execute(select(DepartmentFormVersion).where(DepartmentFormVersion.version == version))
        ).scalar_one_or_none()
        if row is None or row.service_code != service_code:
            raise not_found()
    previous = await _active(db, service_code)
    route = await db.get(DepartmentFormRoute, service_code)
    out = {
        "service_code": service_code,
        "active": version,
        "previous": previous,
        "department": route.department if route else None,
    }
    if previous == version:
        return {**out, "changed": False}
    db.add(
        DepartmentFormActivation(
            service_code=service_code,
            version=version,
            reason=reason if version is not None else "deactivate",
            activated_at=utcnow(),
            activated_by=actor.sub,
        )
    )
    await _audit(
        db,
        actor,
        f"forms.{reason if version else 'deactivate'}",
        service_code,
        {"version": version, "previous": previous},
    )
    await db.flush()
    return {**out, "changed": True}


async def rollback(db: AsyncSession, actor: Principal, service_code: str) -> dict[str, Any]:
    """Back to the version the service code used before the active one; the general map at the start."""
    current = await _active(db, service_code)
    history = (
        await db.execute(
            select(DepartmentFormActivation.version)
            .where(DepartmentFormActivation.service_code == service_code)
            .order_by(DepartmentFormActivation.seq.desc())
        )
    ).scalars()
    target = next((v for v in history if v != current), None)
    if current is None:
        raise SafeError("form_nothing_to_roll_back", "Geri dönülecek önceki bir sürüm yok.", status_code=409)
    return await activate(db, actor, service_code, target, reason="rollback")


async def set_route(
    db: AsyncSession, actor: Principal, service_code: str, department: str, packs: Mapping[str, str]
) -> dict[str, Any]:
    """Route ``service_code`` to the question pack ``department``."""
    if department not in packs:
        raise SafeError("unknown_department", "Böyle bir soru seti yok.", status_code=422)
    await lock_chain(db, LOCK)
    route = await db.get(DepartmentFormRoute, service_code)
    if route is None:
        raise not_found()
    previous = route.department
    route.department, route.updated_at, route.updated_by = department, utcnow(), actor.sub
    await _audit(db, actor, "forms.route", service_code, {"department": department, "previous": previous})
    await db.flush()
    return {"service_code": service_code, "department": department, "previous": previous}
