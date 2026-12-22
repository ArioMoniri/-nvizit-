"""Which question pack an appointment's department is interviewed with (the "Bölüm formları" routing).

The appointment service sends its own department code and name, spelled its own way ("KARDİYOLOJİ
POLİKLİNİĞİ", "Kardiyoloji Kliniği", code "0012"), and may send its numeric department id as well
(``appointments[].department.id``). A department is matched, in this order, against:

0. the route whose service id is the department's id (``onvizitctl department-route import``);
1. the panel's route of the exact service code (``department_form_routes``, owner decisions 88-91);
2. a route whose code matches after folding (case, Turkish letters, a numeric code's leading zeros);
3. the admin's aliases (``department_route_aliases``: a code or a name and its pack), by match key;
4. a pack whose code or Turkish name matches the code or the name after folding.

Folding is Turkish-aware ("İ" and "I" are the capitals of "i" and "ı") and leaves out the words that only
say which kind of unit it is ("Polikliniği", "Kliniği", "Bölümü", "Servisi", "Birimi", "Anabilim Dalı").
Nothing matched: the general pack, with the requested code kept in the record (``_onvizit.pack.requested``)
and one count per day in ``department_route_misses``, which the health report and the panel list for the
last 7 days. Mapping that code or name (an alias or a route) clears its counts.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from typing import Any

from onvizit_obs import SafeError
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api import audit
from onvizit_api.canonical import utcnow
from onvizit_api.models import DepartmentFormRoute, DepartmentRouteAlias, DepartmentRouteMiss

FALLBACK = "genel"
MISS_DAYS = 7
MAX_LABEL = 160
_FOLD = str.maketrans("ÇçĞğÖöŞşÜüÂâÎîÛûı", "ccggoossuuaaiiuui")
#: Words that only name the kind of unit, left out at the end of a name (after folding).
SUFFIXES = (
    "poliklinigi",
    "poliklinik",
    "poli",
    "klinigi",
    "klinik",
    "bolumu",
    "bolum",
    "servisi",
    "birimi",
    "anabilim dali",
    "ana bilim dali",
    "ad",
)


def turkish_lower(text: str) -> str:
    """Lower case as Turkish has it: "İ" -> "i", "I" -> "ı" (Python's lower() turns "İ" into "i̇")."""
    return text.replace("İ", "i").replace("I", "ı").lower().replace("\u0307", "")


def match_key(text: str) -> str:
    """The key two spellings of one department share: Turkish-aware lower case, plain letters, single
    spaces, no unit word at the end; a numeric code without its leading zeros. Empty for nothing."""
    folded = re.sub(r"[^a-z0-9]+", " ", turkish_lower(text.strip()).translate(_FOLD)).strip()
    if folded.isdigit():
        return str(int(folded))
    changed = True
    while changed and folded:
        changed = False
        for suffix in SUFFIXES:
            if folded.endswith(" " + suffix) or (folded == suffix and suffix not in ("poli", "ad")):
                folded = folded[: -len(suffix)].strip()
                changed = True
                break
    return folded


def name_keys(text: str) -> set[str]:
    """The match keys of a name and of its parts: the words in brackets, the words outside them and each
    side of a slash or a dash ("Dahiliye (İç Hastalıkları)": the whole, "dahiliye",
    "ic hastaliklari")."""
    whole = match_key(text)
    parts = [re.sub(r"\([^)]*\)", " ", text), *re.findall(r"\(([^)]*)\)", text)]
    parts += [p for piece in list(parts) for p in re.split(r"/| - ", piece)]
    return {k for k in (whole, *(match_key(p) for p in parts)) if k}


def service_id_key(value: str | None) -> str:
    """A numeric department id as a route keeps it: digits only, no leading zeros ("" for none)."""
    text = (value or "").strip()
    return str(int(text)) if text.isdigit() and len(text) <= 16 else ""


@dataclass(frozen=True)
class Resolution:
    pack: str | None
    matched: bool  # False: the general pack because nothing matched (or no pack at all)
    via: str  # route_id | route | route_folded | alias | pack | fallback | none
    #: The service code of the route that matched (selects the department's form); None otherwise.
    service_code: str | None = None


def pack_keys(code: str, name: str) -> set[str]:
    """The keys a pack matches by itself: its code and its whole Turkish name. A part of the name
    ("İç Hastalıkları" of "Dahiliye (İç Hastalıkları)") is matched through an alias (discovery's
    automatic one, or the department list's), so the admin can take it back."""
    return {k for k in (match_key(code), match_key(code.replace("_", " ")), match_key(name)) if k}


async def resolve(
    db: AsyncSession,
    code: str | None,
    name: str | None,
    packs: Mapping[str, str],
    service_id: str | None = None,
) -> Resolution:
    """The pack for an appointment's department code, name and (optional) numeric id; ``packs`` maps pack
    code to Turkish name (empty: any routed or aliased pack is taken as it is)."""
    code, name = (code or "").strip(), (name or "").strip()

    def usable(pack: str | None) -> bool:
        return pack is not None and (pack in packs or not packs)

    if ident := service_id_key(service_id):
        route = (
            await db.execute(select(DepartmentFormRoute).where(DepartmentFormRoute.service_id == ident))
        ).scalar_one_or_none()
        if route is not None and usable(route.department):
            return Resolution(route.department, True, "route_id", route.service_code)
    if code:
        route = await db.get(DepartmentFormRoute, code[:8]) if len(code) <= 8 else None
        if route is not None and usable(route.department):
            return Resolution(route.department, True, "route", route.service_code)
    wanted = [k for k in (match_key(code), match_key(name)) if k]
    if not wanted:
        return Resolution(FALLBACK if usable(FALLBACK) else None, False, "fallback")
    if code:
        key = match_key(code)
        for route in (await db.execute(select(DepartmentFormRoute))).scalars():
            if match_key(route.service_code) == key and usable(route.department):
                return Resolution(route.department, True, "route_folded", route.service_code)
    for key in wanted:
        alias = await db.get(DepartmentRouteAlias, key)
        if alias is not None and usable(alias.department):
            return Resolution(alias.department, True, "alias")
    for key in wanted:
        for pack, pack_name in packs.items():
            if key in pack_keys(pack, pack_name):
                return Resolution(pack, True, "pack")
    return Resolution(FALLBACK if usable(FALLBACK) else None, False, "fallback")


async def record_miss(
    db: AsyncSession, code: str | None, name: str | None, on: dt.date | None = None
) -> None:
    """One more count today for a department that matched nothing (the code and name as sent)."""
    code, name = (code or "").strip()[:64], (name or "").strip()[:MAX_LABEL]
    key = match_key(code) or match_key(name)
    if not key:
        return
    stmt = insert(DepartmentRouteMiss).values(
        match_key=key[:MAX_LABEL], seen_on=on or utcnow().date(), code=code, name=name, count=1
    )
    await db.execute(
        stmt.on_conflict_do_update(
            index_elements=["match_key", "seen_on"],
            set_={
                "count": DepartmentRouteMiss.count + 1,
                "code": stmt.excluded.code,
                "name": stmt.excluded.name,
            },
        )
    )


async def unmapped(
    db: AsyncSession, *, days: int = MISS_DAYS, today: dt.date | None = None
) -> list[dict[str, Any]]:
    """The departments that reached the general pack in the last ``days`` days, most frequent first."""
    since = (today or utcnow().date()) - dt.timedelta(days=days - 1)
    rows = (
        await db.execute(select(DepartmentRouteMiss).where(DepartmentRouteMiss.seen_on >= since))
    ).scalars()
    found: dict[str, dict[str, Any]] = {}
    for row in rows:
        entry = found.setdefault(
            row.match_key,
            {
                "match_key": row.match_key,
                "code": row.code,
                "name": row.name,
                "count": 0,
                "last_seen": row.seen_on,
            },
        )
        entry["count"] += row.count
        if row.seen_on >= entry["last_seen"]:
            entry.update(code=row.code, name=row.name, last_seen=row.seen_on)
    out = sorted(found.values(), key=lambda e: (-e["count"], e["match_key"]))
    return [{**e, "last_seen": e["last_seen"].isoformat()} for e in out]


async def clear_misses(db: AsyncSession, texts: Iterable[str]) -> None:
    keys = {match_key(t) for t in texts if t and match_key(t)}
    if keys:
        await db.execute(delete(DepartmentRouteMiss).where(DepartmentRouteMiss.match_key.in_(keys)))


def _bad(field: str) -> SafeError:
    return SafeError("invalid_field", f"Geçersiz alan: {field}.", status_code=422, ids={"field": field})


async def list_aliases(db: AsyncSession) -> list[dict[str, Any]]:
    rows = (await db.execute(select(DepartmentRouteAlias).order_by(DepartmentRouteAlias.label))).scalars()
    return [
        {
            "match_key": r.match_key,
            "label": r.label,
            "department": r.department,
            "source": r.source,
            "updated_at": r.updated_at.isoformat(),
        }
        for r in rows
    ]


async def _audit(
    db: AsyncSession, actor_sub: str, actor_realm: str, action: str, key: str, **details: Any
) -> None:
    await audit.write(
        db,
        audit.ADMIN,
        actor_sub=actor_sub,
        actor_realm=actor_realm,
        action=action,
        target_type="department_route_alias",
        target_id=key,
        details=details,
    )


async def set_alias(
    db: AsyncSession,
    label: str,
    department: str,
    packs: Mapping[str, str],
    *,
    actor_sub: str,
    actor_realm: str,
) -> dict[str, Any]:
    """A code or a name of the appointment service and the pack its patients get (replaces the same key)."""
    label = (label or "").strip()
    key = match_key(label)
    if not key or len(label) > MAX_LABEL:
        raise _bad("label")
    if packs and department not in packs:
        raise _bad("department")
    row = await db.get(DepartmentRouteAlias, key, with_for_update=True)
    if row is None:
        row = DepartmentRouteAlias(
            match_key=key,
            label=label,
            department=department,
            updated_at=utcnow(),
            updated_by=actor_sub,
            source="admin",
        )
        db.add(row)
    else:
        row.label, row.department, row.updated_at, row.updated_by = label, department, utcnow(), actor_sub
        row.source = "admin"  # an automatic alias the admin confirmed or changed is the admin's now
    await db.flush()
    await clear_misses(db, [label])
    await _audit(db, actor_sub, actor_realm, "forms.alias_set", key, department=department)
    return {"match_key": key, "label": label, "department": department}


async def remove_alias(db: AsyncSession, label: str, *, actor_sub: str, actor_realm: str) -> bool:
    key = match_key(label or "")
    row = await db.get(DepartmentRouteAlias, key) if key else None
    if row is None:
        return False
    await db.delete(row)
    await _audit(db, actor_sub, actor_realm, "forms.alias_removed", key)
    return True
